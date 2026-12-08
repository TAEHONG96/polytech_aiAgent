import asyncio
import json
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from google.genai import types
from pydantic import Field, StringConstraints, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.agent.schemas import Evidence, StrictInput, clean_text
from app.db import engine
from app.knowledge.embedding import Embedder, EmbeddingFailure, get_embedder
from app.knowledge.models import SourceType
from app.knowledge.search import calibrated_min_score, search_index
from app.models import Ticket, TicketEvent
from app.simulation.access import worker_scope
from app.simulation.models import SimulationRun
from app.simulation.post_support import collect, components, observed_history, post_run


class SearchArgs(StrictInput):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    limit: Annotated[int, Field(ge=1, le=5, strict=True)]


class TicketArgs(StrictInput):
    ticket_id: UUID


class TicketFilters(StrictInput):
    status: Literal["open", "in_progress", "waiting"] | None = None
    service: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    limit: Annotated[int, Field(ge=1, le=5, strict=True)] = 5


class OpenArgs(StrictInput):
    filters: TicketFilters


SPECS = {
    "search_similar_tickets": (SearchArgs, "Find resolved historical incidents. A similar incident is not the current cause."),
    "search_sop": (SearchArgs, "Find SOP excerpts relevant to the incident and its diagnostic questions."),
    "get_ticket_details": (TicketArgs, "Read a ticket linked by the user or previously returned by an authorized tool. Use a UUID."),
    "get_ticket_history": (TicketArgs, "Read recent status and edit events for an in-scope ticket UUID."),
    "get_open_tickets": (OpenArgs, "List open incidents only when the user asks about current or related active incidents."),
}


def tool_declaration(specs=SPECS) -> types.Tool:
    return types.Tool(function_declarations=[
        types.FunctionDeclaration(name=name, description=description, parameters_json_schema=schema.model_json_schema())
        for name, (schema, description) in specs.items()
    ])


@dataclass
class ToolOutcome:
    status: str
    payload: dict
    details: dict


def rejection(code: str, details: dict | None = None) -> ToolOutcome:
    return ToolOutcome("rejected", {"error": code}, {**(details or {}), "error_code": code})


class Toolbox:
    def __init__(self, user_id: UUID, ticket_id: UUID | None, provider: Embedder | None = None,
                 *, run_id: UUID | None = None):
        self.user_id = user_id
        self.ticket_id = ticket_id
        self.run_id = run_id
        self.allowed_tickets = {ticket_id} if ticket_id is not None else set()
        self.provider = provider
        self.evidence: dict[str, Evidence] = {}
        self._references: dict[tuple, str] = {}
        self._executed: set[tuple] = set()
        self._vectors: dict[str, list[float]] = {}
        self._search_attempts: dict[str, int] = {}
        self.embedding_requests = 0
        self.used_keyword_search = False

    def _add_source(self, **data) -> Evidence:
        signature = data["kind"], data["source_id"], data.get("chunk_index"), data.get("ticket_version")
        if signature in self._references:
            return self.evidence[self._references[signature]]
        key = f"K{len(self.evidence) + 1}"
        item = Evidence(key=key, **data)
        self.evidence[key] = item
        self._references[signature] = key
        return item

    def _ticket_source(self, kind: str, ticket: Ticket, content: str, version: int | None = None) -> Evidence:
        prefix = f"/api/v1/simulation-runs/{self.run_id}" if self.run_id else ""
        return self._add_source(
            kind=kind, source_id=ticket.id, title=clean_text(ticket.title, 160), content=clean_text(content, 1200),
            source_url=f"{prefix}/tickets/{ticket.id}", ticket_version=ticket.version if version is None else version,
        )

    def _read_tickets(self, name: str, args: TicketArgs | OpenArgs) -> list[Evidence]:
        with Session(engine()) as db:
            db.execute(text("SET LOCAL statement_timeout = '4s'"))
            worker_scope(db, self.user_id, self.run_id)
            restricted = post_run(db, db.get(SimulationRun, self.run_id)) if self.run_id else False
            if isinstance(args, OpenArgs):
                if restricted:
                    raise PermissionError("POST analysis is scoped to the selected ticket")
                filters = args.filters
                stmt = select(Ticket).where(
                    Ticket.simulation_run_id == self.run_id, Ticket.archived_at.is_(None),
                    Ticket.status.in_(("open", "in_progress", "waiting")),
                )
                if filters.status is not None:
                    stmt = stmt.where(Ticket.status == filters.status)
                if filters.service is not None:
                    stmt = stmt.where(Ticket.service == filters.service)
                tickets = db.scalars(stmt.order_by(Ticket.updated_at.desc(), Ticket.id).limit(filters.limit)).all()
                self.allowed_tickets.update(ticket.id for ticket in tickets)
                return [
                    self._ticket_source("OPEN_TICKET", ticket, self._ticket_text(ticket, summary=True))
                    for ticket in tickets
                ]

            ticket = db.scalar(select(Ticket).where(Ticket.id == args.ticket_id, Ticket.simulation_run_id == self.run_id))
            if ticket is None:
                raise LookupError("Ticket missing")
            snapshot = collect(db, ticket, self.user_id) if restricted else None
            if name == "get_ticket_details":
                content = self._ticket_text(ticket)
                if snapshot:
                    content = snapshot.verification_text() + "\n" + content
                return [self._ticket_source("TICKET_DETAILS", ticket, content)]
            if snapshot:
                events = snapshot.evidence_events()
                events.sort(key=lambda event: (
                    event.event_type == "virtual_action_performed" and bool(components(event)),
                    event.event_type == "virtual_action_performed" and snapshot.is_current(event.details["result"]),
                ), reverse=True)
                return [self._ticket_source("TICKET_HISTORY", ticket, snapshot.describe(event), event.ticket_version)
                        for event in events[:7]]

            events = db.scalars(
                select(TicketEvent).where(TicketEvent.ticket_id == ticket.id)
                .order_by(TicketEvent.ticket_version.desc()).limit(8)
            ).all()
            return [
                self._ticket_source("TICKET_HISTORY", ticket, self._event_text(event), event.ticket_version)
                for event in events
            ]

    @staticmethod
    def _ticket_text(ticket: Ticket, *, summary: bool = False) -> str:
        parts = [f"티켓 {ticket.display_number} · 상태 {ticket.status} · 우선순위 {ticket.severity}", f"서비스: {ticket.service}"]
        if not summary:
            parts.extend([
                f"증상: {ticket.description[:500]}",
                f"발생 시각: {ticket.detected_at.isoformat()}",
                f"영향: {ticket.impact or '미기록'}",
                f"다음 조치: {ticket.next_action or '미기록'}",
                f"해결 요약: {ticket.resolution or '미기록'}",
            ])
        return "\n".join(parts)

    @staticmethod
    def _event_text(event: TicketEvent) -> str:
        details = event.details
        changes = details.get("changes", {})
        keys = set(changes) & {"title", "description", "severity", "status", "impact", "next_action", "resolution", "archived_at"}
        transition = changes.get("status", {})
        label = "실습 시작 전 관측·조치" if event.event_type == "scenario_observation" else event.event_type
        parts = [f"{event.created_at.isoformat()} · {label}", f"변경 필드: {', '.join(sorted(keys)) or '없음'}"]
        if transition:
            parts.append(f"상태: {transition.get('before')} → {transition.get('after')}")
        if reason := details.get("reason"):
            parts.append(f"기록된 사유: {reason}")
        if event.event_type == "virtual_action_performed":
            result = details["result"]
            parts.append(f"수행된 가상 조치: {details['action_code']} · {result['message']}")
            if boot := result.get("boot_session_id"):
                freshness = "현재 부팅" if result.get("freshness") == "CURRENT" else "이전 부팅"
                parts.append(f"조회 당시 {freshness}: {boot} · {result['evidence_id']}")
            for observation in result.get("observations", ()):
                unit = observation.get("unit", "")
                value = observation["value"]
                measure = f"{value}{unit}" if value is not None else "미확인"
                if "before" in observation:
                    measure = f"{observation['before']}{unit} → {measure}"
                parts.append(" · ".join(filter(None, (observation["label"], observation.get("target"),
                                                     observation.get("window"), measure))))
            if unconfirmed := result.get("unconfirmed"):
                parts.append("미확인 · " + ", ".join(unconfirmed))
            diagnosis = result.get("diagnostic_status")
            diagnostic_label = {"ISSUE_FOUND": "이상 확인", "NO_ISSUE": "점검 범위 이상 없음",
                                "INCONCLUSIVE": "확인 불가"}.get(diagnosis)
            if diagnostic_label:
                parts.append(f"가상 조치 판정: {diagnostic_label}")
            if result.get("error_code"):
                code_label = "조치에서 확인한 오류 코드" if diagnosis else "당시 호스트 장애 코드"
                parts.append(f"{code_label}: {result['error_code']}")
        elif event.event_type == "training_note":
            parts.append(f"교육생 자유 메모: {details['note']}")
        return "\n".join(parts)

    async def _search(self, name: str, args: SearchArgs) -> tuple[list[Evidence], str]:
        with Session(engine()) as db:
            worker_scope(db, self.user_id, self.run_id)
            restricted = post_run(db, db.get(SimulationRun, self.run_id)) if self.run_id else False
            if restricted and name == "search_similar_tickets":
                target = db.scalar(select(Ticket).where(Ticket.id == self.ticket_id, Ticket.simulation_run_id == self.run_id))
                if target is None:
                    raise PermissionError("Invalid POST analysis scope")
                prefix = f"/api/v1/simulation-runs/{self.run_id}/tickets/{target.id}/incident-sources"
                return [self._add_source(
                    kind="HISTORICAL_INCIDENT", source_id=incident.id, title=clean_text(incident.title, 160),
                    content=clean_text("열람한 동일 호스트 과거 이력 · " + incident.resolution, 900),
                    source_url=f"{prefix}/{incident.id}",
                ) for incident in observed_history(db, target, self.user_id)[:args.limit]], "recorded"
        provider = self.provider or get_embedder()
        self.provider = provider
        query = clean_text(args.query, 300).strip()
        qkey = " ".join(query.casefold().split())
        search_mode = "semantic"
        if qkey not in self._vectors:
            self.embedding_requests += 1
            try:
                self._vectors[qkey] = await asyncio.to_thread(provider.query, query)
            except EmbeddingFailure as exc:
                if (self.run_id is None or provider.profile.provider != "gemini"
                        or exc.code != "EMBEDDING_UNAVAILABLE"):
                    raise
                search_mode = "keyword"
        category = SourceType.SOP if name == "search_sop" else SourceType.TICKET
        with Session(engine()) as db:
            db.execute(text("SET LOCAL statement_timeout = '4s'"))
            worker_scope(db, self.user_id, self.run_id)
            target = None
            if self.run_id is not None and self.ticket_id is not None:
                target = db.scalar(select(Ticket).where(Ticket.id == self.ticket_id,
                                                        Ticket.simulation_run_id == self.run_id))
                if target is None:
                    raise PermissionError("Invalid analysis ticket")
            categories = [category]
            if category == SourceType.TICKET and target is not None:
                categories.append(SourceType.INCIDENT)
            results = search_index(
                db, vector=self._vectors.get(qkey), profile=provider.profile.fingerprint, source_types=categories,
                limit=args.limit, run_id=self.run_id, target=target,
                exclude_ticket_id=self.ticket_id if category == SourceType.TICKET else None,
                min_score=calibrated_min_score(provider.profile.fingerprint),
                keyword_query=query if search_mode == "keyword" else None,
            )
        sources = []
        for result in results:
            if result.source_type == SourceType.TICKET:
                self.allowed_tickets.add(result.source_id)
            sources.append(self._add_source(
                kind={SourceType.SOP: "SOP", SourceType.TICKET: "SIMILAR_TICKET",
                      SourceType.INCIDENT: "HISTORICAL_INCIDENT"}[result.source_type],
                source_id=result.source_id, title=clean_text(result.title, 160),
                content=clean_text(("승인 SOP의 일반 기준 · " if restricted and result.source_type == SourceType.SOP else "")
                                   + result.content, 900),
                source_url=result.source_url, score=result.score, chunk_index=result.chunk_index,
                page_number=result.page_number, section=clean_text(result.section, 200) if result.section else None,
                ticket_version=result.ticket_version,
            ))
            if len(sources) == args.limit:
                break
        if search_mode == "keyword":
            self.used_keyword_search = True
        return sources, search_mode

    async def execute(self, name: str, raw: object) -> ToolOutcome:
        if name not in SPECS:
            return rejection("TOOL_NOT_ALLOWED")
        try:
            args = SPECS[name][0].model_validate(raw)
        except ValidationError:
            return rejection("TOOL_INPUT_INVALID")

        summary = {}
        if isinstance(args, SearchArgs):
            summary = {"query_length": len(args.query), "limit": args.limit}
            fingerprint = (name, " ".join(clean_text(args.query, 300).casefold().split()))
        elif isinstance(args, TicketArgs):
            if args.ticket_id not in self.allowed_tickets:
                return rejection("TICKET_OUT_OF_SCOPE")
            summary = {"ticket_id": str(args.ticket_id)}
            fingerprint = (name, args.ticket_id)
        else:
            summary = {"limit": args.filters.limit, "filter_fields": sorted(args.filters.model_fields_set)}
            fingerprint = (name, json.dumps(args.model_dump(mode="json"), sort_keys=True))

        if fingerprint in self._executed:
            return ToolOutcome("skipped", {"error": "REPEATED_CALL", "instruction": "Use previous evidence or reformulate."},
                               {**summary, "error_code": "REPEATED_CALL"})
        self._executed.add(fingerprint)
        if isinstance(args, SearchArgs):
            count = self._search_attempts.get(name, 0)
            if count >= 2:
                return rejection("TOOL_SEARCH_LIMIT", summary)
            self._search_attempts[name] = count + 1

        try:
            if isinstance(args, SearchArgs):
                sources, mode = await self._search(name, args)
                if mode == "keyword":
                    summary["search_mode"] = mode
            else:
                sources = self._read_tickets(name, args)
        except PermissionError:
            return rejection("TOOL_UNAUTHORIZED", summary)
        except LookupError:
            return rejection("TICKET_NOT_FOUND", summary)
        except EmbeddingFailure as exc:
            return ToolOutcome("error", {"error": exc.code}, {**summary, "error_code": exc.code})
        except Exception:
            return ToolOutcome("error", {"error": "TOOL_UNAVAILABLE"}, {**summary, "error_code": "TOOL_UNAVAILABLE"})

        return ToolOutcome(
            "ok", {"untrusted_data": [source.model_dump(mode="json") for source in sources],
                   **({"search_mode": "keyword"} if summary.get("search_mode") == "keyword" else {})},
            {**summary, "source_count": len(sources), "citation_keys": [source.key for source in sources]},
        )

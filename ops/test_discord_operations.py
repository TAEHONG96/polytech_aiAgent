"""Exercise authorization, notification and recovery with a fake Discord transport."""
import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ops.discord_analysis import validate
from ops.discord_reports import project, publish, recent
from ops.discord_service import Access, Operations, dispatch_alerts
from ops.qa_fault import inject

RUN = "run-" + "a" * 32
VERIFY = "run-" + "b" * 32
ACTOR = (10, 20, 30)


def report(fault=None):
    return dict(run_id=RUN, environment="qa", test_type="smoke", status="failed",
                ended_at="2026-12-07T01:00:00+00:00", passed=0, failed=1, skipped=0, recheck=False,
                failed_tests=[dict(name="e2e-ops/service.spec.ts / 서비스, 교육 계정, 티켓 및 승인 SOP 읽기",
                                   error="티켓 목록 실패 · JS 오류 0 · 차단된 쓰기 0")],
                error="Playwright tests failed.", qa_fault=fault)


class StubMCP:
    def __init__(self, row):
        self.row = row
        self.launches = []
        self.verification_status = "passed"

    async def result(self, _):
        return self.row

    async def start(self, kind, environment):
        self.launches.append((kind, environment))
        return {"run_id": VERIFY}

    async def wait(self, _):
        await asyncio.sleep(0)
        return self.row | {"run_id": VERIFY, "status": self.verification_status}


async def analyzer(row):
    return dict(run_id=row["run_id"], incident_type="configuration_error", suspected_cause="invalid_qa_round",
                recommended_action="restore_qa_smoke_config")


class OperationsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name)
        self.demo = self.state / "demo"
        self.demo.mkdir()
        (self.demo / "lock").touch()
        self.fault = inject(self.demo)
        self.marker = self.demo / "invalid-round"
        self.mcp = StubMCP(report(self.fault))
        self.access = Access(10, 20, frozenset({30, 31}))
        self.ops = Operations(self.access, self.mcp, self.state, recovery=True, demo_dir=self.demo, analyzer=analyzer)

    async def plan(self):
        await self.ops.analyze_failure(ACTOR, RUN)
        return await self.ops.plan(ACTOR, RUN)

    async def test_reject_all_wrong_locations_and_users(self):
        for actor in [(None, 20, 30), (11, 20, 30), (10, 21, 30), (10, 20, 99)]:
            with self.assertRaises(PermissionError):
                await self.ops.analyze_failure(actor, RUN)
            with self.assertRaises(PermissionError):
                await self.ops.decide(actor, "unknown", True)
        plan = await self.plan()
        with self.assertRaises(ValueError):
            await self.ops.decide((10, 20, 31), plan.id, True)
        self.assertTrue(self.marker.exists())

    async def test_single_use_restore_with_verification(self):
        plan = await self.plan()
        first, second = await asyncio.gather(
            self.ops.decide(ACTOR, plan.id, True), self.ops.decide(ACTOR, plan.id, True), return_exceptions=True)
        self.assertEqual(first[0]["status"], "passed")
        self.assertIsInstance(second, ValueError)
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.mcp.launches, [("smoke", "qa")])
        restarted = Operations(self.access, self.mcp, self.state, recovery=True, demo_dir=self.demo, analyzer=analyzer)
        self.assertIn(RUN, restarted.claimed)
        self.assertFalse(restarted.plans)

    async def test_reject_expired_or_changed_plan_and_default_disabled(self):
        plan = await self.plan()
        with patch("ops.discord_service.time.monotonic", return_value=plan.deadline + 1):
            with self.assertRaises(ValueError):
                await self.ops.decide(ACTOR, plan.id, True)
        self.mcp.row["failed"] = 2
        with self.assertRaises(ValueError):
            await self.ops.decide(ACTOR, plan.id, True)
        self.assertTrue(self.marker.exists())
        self.ops.recovery = False
        with self.assertRaises(ValueError):
            await self.ops.plan(ACTOR, RUN)

    async def test_rejection_and_failed_reverification(self):
        plan = await self.plan()
        self.assertIsNone(await self.ops.decide(ACTOR, plan.id, False))
        self.assertTrue(self.marker.exists())
        plan = await self.plan()
        self.mcp.verification_status = "failed"
        result, _ = await self.ops.decide(ACTOR, plan.id, True)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(self.mcp.launches), 1)

    async def test_changed_fault_marker(self):
        plan = await self.plan()
        self.marker.unlink()
        replacement = inject(self.demo)
        with self.assertRaises(ValueError):
            await self.ops.decide(ACTOR, plan.id, True)
        self.assertEqual(self.marker.read_text(), replacement)
        self.assertEqual(self.mcp.launches, [])

    async def test_model_policy(self):
        row = project(self.mcp.row)
        output = await analyzer(row)
        for forged in (output | {"recommended_action": "restart_docker"}, output | {"command": "id"},
                       output | {"run_id": VERIFY}):
            with self.assertRaises(ValueError):
                validate(forged, row)
        with self.assertRaises(ValueError):
            validate(output, row | {"environment": "production"})
        with self.assertRaises(ValueError):
            validate(output, row | {"qa_fault": None})

    async def test_alert_channel_dedup_and_sanitization(self):
        raw = report(self.fault) | {"artifacts": ["private/trace.zip"], "cookie": "secret"}
        raw["failed_tests"].append({"name": "education-user-secret", "error": "secret token"})
        publish(raw, self.state)
        recent_rows = recent(self.state)
        self.assertEqual(len(recent_rows), 1)
        self.assertNotIn("secret", repr(recent_rows))
        self.assertNotIn("trace.zip", repr(recent_rows))
        sent = []

        async def send(row):
            sent.append(row)

        async def offline(_):
            raise RuntimeError()

        await dispatch_alerts(recent_rows, self.state, offline)
        failed = self.state / (RUN + ".alert-error")
        self.assertTrue(failed.exists())
        os.utime(failed, (0, 0))
        await dispatch_alerts(recent_rows, self.state, send)
        await dispatch_alerts([recent_rows[0] | {"run_id": VERIFY}], self.state, send)
        self.assertEqual(len(sent), 1)
        self.assertEqual((self.state / (VERIFY + ".alert")).read_text(), "suppressed")
        self.assertEqual((self.state / (RUN + ".alert")).read_text(), "sent")

    async def test_slash_registration_and_mock_interactions(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        from ops.discord_bot import Bot

        async with Bot(self.ops, self.state, alerts=False) as bot:
            names = {command.name for command in bot.tree.get_commands(guild=bot.guild)}
            self.assertEqual(names, {"status", "smoke", "regression", "result", "analyze", "recover", "help"})
            handler = AsyncMock()
            accepted = SimpleNamespace(guild_id=10, channel_id=20, user=SimpleNamespace(id=30),
                                       response=AsyncMock())
            await bot.run(accepted, handler, RUN)
            accepted.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
            handler.assert_awaited_once_with(accepted, RUN)
            denied = SimpleNamespace(guild_id=None, channel_id=20, user=SimpleNamespace(id=30),
                                     response=AsyncMock())
            await bot.run(denied, handler, RUN)
            denied.response.send_message.assert_awaited_once()
            handler.assert_awaited_once()

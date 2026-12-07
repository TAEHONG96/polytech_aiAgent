---
name: dco-project-development
description: DCO Ticket Assistant의 FastAPI, React, 데이터 모델 및 업무 계약을 변경할 때 사용한다.
---

AGENTS.md의 공통 범위를 확인하고 변경 경계에 해당하는 [아키텍처](../../../docs/ARCHITECTURE.md), [API](../../../docs/API.md), [DB](../../../docs/DATABASE.md)를 읽는다.
운영 티켓과 교육 회차의 공용 도메인 로직은 유지하고 인증된 진입점과 소유권 경계를 각각 확인한다. 상태 전이·감사 이벤트는 도메인 코드에서 관리하고 기존 GET /health 계약을 유지한다.
DB 계약 변경에는 Alembic과 이전 데이터 호환 검증을 포함한다. 관련 API 테스트와 화면 흐름을 실행하고, 변경한 계약과 미검증 범위를 보고한다.

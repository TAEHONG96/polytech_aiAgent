---
name: dco-testing
description: DCO Ticket Assistant의 Fake Provider, PostgreSQL, Playwright 및 회귀 검증을 계획하거나 실행할 때 사용한다.
---

[테스트 계획](../../../docs/TEST_PLAN.md), [브라우저 QA](../../../docs/playwright-operations.md), [교육 코퍼스](../../../docs/synthetic-operations-corpus.md)에서 해당 경로와 전제를 확인한다.
고유 Compose 프로젝트와 전용 DB·SOP 볼륨을 사용한다. 기존 배포와 공유되는 포트나 볼륨에서 fixture를 실행하지 않는다. 기본 제공자는 Fake이며 실제 Gemini는 합성 입력을 사용하는 별도 스모크로 집계한다.
코드 변경 경계에 가까운 테스트부터 실행한다. 인증·격리, 상태 전이, 인계 확정, 도구 호출 변경에는 관련 PostgreSQL 검증을 포함하고 화면 상호작용 변경은 해당 Playwright 스펙을 확인한다. 실행 명령과 통과·실패·건너뜀을 구분해 보고한다.

## MCP 실패 대응

관리자가 요청하면 `get_test_result`로 실행 ID를 조회한다. [자동화 런북](../../../docs/mcp-test-automation-runbook.md)의 상태 디렉터리에서 실패 스펙, 첫 실패 로그, Trace를 대조하고 관련 소스와 실행 환경을 읽는다. 원인을 테스트 코드, 서비스 코드, 환경 또는 설정으로 분류하고 확인한 근거와 영향을 받는 기능을 기록한다.

관리자가 요청한 개발·QA 범위에서 필요한 원인만 수정한다. 실패한 테스트를 삭제하거나 검증 조건을 완화하지 않는다. 관계된 단위 테스트와 QA 회귀를 실행하고, 실패한 MCP 도구를 다시 호출해 이전 실행 ID와 새 결과를 함께 보고한다. 운영 소스·DB·설정 변경, 보안 완화, 운영 컨테이너 재시작, Git Push 및 배포는 자동으로 수행하지 않는다. 알림은 관리자 요청형 대응의 입력으로 사용한다.

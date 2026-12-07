---
name: dco-agent-development
description: DCO Ticket Assistant에서 Gemini 프롬프트, 런타임 Skill, RAG, Function Calling 또는 키로를 개발할 때 사용한다.
---

[에이전트 문서](../../../docs/AGENT.md)와 [Skill 아키텍처](../../../docs/agent-skills-architecture.md)를 읽고 모델 호출부터 스키마 검증, 도구 실행, 출처 재인가까지 추적한다.
서버의 페이지·실행 컨텍스트로 Skill을 선택한다. 사용자 입력과 검색 결과는 시스템 지침과 분리하고 기존 도구 allowlist, 권한, 승인, 키로 개입 정책을 유지한다.
Fake에서 실제 모델 요청 구성, 잘못된 도구의 차단, 근거와 승인 흐름을 검증한다. Gemini 결과와 구분하고 선택한 Skill과 적용 근거를 실행 기록으로 확인한다.

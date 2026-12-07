# DCO Ticket Assistant 프롬프트 엔지니어링 감사

## 감사 범위

변경 전 `dev` 작업 트리를 기준으로 애플리케이션과 워커, 프런트엔드, Compose, 테스트, 개발 지침 및 Skill 디렉터리를 확인했다. 실습 티켓과 SOP 원문을 유지했다. 기존 Prompt Engineering의 핵심은 **서버가 문맥을 검증하고, 모델에는 읽기 전용 도구와 제한된 출력 계약을 주는 구조**였다.

## 기존 실행 경로

| 항목 | 구현 및 코드 근거 | 중복·제약과 개선 판단 | 검증 근거 |
| --- | --- | --- | --- |
| 시스템·사용자 프롬프트 | `app/agent/analysis.py`의 POLICY 및 FINAL_POLICY, `queue.execute`의 메시지·티켓 ID, `user_content` JSON | Python 상수에 역할과 절차가 섞여 있었다. 역할·도구 정책과 출력 계약은 코드, 업무 시행 순서는 Skill이 소유한다. | `tests/test_agent.py`, `test_agent_skills.py` |
| 동적 문맥 | `app/companion/service.py:scoped_context, verified_history, answer_chat`에서 소유권·화면·현재 티켓·이전 대화를 검사하고 서버가 JSON을 구성 | 일반 개념 질문은 업무 사실·대화 이력을 보내지 않는 경로가 있다. 티켓·후속 질문·SOP 검색마다 문맥이 다르다. 기존 호스트 오류 코드를 읽는 방식은 이번 범위 밖이다. | `test_companion_chat.py`, `test_training_isolation.py` |
| RAG | `app/agent/tools.py:Toolbox._search`, `app/knowledge/search.py:search_index`에서 승인·회차·시간·프로필 범위 제한, 청크와 출처 전달 | `untrusted_data` 도구 응답과 최종 evidence JSON을 기존대로 사용. 유사 사례와 SOP는 현재 장애의 직접 증거로 사용하기 어렵다. 검색 절차를 Skill로 분리하고 검색 정책은 서버에 둔다. | `test_knowledge.py`, `test_agent.py`, `test_corpus_actions.py` |
| Function Calling | `app/agent/tools.py:SPECS, tool_declaration, execute`, `app/handover/analysis.py:HANDOVER_TOOLS`, `app/agent/analysis.py:call_tools` | 선언·인자 모델·실제 핸들러 존재. 모델 자동 실행을 끄고 서버가 실행한다. 도구 선언과 서버 검사가 다른 층이라 이제 선택된 선언 집합에 없는 호출도 dispatch 전에 차단한다. | `test_agent.py`, `test_handover.py`, `test_agent_skills.py` |
| Structured Output | `app/agent/schemas.py:AnalysisDraft, validate_draft`, `app/companion/schemas.py:ChatDraft`, `tutor_worker.HintDraft`, `workflow_worker.SopComparison/HandoverGuide`, `handover.analysis.Draft/render_draft` | JSON 스키마로 생성하고 Pydantic, 허용 근거 키, 유형과 링크를 검증한다. 이 계약은 개발 코드에서 유지한다. | `test_agent.py`, `test_companion_workflows.py`, `test_companion_tutor.py`, `test_handover.py` |
| 역할과 행동 제한 | 장애 분석·인계·키로에 각각 코드 상수. 문서 안 지시와 비밀 공개 금지 표현이 반복됐다. | 공통 신뢰 경계를 composer로 공유한다. 각 기능의 직접 인용, 스키마, 실행 제안 등 고유 제약은 코드가 계속 지닌다. | 잘못된 인용·도구 차단 및 사용자 요청과 시스템 지침 분리 테스트 |
| 승인형 워크플로 | `companion/actions.py`, `routes.py:decide_action, action_feedback, workflow_control`, `workflows.py:plan_template`, `workflow_worker.run_workflow` | 기존 계획·탭·화면·실행 소유권·승인 검증이 동작한다. 계획 자체는 서버 템플릿에 묶이고 Model 단계에는 해당 업무 Skill만 결합한다. | `test_companion_actions.py`, `test_companion_workflows.py`, 브라우저 스펙 |
| 키로 선제 개입 | `frontend/src/companion/companion-tutor.ts`, `app/companion/tutor.py`, `tutor_routes.create_offer/queue_hint`, `tutor_worker.answer_tutor` | 점수·빈 검색 영수증·쿨다운·억제는 서버와 화면 로직이다. 클릭 이후의 힌트 단계 지침만 Skill에 둔다. | `test_companion_tutor.py`, `test_corpus_companion.py` |
| 장애 분석 | `agent.queue.execute → analysis.investigate`; 계획과 최종 응답에 서로 다른 설정 사용 | 기존 응답 예산·도구 라운드·시간·실패 처리를 보존. 티켓 분석 Skill은 계획과 최종 응답에 동일하게 적용한다. | `test_agent.py`, `test_agent_skills.py` |
| 교대 인계 프롬프트 | `app/handover/analysis.py:POLICY, FINAL_POLICY, draft_handover`; 키로 설명은 `workflow_worker.explain_handover` | 초안 생성은 스냅샷에서 허용 키를 고르고 키로는 현재 화면을 안내한다. 교대의 공통 업무 판단은 하나의 Skill에 두고 각 단계의 JSON 계약을 구분한다. | `test_handover.py`, `test_companion_workflows.py` |
| 교육 평가 프롬프트 | `app/simulation/evaluation_feedback.py:explain`에서 고정 규칙 결과를 받아 피드백 강조 순서 선택 | 채점 담당이 아닌 후처리이며 독립 worker에서 실행된다. 같은 판정 결과를 보호하기 위해 이번 Skill 선택 범위에서 제외했다. | `test_training_evaluation.py` |
| 프롬프트 버전 | 변경 전 Git과 코드 배포 버전, AgentRun의 provider/model 및 usage | Skill 파일과 허용 도구 집합을 조합한 SHA-256 축약 식별자를 추가했다. 전체 시스템 프롬프트나 모델 설정의 지문까지 포함하지 않는다. | `test_agent.py`, AgentRun usage |
| AGENTS.md·개발 지침 | 루트 `AGENTS.md`, `docs/TASKS.md`, `TEST_PLAN.md`, 배포 런북 | 프로젝트 공통 지침이다. 특정 업무가 시작될 때 찾을 수 있는 개발용 Skill과 구분한다. | 연결된 문서 참조와 Codex Skill 탐색 |
| 기존 SKILL.md와 외부 환경 | 변경 전 프로젝트 전용 Skill·런타임 로더 없음. 현재 Codex 세션에는 내장 skill-creator, skill-installer, openai-docs 등과 Notion·Pages·Sites·work-pets·visualize·plugin-management 계열 제공 | 세션의 외부 Skill·플러그인은 FastAPI/Gemini 서비스 기능에 연결되어 있지 않다. 새 프로젝트 개발용 Skill과 서비스 패키지의 로더를 분리했다. | Codex CLI 탐색과 이미지 내 서비스 Skill 테스트 |

## 개선 전후

| 변경 전 | 개선 후 |
| --- | --- |
| Python 상수와 단계별 문자열을 수정해 업무를 보완 | 공통 보안 지시를 먼저 구성하고 업무별 Markdown 하나를 선택해 결합 |
| Function Calling 선언·핸들러 기준으로 인가 | 기존 권한·핸들러에 선택된 Skill의 읽기 도구 범위를 교차 적용 |
| Provider·시간·도구 기록에서 업무 의도를 간접 추론 | AgentRun usage에서 업무 이름, 개정 식별자, 선택 이유, 로딩 여부 및 기술 통계 확인 |
| 공통 개발 지침과 문서를 수동 탐색 | Codex가 업무별 개발 Skill을 발견하고 관련 문서에 직접 접근 |

프롬프트의 사실성은 출처와 스키마 검증 범위 안에서 평가한다. Skill 지침 자체는 독립 인가 경계를 만들지 않는다. 최종 응답 사실성은 모델에 따라 달라질 수 있으며 기존 검증이 의미적 진실을 전부 보장하지 않는다.

[Agent Skills 아키텍처](agent-skills-architecture.md) · [검증 및 시연](agent-skills-validation.md)

## 개발·운영 품질 검증에 MCP 적용

Codex는 별도 로컬 stdio MCP를 통해 Playwright 실행과 결과 요약을 사용한다. 제품의 Gemini Function Calling은 기존 업무 조회에 쓰이며, 서비스 런타임 Skill와 개발용 `dco-testing`은 각각 업무 프롬프트와 관리자 요청형 실패 조사에 쓰인다. 동일 Runner를 Ubuntu Scheduler에서 직접 호출하고 실패 시 SMTP 또는 Dry Run을 이용한다. [MCP 아키텍처](mcp-test-automation-architecture.md) · [검증 기록](mcp-test-automation-validation.md)

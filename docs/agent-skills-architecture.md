# DCO Ticket Assistant Agent Skills 아키텍처

## 두 실행 환경

| 환경 | 위치 | 소비 주체 | 용도 |
| --- | --- | --- | --- |
| 개발 | `.agents/skills/<name>/SKILL.md` | Codex CLI | 변경 요청에 맞는 저장소 업무 절차와 검증 문서를 찾아 읽는다. |
| 서비스 | `app/agent/skills/<name>/SKILL.md` | FastAPI 작업을 처리하는 Gemini/Fake 워커 | 권한을 검증한 업무의 지침을 모델 호출과 서버 도구 범위에 적용한다. |

[Codex Skill 탐색 문서](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)와 [Agent Skills 명세](https://agentskills.io/specification)를 확인했다. `AGENTS.md`에는 저장소 공통 범위와 불변 조건을 유지한다. Dockerfile의 `COPY app ./app`이 서비스 파일을 포함한다.

| 개발 Skill | 적용 업무 |
| --- | --- |
| dco-project-development | 도메인 변경, API·DB 계약, 호환 검증 |
| dco-testing | 격리된 Fake·PostgreSQL·Playwright 검증 |
| dco-security-review | 인증·인가·세션·격리의 방어적 검토 |
| dco-scenario-design | 시나리오, 시드, SOP, 관측과 평가 |
| dco-deployment | Compose·Nginx·배포 검증과 복구 |
| dco-agent-development | Gemini·RAG·도구·키로 개발과 회귀 검증 |

## 실행 경로, 입력과 출력

| 서비스 Skill | 선택 경로와 입력 | 실행, 출력 및 승인 |
| --- | --- | --- |
| ticket-analysis | 장애 분석 API, 키로 티켓 요약, 워크플로 분석 단계. 현재 티켓/스냅샷, 요청, 허용된 관측 | 분석 API는 티켓 상세·이력, SOP, 유사 사례, 요청 범위의 열린 티켓 도구로 조사한다. 요약과 워크플로는 서버가 제공한 자료를 쓴다. 사실·가설·다음 단계를 구분하고 기존 스키마·인용 검사를 받는다. |
| sop-retrieval | SOP 의도, SOP 열기 계획, 워크플로 SOP 검색·비교. 승인 SOP 범위와 검색어 | 검색은 `search_sop`, 비교는 승인 문서·근거 키를 대조한다. 빈 자료와 검색 실패를 구분한다. 문서 열기는 기존 승인 절차를 거친다. |
| troubleshooting-guide | 키로 진단·후속 의도. 현재 티켓과 일치하는 기존 대화, 필요 시 RAG | 서버 호스트가 필요에 따라 `search_sop`, `get_ticket_history`, `search_similar_tickets`를 사용한다. 다음 확인 단계와 근거를 제시하고 가설의 한계를 밝힌다. |
| virtual-action-guide | 실습 티켓의 진단·후속 요청에서 가상 조치 표현 확인. 검증된 페이지와 관측 | 진단과 같은 기존 읽기 도구를 사용한다. 조치 조건과 사후 검증을 안내한다. 가상 조치 실행과 업무 상태 변경은 기존 교육생 행동과 도메인 API를 통해 이루어진다. |
| shift-handover | 인계 초안, 키로 발신 인계 화면 설명. 교대 ID와 포착된 기록 또는 발신 화면 문맥 | 초안은 선언된 `get_shift_tickets`, 대상 티켓 상세·이력·후속 작업·인계 공백, SOP·유사 사례 집합을 쓴다. 화면 설명은 검증된 필드만 사용한다. 리비전 편집과 확정은 별도 절차다. |
| proactive-assistance | 기존 제안을 클릭해 생성 요청이 허용된 튜터 힌트. 검증 신호·단계·현재 티켓과 이전 힌트 | `search_sop`로 최대 3개 후보를 찾고 단계에 맞춰 질문·확인 위치·초기 절차를 제공한다. 승인 없는 이동과 업무 변경은 실행되지 않는다. |

일반 개념, 서버 기록만으로 완결되는 응답, 워크플로의 기본 계획 검증은 별도 업무 Skill을 요구하지 않는다. 인계 스냅샷이 비어 있으면 기존 빈 초안을 즉시 반환한다. Skill 선택에 추가 LLM 호출은 없다.

## 구성과 신뢰 경계

```mermaid
flowchart LR
    A["요청·검증된 페이지 또는 서버 업무"] --> B["기존 워커 분기·의도 분류"]
    B --> C["등록된 업무 Skill 선택"]
    C --> D["패키지 파일 로딩과 개정 지문"]
    D --> E["공통 지시 → 단계별 정책·스키마 → 업무 지침"]
    B --> F["사용자 요청·업무 문맥·검색 근거 JSON"]
    E --> G["Gemini 또는 Fake"]
    F --> G
    G --> H["선언 도구 검사 → 기존 핸들러·권한"]
    G --> I["출력 스키마·인용·기존 승인 검증"]
    H --> J["AgentRun 및 도구 감사"]
    I --> J
```

- `app/agent/skills/__init__.py`에서 고정 이름 레지스트리를 관리한다. 파일은 배포 이미지의 등록된 경로에서만 읽으며 크기, UTF-8, 이름·설명·본문을 검사한다. 서비스 로더의 frontmatter는 저장소의 두 필드 한 줄 형식으로 제한한다. 프로세스에서 성공 결과를 캐시하며 변경 배포 후 워커 재시작으로 적용한다.
- `compose_system`은 공통 정책, 기존 기능별 보안·출력 정책, 선택 Skill을 차례대로 결합한다. 사용자 질문, 페이지·업무 문맥, RAG·도구 결과는 별도 데이터로 전달된다. 키로의 해석과 검색 결과는 서버 권한·승인 조건에 영향을 주지 않는다.
- Skill의 읽기 도구 이름은 기존 `SPECS/HANDOVER_TOOLS`와 교차해 모델에 광고한다. `call_tools`가 실제 선언 집합을 다시 검사한다. 서버 주도 호출도 `Skill.execute`가 도구 이름을 확인하고 기존 Toolbox로 위임한다. 티켓·회차·조직 권한, 스키마, 타임아웃, 사용자 승인, 도구 호출 예산은 기존 경로에서 강제한다.
- 로딩 실패는 `AI_SKILL_UNAVAILABLE`로 기록한다. 선택한 업무를 임의의 Skill이나 더 넓은 도구로 다시 실행하지 않는다. 워크플로는 기존 단계 실패 처리와 상태를 사용한다. 공통 정책만 필요한 경로는 정상 동작한다.

## 실행 추적과 변경 절차

`agent_runs.usage` JSONB에 `skills[]`의 `name, revision, reason, loaded`, `tool_names[]`, `elapsed_ms`를 추가했다. 상태·오류·시각과 AgentRun UUID는 기존 레코드를 사용한다. 도구 이름은 기존 핸들러로 전달된 시도의 중복 제거 목록이다. 모델 주도 도구의 개별 결과·소요 시간은 기존 `agent_tool_calls`가 기록한다. 키로 워크플로 재개는 이전 usage를 읽어 선택과 도구 이름을 보존한다. 전환 이전 행은 추가 필드가 없을 수 있다. 컬럼과 마이그레이션, 의존성은 추가하지 않았다.

개발 Skill은 `.agents/skills`에 설명과 업무 과정을 업데이트하고 새 세션에서 발견 여부를 확인한다. 서비스 Skill 변경 시 `app/agent/skills` 본문, 레지스트리 도구 범위, 해당 워커 선택 분기와 테스트를 함께 검토한다. 새 도구는 기존 핸들러와 권한 검증이 있어야 등록할 수 있다. Skill 개정 지문과 테스트 결과로 적용 버전을 확인한다.

[기존 에이전트 설계](AGENT.md) · [검증 및 시연](agent-skills-validation.md)

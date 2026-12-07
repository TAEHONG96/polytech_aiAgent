# Agent Skills 검증과 교수 시연

## 검증 방법

| 검증 범위 | 확인 방법 |
| --- | --- |
| 개발 Skill 메타데이터·참조 | 내장 skill-creator의 `quick_validate.py`를 각 디렉터리에 실행한다. Skill 상대 링크의 대상과 AGENTS.md의 역할을 확인한다. |
| Codex 발견 | 저장소 루트에서 CLI를 다시 시작해 `/skills` 목록을 확인한다. 개발 Skill을 명시적으로 지정해 읽기 전용 요청으로 참조 문서와 검증 절차를 확인한다. 예를 들어 `$dco-agent-development 현재 분석 요청의 도구와 검증 경계를 코드 근거와 함께 알려줘. 파일은 변경하지 마.`처럼 요청한다. |
| 로딩·선택·프롬프트 결합 | `tests/test_agent_skills.py`에서 등록 파일, 요청 의도와 페이지에 따른 선택, 하나만 주입, 누락·손상 파일 오류, 사용자 데이터와 시스템 프롬프트의 분리, 함수 선언 밖 호출을 확인한다. |
| 서버 동작과 추적 | `test_agent.py`, `test_companion_chat.py`, `test_companion_workflows.py`, `test_companion_tutor.py`에서 실제 워커/AgentRun 기록, 기존 RAG·도구·승인·거절을 확인한다. |
| 기존 기능 | Fake/PostgreSQL 전체 테스트에서 세션·티켓·교육생 격리·SOP·분석·가상 조치·인계·완료·평가·키로 회귀를 확인한다. 전용 코퍼스와 Playwright 실행 조건은 [교육 코퍼스 런북](synthetic-operations-corpus.md)을 따른다. |

### 재현 명령

기존 배포와 볼륨을 공유하지 않는 새 QA 프로젝트에서 실행한다.

```bash
export AGENT_PROVIDER=fake GEMINI_API_KEY=
qa() {
  docker compose --env-file .env.example -p dco-skills-qa -f compose.yaml "$@"
}
qa up -d --wait db
qa run --rm --no-deps migrate
qa build test
qa run --rm --no-deps test python -m pytest -p no:cacheprovider -q -rs
```

일반 DB 회귀는 실제 API와 백그라운드 워커가 같은 테스트 DB의 큐를 동시에 소비하지 않도록 단독으로 실행한다. 브라우저·코퍼스 검증은 별도 경로에서 Fake 워커와 합성 시드를 사용한다.

## 실행 결과

Codex CLI `0.171.0`의 새 app-server에서 `skills/list`를 호출해 프로젝트 개발 Skill 6개가 활성 상태로 발견되는 것을 확인했다. 내장 메타데이터 검사기는 개발용 6개와 서비스용 6개를 모두 통과시켰다. 자연어만으로 개발 Skill을 고르는 모델 턴의 재현성은 별도 검증 사항이다.

기본 Fake/PostgreSQL 전체 회귀는 **163개 통과, 9개 건너뜀**이다. 건너뛴 9개는 선택 코퍼스 전용이다. 별도 Fake 환경에 시드 16버전·80개 티켓·20개 SOP를 적재한 뒤 건너뛴 케이스를 포함한 `test_corpus_actions.py` **12개가 통과**했다. 최종 작업 트리의 Skill 전용 테스트는 **9개 통과**다. 기존 Playwright 이미지에서 채팅·힌트·컴패니언 21개가 통과했다.

전용 Fake 코퍼스의 브라우저 테스트에서 사용자 승인형 조치, 튜터 클릭·단계별 힌트, SOP 비교 후 흐름 재개, 승인형 워크플로 **4개가 통과**했다. 첫 전체 회귀에서 SOP 비교 단계의 Skill 변수 연결 누락을 수정했다. 다음 실행에서는 브라우저 워커가 같은 DB 큐를 소비해 테스트가 한 건 실패했다. 워커를 중지한 단독 회귀에서 전체 테스트가 통과했다. Docker의 기본 주소 풀이 소진된 환경은 신규 QA 프로젝트의 명시적 서브넷과 독립 Gemini 워커 컨테이너로 검증을 이어 갔다.

가상 조치 의도 분류를 실습 티켓 문맥으로 한정한 최종 작업 트리에서 Skill·키로 채팅·튜터·워크플로 회귀 **58개가 통과**했다. 저장소의 `phase4.spec.ts`를 실행한 브라우저에서는 가상 진단, 인계 확정, 평가 조회, 재실습 및 사용자 격리 **1개가 통과**했다. 위 테스트 수에는 서로 겹치는 케이스가 있다.

Fake AgentRun의 실제 기록에서 요청 문장과 계정 정보를 제외한 발췌다.

```json
{
  "run_id": "f8e1db79-c5da-4313-bd27-15d6e8d6a795",
  "provider": "fake",
  "status": "succeeded",
  "skills": [{
    "name": "troubleshooting-guide",
    "revision": "fed083a3d973",
    "reason": "chat_troubleshooting",
    "loaded": true
  }],
  "tool_names": ["search_sop", "get_ticket_history", "search_similar_tickets"],
  "elapsed_ms": 210
}
```

실제 Gemini는 신규 워커 이미지에서 합성 POST 티켓의 읽기 어댑터로 검증했다. 기존 Gemini 클라이언트, Skill 선택·조합, Function Calling 라운드, 도구 입력·시스템 경계, 구조화 사실 인용을 실행했다. 합성 티켓은 메모리에서 제공했으며 실서비스 DB와 임베딩 엔드포인트는 이 스모크 범위에 포함되지 않는다.

```json
{
  "provider": "gemini",
  "model": "gemini-3.8-flash",
  "status": "succeeded",
  "skills": [{
    "name": "ticket-analysis",
    "revision": "6155b905b32a",
    "reason": "analysis_endpoint",
    "loaded": true
  }],
  "tools": ["get_ticket_details"],
  "model_requests": 3,
  "confirmed_facts": 1
}
```

제품 경로에서 재현하려면 [코퍼스 Gemini 절차](synthetic-operations-corpus.md)를 따라 전용 시연 스택에서만 Gemini를 활성화한다. 합성 티켓에 대해 장애 분석을 요청하고 응답의 `usage.skills`와 `tool_calls`를 대조한다. 실제 키로·인계·SOP 인덱스의 전체 Gemini 브라우저 경로는 이 스모크의 검증 범위 밖이다. 운영 배포는 적용하지 않았다.

## 교수 대상 시연 및 서비스 소개

1. **개발용 Skill**. Codex 새 세션에서 `$dco-agent-development`를 명시해 분석 워커의 입력, 함수 선언, 결과 검증을 조사한다. `$dco-testing`으로 같은 변경의 Fake/PostgreSQL과 Gemini 스모크를 구분한다. AGENTS.md의 전역 개발 범위에 업무별 문서 참조를 더하는 사례다.
2. **Prompt Engineering**. 실습 티켓을 열고 ‘현재 장애에서 무엇을 먼저 확인해야 하나요?’라고 묻는다. 시스템 정책과 업무 지침, 확인된 티켓 문맥, 승인 SOP 구절이 서로 다른 위치에 들어가는 점을 보여 준다. 관측과 가설을 구분하는 구조화 답변을 확인한다.
3. **서비스용 Skill과 도구**. 동일 티켓에서 장애 분석을 요청한다. AgentRun의 `skills`는 선택한 업무 지침과 개정을 보여 주고 `agent_tool_calls`는 조회 함수가 실제 실행된 결과를 보여 준다. Skill은 조사 방법을 지정하며 Function Calling은 인자를 검증해 허용된 조회를 실행한다.
4. **사용자 승인**. 키로에 SOP를 찾아 열어 달라고 요청한다. 후보 제안 이후 거절하면 이동이 없고, 새 제안에 동의하면 선택한 문서가 열린다. SOP 선택과 승인 상태를 확인한다.
5. **선제 개입과 인계**. 코퍼스에서 빈 검색을 반복해 힌트 제안을 확인한다. 제안 시점과 클릭 후 모델 실행을 구분하고, 발신 인계 초안의 근거와 최종 확정은 기존 권한 흐름에서 확인한다.

개선 전에는 프롬프트 상수와 기능별 호출 경로로 판단 흐름을 설명했다. 개선 후에는 과제별 Skill 이름, 개정 지문, 호출한 도구와 검증 결과를 한 실행 ID로 추적할 수 있다. 가상 조치·시나리오·SOP의 내용을 유지하면서 업무 지침을 수정할 수 있다는 점이 유지보수상의 이점이다.

[프롬프트 감사](prompt-engineering-audit.md) · [Agent Skills 아키텍처](agent-skills-architecture.md)

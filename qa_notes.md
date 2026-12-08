# A2A 2라운드 방어 & QA 점검 노트 (`qa_notes.md`)

- **점검 대상(In-Scope)**: 공개 데모(`polytech-quick-demo`, 공개 주소 `https://possible-chem-primarily-shaw.trycloudflare.com` / 로컬 게이트웨이 `http://127.0.0.1:28087`)
- **제외 대상(Out-of-Scope)**: `18087`(`polytech-qa-synthetic-corpus`), `8081`(`docker-web`), 별도 테스트/QA 전용 컨테이너 및 미사용 모드

---

## 1라운드 적발 및 방어 대상 TOP 3 확정

### 1순위 · [첫 방문자 경찰] 첫 화면 로그인 벽 & 30초 체험 동선·예시 버튼 부재
- **원인 추정**: 시크릿 창에서 `/` 접속 시 `Login` 화면(`frontend/src/main.tsx`)에 서비스 한 줄 소개·`/about` 둘러보기 동선이 없고, 로그인 후 `/simulation` 및 AI 분석·지식 검색 화면(`/agent`, `/knowledge/search`, 실습 워크스페이스 `Knowledge`·`TrainingAnalysis`)에 원클릭 예시 질문/샘플 버튼이 없어 첫 방문자가 무엇을 입력·클릭할지 망설이게 됨.
- **최소 방어 수정 방향**: 로그인/가입 화면 상단에 1줄 문제 해결 소개와 `/about` 둘러보기·체험 안내를 추가하고, `/simulation` 추천 시작 안내 및 AI 장애 분석·지식 검색 화면에 클릭 한 번으로 바로 실행되는 예시 버튼 2~3개를 배치한다. (기존 `로그인`, `교육 계정 만들기` 레이블·접근성 유지)
- **2라운드 통과 기준**: 시크릿 창에서 30초 안에 앱 목적 파악·`/about` 또는 `/register` 진입이 가능하고, 대표 검색·AI 분석 화면에서 예시 버튼 클릭 한 번으로 실제 결과가 출력된다.

### 2순위 · [깐깐한 QA 경찰] 공백 입력 시 422 Console 오류·대기/오류 복구 동선·375px 모바일 정렬 미비
- **원인 추정**: `probe.mjs` 실측에서 공백(`"   "`) 입력 시 `Knowledge`·`TrainingAnalysis`·`Login/Register` 등이 `.trim()` 사전 검사 없이 API를 호출해 HTTP 422(`입력을 확인하세요.`) 및 Console 빨간 오류를 유발하고, 일부 조회 실패 시 재시도/로그인 이동 동선과 3초 이상 AI 대기 안내가 부족하며, `375px` 뷰에서 `.fields`/`.details` 및 `.training-shifts`(3열)·`.training-sidebar nav`가 좁아지거나 접힘 처리가 미흡하다.
- **최소 방어 수정 방향**: 주요 입력 폼(로그인·가입·티켓·상태·가상조치·지식검색·AI분석·인계초안)에 `.trim()` 및 가입 사용자명 규칙 사전 검사를 넣어 공백/부적합 입력을 클라이언트에서 친절한 한국어 안내로 차단하고, AI/검색 진행 상태 안내 및 401/네트워크 오류 시 재시도·로그인 이동 버튼을 제공하며, `375px` 모바일 CSS를 1열/줄바꿈 정렬로 보완한다.
- **2라운드 통과 기준**: 공백·이상 입력·연타 시 크래시/흰 화면/Console 422 오류 0건, 느린 응답 안내와 오류 복구 동선 작동, `1280px`·`375px` 모두 가로 스크롤 0건(`scrollWidth <= innerWidth`).

### 3순위 · [보안·출시 경찰 & 운영] AI·모의 데이터 범위 고지 누락 + 결과 카드 가독성 + 호스트 디스크 포화(503) 점검
- **원인 추정**: 로그인·운영·교육생 전 화면 하단에 "AI 생성 결과 및 교육용 가상·모의 데이터 기반 시연 환경" 한 줄 고지가 없고, AI 분석 결과 카드(`ReportView`)의 근거 키 `[K1]` 가독성·모바일 정렬 보완이 필요하며, 호스트 루트 디스크 잔여 19MB로 인해 `POST /simulation-runs`에서 `503 DB_UNAVAILABLE (DiskFull)` 발생 이력이 확인됨.
- **최소 방어 수정 방향**: 공용 하단 고지 푸터를 전 화면에 고정 표시하고, `ReportView`의 `[K1]` 근거 배지·줄바꿈·카드 가독성을 다듬으며, 미사용 Docker 캐시·종료된 구형 QA 컨테이너 정리로 디스크 여유를 확보한 뒤 공개 데모를 재빌드·검증한다.
- **2라운드 통과 기준**: 전 화면 하단에 AI·가상 데이터 고지 문구가 노출되고, Git/빌드 결과 내 비밀값·깨진 링크(404) 0건이며, 공개 주소에서 시나리오 시작~AI 분석까지 HTTP 5xx 0건으로 완료된다.

---

## 적용한 방어 수정 요약

- [frontend/src/ui.tsx](file:///home/labuser/project/my-service/frontend/src/ui.tsx): `ErrorNotice`에 재시도(`onRetry`)·세션 만료 시 `로그인으로 이동` 동선 추가, 전 화면 공용 `DemoFooter`(AI 생성·가상/모의 데이터 고지) 추가
- [frontend/src/main.tsx](file:///home/labuser/project/my-service/frontend/src/main.tsx): `Login` 상단 1줄 문제 해결 소개 + `/about` 서비스 둘러보기 버튼, 가입 사용자명/비밀번호 규칙 클라이언트 사전 검증 및 한국어 안내, 티켓 등록·상태 변경 공백/중복 제출 차단, `DemoFooter` 상시 배치
- [frontend/src/training.tsx](file:///home/labuser/project/my-service/frontend/src/training.tsx): `/simulation` 상단 `30초 추천 체험 동선` 카드 및 `추천 실습 바로 체험하기` 버튼 추가, 실습 시작 대기 안내 보강
- [frontend/src/training-workspace.tsx](file:///home/labuser/project/my-service/frontend/src/training-workspace.tsx): `SOP·유사 장애 검색`·`AI 분석과 권고`에 원클릭 빠른 예시 버튼 3종씩 추가, 공백 입력 사전 차단(422 방지), 대기 안내 및 재시도 버튼 추가, 자유 메모/상태 변경 공백·연타 방어
- [frontend/src/agent.tsx](file:///home/labuser/project/my-service/frontend/src/agent.tsx), [frontend/src/knowledge.tsx](file:///home/labuser/project/my-service/frontend/src/knowledge.tsx), [frontend/src/ticket-operations.tsx](file:///home/labuser/project/my-service/frontend/src/ticket-operations.tsx), [frontend/src/handover.tsx](file:///home/labuser/project/my-service/frontend/src/handover.tsx), [frontend/src/training-evaluation.tsx](file:///home/labuser/project/my-service/frontend/src/training-evaluation.tsx): 예시 질문/검색어 버튼 추가, 공백 입력 차단, 중복 제출 방어, `ReportView` 근거 키(`[K1]`) 배지·줄바꿈 가독성 개선
- [frontend/src/style.css](file:///home/labuser/project/my-service/frontend/src/style.css), [frontend/src/training.css](file:///home/labuser/project/my-service/frontend/src/training.css), [frontend/src/companion/companion.css](file:///home/labuser/project/my-service/frontend/src/companion/companion.css): `375px` 모바일 1열 정렬(`.fields`, `.details`, `#schedule .training-shifts`), 내비게이션 줄바꿈, 설정 패널 모바일 위치(`max-width: 420px`) 보완

---

## [2라운드 재검증 판정]

- **최종 판정**: **`통과(COMPLETED)`**
- **실행한 검증 근거**:
  - `polytech-quick-demo` `nginx` Docker 빌드(`tsc --noEmit && vite build`) 오류 0건 통과 및 재기동 완료
  - 공개 주소(`https://possible-chem-primarily-shaw.trycloudflare.com`) Playwright 2라운드 통합 점검(`1280x800` & `375x812`):
    - `/`, `/about`, `/register`, `/login`, `/simulation`, `/simulation-runs/:id`, `/sops`, `/tickets/:id`, `AI 분석 결과`, `키로 채팅` 전 구간 가로 스크롤(`overflow-x`) **0건**
    - 공백·비규칙 입력 시 클라이언트 한국어 안내 즉시 표시, 네트워크 **422/404/5xx 0건**, 예기치 않은 Console 오류 **0건** (`UNEXPECTED CONSOLE ERRORS: []`)
    - 추천 실습 시작 → 예시 버튼 1클릭 SOP 검색(5건 반환) → 예시 버튼 1클릭 AI 분석(`ReportView` 및 `[K1]` 인용 배지 2건 렌더링) 통과
  - 공개 엔드포인트/보안 점검: `GET /health` `200 {"status":"ok"}`, `GET /api/v1/ready` `404`, 미인증 `GET /api/v1/tickets` `401`, `GET /api/v1/simulation` `401`, `git ls-files` 및 빌드 산출물(`/usr/share/nginx/html`) 비밀값 스캔 **0건**, `pytest tests/test_health.py` `1 passed`
- **시크릿 창에서 직접 눌러 확인할 테스트 순서 (2줄)**:
  1. 시크릿 창으로 `https://possible-chem-primarily-shaw.trycloudflare.com` 접속 → 상단 소개와 `서비스 둘러보기(`/about`)` 확인 후 `교육 계정 만들기`에서 공백/한글 입력 시 한국어 안내가 뜨는지 보고 영문 계정으로 가입·로그인한다.
  2. `/simulation`에서 `추천 실습 바로 체험하기`를 눌러 티켓을 연 뒤, `SOP·유사 장애 검색`과 `AI 분석과 권고`의 **빠른 예시 버튼 1개씩**을 클릭해 결과와 `[K1]` 출처, 하단 `AI·가상 데이터 고지`를 확인한다.
- **오후 3분 발표용 ‘1라운드 반려 → 2라운드 방어 성공’ 요약 (2줄)**:
  1. 1라운드 점검에서 첫 화면 로그인 벽·예시 버튼 부재, 공백 입력 시 422 콘솔 오류와 모바일 3열 깨짐, 하단 AI/가상 데이터 고지 누락 및 호스트 디스크 포화(503)를 적발해 즉시 수정했습니다.
  2. 2라운드 재검증에서 데스크톱(1280px)·모바일(375px) 전 화면 가로 스크롤 0건, 4xx/5xx 및 예기치 않은 콘솔 오류 0건, 원클릭 체험 동선과 보안·고지 기준까지 모두 통과(`COMPLETED`)했습니다.

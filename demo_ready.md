# DCO Ticket Assistant · 발표 및 3중 안전망 가이드 (`demo_ready.md`)

> 최종 점검 기준: `polytech-quick-demo` (2라운드 재검증 `통과(COMPLETED)`)

---

## 1. 공개 주소 & 배포 환경 (1번 안전망)

- **공개 데모 HTTPS 주소 (Quick Tunnel)**: `https://possible-chem-primarily-shaw.trycloudflare.com`
- **로컬 게이트웨이 주소**: `http://127.0.0.1:28087`
- **상태 확인 엔드포인트**: `GET /health` → `200 OK` (`{"status":"ok"}`)
- **실행 모드**: `APP_ENV=simulation`, `AGENT_PROVIDER=fake` (교육용 합성 코퍼스 + Fake Provider, 외부 API 과금/실제 운영 명령 없음), `APP_PUBLIC_TRAINING_REGISTRATION=1`

### 발표 10분 전 임시 터널 주소 갱신·생존 확인 절차
Quick Tunnel(`trycloudflare.com`)은 호스트 재부팅이나 `polytech-quick-tunnel` 재시작 시 주소가 바뀔 수 있습니다. 발표 10분 전에 아래 순서로 확인하세요.

```bash
# 1) 컨테이너 및 터널 연결 상태 확인
docker ps --filter "name=polytech-quick"
curl -sS https://possible-chem-primarily-shaw.trycloudflare.com/health

# 2) 만약 터널 주소가 만료됐거나 응답이 없으면 logs에서 새 주소 확인 (또는 재실행)
docker logs polytech-quick-tunnel --tail 30 | grep -i trycloudflare
```

> 주의: 새 `trycloudflare.com` 주소로 바뀐 경우에는 `APP_ORIGIN`을 새 HTTPS 주소로 맞춘 뒤 `api`·`worker`를 재기동해야 로그인/가입 시 `ORIGIN_DENIED(403)`가 나지 않습니다.

---

## 2. 인터넷 장애 시 10초 비상 로컬 실행 안내 (2번 안전망)

외부 네트워크 또는 터널 장애가 발생하면, 호스트 로컬에서 즉시 시연할 수 있습니다.

1. **현재 띄워진 공개 데모 로컬 게이트웨이 직접 사용** (`http://127.0.0.1:28087`는 이미 기동 중):
   - 단, `APP_ORIGIN`이 터널 URL로 설정되어 있으므로 로컬 브라우저에서 로그인하려면 로컬 개발용 스택(`http://127.0.0.1:8080`)을 띄우는 것이 가장 안전합니다.
2. **비상 로컬 스택 10초 기동 명령** (기본 포트 `8080`, `local-demo-password` / `demo` 계정 포함):

```bash
# 저장소 루트에서 실행
docker compose --env-file .env.example up -d --build
# 상태 확인
curl -sS http://127.0.0.1:8080/health
```

- **비상 로컬 주소**: `http://127.0.0.1:8080`
- **비상 데모 계정** (`.env.example` 기본 부트스트랩):
  - 운영자 체험: 사용자명 `demo` / 비밀번호 `local-demo-password`
  - 시연 데이터: `app.bootstrap` 및 합성 SOP/티켓 코퍼스 사용

---

## 3. 오후 3분 발표 시연 클릭 3단계 동선 (3번 안전망)

### 대표 버튼 1개 (관객/심사위원 체험 추천)
- **`추천 실습 바로 체험하기 ([교육용] 메모리 장애)`** (로그인 후 `/simulation` 상단 빠른 체험 카드) — 클릭 한 번으로 가상 데이터센터 교대 근무 워크스페이스에 진입합니다.

### 3분 발표 클릭 3단계 동선
1. **1단계 · 첫 30초 이해 & 진입 (`/`)**:
   - 시크릿 창에서 공개 주소 접속 → 상단 1줄 소개 확인 → `서비스 둘러보기(/about)`에서 13종 AI 아키텍처·키로(Kiro) 미리보기 잠깐 시연 후 `교육 계정 만들기(/register)`로 가입·로그인
2. **2단계 · 원클릭 장애 조사 & AI 분석 (`/simulation` → 티켓)**:
   - `/simulation`에서 **`추천 실습 바로 체험하기`** 클릭 → 첫 번째 장애 티켓 열기
   - `SOP·유사 장애 검색`의 **빠른 예시 버튼** 1클릭(승인 SOP 근거 확인) → `AI 분석과 권고`의 **빠른 예시 버튼** 1클릭 → 사실/가설/권장 절차와 `[K1]` 출처 카드 확인
3. **3단계 · 가상 조치 & AI 어시스턴트 키로 협업 (`#actions` → 키로)**:
   - 가상 조치(`BMC 진단` 등) 수행 또는 우측 하단 **키로(Kiro)** 채팅을 열어 현재 화면 문맥 기반 힌트·승인형 워크플로 시연 → 하단 `AI 생성 결과 및 교육용 가상·모의 데이터 고지` 언급하며 마무리

---

## 4. 보안·비밀값 0건 점검 및 캡처 화면 3장 목록

### 비밀값 점검 결과
- `git ls-files` 추적 파일 내 `.env` / `.env.tunnel` / `.env.discord` / 개인키: **0건**
- 배포된 프런트엔드 빌드 산출물(`polytech-quick-demo-nginx-1:/usr/share/nginx/html`) 내 API 키·토큰 패턴 스캔: **0건**
- 미인증 보호 API(`GET /api/v1/tickets`, `GET /api/v1/simulation`): **401 차단 확인**, `GET /api/v1/ready`: **404 차단 확인**, `GET /health`: **200 `{"status":"ok"}`**

### 발표/제출용 캡처 핵심 화면 3장 (`docs/ppt/` 저장 완료)
1. **캡처 1 — 첫 화면 ([01-first-screen.png](docs/ppt/01-first-screen.png))**: 로그아웃 상태에서 상단 서비스 1줄 소개, `서비스 둘러보기` 버튼, `교육 계정 만들기` 동선, 하단 `AI·가상 데이터 고지`가 함께 보이는 화면
2. **캡처 2 — 대표 AI 시연 결과 ([02-ai-analysis.png](docs/ppt/02-ai-analysis.png))**: 빠른 예시 버튼 클릭 후 생성된 `분석 요약`·`확인된 사실`·`[K1]` 인용 배지와 `참고 출처` 카드가 나온 화면
3. **캡처 3 — 모바일·QA 방어 ([03-mobile-qa.png](docs/ppt/03-mobile-qa.png))**: `375px` 모바일 뷰에서 깨짐·가로 스크롤(`overflow-x`) 없이 깔끔히 정렬된 화면 및 공백 입력 시 친절한 한국어 안내가 뜨는 화면

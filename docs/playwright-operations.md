# Ubuntu Playwright 운영 Runbook

`infra/playwright/run.sh deploy`는 기존 운영 Compose를 기동하고 준비 상태와 공개 HTTPS를 확인한다. 이어서 전용 교육 계정으로 읽기 Smoke를 실행하고, 별도 Fake Compose 프로젝트 두 개에서 기존 Playwright 테스트를 실행한다. 실패 시 배포 검증 명령은 0이 아닌 상태를 반환한다. 복구와 롤백은 운영자가 [배포와 복구 절차](DEPLOYMENT.md)에 따라 판단한다.

| 실행 | 확인 범위 |
| --- | --- |
| 배포 검증 `system` | 로그인, 티켓과 SOP 검색, Fake 장애 분석, 인계와 확정, 교육 시나리오 진입, 가상 조치, 실습 평가, 다른 계정의 직접 URL 접근 거부 |
| 배포 검증 `corpus` | 합성 코퍼스에서 Fake 키로 채팅, 승인 범위와 화면 이동, SOP·조치의 응답 확인 |
| 운영 `smoke` | 공개 health, 실제 브라우저 로그인, 교육생 권한, 지정 회차의 티켓 목록·상세, 승인 SOP 목록·원문, 처리되지 않은 JS 오류 |

배포 검증은 빌드된 정적 프런트엔드를 사용한다. React 개발 모드의 지연 응답 테스트와 로그인 한도를 의도적으로 소진하는 Nginx 테스트는 기존 개발 회귀 설정에서 실행한다.

배포 검증은 현재 체크아웃을 빌드하고 프로젝트마다 고유 이름과 DB·SOP 볼륨을 사용한다. 기본 루프백 QA 포트는 `18095`이며 `DCO_TEST_QA_PORT`로 바꿀 수 있다. 스택은 순차 실행하고 테스트가 끝나면 해당 임시 프로젝트와 볼륨을 제거한다. 시스템 강제 종료 뒤에는 실행 로그에 기록된 임시 프로젝트 이름과 볼륨을 확인한 후 정리한다. 운영 Smoke는 조회와 로그인만 수행한다. 로그인으로 평소와 같은 앱 세션이 생기며, 운영 티켓이나 실습 회차는 변경하지 않는다. SOP 검색 POST는 워커의 임베딩을 호출할 수 있으므로 운영 Smoke는 승인 목록과 원문 조회로 확인한다. 전체 검색·분석·키로 동작은 격리 Fake 검증에서 실행한다.

Docker 주소 풀이 고갈된 호스트는 `DCO_TEST_QA_NETWORKS`로 네트워크의 `ipam.config.subnet`만 지정한 별도 Compose 파일을 제공할 수 있다. `data`, `web`, `ingress`, `embedding_egress`에 호스트 경로 및 기존 Docker 네트워크와 겹치지 않는 CIDR을 사용한다.

## 설정 및 시작

배포 계정은 Docker와 Compose를 사용할 수 있어야 한다. 동일 계정과 동일한 상태 디렉터리에서 배포와 모니터링을 실행한다. 운영에서 관리자가 승인한 전용 교육생 계정과 미리 생성한 합성 실습 회차를 준비한다. 회차에는 조회할 티켓 및 승인 SOP가 있어야 한다. 가입을 위해 배포 서비스의 인증 설정을 변경하지 않는다. 계정 또는 회차를 제공할 수 없는 환경에서는 운영 Smoke가 실패한다.

```bash
umask 077
install -d -m 700 ~/.config/dco-playwright
install -d -m 700 ~/.config/systemd/user
install -m 644 infra/playwright/dco-playwright.{service,timer} ~/.config/systemd/user/
install -m 600 /dev/null ~/.config/dco-playwright/smoke.env
install -m 600 /dev/null ~/.config/dco-playwright/runner.env
```

위의 빈 설정 파일 생성은 최초 설치에서만 시행한다. `smoke.env`는 Docker 환경 파일 형식이며 값은 실제 HTTPS 출처, 전용 계정과 합성 회차 UUID로 채운다.

```dotenv
DCO_SMOKE_ORIGIN=https://ops.example.org
DCO_SMOKE_USERNAME=dedicated-smoke-trainee
DCO_SMOKE_PASSWORD=REPLACE
DCO_SMOKE_RUN_ID=REPLACE
```

`runner.env`에는 `DCO_REPO_DIR=/absolute/path/to/my-service`를 설정한다. 별도 경로를 쓰면 `DCO_TEST_STATE_DIR`과 `DCO_SMOKE_ENV_FILE`도 설정하고 수동 실행과 배포에 동일하게 제공한다.

```bash
docker build -f frontend/Dockerfile.playwright -t dco-playwright:1.57.0 frontend
bash infra/playwright/run.sh smoke
systemctl --user daemon-reload
systemctl --user enable --now dco-playwright.timer
systemctl --user list-timers dco-playwright.timer
loginctl show-user "$USER" -p Linger
```

로그인 전에도 재부팅 후 자동 실행하려면 시스템 관리자 승인 후 `sudo loginctl enable-linger <배포계정>`을 실행하고 `Linger=yes`를 확인한다. 타이머는 15분마다 실행되고 부팅 중 놓친 일정은 사용자 관리자가 올라올 때 보충한다. 배포와 Smoke는 같은 파일 잠금을 사용한다. 배포·검증 중 도래한 Smoke는 건너뛴다. 브라우저는 Headless Chromium 단일 worker이며 최초 실패에 한해 재시도한다. Playwright 전체 한도는 115초, systemd 한도는 150초다.

## 배포, 실행 및 중지

```bash
bash infra/playwright/run.sh deploy
bash infra/playwright/run.sh verify
bash infra/playwright/run.sh smoke
systemctl --user start dco-playwright.service
systemctl --user disable --now dco-playwright.timer
systemctl --user stop dco-playwright.service
```

`deploy`는 표준 운영 Compose의 `.env.prod`와 `polytech-prod`를 기본으로 쓴다. 기존 배포 환경 파일 또는 프로젝트를 쓰려면 `DCO_DEPLOY_ENV_FILE`과 `DCO_DEPLOY_PROJECT`로 같은 값을 지정한다. 기존 백업 절차를 먼저 완료한 뒤 실행한다.

기존 루프백 코퍼스와 별도 퀵터널 조합에서는 `DCO_DEPLOY_PROFILE=corpus`로 실행한다. 기존 `APP_PORT`, 공개 `APP_ORIGIN`, `CORPUS_NGINX_TARGET=training-tunnel`, 데이터베이스 설정을 동일한 보호된 환경 파일로 전달한다. 퀵터널 프로세스는 별도로 유지한다. 기존 Gemini 오버레이를 사용하는 코퍼스는 동일 파일을 `DCO_DEPLOY_COMPOSE_OVERLAY`로 전달한다. 실행 중인 worker와 배포 설정의 provider가 다르면 기동 전에 중단한다.

주기는 `systemctl --user edit dco-playwright.timer`에 다음 내용을 넣어 변경한다. 저장 후 타이머를 다시 시작하고 다음 시각을 확인한다.

```ini
[Timer]
OnCalendar=
OnCalendar=*:0/30
```

## 로그와 장애 대응

```bash
journalctl --user -u dco-playwright.service -n 100
systemctl --user status dco-playwright.timer dco-playwright.service
ls -td ~/.local/state/dco-playwright/run-*
```

실행 폴더의 `status`와 `run.log`에서 유형, 시각, 소요 시간, 종료 상태를 확인한다. 각 스위트의 `results.json`에는 성공·실패 개수, 실패 테스트명과 오류, 시도별 결과가 있다. 운영 Smoke는 단계별 HTTP 상태를 첨부한다. 재시도 통과 시에도 최초 실패의 결과·스크린샷·Trace는 보존된다. 격리 스위트에서는 합성 데이터 브라우저 Trace를 저장한다. 운영 Smoke의 실패 스크린샷·Trace는 상태와 HTTP 코드만 넣은 진단 페이지로 생성하며 인증된 브라우저 화면, 쿠키, 요청 본문 및 SOP 내용은 기록하지 않는다. 실행 산출물은 계정 전용 상태 디렉터리에 저장되고 다음 실행에서 14일이 지난 폴더를 정리한다.

실패 시 최초 실패와 재시도부터 비교한다. health 실패는 Nginx·TLS·네트워크 및 컨테이너 상태를, 로그인 실패는 전용 계정·출처·세션을, 티켓·SOP 실패는 지정 회차와 자료 승인을 확인한다. 격리 스위트 실패는 해당 Playwright JSON, Trace, Compose 로그를 확인한다. 실제 장애를 유도하는 검증은 임시 격리 환경에서만 실행한다.

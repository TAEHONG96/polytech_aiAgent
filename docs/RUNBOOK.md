# 로컬 QA 및 배포 런북

| 용도 | 주소와 Compose 프로젝트 | 절차 |
| --- | --- | --- |
| 개발 및 코드 즉시 반영 | `127.0.0.1:8080`, 체크아웃 기본 프로젝트 | [README 개발 실행](../README.md#개발-실행) |
| Windows WSL2 교육 QA·시연 | `127.0.0.1:18087`, `polytech-qa-corpus-fix` | 아래 PowerShell 절차 |
| Windows WSL2 런북 검증 | `127.0.0.1:18187`, `polytech-qa-corpus-runbook-check` | 동일 명령에 `-Validation` 추가 |
| Ubuntu 운영 | 운영 HTTPS 도메인, 기본 `polytech-prod` | [Ubuntu 배포와 복구](DEPLOYMENT.md) |
| 자동 회귀 | 기본 루프백 `18095`, 실행별 격리 프로젝트 | [Playwright 운영 런북](playwright-operations.md) |

## Windows Docker Desktop · WSL2

Docker Desktop의 WSL2 엔진을 시작한 뒤 Windows PowerShell에서 실행한다. 기본 환경 파일은 `.env.example`이다. 기존 QA가 전용 환경 파일을 사용했다면 각 명령에 같은 `-EnvFile '경로'`를 지정한다. 스크립트는 기존 DB 계정 설정 및 Fake 공급자를 확인하고, 사용 중인 프로젝트·포트·볼륨이 예상과 다르면 중단한다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\infra\windows-qa.ps1 Check
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\infra\windows-qa.ps1 Build
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\infra\windows-qa.ps1 Apply
```

`RemoteSigned`는 위 명령으로 시작한 PowerShell 프로세스의 실행 정책이다. 저장소에서 검토한 스크립트를 실행한다. [PowerShell 실행 정책](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies)

- **Check**는 Docker `desktop-linux`에서 포트 소유자, Compose 구성과 기존 네트워크·볼륨을 확인한다.
- **Build**는 API·worker·migrate가 공유하는 백엔드 이미지와 정적 프런트엔드를 담은 Nginx 이미지를 Docker의 캐시를 사용해 빌드한다. 빌드 시간을 출력한다.
- **Apply**는 같은 체크아웃에서 성공한 `Build`의 이미지 ID를 확인해 적용한다. 기존 QA의 이미지나 설정이 바뀌면 DB와 SOP를 백업한 뒤 같은 볼륨과 네트워크를 사용한다. 서비스가 정상이고 이미지와 설정이 같으면 재생성과 백업을 건너뛴다. 기동이 끝나면 DB·API·worker health, migrate 종료 코드, Nginx 설정, `/health`, `/login`, 실제 JavaScript 응답과 가입 가능 여부를 확인한다. [Docker Compose 기동 옵션](https://docs.docker.com/reference/cli/docker/compose/up/)

새 QA는 빈 DB와 운영자 계정으로 시작한다. 실습 자료가 필요하면 `Apply`가 성공한 뒤 같은 명령의 `Apply`를 `Seed`로 바꿔 실행한다. 기존 합성 자료와 같은 내용은 재사용한다. [합성 코퍼스 자료와 검증](synthetic-operations-corpus.md#전용-compose에서-적재-및-검증)

마지막으로 [18087 로그인 화면](http://127.0.0.1:18087/login)을 열고 로그인, 화면 이동과 새로고침을 확인한다. 기존 합성 자료가 있는 QA에서는 티켓 검색, SOP 목록 및 교대 인수인계 화면을 확인한다. 실행 상태만 다시 확인하려면 같은 명령의 `Apply`를 `Verify`로 바꾼다. 격리 검증에서 `-Validation`을 사용한 경우 브라우저 주소는 `http://127.0.0.1:18187/login`이다.

## 실패 시 확인 순서

1. `Check`가 실패하면 오류에 표시된 프로젝트, 포트 또는 자원 소유자를 확인한다. 18087을 다른 스택이 쓰는 경우 먼저 그 스택의 용도를 확인한다. 현재 QA 네트워크와 백업은 `%LOCALAPPDATA%\polytech-windows-qa\polytech-qa-corpus-fix` 아래에서 확인할 수 있다. 이 경로의 `networks.yaml`은 기존 네트워크를 재사용하기 위해 스크립트가 생성한다.
2. `Build`가 실패하면 출력에서 첫 번째로 실패한 Dockerfile 단계를 확인한다. 성공한 빌드의 서비스 반영은 `Apply` 결과로 판단한다. 이미지가 없는 경우 `Build`를 다시 실행한다.
3. `Apply`나 `Verify`가 실패하면 `docker --context desktop-linux logs --tail 100 polytech-qa-corpus-fix-nginx-1`에서 시작하고, DB·마이그레이션 오류가 표시되면 같은 명령의 컨테이너 이름을 `polytech-qa-corpus-fix-db-1` 또는 `polytech-qa-corpus-fix-migrate-1`로 바꿔 확인한다.
4. 갱신 전 백업에는 `polytech.dump`, `sops.tar`, `SHA256SUMS`가 있다. 적용 실패 후 데이터 복원이 필요하면 체크섬을 검증하고 별도 프로젝트·빈 볼륨에 먼저 복원한다. 스키마 변경 여부를 확인한 뒤 이전 리비전의 사용 여부를 결정한다. [복원 절차](DEPLOYMENT.md#별도-볼륨-복원-리허설)

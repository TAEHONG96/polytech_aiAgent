---
name: dco-deployment
description: DCO Ticket Assistant의 Docker Compose, Ubuntu, Nginx 배포와 상태 확인 및 복구를 검증할 때 사용한다.
---

[배포 문서](../../../docs/DEPLOYMENT.md)와 [스테이징 런북](../../../docs/phase5-staging-runbook.md)을 기준으로 목적에 맞는 Compose 파일 조합을 확인한다.
개발·QA·공개 환경의 프로젝트명, 볼륨, origin, Nginx 경로 및 health/readiness를 확인한다. DB 포트를 외부에 열지 않고 Gemini 키를 워커 환경에만 둔다.
배포 환경을 변경하기 전에 기존 상태와 복구 경로를 확인한다. 적용한 구성, health 결과, 필요한 재검증을 보고하고 환경 파일 내용은 출력하지 않는다.

---
name: dco-scenario-design
description: DCO Ticket Assistant의 교육용 장애 티켓, 가상 조치, SOP와 평가 사례를 설계하거나 수정할 때 사용한다.
---

[교육 코퍼스](../../../docs/synthetic-operations-corpus.md)와 [현행 분석](../../../docs/simulation-current-state-analysis.md)을 읽고 tests/corpus_data.py, tests/corpus_v11.py, tests/qa_seed_corpus.py와 app/simulation을 대조한다.
증상·공개 관측·내부 상태·SOP·기대 처리 결과를 구분한다. 선행 증거, 관측 누락, 복구 검증과 미해결 이관을 함께 설계한다. 운영 장애 기록과 기존 발행 버전은 보존한다.
tests/test_corpus_actions.py와 해당 평가·격리 검증으로 실행 가능한 경로를 확인한다. 오프라인 기대값과 실제 런타임 판정을 구분해 보고한다.

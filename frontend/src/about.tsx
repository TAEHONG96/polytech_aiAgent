import { useEffect, useState } from 'react'
import { companionAsset } from './companion/companion-assets'
import type { CompanionState } from './companion/companion-events'
import './about.css'

type CategoryKey = 'all' | 'rag' | 'skills' | 'tools' | 'agent'

interface TechItem {
  id: string
  theory: string
  applied: string
  status: '구현'
  category: Exclude<CategoryKey, 'all'>
  description: string
  tags: string[]
  icon: 'prompt' | 'context' | 'vector' | 'db' | 'rag' | 'tool' | 'schema' | 'devskill' | 'srvskill' | 'proactive' | 'hitl' | 'obs' | 'playwright'
}

const techItems: TechItem[] = [
  {
    id: 'prompt-engineering',
    theory: 'Prompt Engineering',
    applied: '공통 정책 및 업무별 지침 모듈화',
    status: '구현',
    category: 'skills',
    description: 'COMMON_POLICY 공통 보안·신뢰 경계와 기능별 출력 정책, 업무별 SKILL.md 지침을 compose_system으로 계층 조합해 역할을 분리합니다.',
    tags: ['COMMON_POLICY', 'compose_system', 'SKILL.md'],
    icon: 'prompt',
  },
  {
    id: 'context-engineering',
    theory: 'Context Engineering',
    applied: '티켓·페이지·RAG 컨텍스트 구성',
    status: '구현',
    category: 'skills',
    description: '서버가 사용자 소유권, 현재 화면(page_id·section), 티켓 상태, 대화 이력, 검색 근거를 검증한 뒤 구조화된 JSON 컨텍스트로 전달합니다.',
    tags: ['scoped_context', 'PageContext', 'verified_history'],
    icon: 'context',
  },
  {
    id: 'embedding',
    theory: 'Embedding',
    applied: '768차원 벡터 임베딩',
    status: '구현',
    category: 'rag',
    description: 'SOP 문서와 해결 티켓 청크 및 질의를 gemini-embedding-2(시연 환경 FakeEmbedder)로 768차원 정규화 벡터로 변환합니다.',
    tags: ['EMBEDDING_DIM=768', 'gemini-embedding-2', 'chunks-v1'],
    icon: 'vector',
  },
  {
    id: 'vector-db',
    theory: 'Vector DB',
    applied: 'PostgreSQL + pgvector',
    status: '구현',
    category: 'rag',
    description: 'PostgreSQL pgvector VECTOR(768) 컬럼에 문서 청크를 저장하고 코사인 유사도 기반으로 승인 범위 내 문서를 고속 조회합니다.',
    tags: ['PostgreSQL', 'pgvector', 'VECTOR(768)'],
    icon: 'db',
  },
  {
    id: 'rag',
    theory: 'RAG',
    applied: 'SOP 기반 지식 검색 및 장애 분석',
    status: '구현',
    category: 'rag',
    description: '승인된 SOP와 과거 해결 티켓 구절을 출처 키(evidence)와 함께 검색·주입해 사실과 가설이 구분된 근거 기반 분석 초안을 작성합니다.',
    tags: ['search_sop', 'search_similar_tickets', 'evidence'],
    icon: 'rag',
  },
  {
    id: 'function-calling',
    theory: 'Function Calling',
    applied: '업무별 도구 선택 및 실행',
    status: '구현',
    category: 'tools',
    description: '모델 자동 실행을 비활성화하고 Skill별 허용 읽기 전용 도구(SPECS)와 교차 검증한 뒤 서버 Toolbox에서 안전하게 실행합니다.',
    tags: ['SPECS', 'Toolbox', 'read-only'],
    icon: 'tool',
  },
  {
    id: 'structured-output',
    theory: 'Structured Output',
    applied: 'JSON Schema 및 응답 검증',
    status: '구현',
    category: 'tools',
    description: 'AnalysisDraft, ChatDraft, HintDraft, WorkflowPlan 등 JSON Schema 생성 후 Pydantic 규격 및 허용 인용 키 무결성을 검증합니다.',
    tags: ['JSON Schema', 'Pydantic', 'validate_draft'],
    icon: 'schema',
  },
  {
    id: 'development-skills',
    theory: 'Development Skills',
    applied: 'Codex용 Skill 6개',
    status: '구현',
    category: 'skills',
    description: '도메인 개발·에이전트·테스트·보안·시나리오·배포 절차 6종을 .agents/skills/에 정의해 Codex가 작업 맥락에 맞게 참조합니다.',
    tags: ['dco-project-development', 'dco-agent-development', 'dco-testing +3'],
    icon: 'devskill',
  },
  {
    id: 'service-skills',
    theory: 'Service Skills',
    applied: 'Gemini·키로용 Skill 6개',
    status: '구현',
    category: 'skills',
    description: 'ticket-analysis, sop-retrieval, troubleshooting-guide, virtual-action-guide, shift-handover, proactive-assistance 6종을 런타임에 로딩합니다.',
    tags: ['app/agent/skills/', 'SHA-256 revision', '6 Skills'],
    icon: 'srvskill',
  },
  {
    id: 'proactive-agent',
    theory: 'Proactive Agent',
    applied: '키로의 선제적 개입',
    status: '구현',
    category: 'agent',
    description: '교육생의 화면 전환, 빈 SOP 검색, 작업 정체 신호를 감지해 쿨다운·중복 억제 규칙에 따라 튜터 힌트와 다음 확인 포인트를 먼저 제안합니다.',
    tags: ['TutorOffer', 'cooldown', 'proactive-assistance'],
    icon: 'proactive',
  },
  {
    id: 'human-in-the-loop',
    theory: 'Human-in-the-loop',
    applied: '사용자 승인형 워크플로',
    status: '구현',
    category: 'agent',
    description: '키로의 문서 열기·화면 이동·다단계 조사 워크플로는 사용자 승인, 일시정지, 취소 제어를 거쳐야만 실행되며 실제 조치는 사람이 확정합니다.',
    tags: ['WAITING_APPROVAL', 'decide_action', 'workflow_control'],
    icon: 'hitl',
  },
  {
    id: 'agent-observability',
    theory: 'Agent Observability',
    applied: 'Skill 및 도구 실행 추적',
    status: '구현',
    category: 'tools',
    description: 'AgentRun.usage JSONB에 선택 Skill(이름·개정 지문·사유), 호출 도구 목록, 토큰·소요 시간 및 agent_tool_calls 상세 이력을 기록합니다.',
    tags: ['AgentRun.usage', 'agent_tool_calls', 'revision'],
    icon: 'obs',
  },
  {
    id: 'playwright',
    theory: 'Playwright',
    applied: '브라우저 자동화 테스트',
    status: '구현',
    category: 'agent',
    description: '운영 읽기 Smoke와 격리 QA 회귀(기본 업무·키로·실습·Phase 5)를 Playwright 및 로컬 MCP Test Runner로 자동 검증합니다.',
    tags: ['Playwright E2E', 'MCP Test Runner', 'Smoke/Regression'],
    icon: 'playwright',
  },
]

const categories: { key: CategoryKey; label: string }[] = [
  { key: 'all', label: '전체 (13)' },
  { key: 'rag', label: '지식·RAG (3)' },
  { key: 'skills', label: '프롬프트·Skill (4)' },
  { key: 'tools', label: '도구·출력·관측 (3)' },
  { key: 'agent', label: '키로·승인·테스트 (3)' },
]

interface PipelineStage {
  step: string
  category: Exclude<CategoryKey, 'all'>
  title: string
  summary: string
  chips: string[]
}

const pipelineStages: PipelineStage[] = [
  {
    step: '01',
    category: 'rag',
    title: '임베딩 & 벡터 검색',
    summary: 'SOP·해결 티켓을 768차원 벡터로 색인하고 pgvector 코사인 유사도로 관련 구절을 찾습니다.',
    chips: ['Embedding', 'Vector DB', 'RAG'],
  },
  {
    step: '02',
    category: 'skills',
    title: '정책·문맥·Skill 조합',
    summary: '공통 보안 정책 + 서버 검증 컨텍스트 + 업무별 Skill 6종을 조합해 모델 입력을 구성합니다.',
    chips: ['Prompt Eng.', 'Context Eng.', 'Skills'],
  },
  {
    step: '03',
    category: 'tools',
    title: '도구 실행·검증·추적',
    summary: '허용된 읽기 도구만 호출하고 JSON Schema 검증 후 Skill·도구 실행 이력을 기록합니다.',
    chips: ['Function Calling', 'Structured Output', 'Observability'],
  },
  {
    step: '04',
    category: 'agent',
    title: '선제 개입·승인·검증',
    summary: '키로가 적시에 힌트를 제안하고 승인형 워크플로로 협업하며 Playwright로 품질을 보증합니다.',
    chips: ['Proactive Agent', 'Human-in-the-loop', 'Playwright'],
  },
]

const kiroShowcaseStates: { state: CompanionState; label: string; tag: string; message: string }[] = [
  {
    state: 'hint',
    label: '선제 힌트',
    tag: 'Proactive Agent',
    message: '검색 결과가 비어 있어요. 장애 증상 키워드로 승인 SOP를 다시 찾아볼까요?',
  },
  {
    state: 'thinking',
    label: '근거 조사',
    tag: 'Function Calling + RAG',
    message: '현재 티켓과 승인 SOP를 살펴보고, 점검에 참고할 과거 장애 기록을 찾고 있어요.',
  },
  {
    state: 'chatting',
    label: '승인형 협업',
    tag: 'Human-in-the-loop',
    message: '비교한 SOP 중 가장 적합한 절차를 열기 전에 사용자 승인을 먼저 확인합니다.',
  },
  {
    state: 'happy',
    label: '검증 완료',
    tag: 'Structured Output',
    message: '확인된 사실과 아직 확인할 가설을 정리했어요. 다음 점검에 쓸 근거도 함께 볼 수 있어요.',
  },
]

const trainingSteps = [
  { title: '이전 교대 인수', description: '진행 중이거나 대기 중인 티켓 두 건을 넘겨받고, 해결된 사례를 참고해 이번 교대의 우선순위를 정합니다.' },
  { title: '티켓 조사와 근거 확인', description: '반복 장애와 정보가 부족한 티켓을 조사합니다. 승인된 표준 운영 절차(SOP)와 동일 호스트의 과거 장애 기록에서 판단 근거를 찾습니다.' },
  { title: '가상 조치와 재검증', description: '조건을 확인한 뒤 가상 조치를 수행하고 같은 지표를 다시 측정합니다. 근거가 부족하면 조치를 보류하고 필요한 자료를 요청합니다.' },
  { title: '다음 교대 인계와 평가', description: '티켓별 조치 결과, 잔여 위험, 다음 확인 항목을 다음 근무조에 인계합니다. 조치 이력과 발신 인계를 바탕으로 실습 평가를 확인합니다.' },
]

const scenarioTopics = [
  { title: '부팅', description: 'POST 정지와 부팅 장치 미인식' },
  { title: '메모리', description: 'ECC 오류 증가와 프로세스 메모리 압박' },
  { title: '스토리지', description: '응답 지연과 이중 경로 축소' },
  { title: '네트워크', description: '링크 플랩과 구간별 패킷 손실' },
  { title: '전원', description: '전원 이중화 상실과 센서 기록 누락' },
  { title: 'BMC 관리 접속', description: '관리 접속 시간 초과와 원격 콘솔 끊김' },
  { title: '긴급 장애', description: 'P1 대응 시간선과 서비스별 복구 확인' },
  { title: '복구 감시', description: '복구 후 간헐 오류와 재발 관찰' },
]

function TechIcon({ kind }: { kind: TechItem['icon'] }) {
  const common = { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }
  switch (kind) {
    case 'prompt':
      return <svg {...common}><path d="M4 6h16M4 12h10M4 18h14" /><circle cx="19" cy="12" r="2" /></svg>
    case 'context':
      return <svg {...common}><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M8 9h8M8 13h5" /></svg>
    case 'vector':
      return <svg {...common}><path d="M4 19 19 4M14 4h5v5M5 9l4-4M15 19l4-4" /></svg>
    case 'db':
      return <svg {...common}><ellipse cx="12" cy="5" rx="8" ry="3" /><path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5" /><path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3" /></svg>
    case 'rag':
      return <svg {...common}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5M8 11h6M11 8v6" /></svg>
    case 'tool':
      return <svg {...common}><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76Z" /></svg>
    case 'schema':
      return <svg {...common}><path d="M8 4H6a2 2 0 0 0-2 2v4a2 2 0 0 1-2 2 2 2 0 0 1 2 2v4a2 2 0 0 0 2 2h2M16 4h2a2 2 0 0 1 2 2v4a2 2 0 0 0 2 2 2 2 0 0 0-2 2v4a2 2 0 0 1-2 2h-2" /></svg>
    case 'devskill':
      return <svg {...common}><path d="m8 9-4 3 4 3M16 9l4 3-4 3M13 6l-2 12" /></svg>
    case 'srvskill':
      return <svg {...common}><path d="M12 3 4 7v6c0 5 3.5 7.5 8 9 4.5-1.5 8-4 8-9V7l-8-4Z" /><path d="m9 12 2 2 4-4" /></svg>
    case 'proactive':
      return <svg {...common}><path d="M12 3a6 6 0 0 0-4 10.5V17h8v-3.5A6 6 0 0 0 12 3ZM9 21h6" /></svg>
    case 'hitl':
      return <svg {...common}><circle cx="9" cy="7" r="4" /><path d="M2 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2M17 11l2 2 4-4" /></svg>
    case 'obs':
      return <svg {...common}><path d="M3 12h4l3-7 4 14 3-7h4" /></svg>
    case 'playwright':
      return <svg {...common}><rect x="3" y="4" width="18" height="14" rx="2" /><path d="M8 21h8M12 18v3M9 11l2 2 4-4" /></svg>
  }
}

export function AboutPage({ mode, signedIn }: { mode: 'operator' | 'trainee'; signedIn: boolean }) {
  const [category, setCategory] = useState<CategoryKey>('all')
  const [kiroIndex, setKiroIndex] = useState(0)
  const [autoCycle, setAutoCycle] = useState(true)

  useEffect(() => {
    if (!autoCycle) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const timer = window.setInterval(() => {
      setKiroIndex(current => (current + 1) % kiroShowcaseStates.length)
    }, 3600)
    return () => window.clearInterval(timer)
  }, [autoCycle])

  const activeKiro = kiroShowcaseStates[kiroIndex]
  const kiroImage = companionAsset(activeKiro.state) ?? companionAsset('idle')
  const visibleItems = category === 'all' ? techItems : techItems.filter(item => item.category === category)

  return (
    <div className="about-page">
      <section className="about-hero" aria-labelledby="about-title">
        <div className="about-hero-copy">
          <span className="about-eyebrow">
            <span className="about-live-dot" aria-hidden="true" />
            DCO Labs
          </span>
          <h1 id="about-title">데이터센터 운영 교육 시뮬레이션</h1>
          <p className="about-lead">
            가상 데이터센터의 교대 근무자가 되어 이전 근무조의 티켓을 인수하고, 장애를 조사해 가상 조치를 수행합니다.
            조치 결과와 남은 위험을 다음 근무조에 전달하는 과정까지 한 회차에서 실습합니다.
          </p>
          <div className="about-kpi-row" aria-label="합성 운영 코퍼스 구성">
            <span className="about-kpi"><strong>8종</strong> 장애 시나리오</span>
            <span className="about-kpi"><strong>20개</strong> 승인 SOP</span>
            <span className="about-kpi"><strong>80개</strong> 실습 티켓 템플릿</span>
          </div>
          <div className="about-cta-row">
            {mode === 'trainee'
              ? <a className="about-btn-primary" href="/simulation">내 실습 열기</a>
              : !signedIn && <a className="about-btn-primary" href="/login">로그인하고 체험하기</a>}
            <a className="about-btn-ghost" href="#training-scenarios">실습 시나리오 보기</a>
          </div>
        </div>

        <aside className="about-kiro-stage" aria-label="AI 어시스턴트 키로 상태 미리보기">
          <div className="about-kiro-header">
            <strong>AI 파트너 · 키로 (Kiro)</strong>
            <span>실습 중 키로의 도움 미리보기</span>
          </div>
          <div className="about-kiro-viewport">
            <div className="about-kiro-avatar-wrap">
              {kiroImage && (
                <img
                  className="about-kiro-avatar"
                  src={kiroImage}
                  alt={`키로 ${activeKiro.label} 모습`}
                  data-mood={activeKiro.state}
                />
              )}
            </div>
            <div className="about-kiro-bubble" key={activeKiro.state}>
              <span className="about-kiro-tag">{activeKiro.tag}</span>
              <p>{activeKiro.message}</p>
            </div>
          </div>
          <div className="about-kiro-controls" role="group" aria-label="키로 상태 선택">
            {kiroShowcaseStates.map((item, idx) => (
              <button
                key={item.state}
                type="button"
                className="about-kiro-pill"
                aria-pressed={idx === kiroIndex}
                onClick={() => { setAutoCycle(false); setKiroIndex(idx) }}
              >
                {item.label}
              </button>
            ))}
          </div>
        </aside>
      </section>

      <section className="about-section" aria-labelledby="service-flow-title">
        <div className="about-section-head">
          <div>
            <h2 id="service-flow-title">한 회차의 실습 흐름</h2>
            <p>이전 근무조, 현재 교육생, 다음 근무조의 12시간 교대가 이어집니다. 시나리오마다 티켓 다섯 건을 다룹니다.</p>
          </div>
        </div>
        <div className="about-feature-grid">
          {trainingSteps.map(({ title, description }) => (
            <article className="about-feature-card" key={title}>
              <h3>{title}</h3>
              <p>{description}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="about-section" id="training-scenarios" aria-labelledby="training-scenarios-title">
        <div className="about-section-head">
          <div>
            <h2 id="training-scenarios-title">합성 운영 코퍼스의 실습 시나리오</h2>
            <p>교육용 티켓과 가상 측정값으로 장애 유형별 대응을 연습합니다.</p>
          </div>
        </div>
        <div className="about-feature-grid">
          {scenarioTopics.map(({ title, description }) => (
            <article className="about-feature-card" key={title}>
              <h3>{title}</h3>
              <p>{description}</p>
            </article>
          ))}
        </div>
        <article className="about-feature-card">
          <h3>예시 · 네트워크 경로 전환 판단</h3>
          <p>양단 포트 지표와 우회 시험 결과로 가상 전환 조건을 확인합니다. 전환했다면 같은 대상의 패킷 손실률을 다시 측정하고, 반대편 표본이 없다면 자료를 요청한 뒤 다음 교대에 확인 항목을 전달합니다.</p>
        </article>
      </section>

      <section className="about-section" aria-labelledby="architecture-flow-title">
        <div className="about-section-head">
          <div>
            <h2 id="architecture-flow-title">동작 파이프라인</h2>
            <p>카드를 선택하면 아래 구현 기술 목록을 해당 계층으로 바로 필터링할 수 있습니다.</p>
          </div>
        </div>
        <div className="about-pipeline">
          {pipelineStages.map((stage, idx) => (
            <button
              key={stage.step}
              type="button"
              className={`about-stage-card ${category === stage.category ? 'is-selected' : ''}`}
              onClick={() => setCategory(current => current === stage.category ? 'all' : stage.category)}
              aria-pressed={category === stage.category}
            >
              <div className="about-stage-top">
                <span className="about-stage-num">{stage.step}</span>
                {idx < pipelineStages.length - 1 && (
                  <svg className="about-stage-connector" viewBox="0 0 36 12" aria-hidden="true">
                    <line x1="2" y1="6" x2="30" y2="6" />
                    <path d="M27 2l5 4-5 4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </div>
              <h3>{stage.title}</h3>
              <p>{stage.summary}</p>
              <div className="about-stage-chips">
                {stage.chips.map(chip => <span className="about-chip" key={chip}>{chip}</span>)}
              </div>
            </button>
          ))}
        </div>
      </section>

      <section className="about-section" id="tech-matrix" aria-labelledby="tech-matrix-title">
        <div className="about-section-head">
          <div>
            <h2 id="tech-matrix-title">구현 기술 아키텍처</h2>
            <p>수업 이론을 실제 운영 지원 서비스와 교육 시뮬레이션 전반에 적용한 13가지 구현 내역입니다.</p>
          </div>
        </div>

        <div className="about-toolbar">
          <div className="about-tabs" role="group" aria-label="기술 분류 필터">
            {categories.map(cat => (
              <button
                key={cat.key}
                type="button"
                className={`about-tab ${category === cat.key ? 'is-active' : ''}`}
                aria-pressed={category === cat.key}
                onClick={() => setCategory(cat.key)}
              >
                {cat.label}
              </button>
            ))}
          </div>
        </div>

        <div className="about-tech-grid">
          {visibleItems.map(item => (
            <article className="about-tech-card" key={item.id}>
              <div className="about-tech-head">
                <div className="about-tech-title-wrap">
                  <span className="about-tech-icon"><TechIcon kind={item.icon} /></span>
                  <div>
                    <h3>{item.theory}</h3>
                    <p className="about-tech-summary">{item.applied}</p>
                  </div>
                </div>
                <span className="about-status-badge">{item.status}</span>
              </div>
              <p className="about-tech-desc">{item.description}</p>
              <div className="about-tech-tags">
                {item.tags.map(tag => <span className="about-code-tag" key={tag}>{tag}</span>)}
              </div>
            </article>
          ))}
        </div>

        <details className="about-matrix-details" open>
          <summary>전체 구현 기술 요약 표 (13개 항목)</summary>
          <div className="about-matrix-wrap">
            <table className="about-matrix-table">
              <thead>
                <tr>
                  <th scope="col">수업 이론</th>
                  <th scope="col">적용 내용</th>
                  <th scope="col">상태</th>
                </tr>
              </thead>
              <tbody>
                {techItems.map(item => (
                  <tr key={item.id}>
                    <td><strong>{item.theory}</strong></td>
                    <td>{item.applied}</td>
                    <td><span className="about-status-badge">{item.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>

    </div>
  )
}

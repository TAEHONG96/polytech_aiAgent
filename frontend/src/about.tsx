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
    label: '도구·RAG 조사',
    tag: 'Function Calling + RAG',
    message: '티켓 이력과 768차원 pgvector 인덱스를 대조해 근거 키를 모으고 있어요.',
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
    message: '사실·가설·점검 순서와 인용 출처가 JSON Schema 검증을 통과했습니다!',
  },
]

const operatorFeatures = [
  { href: '/tickets', title: '장애 티켓', description: '장애를 등록하고 우선순위, 상태, 담당 정보를 관리하며 처리 이력과 해결 내용을 추적합니다.' },
  { href: '/knowledge', title: 'SOP 문서', description: '운영 절차 문서를 등록하고 청킹·임베딩 색인 상태를 실시간으로 확인합니다.' },
  {
    href: '/knowledge/search',
    title: '지식 검색 (RAG)',
    description: 'SOP와 해결 티켓을 768차원 벡터로 임베딩하고 PostgreSQL + pgvector 코사인 유사도로 관련 구절을 찾아 보여줍니다.',
  },
  {
    href: '/agent',
    title: 'AI 장애 분석',
    description: 'Gemini 에이전트가 Function Calling으로 티켓·SOP·유사 사례를 조회하고 Structured Output으로 분석 초안을 생성합니다.',
  },
  { href: '/handovers', title: '교대 인수인계', description: '교대 회차별 티켓과 작업 기록을 검토하고, 인계조 확정과 인수조 확인을 남깁니다.' },
]

const trainingSteps = [
  { step: '1단계 · 인계 확인', title: '이전 교대 인계 읽기', description: '미결 장애와 주의사항을 확인하고 현재 근무 회차의 우선순위를 파악합니다.' },
  { step: '2단계 · 조사 및 RAG', title: '티켓·승인 SOP 탐색', description: '티켓 이력과 768차원 벡터 기반 SOP 지식 검색으로 원인 가설을 좁힙니다.' },
  { step: '3단계 · 키로 협업', title: '가상 조치 & 승인형 워크플로', description: '선제적 힌트와 승인형 워크플로로 절차를 점검한 뒤 가상 조치를 수행합니다.' },
  { step: '4단계 · 인계 및 평가', title: '교대 인계 확정 & 피드백', description: '조치 결과를 다음 근무조에 인계하고 행동 기록 기반의 평가 판정 근거를 확인합니다.' },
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
            DCO Ticket Assistant · AI 에이전트 아키텍처
          </span>
          <h1 id="about-title">{mode === 'trainee' ? '장애 대응 실습 소개' : 'IT 운영 지원 소개'}</h1>
          <p className="about-lead">
            {mode === 'trainee'
              ? '가상 데이터센터에서 이전 교대의 인계를 읽고, 768차원 RAG 지식 검색과 AI 에이전트 키로(Kiro)의 협업으로 장애를 조사해 다음 근무조에 인계합니다.'
              : '장애 접수부터 PostgreSQL + pgvector 기반 SOP 검색, Function Calling 분석 초안 검토, 교대 인수인계까지 한곳에서 운영하는 AI 지원 플랫폼입니다.'}
          </p>
          <div className="about-kpi-row" aria-label="핵심 적용 지표">
            <span className="about-kpi"><strong>13</strong> 구현 기술</span>
            <span className="about-kpi"><strong>768차원</strong> 벡터 임베딩</span>
            <span className="about-kpi"><strong>6 + 6</strong> 개발·서비스 Skill</span>
            <span className="about-kpi"><strong>Playwright</strong> 자동 검증</span>
          </div>
          <div className="about-cta-row">
            {mode === 'trainee'
              ? <a className="about-btn-primary" href="/simulation">내 실습 열기</a>
              : !signedIn && <a className="about-btn-primary" href="/login">로그인하고 체험하기</a>}
            <a className="about-btn-ghost" href="#tech-matrix">구현 기술 13종 보기</a>
          </div>
        </div>

        <aside className="about-kiro-stage" aria-label="AI 어시스턴트 키로 상태 미리보기">
          <div className="about-kiro-header">
            <strong>AI 파트너 · 키로 (Kiro)</strong>
            <span>상태별 협업 시뮬레이션</span>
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

      <section className="about-section" aria-labelledby="service-flow-title">
        <div className="about-section-head">
          <div>
            <h2 id="service-flow-title">{mode === 'trainee' ? '실습 진행 흐름' : '주요 운영 기능'}</h2>
            <p>
              {mode === 'trainee'
                ? '교육생은 가상 데이터센터 교대 근무 시나리오 안에서 아래 단계를 수행합니다.'
                : '운영자와 교육 환경이 공유하는 핵심 업무 화면입니다.'}
            </p>
          </div>
        </div>

        {mode === 'trainee' ? (
          <div className="about-feature-grid">
            {trainingSteps.map(item => (
              <article className="about-feature-card" key={item.step}>
                <span className="about-chip">{item.step}</span>
                <h3>{item.title}</h3>
                <p>{item.description}</p>
              </article>
            ))}
          </div>
        ) : (
          <div className="about-feature-grid">
            {operatorFeatures.map(({ href, title, description }) => (
              <article className="about-feature-card" key={href}>
                <h3>{signedIn ? <a href={href}>{title}</a> : title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}

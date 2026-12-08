import { statuses } from './api'
import type { Ticket } from './api'

export function ErrorNotice({ message, onRetry, showLogin }: {
  message: string; onRetry?: () => void; showLogin?: boolean
}) {
  if (!message) return null
  const needsLogin = showLogin ?? message.includes('로그인이 필요합니다')
  return (
    <div className="notice" role="alert">
      <span>{message}</span>
      {(onRetry || needsLogin) && (
        <div className="row notice-actions">
          {onRetry && <button type="button" className="secondary" onClick={onRetry}>다시 시도</button>}
          {needsLogin && <a className="button secondary" href="/login">로그인으로 이동</a>}
        </div>
      )}
    </div>
  )
}

export function DemoFooter() {
  return (
    <footer className="demo-footer">
      <p>이 서비스는 AI 생성 결과 및 교육용 가상·모의 데이터 기반 시연 환경이며, 실제 운영 장비나 운영 명령을 실행하지 않습니다.</p>
    </footer>
  )
}

export function Badge({ children, tone = 'neutral' }: {
  children: string; tone?: 'neutral' | 'info' | 'warning' | 'critical' | 'success'
}) {
  return <span className={'badge badge-' + tone}>{children}</span>
}

export function TicketStatus({ ticket }: { ticket: Pick<Ticket, 'status' | 'archived_at'> }) {
  const tones = { open: 'info', in_progress: 'info', waiting: 'warning', resolved: 'success', closed: 'neutral' } as const
  return <Badge tone={ticket.archived_at ? 'neutral' : tones[ticket.status]}>
    {ticket.archived_at ? '보관됨' : statuses[ticket.status]}
  </Badge>
}

export function Priority({ value }: { value: Ticket['severity'] }) {
  return <span className={'priority priority-' + value} aria-label={'우선순위 ' + value}>{value}</span>
}

export function Feedback({ children, kind = 'pending' }: { children: string; kind?: 'pending' | 'success' | 'empty' }) {
  return <p className={'feedback feedback-' + kind} role="status">{children}</p>
}

export type Dimm = {
  part_id: string
  type: string
  capacity_gib: number
  rated_mt_s: number
  rank: string
  timing: string
  slot?: string
  configured_mt_s?: number
  spd?: string
  training?: string
  available?: boolean
}

type Inventory = {
  slots: Dimm[]
  boot_session_id?: string | null
  captured_at?: string
}

type LogEntry = {
  entry_id: string
  boot_session_id: string | null
  timestamp?: string
  elapsed_sec?: number
  source?: string
  sensor?: string
  severity: string
  code: string | null
  message: string
}

const propertyLabels: Record<string, string> = {
  type: '유형', capacity_gib: '용량', rated_mt_s: '정격 속도', rank: 'Rank', timing: '타이밍',
}

export type PostEvidence = {
  evidence_id?: string
  boot_session_id?: string
  freshness?: "CURRENT" | "HISTORICAL"
  logs?: LogEntry[]
  dimms?: Dimm[]
  inventory?: { current: Inventory | null; last_successful: Inventory }
  compatibility?: {
    slot: string
    candidate: Dimm | null
    peer: Omit<Dimm, 'part_id'>
    approved: boolean
    available: boolean
    differences: string[]
    compatible: boolean
  }
  work_receipt?: {
    slot: string
    cpu: number
    channel: string
    removed_part_id: string
    installed: Dimm
    compatibility?: string
  }
}

const logTime = new Intl.DateTimeFormat('ko-KR', {
  timeZone: 'Asia/Seoul', dateStyle: 'short', timeStyle: 'medium',
})

function DimmTable({ rows, caption }: { rows: Dimm[]; caption: string }) {
  const showLocation = rows.some(row => row.slot)
  const showConfigured = rows.some(row => row.configured_mt_s !== undefined)
  const showAvailability = rows.some(row => row.available !== undefined)
  return <div className="training-evidence-table" role="region" aria-label={caption} tabIndex={0}><table>
    <caption>{caption}</caption>
    <thead><tr>{showLocation && <th scope="col">슬롯</th>}<th scope="col">부품 ID</th><th scope="col">유형</th>
      <th scope="col">용량</th><th scope="col">정격</th><th scope="col">Rank</th><th scope="col">타이밍</th>
      {showConfigured && <><th scope="col">동작 속도</th><th scope="col">SPD</th><th scope="col">트레이닝</th></>}
      {showAvailability && <th scope="col">회차 재고</th>}
    </tr></thead>
    <tbody>{rows.map(row => <tr key={row.part_id}>
      {showLocation && <td>{row.slot}</td>}<th scope="row">{row.part_id}</th><td>{row.type}</td>
      <td>{row.capacity_gib} GiB</td><td>{row.rated_mt_s} MT/s</td><td>{row.rank}</td><td>{row.timing}</td>
      {showConfigured && <><td>{row.configured_mt_s} MT/s</td><td>{row.spd}</td><td>{row.training}</td></>}
      {showAvailability && <td>{row.available ? '사용 가능' : '사용 불가'}</td>}
    </tr>)}</tbody>
  </table></div>
}

function LogTable({ entries, boot }: { entries: LogEntry[]; boot?: string }) {
  return <details>
    <summary>상세 로그 ({entries.length}건)</summary>
    <div className="training-evidence-table" role="region" aria-label="상세 로그" tabIndex={0}><table>
      <caption>합성 로그 · 현재 조회 기준 {boot}</caption>
      <thead><tr><th scope="col">항목</th><th scope="col">세션</th><th scope="col">시각</th>
        <th scope="col">심각도</th><th scope="col">코드 · 센서</th><th scope="col">메시지</th></tr></thead>
      <tbody>{entries.map(entry => <tr key={entry.entry_id}>
        <th scope="row">{entry.entry_id}</th>
        <td>{entry.boot_session_id ?? '이전 작업'}{entry.boot_session_id === boot ? ' · 조회 세션' : ''}</td>
        <td>{entry.timestamp ? logTime.format(new Date(entry.timestamp)) + ' KST'
          : entry.elapsed_sec === undefined ? '—' : 'T+' + entry.elapsed_sec + '초'}</td>
        <td>{entry.severity}</td><td>{entry.code ?? entry.sensor ?? '—'}</td>
        <td>{entry.message}{entry.source === 'OBSERVER' && <small> · 관찰 기록</small>}</td>
      </tr>)}</tbody>
    </table></div>
  </details>
}

export function PostEvidenceDetails({ result }: { result: PostEvidence }) {
  const { evidence_id, boot_session_id, freshness, logs, dimms, inventory, compatibility, work_receipt } = result
  if (!evidence_id) return null
  return <>
    <small>합성 관측 · {evidence_id}{boot_session_id && ' · ' + boot_session_id}
      {freshness === 'HISTORICAL' && ' · 조회 당시 보존 자료'}</small>
    {logs && <LogTable entries={logs} boot={boot_session_id} />}
    {dimms && <details open={evidence_id === 'EV-07'}>
      <summary>{evidence_id === 'EV-10' ? '예비 DIMM 사양 및 재고' : '선택 슬롯 및 동일 채널 사양'}</summary>
      <DimmTable rows={dimms} caption={evidence_id === 'EV-10' ? '조회 시점의 회차 재고' : '가상 장비에서 읽은 부품 라벨'} />
    </details>}
    {inventory && <details>
      <summary>현재 인식 및 마지막 정상 인벤토리</summary>
      {inventory.current
        ? <DimmTable rows={inventory.current.slots} caption={'현재 인식 · ' + boot_session_id} />
        : <p>현재 DIMM 수량과 인식 용량 미확인</p>}
      <DimmTable rows={inventory.last_successful.slots} caption={'마지막 정상 인벤토리 · 과거 기록 · '
        + (inventory.last_successful.captured_at
          ? logTime.format(new Date(inventory.last_successful.captured_at)) + ' KST'
          : inventory.last_successful.boot_session_id ?? '수집 시각 미확인')} />
    </details>}
    {compatibility && <>
      <p>장비 승인 {compatibility.approved ? '확인' : '기준 미충족'} · 재고 {compatibility.available ? '사용 가능' : '사용 불가'}</p>
      {compatibility.differences.length > 0 && <p>불일치 항목 {compatibility.differences.map(field => propertyLabels[field]).join(', ')}</p>}
      {compatibility.candidate && <details>
        <summary>사양 비교</summary>
        <DimmTable rows={[{ ...compatibility.peer, part_id: '현재 채널 부품' }, compatibility.candidate]} caption="동일 채널 사양 비교" />
      </details>}
    </>}
    {work_receipt && <details>
      <summary>물리 작업 영수증</summary>
      <p>CPU{work_receipt.cpu} / {work_receipt.channel} / {work_receipt.slot} · 안전 및 고정 클립 확인 · 장착 및
        원상 복구 완료{work_receipt.compatibility && ' · 승인 및 호환성 확인'}</p>
      <DimmTable rows={[work_receipt.installed]} caption="작업 후 장착 부품" />
    </details>}
  </>
}

/**
 * ContractPanel.jsx — 계약업체 관리 탭
 */
import React, { useState, useEffect, useCallback, useRef } from 'react'

// ─── 유틸리티 ──────────────────────────────────────────────────────────────
const fmtMoney = (n) => '₩' + Number(n || 0).toLocaleString()

function calcDays(dateStr) {
  if (!dateStr) return 9999
  try {
    const s = dateStr.replace(/\./g, '-')
    const [y, m, d] = s.split('-').map(Number)
    const dt = new Date(y, m - 1, d)
    const today = new Date(); today.setHours(0, 0, 0, 0)
    return Math.ceil((dt - today) / 86400000)
  } catch { return 9999 }
}

const toInput   = (s) => (s || '').replace(/\./g, '-')
const fromInput = (s) => (s || '').replace(/-/g, '.')

function rowStyle(days) {
  if (days <  0)  return { background: 'rgba(107,114,128,0.15)', borderLeft: '3px solid #6b7280' }
  if (days <= 30) return { background: 'rgba(239,68,68,0.18)',   borderLeft: '3px solid #ef4444' }
  if (days <= 60) return { background: 'rgba(249,115,22,0.15)',  borderLeft: '3px solid #f97316' }
  if (days <= 90) return { background: 'rgba(234,179,8,0.12)',   borderLeft: '3px solid #eab308' }
  return { borderLeft: '3px solid transparent' }
}

function DDay({ days }) {
  const base = {
    borderRadius: 4, padding: '2px 8px', fontSize: '0.76rem',
    fontWeight: 700, display: 'inline-block', minWidth: 56, textAlign: 'center', whiteSpace: 'nowrap',
  }
  if (days < 0)   return <span style={{ ...base, background: '#6b7280', color: '#fff' }}>만료</span>
  if (days <= 30) return <span style={{ ...base, background: '#ef4444', color: '#fff' }}>D-{days}</span>
  if (days <= 60) return <span style={{ ...base, background: '#f97316', color: '#fff' }}>D-{days}</span>
  if (days <= 90) return <span style={{ ...base, background: '#eab308', color: '#000' }}>D-{days}</span>
  return <span style={{ ...base, background: 'var(--surface-raised)', color: 'var(--fg-muted)' }}>D-{days}</span>
}

// ─── 공통 스타일 토큰 (CSS 변수는 실제 정의된 것만 사용) ─────────────────
const S = {
  // 모달 카드 — --surface 가 실제 정의된 배경 변수
  modal: {
    background: 'var(--surface)',
    border: '1px solid var(--border)',
    borderRadius: 12,
    boxShadow: '0 24px 80px rgba(0,0,0,0.55), 0 4px 16px rgba(0,0,0,0.3)',
  },
  th: {
    padding: '9px 10px', fontSize: '0.79rem', fontWeight: 600,
    color: 'var(--fg-muted)', background: 'var(--surface-raised)',
    whiteSpace: 'nowrap', borderBottom: '1px solid var(--border)',
  },
  td:     { padding: '9px 10px', borderBottom: '1px solid var(--border)', fontSize: '0.875rem', color: 'var(--fg)' },
  btn:    { border: 'none', borderRadius: 6, padding: '6px 16px', cursor: 'pointer', fontWeight: 600, fontSize: '0.83rem' },
  iconBtn:{ border: 'none', background: 'none', cursor: 'pointer', fontSize: 16, padding: '2px 5px', color: 'var(--fg)' },
  // 입력 필드 — 배경을 --surface-raised 로
  input: {
    width: '100%', padding: '8px 10px', borderRadius: 6,
    border: '1px solid var(--border)', background: 'var(--surface-raised)',
    color: 'var(--fg)', fontSize: '0.88rem', boxSizing: 'border-box',
    outline: 'none',
  },
  label: { display: 'block', fontSize: '0.78rem', color: 'var(--fg-muted)', marginBottom: 4, fontWeight: 500 },
  // 오버레이 — 충분히 어둡게
  overlay: {
    position: 'fixed', inset: 0, zIndex: 1500,
    background: 'rgba(0,0,0,0.70)',
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    backdropFilter: 'blur(2px)',
  },
}

// ─── 이미지/PDF 미리보기 ───────────────────────────────────────────────────
function PreviewModal({ contractId, isPdf, onClose }) {
  const url = `/api/contracts/${contractId}/image`
  return (
    <div
      style={{ position: 'fixed', inset: 0, zIndex: 2200, background: 'rgba(0,0,0,0.92)',
               display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
               backdropFilter: 'blur(3px)' }}
      onClick={onClose}
    >
      <button onClick={onClose} style={{
        position: 'absolute', top: 18, right: 26, fontSize: 28, color: '#fff',
        background: 'rgba(255,255,255,0.1)', border: '1px solid rgba(255,255,255,0.2)',
        borderRadius: 8, width: 40, height: 40, cursor: 'pointer', zIndex: 2201,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}>✕</button>
      <div onClick={(e) => e.stopPropagation()}
        style={{ maxWidth: '90vw', maxHeight: '90vh', overflow: 'auto', borderRadius: 8 }}>
        {isPdf ? (
          <iframe src={url} title="계약서 미리보기"
            style={{ width: '78vw', height: '84vh', border: 'none', borderRadius: 8 }} />
        ) : (
          <img src={url} alt="계약서"
            style={{ maxWidth: '85vw', maxHeight: '85vh', borderRadius: 8, objectFit: 'contain',
                     boxShadow: '0 8px 40px rgba(0,0,0,0.6)' }} />
        )}
      </div>
      <div style={{ marginTop: 12, color: 'rgba(255,255,255,0.5)', fontSize: '0.8rem' }}>클릭하여 닫기</div>
    </div>
  )
}

// ─── 계약 등록/수정 폼 ────────────────────────────────────────────────────
const EMPTY = {
  category: '', vendor_name: '', amount_supply: '', amount_vat: '', amount_total: '',
  contract_type: '계약기간(1년)', date_from: '', date_to: '', notes: '',
}

function ContractFormModal({ initial, defaultVendor, onSave, onClose }) {
  const isEdit = !!initial
  const [form, setForm] = useState(() => {
    if (initial) return {
      ...initial,
      date_from:     toInput(initial.date_from),
      date_to:       toInput(initial.date_to),
      amount_supply: String(initial.amount_supply ?? ''),
      amount_vat:    String(initial.amount_vat    ?? ''),
      amount_total:  String(initial.amount_total  ?? ''),
    }
    return { ...EMPTY, vendor_name: defaultVendor || '' }
  })
  const [saving, setSaving] = useState(false)
  const [err, setErr]       = useState('')

  const set = (k, v) => setForm((f) => {
    const next = { ...f, [k]: v }
    if (k === 'amount_supply') {
      const sup = parseInt(v) || 0
      const vat = Math.round(sup * 0.1)
      next.amount_vat   = String(vat)
      next.amount_total = String(sup + vat)
    }
    if (k === 'amount_vat') {
      next.amount_total = String((parseInt(next.amount_supply) || 0) + (parseInt(v) || 0))
    }
    return next
  })

  const save = async () => {
    if (!form.category || !form.vendor_name || !form.date_from || !form.date_to) {
      setErr('구분, 업체명, 시작일, 종료일은 필수입니다.'); return
    }
    setSaving(true); setErr('')
    const payload = {
      ...form,
      date_from:     fromInput(form.date_from),
      date_to:       fromInput(form.date_to),
      amount_supply: parseInt(form.amount_supply) || 0,
      amount_vat:    parseInt(form.amount_vat)    || 0,
      amount_total:  parseInt(form.amount_total)  || 0,
    }
    try {
      const res = await fetch(
        isEdit ? `/api/contracts/${initial.id}` : '/api/contracts',
        { method: isEdit ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload) }
      )
      if (!res.ok) throw new Error('서버 오류')
      onSave()
    } catch (e) {
      setErr('저장 실패: ' + e.message)
    } finally { setSaving(false) }
  }

  return (
    <div style={{ ...S.overlay, zIndex: 1900 }} onClick={onClose}>
      <div style={{
        ...S.modal,
        padding: '28px 32px',
        width: 560,
        maxWidth: '96vw',
        maxHeight: '92vh',
        overflowY: 'auto',
      }} onClick={(e) => e.stopPropagation()}>

        {/* 헤더 */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 22 }}>
          <div style={{ fontWeight: 700, fontSize: '1.05rem', color: 'var(--fg)' }}>
            {isEdit ? '✏️ 계약 수정' : '➕ 신규 계약 등록'}
          </div>
          <button onClick={onClose} style={{ ...S.iconBtn, fontSize: 22 }}>✕</button>
        </div>

        {err && (
          <div style={{ marginBottom: 16, padding: '10px 14px', borderRadius: 7,
                        background: 'rgba(239,68,68,0.15)', color: '#ef4444',
                        border: '1px solid rgba(239,68,68,0.3)', fontSize: '0.83rem' }}>
            ⚠️ {err}
          </div>
        )}

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
          <div style={{ gridColumn: '1/-1' }}>
            <label style={S.label}>구분 <span style={{ color: '#ef4444' }}>*</span></label>
            <input style={S.input} value={form.category}
              onChange={(e) => set('category', e.target.value)} placeholder="예: 서버유지보수료" />
          </div>
          <div style={{ gridColumn: '1/-1' }}>
            <label style={S.label}>업체명 <span style={{ color: '#ef4444' }}>*</span></label>
            <input style={S.input} value={form.vendor_name}
              onChange={(e) => set('vendor_name', e.target.value)} placeholder="업체명을 입력하세요" />
          </div>
          <div>
            <label style={S.label}>공급가 (원)</label>
            <input style={S.input} type="number" value={form.amount_supply}
              onChange={(e) => set('amount_supply', e.target.value)} placeholder="0" />
          </div>
          <div>
            <label style={S.label}>VAT — 공급가 입력 시 자동계산</label>
            <input style={S.input} type="number" value={form.amount_vat}
              onChange={(e) => set('amount_vat', e.target.value)} />
          </div>
          <div style={{ gridColumn: '1/-1' }}>
            <label style={S.label}>합계금액 (자동)</label>
            <input style={{ ...S.input, background: 'var(--surface-raised)', fontWeight: 700, cursor: 'default' }}
              value={fmtMoney(form.amount_total)} readOnly />
          </div>
          <div>
            <label style={S.label}>시작일 <span style={{ color: '#ef4444' }}>*</span></label>
            <input style={S.input} type="date" value={form.date_from}
              onChange={(e) => set('date_from', e.target.value)} />
          </div>
          <div>
            <label style={S.label}>종료일 <span style={{ color: '#ef4444' }}>*</span></label>
            <input style={S.input} type="date" value={form.date_to}
              onChange={(e) => set('date_to', e.target.value)} />
          </div>
          <div style={{ gridColumn: '1/-1' }}>
            <label style={S.label}>계약유형</label>
            <input style={S.input} value={form.contract_type}
              onChange={(e) => set('contract_type', e.target.value)} />
          </div>
          <div style={{ gridColumn: '1/-1' }}>
            <label style={S.label}>비고</label>
            <input style={S.input} value={form.notes}
              onChange={(e) => set('notes', e.target.value)} placeholder="선택 입력" />
          </div>
        </div>

        {/* 버튼 */}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 24,
                      paddingTop: 18, borderTop: '1px solid var(--border)' }}>
          <button style={{ ...S.btn, background: 'var(--surface-raised)', color: 'var(--fg)' }}
            onClick={onClose}>취소</button>
          <button
            style={{ ...S.btn, background: '#3b82f6', color: '#fff', opacity: saving ? 0.65 : 1 }}
            onClick={save} disabled={saving}
          >{saving ? '저장 중…' : isEdit ? '수정 완료' : '등록'}</button>
        </div>
      </div>
    </div>
  )
}

// ─── 업체 상세 모달 (계약 이력 전체) ────────────────────────────────────
function VendorModal({ vendorName, onClose, onPreview, onRefreshMain }) {
  const [history, setHistory]   = useState([])
  const [loading, setLoading]   = useState(true)
  const [showForm, setShowForm] = useState(false)
  const [editItem, setEditItem] = useState(null)
  const fileInputRef            = useRef()
  const uploadTarget            = useRef(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await fetch(`/api/contracts/vendor?name=${encodeURIComponent(vendorName)}`)
      setHistory(await res.json())
    } catch { /* ignore */ }
    setLoading(false)
  }, [vendorName])

  useEffect(() => { load() }, [load])

  const refresh = () => { load(); onRefreshMain() }

  const handleDelete = async (id) => {
    if (!confirm('이 계약을 삭제하시겠습니까?')) return
    await fetch(`/api/contracts/${id}`, { method: 'DELETE' })
    refresh()
  }

  const triggerUpload = (id) => { uploadTarget.current = id; fileInputRef.current.click() }

  const handleFileChange = async (e) => {
    const file = e.target.files[0]
    if (!file || !uploadTarget.current) return
    const fd = new FormData(); fd.append('file', file)
    await fetch(`/api/contracts/${uploadTarget.current}/image`, { method: 'POST', body: fd })
    e.target.value = ''; uploadTarget.current = null
    refresh()
  }

  const totals = {
    supply: history.reduce((s, c) => s + (c.amount_supply || 0), 0),
    vat:    history.reduce((s, c) => s + (c.amount_vat    || 0), 0),
    total:  history.reduce((s, c) => s + (c.amount_total  || 0), 0),
  }

  return (
    <div style={{ ...S.overlay, zIndex: 1700 }} onClick={onClose}>
      <div style={{
        ...S.modal,
        padding: '24px 28px',
        width: 1020,
        maxWidth: '97vw',
        maxHeight: '90vh',
        overflow: 'auto',
      }} onClick={(e) => e.stopPropagation()}>

        {/* 헤더 */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20 }}>
          <div>
            <div style={{ fontWeight: 700, fontSize: '1.1rem', color: 'var(--fg)' }}>🏢 {vendorName}</div>
            <div style={{ fontSize: '0.8rem', color: 'var(--fg-muted)', marginTop: 3 }}>
              계약 이력 전체 · {history.length}건
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <button style={{ ...S.btn, background: '#3b82f6', color: '#fff' }}
              onClick={() => { setEditItem(null); setShowForm(true) }}>
              + 신규 계약 추가
            </button>
            <button onClick={onClose} style={{ ...S.iconBtn, fontSize: 22 }}>✕</button>
          </div>
        </div>

        {/* 이력 테이블 */}
        {loading ? (
          <div style={{ textAlign: 'center', padding: 40, color: 'var(--fg-muted)' }}>⏳ 로딩 중…</div>
        ) : (
          <div style={{ overflowX: 'auto', borderRadius: 8, border: '1px solid var(--border)' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
              <thead>
                <tr>
                  {['구분','공급가','VAT','금액','계약유형','시작일','종료일','D-Day','비고','계약서','관리'].map((h, i) => (
                    <th key={h} style={{
                      ...S.th,
                      textAlign: [1,2,3].includes(i) ? 'right' : [7,9,10].includes(i) ? 'center' : 'left',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {history.map((c) => {
                  const days  = calcDays(c.date_to)
                  const isPdf = (c.image_filename || '').endsWith('.pdf')
                  return (
                    <tr key={c.id} style={rowStyle(days)}>
                      <td style={S.td}>{c.category}</td>
                      <td style={{ ...S.td, textAlign: 'right' }}>{fmtMoney(c.amount_supply)}</td>
                      <td style={{ ...S.td, textAlign: 'right', color: 'var(--fg-muted)' }}>{fmtMoney(c.amount_vat)}</td>
                      <td style={{ ...S.td, textAlign: 'right', fontWeight: 700 }}>{fmtMoney(c.amount_total)}</td>
                      <td style={{ ...S.td, fontSize: '0.78rem', color: 'var(--fg-muted)' }}>{c.contract_type}</td>
                      <td style={S.td}>{c.date_from}</td>
                      <td style={{ ...S.td, fontWeight: days <= 60 ? 700 : 400 }}>{c.date_to}</td>
                      <td style={{ ...S.td, textAlign: 'center' }}><DDay days={days} /></td>
                      <td style={{ ...S.td, color: 'var(--fg-muted)', fontSize: '0.78rem',
                                   maxWidth: 100, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {c.notes}
                      </td>
                      {/* 계약서 */}
                      <td style={{ ...S.td, textAlign: 'center' }}>
                        <div style={{ display: 'flex', gap: 3, justifyContent: 'center' }}>
                          {c.image_filename ? (
                            <>
                              <button style={S.iconBtn} title="미리보기" onClick={() => onPreview(c.id, isPdf)}>👁️</button>
                              <button style={{ ...S.iconBtn, fontSize: 13 }} title="계약서 교체" onClick={() => triggerUpload(c.id)}>🔄</button>
                            </>
                          ) : (
                            <button style={{ ...S.btn, background: 'var(--surface-raised)', color: 'var(--fg)',
                                             fontSize: '0.74rem', padding: '3px 9px' }}
                              onClick={() => triggerUpload(c.id)}>📎 업로드</button>
                          )}
                        </div>
                      </td>
                      {/* 관리 */}
                      <td style={{ ...S.td, textAlign: 'center' }}>
                        <div style={{ display: 'flex', gap: 4, justifyContent: 'center' }}>
                          <button style={S.iconBtn} title="수정" onClick={() => { setEditItem(c); setShowForm(true) }}>✏️</button>
                          <button style={S.iconBtn} title="삭제" onClick={() => handleDelete(c.id)}>🗑️</button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
              <tfoot>
                <tr style={{ fontWeight: 700, borderTop: '2px solid var(--border)' }}>
                  <td style={{ ...S.td, background: 'var(--surface-raised)' }}>합계</td>
                  <td style={{ ...S.td, textAlign: 'right', background: 'var(--surface-raised)' }}>{fmtMoney(totals.supply)}</td>
                  <td style={{ ...S.td, textAlign: 'right', background: 'var(--surface-raised)', color: 'var(--fg-muted)' }}>{fmtMoney(totals.vat)}</td>
                  <td style={{ ...S.td, textAlign: 'right', background: 'var(--surface-raised)' }}>{fmtMoney(totals.total)}</td>
                  <td colSpan={7} style={{ background: 'var(--surface-raised)', borderBottom: '1px solid var(--border)' }} />
                </tr>
              </tfoot>
            </table>
          </div>
        )}

        {/* 숨김 파일 입력 */}
        <input ref={fileInputRef} type="file" style={{ display: 'none' }}
          accept=".jpg,.jpeg,.png,.gif,.pdf,.webp" onChange={handleFileChange} />
      </div>

      {/* 계약 폼 (업체 고정) */}
      {showForm && (
        <ContractFormModal
          initial={editItem}
          defaultVendor={vendorName}
          onClose={() => { setShowForm(false); setEditItem(null) }}
          onSave={() => { setShowForm(false); setEditItem(null); refresh() }}
        />
      )}
    </div>
  )
}

// ─── 메인 패널 ─────────────────────────────────────────────────────────────
export default function ContractPanel() {
  const [latest,    setLatest]    = useState([])
  const [loading,   setLoading]   = useState(true)
  const [selVendor, setSelVendor] = useState(null)
  const [showNewForm, setShowNewForm] = useState(false)   // ← 메인에서 신규 추가
  const [preview,   setPreview]   = useState(null)        // { id, isPdf }

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res  = await fetch('/api/contracts')
      const data = await res.json()
      setLatest(data.latest || [])
    } catch { /* ignore */ }
    setLoading(false)
  }, [])

  useEffect(() => { load() }, [load])

  // 요약 통계
  const exp30  = latest.filter((c) => { const d = calcDays(c.date_to); return d >= 0 && d <= 30 }).length
  const exp60  = latest.filter((c) => { const d = calcDays(c.date_to); return d >= 0 && d <= 60 }).length
  const sumSup = latest.reduce((s, c) => s + (c.amount_supply || 0), 0)
  const sumTot = latest.reduce((s, c) => s + (c.amount_total  || 0), 0)

  const sorted = [...latest].sort((a, b) => calcDays(a.date_to) - calcDays(b.date_to))
  const foot   = {
    supply: sorted.reduce((s, c) => s + (c.amount_supply || 0), 0),
    vat:    sorted.reduce((s, c) => s + (c.amount_vat    || 0), 0),
    total:  sorted.reduce((s, c) => s + (c.amount_total  || 0), 0),
  }

  return (
    <div style={{ padding: '20px 24px', minHeight: '100%' }}>

      {/* ── 요약 카드 ── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5,1fr)', gap: 12, marginBottom: 20 }}>
        {[
          { label: '계약 업체 수',     value: `${latest.length}개`, color: 'var(--fg)' },
          { label: '30일 이내 만료',   value: `${exp30}건`,         color: exp30 > 0 ? '#ef4444' : 'var(--fg)' },
          { label: '60일 이내 만료',   value: `${exp60}건`,         color: exp60 > 0 ? '#f97316' : 'var(--fg)' },
          { label: '연간 공급가 합계', value: fmtMoney(sumSup),     color: 'var(--fg)' },
          { label: '연간 총 계약금액', value: fmtMoney(sumTot),     color: '#3b82f6' },
        ].map(({ label, value, color }) => (
          <div key={label} style={{
            background: 'var(--surface)', border: '1px solid var(--border)',
            borderRadius: 10, padding: '14px 18px',
          }}>
            <div style={{ fontSize: '0.76rem', color: 'var(--fg-muted)', marginBottom: 6 }}>{label}</div>
            <div style={{ fontSize: '1.28rem', fontWeight: 700, color }}>{value}</div>
          </div>
        ))}
      </div>

      {/* ── 메인 테이블 카드 ── */}
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 10, overflow: 'hidden' }}>

        {/* 카드 헤더 */}
        <div style={{ padding: '13px 18px', borderBottom: '1px solid var(--border)',
                      display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontWeight: 600, color: 'var(--fg)' }}>
            📋 유지보수 계약 현황
            <span style={{ fontWeight: 400, color: 'var(--fg-muted)', fontSize: '0.83rem', marginLeft: 8 }}>
              업체별 최신 계약 기준 · 종료일 임박 순
            </span>
          </span>

          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            {/* 범례 */}
            <div style={{ display: 'flex', gap: 12, fontSize: '0.76rem', color: 'var(--fg-muted)' }}>
              {[
                { bg: 'rgba(239,68,68,0.3)',   label: '30일 이내' },
                { bg: 'rgba(249,115,22,0.25)', label: '60일 이내' },
                { bg: 'rgba(234,179,8,0.22)',  label: '90일 이내' },
              ].map((x) => (
                <span key={x.label} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  <span style={{ width: 10, height: 10, borderRadius: 2, background: x.bg, display: 'inline-block' }} />
                  {x.label}
                </span>
              ))}
            </div>

            {/* ★ 신규 계약업체 추가 버튼 */}
            <button
              style={{ ...S.btn, background: '#3b82f6', color: '#fff', display: 'flex', alignItems: 'center', gap: 5 }}
              onClick={() => setShowNewForm(true)}
            >
              ＋ 신규 계약 추가
            </button>
          </div>
        </div>

        {loading ? (
          <div style={{ textAlign: 'center', padding: 52, color: 'var(--fg-muted)' }}>⏳ 로딩 중…</div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  {['No','구분','업체명','공급가','VAT','금액','계약유형','시작일','종료일','D-Day','계약서','비고'].map((h, i) => (
                    <th key={h} style={{
                      ...S.th,
                      textAlign: [3,4,5].includes(i) ? 'right' : [9,10].includes(i) ? 'center' : 'left',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sorted.map((c, i) => {
                  const days  = calcDays(c.date_to)
                  const isPdf = (c.image_filename || '').endsWith('.pdf')
                  return (
                    <tr key={c.id} style={{ ...rowStyle(days), transition: 'background 0.15s' }}>
                      <td style={{ ...S.td, textAlign: 'center', color: 'var(--fg-muted)', width: 38 }}>{i + 1}</td>
                      <td style={S.td}>{c.category}</td>
                      {/* 업체명 클릭 → 상세 */}
                      <td style={S.td}>
                        <button onClick={() => setSelVendor(c.vendor_name)} style={{
                          background: 'none', border: 'none', cursor: 'pointer',
                          color: '#3b82f6', fontWeight: 700, fontSize: '0.9rem',
                          padding: 0, textDecoration: 'underline', textUnderlineOffset: 2,
                        }}>{c.vendor_name}</button>
                      </td>
                      <td style={{ ...S.td, textAlign: 'right' }}>{fmtMoney(c.amount_supply)}</td>
                      <td style={{ ...S.td, textAlign: 'right', color: 'var(--fg-muted)', fontSize: '0.82rem' }}>{fmtMoney(c.amount_vat)}</td>
                      <td style={{ ...S.td, textAlign: 'right', fontWeight: 700 }}>{fmtMoney(c.amount_total)}</td>
                      <td style={{ ...S.td, fontSize: '0.79rem', color: 'var(--fg-muted)' }}>{c.contract_type}</td>
                      <td style={{ ...S.td, fontSize: '0.83rem' }}>{c.date_from}</td>
                      <td style={{ ...S.td, fontSize: '0.83rem', fontWeight: days <= 60 ? 700 : 400 }}>{c.date_to}</td>
                      <td style={{ ...S.td, textAlign: 'center' }}><DDay days={days} /></td>
                      <td style={{ ...S.td, textAlign: 'center' }}>
                        {c.image_filename ? (
                          <button style={{ ...S.iconBtn, fontSize: 18 }} title="계약서 미리보기"
                            onClick={() => setPreview({ id: c.id, isPdf })}>📄</button>
                        ) : (
                          <span style={{ color: 'var(--fg-muted)', fontSize: '0.74rem' }}>없음</span>
                        )}
                      </td>
                      <td style={{ ...S.td, fontSize: '0.8rem', color: 'var(--fg-muted)' }}>{c.notes}</td>
                    </tr>
                  )
                })}
              </tbody>
              <tfoot>
                <tr style={{ fontWeight: 700, borderTop: '2px solid var(--border)' }}>
                  <td colSpan={3} style={{ ...S.td, textAlign: 'right', background: 'var(--surface-raised)' }}>합계</td>
                  <td style={{ ...S.td, textAlign: 'right', background: 'var(--surface-raised)' }}>{fmtMoney(foot.supply)}</td>
                  <td style={{ ...S.td, textAlign: 'right', background: 'var(--surface-raised)', color: 'var(--fg-muted)' }}>{fmtMoney(foot.vat)}</td>
                  <td style={{ ...S.td, textAlign: 'right', background: 'var(--surface-raised)' }}>{fmtMoney(foot.total)}</td>
                  <td colSpan={6} style={{ background: 'var(--surface-raised)', borderBottom: '1px solid var(--border)' }} />
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </div>

      {/* ── 모달들 ── */}

      {/* 업체 상세 */}
      {selVendor && (
        <VendorModal
          vendorName={selVendor}
          onClose={() => setSelVendor(null)}
          onPreview={(id, isPdf) => setPreview({ id, isPdf })}
          onRefreshMain={load}
        />
      )}

      {/* 메인 신규 계약 추가 */}
      {showNewForm && (
        <ContractFormModal
          initial={null}
          defaultVendor=""
          onClose={() => setShowNewForm(false)}
          onSave={() => { setShowNewForm(false); load() }}
        />
      )}

      {/* 계약서 미리보기 */}
      {preview && (
        <PreviewModal
          contractId={preview.id}
          isPdf={preview.isPdf}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  )
}

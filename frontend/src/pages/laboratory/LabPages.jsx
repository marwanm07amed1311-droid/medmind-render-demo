import ResultTable from '../../components/common/ResultTable'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  FlaskConical, CheckCircle2, AlertCircle, FileText, Upload,
  Sparkles, Check, ArrowRight, ShieldCheck, Clock
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import useCurrentUser from '../../hooks/useCurrentUser'
import { providers, byId } from '../../data/mockProviders'
import { todayISO } from '../../utils/dates'
import { patients } from '../../data/mockPatients'
import { Page, Kpi, Btn, Table, Badge, Notice, Crumbs } from '../../components/common/ui'
import FilePreview, { ReviewSummary } from '../../components/common/FilePreview'
import { CATS } from '../../components/patient/UploadReportModal'
import { fmtDate } from '../../utils/format'

export function LabDash() {
  const s = useDemo()

  // Selected report for the interactive workbench review (Right column in mockup)
  const [selectedReportId, setSelectedReportId] = useState('R-1')
  const [approvedSuccess, setApprovedSuccess] = useState('')

  const labReports = s.reports.filter(r => r.type === 'Laboratory' || r.category === 'Laboratory Test')
  const selectedReport = s.reports.find(r => r.id === selectedReportId) || labReports[0]
  const selectedPatient = selectedReport ? byId(patients, selectedReport.patientId) : null

  const handleApproveAndRelease = () => {
    if (!selectedReport) return
    s.setReportStatus(selectedReport.id, 'Released')
    setApprovedSuccess(`Report "${selectedReport.name}" has been approved and released to the patient's EHR.`)
    setTimeout(() => setApprovedSuccess(''), 4000)
  }

  const c = x => s.reports.filter(r => r.status === x).length

  return (
    <Page
      title={s.lang === 'ar' ? 'منصة المختبر' : 'Workbench'}
      sub="Review and release diagnostic reports. Nothing reaches a patient before release."
      actions={
        <Btn to="/lab/queue">
          <FlaskConical size={16} />
          <span>Full Report Queue</span>
        </Btn>
      }
    >
      {/* 4 KPIs matching the laboratory overview */}
      <div className="grid">
        <Kpi n={c('Processing')} l="Processing" to="/lab/queue" />
        <Kpi n={c('Under Review') + c('Pending Review')} l="Awaiting review" to="/lab/queue" />
        <Kpi n={c('Uploaded by Patient')} l="New patient uploads" to="/lab/queue" />
        <Kpi n={c('Released') + c('Reviewed')} l="Released / Reviewed" />
      </div>

      {approvedSuccess && (
        <div className="notice" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <CheckCircle2 size={18} color="var(--teal)" />
          <span>{approvedSuccess}</span>
        </div>
      )}

      {/* Main Two-Column Layout (Matching Image media_1794634399169_78df1fbb.jpg) */}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 340px), 1fr))', gap: 20 }}>
        {/* Left Column: Pending laboratory reports */}
        <div className="card" style={{ display: 'grid', gap: 14 }}>
          <div>
            <h3 style={{ fontSize: 17 }}>Pending laboratory reports</h3>
            <p className="mu" style={{ fontSize: 12 }}>Verify report content before patient release</p>
          </div>

          <div style={{ display: 'grid', gap: 10 }}>
            {s.reports.slice(0, 6).map(r => {
              const pat = byId(patients, r.patientId)
              const isSelected = r.id === selectedReportId
              return (
                <div
                  key={r.id}
                  onClick={() => setSelectedReportId(r.id)}
                  style={{
                    border: isSelected ? '2px solid var(--teal)' : '1px solid var(--line)',
                    background: isSelected ? '#EEF5F1' : '#fff',
                    borderRadius: 10,
                    padding: 14,
                    cursor: 'pointer',
                    display: 'grid',
                    gap: 4,
                    transition: 'all 0.15s ease'
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <b style={{ fontSize: 14 }}>{r.name} - {pat?.name || 'Patient'}</b>
                    <span
                      className={
                        r.status === 'Released' ? 'badge success' :
                        r.status === 'Processing' ? 'badge' : 'badge warn'
                      }
                      style={{ fontSize: 10 }}
                    >
                      {r.status}
                    </span>
                  </div>
                  <div className="mu" style={{ fontSize: 12 }}>
                    {r.category} | {r.encounter || '-'} | {fmtDate(r.date)}
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        {/* Right Column: Report review - Sample CBC report details */}
        {selectedReport ? (
          <div className="card" style={{ display: 'grid', gap: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--line)', paddingBottom: 12 }}>
              <div>
                <h3 style={{ fontSize: 17 }}>Report review</h3>
                <p className="mu" style={{ fontSize: 12 }}>
                  {selectedReport.name} | Patient: <b>{selectedPatient?.name}</b> ({selectedReport.patientId})
                </p>
              </div>
              <span className="badge ai" style={{ fontSize: 11 }}>
                <Sparkles size={12} />
                <span>Extraction complete</span>
              </span>
            </div>

            {/* Test Results Table */}
            {selectedReport.results && selectedReport.results.length ? (
              <ResultTable results={selectedReport.results} />
            ) : (
              <div className="notice warn">
                No automated discrete values extracted yet. Manual verification required.
              </div>
            )}

            {/* Lab Review Notice matching mockup */}
            <div className="notice warn" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <AlertCircle size={18} color="#8A5A00" />
              <div style={{ fontSize: 13 }}>
                <b>Clinician / lab review required</b> before any patient notification or EHR synchronization.
              </div>
            </div>

            {/* Action Bar */}
            <div className="row" style={{ justifyContent: 'space-between', marginTop: 8 }}>
              <div className="row">
                <Btn o to={`/lab/review/${selectedReport.id}`}>
                  Open Full Inspector
                </Btn>
              </div>

              {selectedReport.status !== 'Released' ? (
                <button className="btn" onClick={handleApproveAndRelease}>
                  <Check size={16} />
                  <span>Approve & Release</span>
                </button>
              ) : (
                <span className="badge success" style={{ padding: '8px 14px', fontSize: 13 }}>
                  <CheckCircle2 size={16} />
                  <span>Officially Released to Patient</span>
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="card" style={{ display: 'grid', placeItems: 'center', padding: 40 }}>
            <p className="mu">Select a laboratory report from the left queue to review results.</p>
          </div>
        )}
      </div>
    </Page>
  )
}

export function LabQueue() {
  const s = useDemo()
  const { orgId } = useCurrentUser()
  const [f, setF] = useState({ st: '', cat: '', q: '', from: '' })
  const set = k => e => setF({ ...f, [k]: e.target.value })
  const [n, setN] = useState({ name: '', category: CATS[0], patientId: patients[0]?.id || '' })
  const [e, setE] = useState('')

  const rows = s.reports.filter(
    r =>
      (!f.st || r.status === f.st) &&
      (!f.cat || r.category === f.cat) &&
      (!f.from || r.date >= f.from) &&
      (!f.q || byId(patients, r.patientId)?.name.toLowerCase().includes(f.q.toLowerCase()))
  )

  const add = ev => {
    ev.preventDefault()
    if (!n.name.trim()) return setE('Report name is required')
    setE('')
    s.addReport({
      ...n,
      type: n.category === 'Radiology / Imaging' ? 'Radiology' : 'Laboratory',
      providerId: orgId,
      encounter: '#ENC-NEW',
      date: todayISO()
    })
    setN({ ...n, name: '' })
  }

  return (
    <Page
      title="Laboratory Report Queue"
      sub="Verify content before release. Patient uploads are reviewed, never released as verified results."
    >
      <div className="card grid">
        <label>
          Filter Patient
          <input value={f.q} onChange={set('q')} placeholder="Patient name..." />
        </label>
        <label>
          Status
          <select value={f.st} onChange={set('st')}>
            <option value="">All Statuses</option>
            {[...new Set(s.reports.map(r => r.status))].map(x => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <label>
          Category
          <select value={f.cat} onChange={set('cat')}>
            <option value="">All Categories</option>
            {CATS.map(c => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          From Date
          <input type="date" value={f.from} onChange={set('from')} />
        </label>
      </div>

      <Table
        rows={rows}
        empty="No reports match your filters."
        cols={[
          { h: 'Patient', render: r => byId(patients, r.patientId)?.name || 'Patient' },
          { h: 'Report Title', k: 'name' },
          { h: 'Category', k: 'category' },
          { h: 'Source', render: r => (r.source === 'patient' ? 'Patient Upload' : 'Diagnostic Lab') },
          { h: 'Date', render: r => fmtDate(r.date) },
          { h: 'Status', render: r => <Badge>{r.status}</Badge> },
          { h: '', render: r => <Btn o to={'/lab/review/' + r.id}>Review</Btn> }
        ]}
      />

      <h2>Add New Test Result (Simulated Laboratory Entry)</h2>
      <form className="card grid" onSubmit={add}>
        <label>
          Report Title / Test Name
          <input
            value={n.name}
            onChange={x => setN({ ...n, name: x.target.value })}
            placeholder="e.g. Lipid Profile, Liver Enzymes..."
          />
        </label>
        <label>
          Category
          <select value={n.category} onChange={x => setN({ ...n, category: x.target.value })}>
            {CATS.slice(0, 2).map(c => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          Target Patient
          <select value={n.patientId} onChange={x => setN({ ...n, patientId: x.target.value })}>
            {patients.map(p => (
              <option key={p.id} value={p.id}>{p.name} ({p.id})</option>
            ))}
          </select>
        </label>
        <div>
          <button className="btn">Add to Processing Queue</button>
        </div>
        {e && <span className="field-err" role="alert">{e}</span>}
      </form>
    </Page>
  )
}

export function LabReview() {
  const { id } = useParams()
  const s = useDemo()
  const r = s.reports.find(x => x.id === id)
  const [enc, setEnc] = useState(r?.encounter || '')
  const [notes, setNotes] = useState(r?.notes || '')
  const [msg, setMsg] = useState('')

  if (!r) {
    return (
      <div>
        <Notice type="err">Report not found. <Link to="/lab/queue">Back to Queue</Link></Notice>
      </div>
    )
  }

  const mine = r.source === 'patient'
  const done = ['Released', 'Reviewed'].includes(r.status)
  const st = x => s.setReportStatus(r.id, x)

  return (
    <Page
      title={'Review: ' + r.name}
      sub={`${byId(patients, r.patientId)?.name || 'Patient'} | ${byId(providers, r.providerId)?.name || 'Provider not recorded'} | ${fmtDate(r.date)}`}
    >
      <Crumbs items={[{ to: '/lab/queue', l: 'Report Queue' }, { l: r.name }]} />

      <div className="row">
        <Badge>{r.status}</Badge>
        <span className="badge navy">{mine ? 'Patient-Provided Upload' : 'Issued by Healthcare Provider'}</span>
      </div>

      {mine && (
        <Notice type="warn">
          Patient-uploaded document. Marking it "Reviewed" records that laboratory staff inspected the document. It does not verify an official diagnosis and is never "Released" as a platform verified result.
        </Notice>
      )}

      {!mine && (
        done ? (
          <Notice>Released: visible in the patient's Reports and Longitudinal Medical Record.</Notice>
        ) : (
          <Notice type="warn">Laboratory review is required before any patient notification.</Notice>
        )
      )}

      {mine && <FilePreview report={r} />}
      <ReviewSummary r={r} />

      {!mine && (
        <ResultTable results={r.results || []} empty="No extracted values yet." />
      )}

      <div className="card grid">
        <label>
          Related Encounter
          <select value={enc} onChange={e => setEnc(e.target.value)}>
            <option value="">None</option>
            {s.appointments.filter(a => a.patientId === r.patientId).map(a => (
              <option key={a.id} value={a.encounter}>
                {a.encounter} ({fmtDate(a.date)})
              </option>
            ))}
          </select>
        </label>
        <label>
          Review Notes
          <textarea rows={2} value={notes} onChange={e => setNotes(e.target.value)} />
        </label>
        <div>
          <Btn
            o
            onClick={() => {
              s.updateReport(r.id, { encounter: enc, notes }, 'Report metadata saved')
              setMsg('Metadata saved successfully.')
              setTimeout(() => setMsg(''), 3000)
            }}
          >
            Save Metadata
          </Btn>
        </div>
        {msg && <Notice>{msg}</Notice>}
      </div>

      <div className="row">
        {mine && r.status === 'Uploaded by Patient' && (
          <Btn onClick={() => st('Pending Review')}>Start Review</Btn>
        )}
        {mine && r.status === 'Pending Review' && (
          <Btn onClick={() => st('Reviewed')}>Mark as Reviewed</Btn>
        )}

        {!mine && r.status === 'Processing' && (
          <Btn o onClick={() => st('Under Review')}>Mark Ready for Review</Btn>
        )}
        {!mine && r.status === 'Under Review' && (
          <>
            <Btn onClick={() => st('Released')}>Approve & Release to Patient</Btn>
            <Btn o onClick={() => st('Processing')}>Request Revision</Btn>
          </>
        )}
        <Btn o to="/lab/queue">Back to Queue</Btn>
      </div>
    </Page>
  )
}

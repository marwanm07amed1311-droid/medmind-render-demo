import ResultTable from '../../components/common/ResultTable'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Sparkles, Printer, Download, FileText, CheckCircle2, AlertTriangle, ShieldCheck } from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import useCurrentUser from '../../hooks/useCurrentUser'
import { providers, byId } from '../../data/mockProviders'
import { Page, Btn, Badge, Table, Notice, KV, Crumbs, useLoading, Skeleton } from '../../components/common/ui'
import FilePreview, { ReviewSummary } from '../../components/common/FilePreview'
import PatientProfile from '../../components/patient/PatientProfile'
import UploadReportModal, { CATS } from '../../components/patient/UploadReportModal'
import { fmtDate } from '../../utils/format'

export const Record = () => {
  const { patientId } = useCurrentUser()
  return (
    <Page
      title="Medical record"
      sub="Your history across the providers you have visited."
    >
      <PatientProfile patientId={patientId} viewer="patient" reportTo={r => '/patient/reports/' + r.id} />
    </Page>
  )
}

export function Reports() {
  const s = useDemo()
  const { patientId } = useCurrentUser()
  const load = useLoading()
  const [open, setOpen] = useState(false)
  const [ok, setOk] = useState('')
  const [f, setF] = useState({ cat: '', status: '', from: '', to: '' })
  const set = k => e => setF({ ...f, [k]: e.target.value })

  // Patients only see provider-released, patient-reviewed, or approved AI notes
  const mine = s.reports.filter(r =>
    r.patientId === patientId &&
    (r.status === 'Released' || r.status === 'Reviewed' || r.status === 'Approved' || r.source === 'patient')
  )

  const rows = mine.filter(
    r =>
      (!f.cat || r.category === f.cat) &&
      (!f.status || r.status === f.status) &&
      (!f.from || r.date >= f.from) &&
      (!f.to || r.date <= f.to)
  )

  return (
    <Page
      title="Reports"
      sub="Reports appear here after the provider releases them."
      actions={<Btn onClick={() => { setOk(''); setOpen(true) }}>Upload a document</Btn>}
    >
      {ok && <Notice>{ok}</Notice>}

      <div className="card grid">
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
          Status
          <select value={f.status} onChange={set('status')}>
            <option value="">All Statuses</option>
            {[...new Set(mine.map(r => r.status))].map(x => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <label>
          From Date
          <input type="date" value={f.from} onChange={set('from')} />
        </label>
        <label>
          To Date
          <input type="date" value={f.to} onChange={set('to')} />
        </label>
      </div>

      {load ? (
        <Skeleton />
      ) : (
        <Table
          rows={rows}
          empty={mine.length ? 'No reports match your filters.' : 'No medical reports available yet.'}
          cols={[
            { h: 'Document Title', k: 'name' },
            { h: 'Category', k: 'category' },
            {
              h: 'Source',
              render: r =>
                r.source === 'patient' ? 'Uploaded by you' :
                r.source === 'ai_engine' ? 'Teleconsultation AI Note' : 'Issued by Facility'
            },
            { h: 'Date', render: r => fmtDate(r.date) },
            {
              h: 'Status',
              render: r => {
                const cls =
                  r.status === 'Released' || r.status === 'Approved' ? 'badge success' :
                  r.status === 'Reviewed' ? 'badge navy' : 'badge warn'
                return <span className={cls}>{r.status}</span>
              }
            },
            {
              h: 'Actions',
              render: r => (
                <div className="row">
                  <Btn o to={'/patient/reports/' + r.id}>View Report</Btn>
                  {(r.status === 'Released' || r.status === 'Approved') && (
                    <Btn o to="/patient/assistant">Ask AI</Btn>
                  )}
                </div>
              )
            }
          ]}
        />
      )}

      {open && (
        <UploadReportModal
          onClose={() => setOpen(false)}
          onDone={(id, t) => {
            setOpen(false)
            setOk(
              'Upload complete: "' +
                t +
                '" (' +
                id +
                ') was added as "Uploaded by Patient". It is recorded in your profile and pending clinical review.'
            )
          }}
        />
      )}
    </Page>
  )
}

export function ReportDetail() {
  const { id } = useParams()
  const s = useDemo()
  const { patientId } = useCurrentUser()
  const r = s.reports.find(x => x.id === id && x.patientId === patientId)

  if (!r) {
    return (
      <div>
        <Notice type="err">
          Report not found or you are not authorized to view this document. <Link to="/patient/reports">Back to Reports</Link>
        </Notice>
      </div>
    )
  }

  const mine = r.source === 'patient'
  const isAI = r.source === 'ai_engine' || r.category === 'Clinical Documentation'
  const prov = byId(providers, r.providerId)?.name || 'Direct Diagnostic Laboratory'

  return (
    <Page
      title={r.name}
      sub={r.category}
      actions={
        <div className="row">
          <button className="btn o" onClick={() => window.print()}>
            <Printer size={16} />
            <span>Print Report</span>
          </button>
        </div>
      }
    >
      <Crumbs items={[{ to: '/patient/reports', l: 'Reports' }, { l: r.name }]} />

      <div className="row">
        <Badge className={r.status === 'Approved' || r.status === 'Released' ? 'badge success' : 'badge'}>
          {r.status}
        </Badge>
        {isAI && (
          <span className="badge ai">
            <Sparkles size={12} />
            <span>AI Clinical Documentation (Physician Approved)</span>
          </span>
        )}
      </div>

      <KV
        items={{
          'Report Date': fmtDate(r.date),
          ...(mine ? { 'Uploaded On': fmtDate(r.uploadedAt), 'File Name': r.fileName } : {}),
          Provider: prov,
          Encounter: r.encounter || '-',
          Source: mine ? 'Uploaded by you' : isAI ? 'AI Clinical Note (Doctor Approved)' : 'Issued by Facility',
          ...(r.description ? { Description: r.description } : {})
        }}
      />

      {mine && (
        <>
          <Notice type="warn">
            This is a patient-uploaded document. It is retained in your private records for clinical consultation reference and has not been altered by MedMind.
          </Notice>
          <FilePreview report={r} />
          <ReviewSummary r={r} />
        </>
      )}

      {/* AI Consultation Note / SOAP viewer */}
      {isAI && r.soap && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3 style={{ fontSize: 17 }}>Physician Consultation SOAP Note</h3>
          <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <div style={{ border: '1px solid var(--line)', padding: 14, borderRadius: 8 }}>
              <b>Subjective (Chief Complaint)</b>
              <p style={{ fontSize: 13, marginTop: 4 }}>{r.soap.subjective}</p>
            </div>
            <div style={{ border: '1px solid var(--line)', padding: 14, borderRadius: 8 }}>
              <b>Objective (Examination)</b>
              <p style={{ fontSize: 13, marginTop: 4 }}>{r.soap.objective}</p>
            </div>
            <div style={{ border: '1px solid var(--line)', padding: 14, borderRadius: 8 }}>
              <b>Assessment & Diagnosis</b>
              <p style={{ fontSize: 13, marginTop: 4 }}>{r.soap.assessment}</p>
            </div>
            <div style={{ border: '1px solid var(--line)', padding: 14, borderRadius: 8 }}>
              <b>Plan & Prescriptions</b>
              <p style={{ fontSize: 13, marginTop: 4, whiteSpace: 'pre-line' }}>{r.soap.plan}</p>
            </div>
          </div>

          {r.doctorApproval && (
            <div className="notice" style={{ background: '#E8F0DC', borderLeftColor: '#3C6B1F', display: 'flex', alignItems: 'center', gap: 8 }}>
              <ShieldCheck size={20} color="#3C6B1F" />
              <div style={{ fontSize: 13, color: '#183D35' }}>
                Signed and approved by <b>{r.doctorApproval.approvedBy}</b>. Digital Signature: <span style={{ fontFamily: 'monospace' }}>{r.doctorApproval.digitalSignature}</span>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Regular Lab / Diagnostic Results Table */}
      {!mine && !isAI && (
        r.status !== 'Released' ? (
          <Notice type="warn">
            This report is still being reviewed by the laboratory. It appears here once it is released.
          </Notice>
        ) : (
          <>
            <ResultTable results={r.results || []} />
            <Notice>
              Released by {prov}. Your doctor can explain what these results mean for you.
            </Notice>
            <div className="row">
              <Btn to="/patient/assistant">Discuss with MedMind AI Assistant</Btn>
            </div>
          </>
        )
      )}
    </Page>
  )
}

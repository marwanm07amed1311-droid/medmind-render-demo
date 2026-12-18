import { useState } from 'react'
import { Link, useParams, useNavigate } from 'react-router-dom'
import {
  Sparkles, CheckCircle2, AlertTriangle, FileText, Edit3, Save,
  XCircle, Printer, Download, Clock, User, ShieldCheck, History,
  ChevronDown, MessageSquare, Play, Pause, Stethoscope
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import { Page, Btn, Notice, Badge, Crumbs, Table, Modal, ScopeNote } from '../../components/common/ui'
import { byId, doctors, providers } from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import useCurrentUser from '../../hooks/useCurrentUser'
import { fmtDate } from '../../utils/format'

export function DoctorAIReportsList() {
  const s = useDemo()
  const { staffId } = useCurrentUser()
  const [statusFilter, setStatusFilter] = useState('')
  const [query, setQuery] = useState('')

  // AI clinical documentation drafts for this doctor only
  const aiReports = s.reports.filter(
    r => r.doctorId === staffId && (r.category === 'Clinical Documentation' || r.type === 'Consultation Note' || r.soap)
  )

  const filtered = aiReports.filter(r => {
    if (statusFilter && r.status !== statusFilter) return false
    if (query) {
      const q = query.toLowerCase()
      const pat = byId(patients, r.patientId)
      const matchPat = pat && pat.name.toLowerCase().includes(q)
      const matchEnc = r.encounter && r.encounter.toLowerCase().includes(q)
      const matchName = r.name && r.name.toLowerCase().includes(q)
      if (!matchPat && !matchEnc && !matchName) return false
    }
    return true
  })

  return (
    <Page
      title={s.lang === 'ar' ? 'مراجعة تقارير الذكاء الاصطناعي' : 'AI report review'}
      sub="Review, edit and sign drafted consultation notes. Nothing is filed until you sign."
    >
      <ScopeNote gap="D-10 · deferred" title="Prototype outside V1 scope">
        AI-drafted notes (D-10) are deferred and V1 ships without AI. Drafts here are sample data; signing updates local demo data only.
      </ScopeNote>
      <div className="notice ai" style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <Sparkles size={24} color="#A24C26" />
        <div>
          <b>Physician Gatekeeper Policy:</b> All AI-generated clinical documentation is strictly held in draft status. Reports are never released to the patient electronic health record until explicitly verified and signed off by the licensed physician.
        </div>
      </div>

      {/* Filter Bar */}
      <div className="card grid" style={{ gap: 14 }}>
        <label>
          Search Patient or Encounter
          <input
            value={query}
            onChange={e => setQuery(e.target.value)}
            placeholder="e.g. Marwan Mohamed, #ENC-1022..."
          />
        </label>
        <label>
          Report Lifecycle Status
          <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)}>
            <option value="">All Statuses</option>
            <option value="Pending Review">Pending Review</option>
            <option value="Under Review">Under Review</option>
            <option value="Approved">Approved & Released</option>
            <option value="Rejected">Rejected</option>
          </select>
        </label>
      </div>

      {/* Reports Table */}
      <Table
        rows={filtered}
        empty="No AI clinical reports currently pending review."
        cols={[
          {
            h: 'Encounter & Title',
            render: r => (
              <div>
                <Link className="pl" to={`/doctor/ai-reports/${r.id}`}>
                  <b>{r.name}</b>
                </Link>
                <div className="mu" style={{ fontSize: 12 }}>{r.encounter} | {fmtDate(r.date)}</div>
              </div>
            )
          },
          {
            h: 'Patient',
            render: r => {
              const p = byId(patients, r.patientId)
              return p ? (
                <div>
                  <Link className="pl" to={`/doctor/patients/${p.id}`}>{p.name}</Link>
                  <div className="mu" style={{ fontSize: 11 }}>ID: {p.id}</div>
                </div>
              ) : '-'
            }
          },
          {
            h: 'AI Confidence',
            render: r => (
              <span className="badge ai" style={{ fontSize: 11 }}>
                <Sparkles size={11} />
                <span>{r.confidenceScore ? `${r.confidenceScore}% (illustrative)` : 'Illustrative'}</span>
              </span>
            )
          },
          {
            h: 'Status',
            render: r => {
              const colorClass =
                r.status === 'Approved' ? 'badge success' :
                r.status === 'Rejected' ? 'badge err' :
                r.status === 'Pending Review' ? 'badge warn' : 'badge'
              return <span className={colorClass}>{r.status}</span>
            }
          },
          {
            h: 'Version',
            render: r => <span className="mu">v{r.version || 1}</span>
          },
          {
            h: 'Actions',
            render: r => (
              <Btn to={`/doctor/ai-reports/${r.id}`}>
                {r.status === 'Approved' ? 'View Final Report' : 'Review & Sign'}
              </Btn>
            )
          }
        ]}
      />
    </Page>
  )
}

export function DoctorAIReportDetail() {
  const { id } = useParams()
  const s = useDemo()
  const nav = useNavigate()

  const report = s.reports.find(r => r.id === id)
  const patient = report ? byId(patients, report.patientId) : null
  const { staffId } = useCurrentUser()
  const doctor = report ? byId(doctors, report.doctorId) : byId(doctors, staffId)

  // Editing state for SOAP note
  const [isEditing, setIsEditing] = useState(false)
  const [soapData, setSoapData] = useState({
    subjective: report?.soap?.subjective || '',
    objective: report?.soap?.objective || '',
    assessment: report?.soap?.assessment || '',
    plan: report?.soap?.plan || ''
  })

  // Audio Playback Simulation
  const [isPlayingAudio, setIsPlayingAudio] = useState(false)

  // Rejection Modal
  const [showRejectModal, setShowRejectModal] = useState(false)
  const [rejectReason, setRejectReason] = useState('')

  // Approval Signature Modal
  const [showSignModal, setShowSignModal] = useState(false)
  const [doctorNotes, setDoctorNotes] = useState('SOAP note verified and approved following teleconsultation. Accurate representation of clinical dialogue.')
  const [actionNotice, setActionNotice] = useState('')

  if (!report) {
    return (
      <div>
        <Notice type="err">
          AI Clinical Report not found. <Link to="/doctor/ai-reports">Back to AI Reports</Link>
        </Notice>
      </div>
    )
  }

  const isApproved = report.status === 'Approved'

  const handleSaveDraft = () => {
    s.updateSOAPNote(report.id, soapData)
    setIsEditing(false)
    setActionNotice('Doctor modifications saved to SOAP draft (version incremented).')
    setTimeout(() => setActionNotice(''), 3000)
  }

  const handleApprove = () => {
    s.approveAIDraft(report.id, {
      name: doctor?.name || 'Dr. Salma Hassan',
      notes: doctorNotes
    })
    setShowSignModal(false)
    setActionNotice('Report officially approved and published to Patient Longitudinal Electronic Health Record.')
  }

  const handleReject = () => {
    if (!rejectReason.trim()) return
    s.rejectAIDraft(report.id, rejectReason)
    setShowRejectModal(false)
    setActionNotice('Report marked as Rejected with mandatory clinical documentation justification.')
  }

  return (
    <Page
      title={report.name}
      sub={`Encounter: ${report.encounter} | Patient: ${patient?.name} | Attending: ${doctor?.name}`}
      actions={
        <div className="row">
          <button
            className="btn o"
            onClick={() => window.print()}
            title="Print or Save PDF"
          >
            <Printer size={16} />
            <span>Print / Export PDF</span>
          </button>
          {!isApproved && (
            <button className="btn" onClick={() => setShowSignModal(true)}>
              <CheckCircle2 size={16} />
              <span>Approve & Sign-Off</span>
            </button>
          )}
        </div>
      }
    >
      <Crumbs
        items={[
          { to: '/doctor/ai-reports', l: 'AI Clinical Reports' },
          { l: report.encounter }
        ]}
      />

      {actionNotice && (
        <div className="notice" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <CheckCircle2 size={18} color="var(--teal)" />
          <span>{actionNotice}</span>
        </div>
      )}

      {/* Patient & Confidence Header Card */}
      <div className="card grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 16 }}>
        <div>
          <span className="mu" style={{ fontSize: 12 }}>Patient Identification</span>
          <h3 style={{ fontSize: 17 }}>{patient?.name}</h3>
          <p className="mu" style={{ fontSize: 12 }}>
            ID: {patient?.id} | {patient?.gender} | DOB: {fmtDate(patient?.dob)} | Phone: {patient?.phone}
          </p>
          <div className="row" style={{ marginTop: 6 }}>
            <span className="badge type">National ID <bdi className="mono">{patient?.nationalId || '—'}</bdi></span>
          </div>
        </div>

        <div>
          <span className="mu" style={{ fontSize: 12 }}>Clinical Background</span>
          <div style={{ fontSize: 13, marginTop: 4 }}>
            <div><b>Known Allergies:</b> <span style={{ fontWeight: 600 }}>{patient?.allergies.join(', ') || 'None recorded'}</span></div>
            <div><b>Chronic Conditions:</b> {patient?.conditions.join(', ') || 'None'}</div>
          </div>
        </div>

        <div>
          <span className="mu" style={{ fontSize: 12 }}>AI Verification Score & Status</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 4, flexWrap: 'wrap' }}>
            <span className="badge ai" style={{ whiteSpace: 'normal' }}>
              <Sparkles size={14} />
              <span>{report.confidenceScore ? `${report.confidenceScore}% AI confidence (illustrative)` : 'AI confidence (illustrative)'}</span>
            </span>
            <span className={isApproved ? 'badge success' : 'badge warn'}>
              {report.status}
            </span>
          </div>
          <div style={{ fontSize: 11, color: '#635F59', marginTop: 4 }}>
            Version: {report.version || 1} | Confidence score is illustrative demo data
          </div>
        </div>
      </div>

      {/* Audio Stream & Transcript Section */}
      <div className="card" style={{ display: 'grid', gap: 14 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <button
              type="button"
              className="btn o"
              style={{ width: 38, height: 38, borderRadius: '50%', padding: 0 }}
              onClick={() => setIsPlayingAudio(!isPlayingAudio)}
            >
              {isPlayingAudio ? <Pause size={18} /> : <Play size={18} />}
            </button>
            <div>
              <b style={{ fontSize: 15 }}>Original Consultation Audio Recording</b>
              <div className="mu" style={{ fontSize: 12 }}>
                Duration: {report.audioDuration || '14:32'} | Whisper STT Speaker Diarization
              </div>
            </div>
          </div>
          {isPlayingAudio && (
            <span className="badge ai">
              Playing Simulated Audio Stream...
            </span>
          )}
        </div>

        {/* Transcript Dialogue Viewer */}
        <div style={{ background: '#FBF8F3', borderRadius: 10, border: '1px solid var(--line)', padding: 14, maxHeight: 220, overflowY: 'auto', display: 'grid', gap: 8 }}>
          {(report.transcript || []).map((t, idx) => (
            <div key={idx} style={{ fontSize: 13, display: 'flex', gap: 8 }}>
              <span style={{ color: '#635F59', fontFamily: 'monospace', minWidth: 44 }}>{t.time}</span>
              <span style={{ fontWeight: 700, color: t.speaker.startsWith('Doctor') ? 'var(--teal-d)' : 'var(--navy)' }}>
                {t.speaker}:
              </span>
              <span>{t.text}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Structured SOAP Note Editor & Review */}
      <div className="card" style={{ display: 'grid', gap: 18 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--line)', paddingBottom: 12 }}>
          <div>
            <h3 style={{ fontSize: 18 }}>Structured SOAP Note</h3>
            <p className="mu" style={{ fontSize: 12 }}>
              Subjective, Objective, Assessment, and Plan components generated from medical speech
            </p>
          </div>
          {!isApproved && (
            <div className="row">
              {isEditing ? (
                <>
                  <button className="btn" onClick={handleSaveDraft}>
                    <Save size={15} />
                    <span>Save SOAP Changes</span>
                  </button>
                  <Btn o onClick={() => setIsEditing(false)}>Cancel</Btn>
                </>
              ) : (
                <Btn o onClick={() => setIsEditing(true)}>
                  <Edit3 size={15} />
                  <span>Edit Note Sections</span>
                </Btn>
              )}
            </div>
          )}
        </div>

        <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', gap: 18 }}>
          {/* Subjective */}
          <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 16, background: '#fff' }}>
            <div style={{ fontWeight: 800, color: 'var(--teal-d)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
              <span className="badge" style={{ padding: '2px 8px' }}>S</span>
              <span>Subjective (Chief Complaint & History)</span>
            </div>
            {isEditing ? (
              <textarea
                rows={5}
                value={soapData.subjective}
                onChange={e => setSoapData({ ...soapData, subjective: e.target.value })}
              />
            ) : (
              <p style={{ fontSize: 14, lineHeight: 1.6, whiteSpace: 'pre-line' }}>{soapData.subjective}</p>
            )}
          </div>

          {/* Objective */}
          <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 16, background: '#fff' }}>
            <div style={{ fontWeight: 800, color: 'var(--teal-d)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
              <span className="badge" style={{ padding: '2px 8px' }}>O</span>
              <span>Objective (Physical Findings & Vitals)</span>
            </div>
            {isEditing ? (
              <textarea
                rows={5}
                value={soapData.objective}
                onChange={e => setSoapData({ ...soapData, objective: e.target.value })}
              />
            ) : (
              <p style={{ fontSize: 14, lineHeight: 1.6, whiteSpace: 'pre-line' }}>{soapData.objective}</p>
            )}
          </div>

          {/* Assessment */}
          <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 16, background: '#fff' }}>
            <div style={{ fontWeight: 800, color: 'var(--teal-d)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
              <span className="badge" style={{ padding: '2px 8px' }}>A</span>
              <span>Assessment & Clinical Impression</span>
            </div>
            {isEditing ? (
              <textarea
                rows={5}
                value={soapData.assessment}
                onChange={e => setSoapData({ ...soapData, assessment: e.target.value })}
              />
            ) : (
              <p style={{ fontSize: 14, lineHeight: 1.6, whiteSpace: 'pre-line' }}>{soapData.assessment}</p>
            )}
          </div>

          {/* Plan */}
          <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 16, background: '#fff' }}>
            <div style={{ fontWeight: 800, color: 'var(--teal-d)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
              <span className="badge" style={{ padding: '2px 8px' }}>P</span>
              <span>Plan (Rx, Diagnostics, Follow-up)</span>
            </div>
            {isEditing ? (
              <textarea
                rows={5}
                value={soapData.plan}
                onChange={e => setSoapData({ ...soapData, plan: e.target.value })}
              />
            ) : (
              <p style={{ fontSize: 14, lineHeight: 1.6, whiteSpace: 'pre-line' }}>{soapData.plan}</p>
            )}
          </div>
        </div>
      </div>

      {/* AI Clinical Warnings and Recommendations */}
      <div className="grid" style={{ gridTemplateColumns: '1fr 1fr' }}>
        <div className="card" style={{ borderLeft: '4px solid #8A5A00', display: 'grid', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#8A5A00', fontWeight: 700 }}>
            <AlertTriangle size={18} />
            <span>AI Clinical Decision Warnings</span>
          </div>
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, display: 'grid', gap: 4 }}>
            {(report.warnings || []).map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>

        <div className="card" style={{ borderLeft: '4px solid var(--teal)', display: 'grid', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--teal-d)', fontWeight: 700 }}>
            <CheckCircle2 size={18} />
            <span>Recommended Clinical Follow-up</span>
          </div>
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, display: 'grid', gap: 4 }}>
            {(report.recommendations || []).map((r, idx) => (
              <li key={idx}>{r}</li>
            ))}
          </ul>
        </div>
      </div>

      {/* Doctor Approval Signature Banner */}
      {isApproved ? (
        <div className="card" style={{ background: '#E8F0DC', border: '1px solid #DCEBE4', display: 'grid', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: '#3C6B1F' }}>
            <ShieldCheck size={24} />
            <b style={{ fontSize: 16 }}>Officially Verified and Approved by Physician</b>
          </div>
          <div style={{ fontSize: 13, color: '#183D35', display: 'grid', gap: 4 }}>
            <div><b>Sign-off Clinician:</b> {report.doctorApproval?.approvedBy}</div>
            <div><b>Digital Signature Hash:</b> <span style={{ fontFamily: 'monospace' }}>{report.doctorApproval?.digitalSignature}</span></div>
            <div><b>Verification Timestamp:</b> {new Date(report.doctorApproval?.approvedAt).toLocaleString()}</div>
            <div><b>Physician Verification Note:</b> "{report.doctorApproval?.doctorNotes}"</div>
          </div>
        </div>
      ) : (
        /* Approval and Rejection Actions Bar */
        <div className="card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <b style={{ fontSize: 15 }}>Ready to finalize clinical documentation?</b>
            <p className="mu" style={{ fontSize: 13 }}>
              Approval will lock the SOAP note, apply your digital signature, and publish it to the patient's EHR.
            </p>
          </div>
          <div className="row">
            <button
              className="btn danger o"
              onClick={() => setShowRejectModal(true)}
            >
              <XCircle size={16} />
              <span>Reject Draft</span>
            </button>
            <button
              className="btn"
              onClick={() => setShowSignModal(true)}
            >
              <CheckCircle2 size={16} />
              <span>Approve & Release to EHR</span>
            </button>
          </div>
        </div>
      )}

      {/* Approval & Signature Modal */}
      {showSignModal && (
        <div className="modal-overlay" onClick={() => setShowSignModal(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Doctor Sign-off & Digital Signature</h3>
              <button style={{ background: 'none', border: 0, cursor: 'pointer' }} onClick={() => setShowSignModal(false)}>✕</button>
            </div>
            <div className="modal-body">
              <p className="mu" style={{ fontSize: 13 }}>
                By signing, you confirm that you have reviewed the AI-generated SOAP note, made any necessary clinical corrections, and approve it as an official medical record.
              </p>
              <label>
                Attending Physician Notes & Attestation
                <textarea
                  rows={3}
                  value={doctorNotes}
                  onChange={e => setDoctorNotes(e.target.value)}
                />
              </label>
              <div style={{ border: '1px solid var(--line)', padding: 12, borderRadius: 8, background: '#FBF8F3', fontSize: 12, display: 'grid', gap: 4 }}>
                <div><b>Physician:</b> {doctor?.name} ({doctor?.title})</div>
                <div><b>Affiliation:</b> {byId(providers, doctor?.providerId)?.name || 'Not recorded'}</div>
                <div><b>Security:</b> 256-bit SHA Digital Signature will be generated</div>
              </div>
              <div className="row" style={{ marginTop: 8 }}>
                <button className="btn" onClick={handleApprove}>
                  Apply Digital Signature & Release
                </button>
                <Btn o onClick={() => setShowSignModal(false)}>Cancel</Btn>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Rejection Modal */}
      {showRejectModal && (
        <div className="modal-overlay" onClick={() => setShowRejectModal(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Reject AI Documentation Draft</h3>
              <button style={{ background: 'none', border: 0, cursor: 'pointer' }} onClick={() => setShowRejectModal(false)}>✕</button>
            </div>
            <div className="modal-body">
              <p className="mu" style={{ fontSize: 13 }}>
                Please provide a clinical rationale for rejecting this AI documentation. This will be logged in the audit trail.
              </p>
              <label>
                Rejection Reason (Mandatory)
                <textarea
                  rows={3}
                  value={rejectReason}
                  onChange={e => setRejectReason(e.target.value)}
                  placeholder="e.g. Dialogue audio corrupted, inaccurate clinical interpretation..."
                  required
                />
              </label>
              <div className="row" style={{ marginTop: 8 }}>
                <button
                  className="btn danger"
                  disabled={!rejectReason.trim()}
                  onClick={handleReject}
                >
                  Confirm Rejection
                </button>
                <Btn o onClick={() => setShowRejectModal(false)}>Cancel</Btn>
              </div>
            </div>
          </div>
        </div>
      )}
    </Page>
  )
}

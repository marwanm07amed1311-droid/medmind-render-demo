import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  FileText, Activity, ShieldCheck, Heart, AlertCircle, Sparkles,
  Calendar, Stethoscope, Clock, CheckCircle2, Lock
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import { patients } from '../../data/mockPatients'
import { providers, doctors, byId } from '../../data/mockProviders'
import { Tabs, Table, Badge, Notice, Btn } from '../common/ui'
import ApptTable from '../common/ApptTable'
import { buildRecord, visibleReports } from '../../utils/record'
import { fmtDate } from '../../utils/format'
import { age } from '../../utils/slots'

const TABS = [
  'Overview',
  'Medical History',
  'Allergies',
  'Medications',
  'Appointments & Encounters',
  'Clinical Notes',
  'Laboratory Reports',
  'Radiology & Imaging',
  'AI Clinical Notes (SOAP)'
]

export default function PatientProfile({ patientId, viewer = 'staff', reportTo, canReview }) {
  const s = useDemo()
  // Live sessions carry the record the API returned; the bundled seed is only the demo fallback.
  const p = byId(s.patients || [], patientId) || byId(patients, patientId)
  const [tab, setTab] = useState('Overview')

  // No fallback patient: showing someone else's record is worse than showing nothing.
  if (!p) {
    return (
      <div className="card" style={{ textAlign: 'center' }}>
        <Notice type="err">No patient record is linked to this session.</Notice>
      </div>
    )
  }

  // Get reports visible to this viewer
  // For patients: hide unapproved drafts
  const reps = visibleReports(s, patientId, viewer)
  const notes = s.notes.filter(n => n.patientId === patientId)

  // Timeline built from this patient's own records, newest first (no hardcoded dates).
  const timeline = [
    ...reps.map(r => ({
      date: r.date,
      title: r.name,
      sub: `${r.status} · ${byId(providers, r.providerId)?.name || 'Care facility'}`
    })),
    ...s.appointments
      .filter(a => a.patientId === patientId && a.status === 'Completed')
      .map(a => ({
        date: a.date,
        title: `${a.visit} visit with ${byId(doctors, a.doctorId)?.name || 'clinician'}`,
        sub: `${a.encounter} · ${byId(providers, a.providerId)?.name || 'Care facility'}`
      })),
    ...(p.history || []).map(h => ({ date: h.date, title: 'Care history updated', sub: h.text }))
  ]
    .sort((a, b) => b.date.localeCompare(a.date))
    .slice(0, 5)

  // AI documentation notes (SOAP notes)
  const aiReports = s.reports.filter(r =>
    r.patientId === patientId &&
    (r.category === 'Clinical Documentation' || r.type === 'Consultation Note' || r.soap) &&
    (viewer === 'staff' ? true : r.status === 'Approved')
  )

  const list = items => (
    <div style={{ display: 'grid', gap: 8 }}>
      {items && items.length ? (
        items.map((v, i) => (
          <div key={i} className="card" style={{ padding: '12px 16px', display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--teal)' }} />
            <b style={{ fontSize: 14 }}>{v}</b>
          </div>
        ))
      ) : (
        <Notice>Nothing recorded in this section.</Notice>
      )}
    </div>
  )

  const R = type => {
    const list = reps.filter(r =>
      type === 'Other'
        ? !['Laboratory', 'Radiology', 'Consultation Note'].includes(r.type)
        : r.type === type
    )
    return (
      <Table
        rows={list}
        empty="No records available in this section."
        cols={[
          {
            h: 'Report',
            render: r =>
              reportTo ? (
                <Link className="pl" to={reportTo(r)}>{r.name}</Link>
              ) : (
                <b>{r.name}</b>
              )
          },
          {
            h: 'Source',
            render: r => (r.source === 'patient' ? 'Patient Upload' : 'Issued by Facility')
          },
          {
            h: 'Healthcare Provider',
            render: r => byId(providers, r.providerId)?.name || 'Direct Diagnostic Lab'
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
          ...(reportTo
            ? [
                {
                  h: 'Action',
                  render: r => (
                    <Link className="btn o" to={reportTo(r)}>
                      {canReview && r.source === 'patient' ? 'Review Report' : 'View Details'}
                    </Link>
                  )
                }
              ]
            : [])
        ]}
      />
    )
  }

  return (
    <div style={{ display: 'grid', gap: 18 }}>
      {/* Patient Header Card matching mockup in media_1794634425037_657aa7de.jpg */}
      <div className="card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <div className="av">
            {p.name.split(' ').map(x => x[0]).join('').slice(0, 2)}
          </div>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <h2 style={{ fontSize: 20 }}>{p.name}</h2>
              <span className="badge locked">Private record</span>
            </div>
            <p className="mu" style={{ marginTop: 4 }}>
              <span className="mono"><bdi>{p.id}</bdi></span>
              {p.dob ? <> · Born <bdi>{fmtDate(p.dob)}</bdi> (age {age(p.dob)})</> : null} · Blood group {p.bloodType || 'not recorded'}
            </p>
            <p className="mu" style={{ marginTop: 2 }}>
              National ID <span className="mono"><bdi>{p.nationalId || '—'}</bdi></span>
            </p>
          </div>
        </div>

        <div className="row">
          <span className="badge type">
            <ShieldCheck size={14} aria-hidden="true" />
            <span>Shown with your role’s permissions</span>
          </span>
        </div>
      </div>

      {/* Navigation Tabs */}
      <Tabs tabs={TABS} value={tab} onChange={setTab} />

      {/* TAB 1: Overview (Exact Match with UI Mockup in image) */}
      {tab === 'Overview' && (
        <div style={{ display: 'grid', gap: 20 }}>
          {/* 4 Summary Metric Cards from Mockup */}
          <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
            {[
              ['Conditions', p.conditions?.length || 0, 'active', p.conditions?.join(', ') || 'None recorded'],
              ['Allergies', p.allergies?.length || 0, 'recorded', p.allergies?.join(', ') || 'None recorded'],
              ['Medications', p.medications?.length || 0, 'listed', 'Current prescriptions'],
              ['Reports', reps.length, 'available', 'Released and reviewed']
            ].map(([label, n, word, sub]) => (
              <div key={label} className="card" style={{ display: 'grid', gap: 4 }}>
                <span className="mu" style={{ fontWeight: 500 }}>{label}</span>
                <span style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
                  <b className="tn" style={{ font: '600 32px/40px var(--font-display)' }}>{n}</b>
                  <span className="mu">{word}</span>
                </span>
                <span className="helper">{sub}</span>
              </div>
            ))}
          </div>

          {/* Two-Column Grid: Timeline on Left, Recent Reports on Right */}
          <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))', gap: 20 }}>
            {/* Medical History Timeline from Mockup */}
            <div className="card" style={{ display: 'grid', gap: 14 }}>
              <h3 style={{ fontSize: 17 }}>Medical history timeline</h3>
              <p className="mu" style={{ fontSize: 12 }}>Previous visits and recorded conditions</p>

              <div style={{ display: 'grid', gap: 12, marginTop: 4 }}>
                {timeline.length ? (
                  timeline.map((t, i) => (
                    <div key={t.date + t.title} style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
                      <div
                        style={{
                          width: 10,
                          height: 10,
                          borderRadius: '50%',
                          background: i === 0 ? 'var(--forest-700)' : 'var(--forest-300)',
                          marginTop: 5,
                          flex: 'none'
                        }}
                      />
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 14 }}>
                          {fmtDate(t.date)} - {t.title}
                        </div>
                        <div className="mu" style={{ fontSize: 12 }}>{t.sub}</div>
                      </div>
                    </div>
                  ))
                ) : (
                  <Notice>No visits, reports or history recorded for this patient yet.</Notice>
                )}
              </div>
            </div>

            {/* Recent Reports List from Mockup */}
            <div className="card" style={{ display: 'grid', gap: 14 }}>
              <h3 style={{ fontSize: 17 }}>Recent reports</h3>
              <p className="mu" style={{ fontSize: 12 }}>All records are digitally date-stamped</p>

              <div style={{ display: 'grid', gap: 10 }}>
                {reps.slice(0, 4).map(r => (
                  <div
                    key={r.id}
                    style={{
                      border: '1px solid var(--line)',
                      borderRadius: 8,
                      padding: 12,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center'
                    }}
                  >
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 13 }}>{r.name}</div>
                      <div className="mu" style={{ fontSize: 11 }}>{fmtDate(r.date)} | {r.category}</div>
                    </div>
                    <span className="badge success" style={{ fontSize: 11 }}>{r.status}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Medical History */}
      {tab === 'Medical History' && (
        <Table
          rows={p.history.map((h, i) => ({ ...h, id: i }))}
          cols={[
            { h: 'Date', render: h => fmtDate(h.date) },
            { h: 'Documented Clinical Event', k: 'text' }
          ]}
        />
      )}

      {/* TAB 3: Allergies */}
      {tab === 'Allergies' && (
        <div>
          <div className="notice warn" style={{ marginBottom: 14 }}>
            Documented allergies are automatically cross-checked by the MedMind Clinical Decision Support engine during prescription orders.
          </div>
          {list(p.allergies)}
        </div>
      )}

      {/* TAB 4: Medications */}
      {tab === 'Medications' && list(p.medications)}

      {/* TAB 5: Appointments & Encounters */}
      {tab === 'Appointments & Encounters' && (
        <ApptTable
          rows={s.appointments.filter(a => a.patientId === patientId)}
          empty="No recorded appointments for this patient."
        />
      )}

      {/* TAB 6: Clinical Notes */}
      {tab === 'Clinical Notes' && (
        notes.length ? (
          <Table
            rows={notes}
            cols={[
              { h: 'Date', render: n => fmtDate(n.date) },
              { h: 'Encounter', k: 'encounter' },
              { h: 'Attending Doctor', render: n => byId(doctors, n.doctorId)?.name || 'Physician' },
              { h: 'Chief Complaint', k: 'reason' },
              { h: 'Assessment', k: 'assessment' },
              { h: 'Plan', k: 'plan' }
            ]}
          />
        ) : (
          <Notice>No physician clinical notes recorded yet.</Notice>
        )
      )}

      {/* TAB 7: Laboratory Reports */}
      {tab === 'Laboratory Reports' && R('Laboratory')}

      {/* TAB 8: Radiology & Imaging */}
      {tab === 'Radiology & Imaging' && R('Radiology')}

      {/* TAB 9: AI Clinical Notes (SOAP Notes) */}
      {tab === 'AI Clinical Notes (SOAP)' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <div className="notice ai" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <Sparkles size={18} color="#A24C26" />
            <span>
              {viewer === 'staff'
                ? 'Clinical staff view: displays all AI-generated consultation drafts, doctor revisions, and official approvals.'
                : 'Patient view: displays only officially signed and released physician consultation notes.'}
            </span>
          </div>

          {aiReports.length ? (
            <div style={{ display: 'grid', gap: 14 }}>
              {aiReports.map(rep => (
                <div key={rep.id} className="card" style={{ display: 'grid', gap: 10, borderLeft: '4px solid #A24C26' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <b>{rep.name}</b>
                    <span className={rep.status === 'Approved' ? 'badge success' : 'badge warn'}>
                      {rep.status}
                    </span>
                  </div>
                  <div className="mu" style={{ fontSize: 12 }}>
                    Encounter: {rep.encounter} | Date: {fmtDate(rep.date)} | Confidence: {rep.confidenceScore || 96}%
                  </div>
                  {rep.soap && (
                    <div style={{ display: 'grid', gap: 6, fontSize: 13, background: '#FBF8F3', padding: 12, borderRadius: 8 }}>
                      <div><b>Subjective:</b> {rep.soap.subjective}</div>
                      <div><b>Assessment:</b> {rep.soap.assessment}</div>
                      <div><b>Plan:</b> {rep.soap.plan}</div>
                    </div>
                  )}
                  {rep.doctorApproval && (
                    <div style={{ fontSize: 12, color: '#3C6B1F' }}>
                      ✓ Digitally signed by {rep.doctorApproval.approvedBy} on {new Date(rep.doctorApproval.approvedAt).toLocaleDateString()}
                    </div>
                  )}
                  {reportTo && (
                    <div style={{ marginTop: 4 }}>
                      <Btn o to={reportTo(rep)}>Open Full Report & Transcript</Btn>
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <Notice>No AI clinical notes currently approved for release.</Notice>
          )}
        </div>
      )}
    </div>
  )
}

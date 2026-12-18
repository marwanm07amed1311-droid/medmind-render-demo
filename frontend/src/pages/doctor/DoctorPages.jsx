import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Sparkles, Video, Users, ClipboardList, Search } from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import useCurrentUser from '../../hooks/useCurrentUser'
import { byId, providers, doctors } from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import { Page, Kpi, Btn, Table, Notice, Crumbs, Badge } from '../../components/common/ui'
import ApptTable from '../../components/common/ApptTable'
import PatientProfile from '../../components/patient/PatientProfile'
import { fmtDate, fmt12 } from '../../utils/format'
import { TODAY } from '../../utils/slots'

const ACTIVE = ['Confirmed', 'Checked In']

export function DocDash() {
  const s = useDemo()
  const ar = s.lang === 'ar'
  // The signed-in doctor's own staff id: their schedule, not another doctor's.
  const { staffId } = useCurrentUser()
  const doctor = byId(doctors, staffId)
  const facility = byId(providers, doctor?.providerId)
  const mine = s.appointments.filter(a => a.doctorId === staffId)
  const pendingAIReps = s.reports.filter(r => r.doctorId === staffId && r.source === 'ai_engine' && r.status !== 'Approved')
  const upcoming = mine.filter(a => ACTIVE.includes(a.status) && a.date >= TODAY).sort((x, y) => (x.date + x.time).localeCompare(y.date + y.time))
  const next = upcoming[0]
  const nextPatient = next && byId(patients, next.patientId)

  return (
    <Page
      eyebrow={`Doctor · ${facility?.name || ''}`}
      title={ar ? 'اليوم' : 'Today'}
      sub={`${doctor?.name || 'Doctor'} · ${doctor?.specialty || ''}`}
      actions={<Btn o to="/doctor/patients"><Users size={18} aria-hidden="true" /><span>Find a patient</span></Btn>}
    >
      <div className="grid-2">
        <section className="focus-panel" aria-label="Next patient" style={{ padding: 26 }}>
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'flex-start' }}>
            <div style={{ flex: 1, minWidth: 220, display: 'grid', gap: 6 }}>
              <p className="fp-label">{next ? (next.date === TODAY ? 'Next patient today' : 'Next patient') : 'No upcoming patients'}</p>
              {next ? (
                <>
                  <h2 style={{ fontSize: 30, lineHeight: '38px' }}>{nextPatient?.name || next.patientName}</h2>
                  <p style={{ color: 'var(--text-on-dark-secondary)' }}>
                    <bdi className="mono">{fmtDate(next.date)} · {fmt12(next.time)}</bdi> · {next.visit} · {next.status}
                  </p>
                </>
              ) : <p style={{ color: 'var(--text-on-dark-secondary)' }}>Your upcoming appointments will appear here.</p>}
            </div>
            <div style={{ display: 'flex', gap: 22 }}>
              <div className="fp-stat"><b>{mine.filter(a => a.date === TODAY && a.status !== 'Cancelled').length}</b><span>Today</span></div>
              <div className="fp-stat"><b>{upcoming.length}</b><span>Upcoming</span></div>
              <div className="fp-stat"><b>{mine.filter(a => a.status === 'Completed').length}</b><span>Completed</span></div>
            </div>
          </div>
          {next && (
            <div className="row" style={{ marginTop: 8 }}>
              <Btn variant="onfocus" to={'/doctor/patients/' + next.patientId}><ClipboardList size={18} aria-hidden="true" />Open chart</Btn>
              {next.visit === 'Online' && <Btn variant="onfocus2" to={`/doctor/teleconsult/room/${next.id}`}><Video size={18} aria-hidden="true" />Open video room</Btn>}
            </div>
          )}
        </section>

        <section className="card raised" style={{ display: 'flex', flexDirection: 'column', gap: 10 }} aria-label="Needs attention">
          <h3 style={{ fontSize: 14.5 }}>Needs attention</h3>
          {pendingAIReps.length === 0 && <p className="mu">No drafts waiting for your review.</p>}
          {pendingAIReps.slice(0, 3).map(r => (
            <Link key={r.id} to={`/doctor/ai-reports/${r.id}`} className="list-row" style={{ minHeight: 56 }}>
              <span className="lead" aria-hidden="true"><Sparkles size={18} /></span>
              <span className="body"><b>{r.name}</b><span>{byId(patients, r.patientId)?.name} · <bdi>{fmtDate(r.date)}</bdi></span></span>
              <Badge>{r.status}</Badge>
            </Link>
          ))}
          <p className="helper" style={{ marginTop: 'auto' }}>AI drafts are a prototype outside V1 scope; nothing is filed until you sign it.</p>
        </section>
      </div>

      <div className="section-head"><h2>{ar ? 'مواعيدي' : 'My appointments'}</h2><Link to="/doctor/schedule">Schedule</Link></div>
      <ApptTable
        showPatient
        profileBase="/doctor/patients/"
        rows={mine}
        empty="No appointments yet."
        actions={a => (
          <div className="row" style={{ gap: 8 }}>
            {a.visit === 'Online' && a.status !== 'Completed' && a.status !== 'Cancelled' && (
              <Btn size="s" to={`/doctor/teleconsult/room/${a.id}`}>
                <Video size={16} aria-hidden="true" />
                <span>Video</span>
              </Btn>
            )}
            <Btn o size="s" to={'/doctor/patients/' + a.patientId}>Chart</Btn>
          </div>
        )}
      />
      <p className="helper">A doctor “my day” list needs the worklist contract (GAP-07). In this demo it is built from sample appointments.</p>
    </Page>
  )
}

export function DocPatients() {
  const s = useDemo()
  const [q, setQ] = useState('')
  const { staffId } = useCurrentUser()
  const ids = [...new Set(s.appointments.filter(a => a.doctorId === staffId).map(a => a.patientId))]

  const row = p => {
    const ap = s.appointments.filter(a => a.doctorId === staffId && a.patientId === p.id)
    const last = ap.filter(a => a.status === 'Completed').map(a => a.date).sort().pop()
    const nx = ap.filter(a => ACTIVE.includes(a.status)).map(a => a.date).sort()[0]
    return { ...p, last, nx }
  }

  const patientList = patients.filter(p => ids.includes(p.id) && (p.name + p.id).toLowerCase().includes(q.toLowerCase())).map(row)

  return (
    <Page
      title={s.lang === 'ar' ? 'المرضى' : 'Patients'}
      sub="Patients you have an appointment with. Opening a chart is recorded in the audit log."
    >
      <label style={{ maxWidth: 400 }}>
        Search
        <span className="field-box">
          <Search size={18} className="lead" aria-hidden="true" />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder="Name or patient ID" />
        </span>
      </label>

      <Table
        empty="No patients match your search criteria."
        rows={patientList}
        cols={[
          {
            h: 'Patient',
            render: p => (
              <span style={{ display: 'grid' }}>
                <Link className="pl" to={'/doctor/patients/' + p.id}>{p.name}</Link>
                <span className="mu mono"><bdi>{p.id}</bdi></span>
              </span>
            )
          },
          { h: 'National ID', render: p => <span className="mono"><bdi>{p.nationalId || '—'}</bdi></span> },
          { h: 'Last visit', render: p => <span className="mono"><bdi>{p.last ? fmtDate(p.last) : '—'}</bdi></span> },
          { h: 'Next visit', render: p => <span className="mono"><bdi>{p.nx ? fmtDate(p.nx) : '—'}</bdi></span> },
          {
            h: '',
            render: p => <Btn o size="s" to={'/doctor/patients/' + p.id}>Open chart</Btn>
          }
        ]}
      />
    </Page>
  )
}

const emptyNote = { encounter: '', reason: '', observations: '', assessment: '', plan: '', medications: '', followup: '' }

export function DocChart() {
  const { id } = useParams()
  const s = useDemo()
  const p = byId(patients, id)
  const [f, setF] = useState(emptyNote)
  const [edit, setEdit] = useState(null)
  const [err, setErr] = useState({})
  const [ok, setOk] = useState('')
  const { staffId } = useCurrentUser()
  const doctor = byId(doctors, staffId)

  const enc = s.appointments.filter(a => a.doctorId === staffId && a.patientId === id)

  if (!p || !enc.length) {
    return (
      <div>
        <Notice type="err" title="You can't open this chart">
          This patient has no appointment with you, so their record isn't available. <Link to="/doctor/patients">Back to patients</Link>
        </Notice>
      </div>
    )
  }

  const notes = s.notes.filter(n => n.patientId === id)

  const save = e => {
    e.preventDefault()
    const x = {}
    if (!f.encounter) x.encounter = 'Select an encounter'
    if (!f.reason.trim()) x.reason = 'Chief complaint is required'
    if (!f.assessment.trim()) x.assessment = 'Assessment is required'
    setErr(x)
    if (Object.keys(x).length) return

    if (edit) {
      s.updateNote(edit, f)
      setOk('Note updated.')
    } else {
      s.saveNote({ ...f, patientId: id, doctorId: staffId, providerId: enc.find(a => a.encounter === f.encounter)?.providerId || doctor?.providerId })
      setOk('Note saved to this demo record. No clinical system is connected in the demo.')
    }
    setF(emptyNote)
    setEdit(null)
    setTimeout(() => setOk(''), 3500)
  }

  const set = k => e => setF({ ...f, [k]: e.target.value })

  return (
    <Page
      eyebrow="Doctor · Patient chart"
      title={p.name}
    >
      <Crumbs
        items={[
          { to: '/doctor/patients', l: 'Patients' },
          { l: p.name }
        ]}
      />

      {/* Patient Profile with Clinical Privileges */}
      <PatientProfile
        patientId={id}
        viewer="staff"
        canReview
        reportTo={r => `/doctor/patients/${id}/reports/${r.id}`}
      />

      {/* Existing Notes */}
      {notes.length > 0 && (
        <>
          <div className="section-head"><h2>Your notes</h2></div>
          <Table
            rows={notes}
            cols={[
              { h: 'Date', render: n => <span className="mono"><bdi>{fmtDate(n.date)}</bdi></span> },
              { h: 'Encounter', render: n => <span className="mono"><bdi>{n.encounter}</bdi></span> },
              { h: 'Chief complaint', k: 'reason' },
              { h: 'Assessment', k: 'assessment' },
              {
                h: '',
                render: n => (
                  <Btn
                    o
                    size="s"
                    onClick={() => {
                      setF({
                        encounter: n.encounter,
                        reason: n.reason,
                        observations: n.observations,
                        assessment: n.assessment,
                        plan: n.plan,
                        medications: n.medications,
                        followup: n.followup
                      })
                      setEdit(n.id)
                      setOk('')
                    }}
                  >
                    Edit note
                  </Btn>
                )
              }
            ]}
          />
        </>
      )}

      {/* Clinical Note Creation Form */}
      <div className="section-head"><h2>{edit ? 'Edit note' : 'New clinical note'}</h2></div>
      {ok && <Notice type="success">{ok}</Notice>}

      <form className="card" onSubmit={save} noValidate style={{ display: 'grid', gap: 14, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))' }}>
        <label style={{ gridColumn: '1 / -1', maxWidth: 520 }}>
          Encounter
          <select value={f.encounter} onChange={set('encounter')} aria-invalid={!!err.encounter}>
            <option value="">Select an encounter</option>
            {enc.map(a => (
              <option key={a.id} value={a.encounter}>
                {a.encounter} ({fmtDate(a.date)} - {a.visit})
              </option>
            ))}
          </select>
          {err.encounter && <span className="field-err" role="alert">{err.encounter}</span>}
        </label>

        {[
          ['reason', 'Chief complaint (subjective)'],
          ['observations', 'Examination findings (objective)'],
          ['assessment', 'Assessment'],
          ['plan', 'Plan'],
          ['medications', 'Medications (dose and route)'],
          ['followup', 'Follow-up and orders']
        ].map(([k, l]) => (
          <label key={k}>
            {l}
            <textarea rows={3} value={f[k]} onChange={set(k)} aria-invalid={!!err[k]} />
            {err[k] && <span className="field-err" role="alert">{err[k]}</span>}
          </label>
        ))}

        <div className="row" style={{ gridColumn: '1 / -1' }}>
          <Btn type="submit">
            {edit ? 'Save changes' : 'Save note'}
          </Btn>
          {edit && (
            <Btn o type="button" onClick={() => { setEdit(null); setF(emptyNote) }}>
              Cancel
            </Btn>
          )}
        </div>
      </form>
    </Page>
  )
}

import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  CalendarDays, UserCheck, TriangleAlert, Clock, CheckCircle2,
  AlertCircle, XCircle, Search, UserPlus, PhoneCall, ArrowRight
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import useCurrentUser from '../../hooks/useCurrentUser'
import { byId, doctors, providers } from '../../data/mockProviders'
import { DEMO_DOCTOR_ID } from '../../data/identity'
import { TODAY } from '../../utils/slots'
import { patients } from '../../data/mockPatients'
import { Page, Kpi, Btn, Notice, Table, Badge, Modal, Confirm, ScopeNote, EmptyState } from '../../components/common/ui'
import { fmtDate, fmt12 } from '../../utils/format'

export function Reception() {
  const s = useDemo()
  // The desk works inside the signed-in receptionist's facility.
  const { orgId } = useCurrentUser()
  const orgDoctors = doctors.filter(d => d.providerId === orgId)
  const defaultDoctorId = orgDoctors[0]?.id || DEMO_DOCTOR_ID
  const [q, setQ] = useState('')
  const [st, setSt] = useState('')
  const [showReschedule, setShowReschedule] = useState(null)
  const [rescheduleDate, setRescheduleDate] = useState(TODAY)
  const [rescheduleTime, setRescheduleTime] = useState('11:00')
  const [showWalkin, setShowWalkin] = useState(false)
  const [walkinData, setWalkinData] = useState({
    patientName: '',
    doctorId: defaultDoctorId,
    time: '12:30',
    symptoms: 'Walk-in urgent triage'
  })

  // Escalations state
  const [escalations, setEscalations] = useState([
    {
      id: 1,
      type: 'Booking issue',
      patient: 'Patient A (Amina El-Sayed)',
      desc: 'Patient could not finalize slot confirmation online due to network timeout.',
      time: '08:45',
      status: 'Pending review'
    },
    {
      id: 2,
      type: 'Unavailable slot conflict',
      patient: 'Patient B (Tarek Mahmoud)',
      desc: 'Selected teleconsultation slot overlaps with Dr. Omar Ali urgent clinic rounds.',
      time: '09:15',
      status: 'Pending review'
    },
    {
      id: 3,
      type: 'Patient needs help finding doctor',
      patient: 'Patient C (Farida Kamel)',
      desc: 'Requested guidance on pediatric neurology referral at Mohandessin branch.',
      time: '09:40',
      status: 'Pending review'
    }
  ])

  // The board shows one desk day. Default: today, or the next clinic day that has bookings
  // (on Fridays/Saturdays the clinic is closed and today's board would be empty).
  const orgAppts = s.appointments.filter(a => !orgId || a.providerId === orgId)
  const firstDay = orgAppts.map(a => a.date).filter(d => d >= TODAY).sort()[0] || TODAY
  const [day, setDay] = useState(orgAppts.some(a => a.date === TODAY) ? TODAY : firstDay)
  const [cancelling, setCancelling] = useState(null)
  const dayAppts = orgAppts.filter(a => a.date === day)
  const todayAppts = dayAppts
    .filter(a =>
      (!st || a.status === st) &&
      (!q || (byId(patients, a.patientId)?.name || a.patientName || '').toLowerCase().includes(q.toLowerCase()))
    )
    .sort((a, b) => a.time.localeCompare(b.time))

  const checkedInCount = dayAppts.filter(a => a.status === 'Checked In').length
  const pendingEscalations = escalations.filter(e => e.status !== 'Resolved').length

  const handleResolveEscalation = id => {
    setEscalations(prev =>
      prev.map(item => (item.id === id ? { ...item, status: 'Resolved' } : item))
    )
    s.logEvent('Escalation resolved by receptionist', 'Reception Desk')
  }

  const handleRescheduleSubmit = e => {
    e.preventDefault()
    if (!showReschedule) return
    s.rescheduleAppointment(showReschedule.id, rescheduleDate, rescheduleTime)
    setShowReschedule(null)
  }

  const handleWalkinSubmit = e => {
    e.preventDefault()
    if (!walkinData.patientName.trim()) return
    s.book({
      providerId: orgId,
      branch: byId(doctors, walkinData.doctorId)?.branch || 'Main Branch',
      doctorId: walkinData.doctorId,
      patientName: walkinData.patientName,
      patientPhone: '+20 100 000 0099',
      date: TODAY,
      time: walkinData.time,
      visit: 'In-person',
      symptoms: walkinData.symptoms
    })
    setShowWalkin(false)
    setWalkinData({ patientName: '', doctorId: defaultDoctorId, time: '12:30', symptoms: 'Walk-in urgent triage' })
  }

  const doctorName = id => byId(doctors, id)?.name
  const patientName = a => byId(patients, a.patientId)?.name || a.patientName

  return (
    <Page
      title={s.lang === 'ar' ? 'مكتب الاستقبال' : 'Front desk'}
      sub="Check-in, rescheduling and cancellations for the selected day."
      actions={
        <Btn onClick={() => setShowWalkin(true)}>
          <UserPlus size={18} aria-hidden="true" />
          <span>Register walk-in</span>
        </Btn>
      }
    >
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
        <Kpi n={dayAppts.filter(a => a.status !== 'Cancelled').length} l={day === TODAY ? 'Bookings today' : `Bookings · ${fmtDate(day)}`} />
        <Kpi n={checkedInCount} l="Checked in, waiting" />
        <Kpi n={pendingEscalations} l="Need assistance" to="/reception/escalations" />
      </div>

      <div className="grid-2" style={{ alignItems: 'start' }}>
        <section className="card" style={{ display: 'grid', gap: 14, padding: 0 }} aria-label="Appointment board">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 12, flexWrap: 'wrap', padding: '18px 18px 0' }}>
            <div>
              <h3>Appointment board</h3>
              <p className="mu"><bdi>{fmtDate(day)}</bdi>{day === TODAY ? ' · today' : ''}</p>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <label style={{ width: 170 }}>
                <span className="sr-only">Day</span>
                <input type="date" value={day} onChange={e => e.target.value && setDay(e.target.value)} aria-label="Day" style={{ minHeight: 44 }} />
              </label>
              <span className="field-box" style={{ width: 200 }}>
                <Search size={18} className="lead" aria-hidden="true" />
                <input aria-label="Search patient" value={q} onChange={e => setQ(e.target.value)} placeholder="Patient name" style={{ minHeight: 44 }} />
              </span>
              <select aria-label="Status" style={{ width: 160, minHeight: 44 }} value={st} onChange={e => setSt(e.target.value)}>
                <option value="">All statuses</option>
                <option value="Confirmed">Confirmed</option>
                <option value="Checked In">Checked In</option>
                <option value="Completed">Completed</option>
                <option value="Cancelled">Cancelled</option>
              </select>
            </div>
          </div>

          {todayAppts.length === 0 ? (
            <EmptyState
              compact
              title={dayAppts.length ? 'No bookings match these filters.' : 'No bookings on this day.'}
              action={day !== firstDay && orgAppts.some(a => a.date === firstDay) ? <Btn o size="s" onClick={() => setDay(firstDay)}>Go to next day with bookings</Btn> : null}
            />
          ) : (
            <div className="tw" style={{ borderRadius: '0 0 16px 16px' }}>
              <table className="cards">
                <thead>
                  <tr>
                    <th scope="col">Time</th>
                    <th scope="col">Patient</th>
                    <th scope="col">Doctor</th>
                    <th scope="col">Status</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {todayAppts.map(a => (
                    <tr key={a.id} className="table-row-hover">
                      <td data-label="Time"><b className="mono"><bdi>{fmt12(a.time)}</bdi></b></td>
                      <td data-label="Patient">
                        <span style={{ display: 'grid' }}>
                          <b>{patientName(a)}</b>
                          <span className="mu mono"><bdi>{a.encounter || a.id}</bdi></span>
                        </span>
                      </td>
                      <td data-label="Doctor">{doctorName(a.doctorId)}</td>
                      <td data-label="Status"><Badge>{a.status}</Badge></td>
                      <td data-label="Actions">
                        <div className="row" style={{ gap: 6 }}>
                          {a.status === 'Confirmed' && (
                            <Btn size="s" onClick={() => s.setStatus(a.id, 'Checked In')}>Check in</Btn>
                          )}
                          {a.status === 'Checked In' && (
                            <Btn o size="s" onClick={() => s.setStatus(a.id, 'Completed')}>Complete</Btn>
                          )}
                          {['Confirmed', 'Checked In'].includes(a.status) && (
                            <Btn o size="s" onClick={() => { setRescheduleDate(a.date); setRescheduleTime(a.time); setShowReschedule(a) }}>Reschedule</Btn>
                          )}
                          {['Confirmed', 'Checked In'].includes(a.status) && (
                            <Btn o size="s" variant="danger" onClick={() => setCancelling(a)}>Cancel…</Btn>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card raised" style={{ display: 'grid', gap: 12 }} aria-label="Escalations">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
            <div>
              <h3>Escalations</h3>
              <p className="mu">Handed over from the prototype assistant</p>
            </div>
            <Badge className={pendingEscalations ? 'warn' : 'success'}>{pendingEscalations ? `${pendingEscalations} pending` : 'All resolved'}</Badge>
          </div>
          {escalations.map(esc => {
            const isResolved = esc.status === 'Resolved'
            return (
              <div key={esc.id} style={{ border: '1px solid var(--border-subtle)', borderRadius: 14, padding: 14, background: isResolved ? 'var(--bg-secondary)' : 'var(--surface)', display: 'grid', gap: 6 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                  <b>{esc.type}</b>
                  <Badge>{esc.status}</Badge>
                </div>
                <span className="mu" style={{ fontWeight: 500, color: 'var(--text-primary)' }}>{esc.patient}</span>
                <p className="mu">{esc.desc}</p>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginTop: 4 }}>
                  <span className="helper">Logged <bdi className="mono">{esc.time}</bdi></span>
                  {!isResolved && <Btn o size="s" onClick={() => handleResolveEscalation(esc.id)}>Mark resolved</Btn>}
                </div>
              </div>
            )
          })}
        </section>
      </div>

      <ScopeNote gap="GAP-07 · GAP-08" title="Day worklist and status changes">
        The backend has no front-desk day list or check-in / complete / no-show contract yet. This board runs on local sample data.
      </ScopeNote>

      {cancelling && (
        <Confirm
          destructive
          title={`Cancel ${patientName(cancelling)}’s appointment?`}
          text={`${doctorName(cancelling.doctorId)} · ${fmtDate(cancelling.date)} at ${fmt12(cancelling.time)}. The slot is released.`}
          yes="Cancel appointment"
          no="Keep appointment"
          onNo={() => setCancelling(null)}
          onYes={() => { s.setStatus(cancelling.id, 'Cancelled'); setCancelling(null) }}
        />
      )}

      {showReschedule && (
        <Modal title="Reschedule appointment" onClose={() => setShowReschedule(null)}>
          <form onSubmit={handleRescheduleSubmit} style={{ display: 'grid', gap: 14 }}>
            <p className="mu">{patientName(showReschedule)} · <bdi className="mono">{showReschedule.id}</bdi></p>
            <label>
              New date
              <input type="date" value={rescheduleDate} onChange={e => setRescheduleDate(e.target.value)} required />
            </label>
            <label>
              New time
              <input type="time" value={rescheduleTime} onChange={e => setRescheduleTime(e.target.value)} required />
              <span className="helper">In V1 the time comes from the doctor’s published slots; the backend validates it.</span>
            </label>
            <div className="dialog-actions">
              <Btn type="submit">Reschedule</Btn>
              <Btn type="button" o onClick={() => setShowReschedule(null)}>Cancel</Btn>
            </div>
          </form>
        </Modal>
      )}

      {showWalkin && (
        <Modal title="Register walk-in" onClose={() => setShowWalkin(false)}>
          <ScopeNote gap="GAP-14">
            Creating a new patient at the desk is blocked in V1 (F-16). This demo adds a local sample booking for the name you enter.
          </ScopeNote>
          <form onSubmit={handleWalkinSubmit} style={{ display: 'grid', gap: 14 }}>
            <label>
              Patient name
              <input value={walkinData.patientName} onChange={e => setWalkinData({ ...walkinData, patientName: e.target.value })} placeholder="As on the national ID" required />
            </label>
            <label>
              Doctor
              <select value={walkinData.doctorId} onChange={e => setWalkinData({ ...walkinData, doctorId: e.target.value })}>
                {orgDoctors.map(d => <option key={d.id} value={d.id}>{d.name} ({d.specialty})</option>)}
              </select>
            </label>
            <label>
              Time
              <input type="time" value={walkinData.time} onChange={e => setWalkinData({ ...walkinData, time: e.target.value })} required />
            </label>
            <label>
              Reason for visit
              <textarea rows={2} value={walkinData.symptoms} onChange={e => setWalkinData({ ...walkinData, symptoms: e.target.value })} />
            </label>
            <div className="dialog-actions">
              <Btn type="submit">Add walk-in</Btn>
              <Btn type="button" o onClick={() => setShowWalkin(false)}>Cancel</Btn>
            </div>
          </form>
        </Modal>
      )}
    </Page>
  )
}

export function Escalations() {
  const s = useDemo()
  const [items, setItems] = useState([
    { id: 1, a: 'Booking Issue', b: 'Patient could not confirm slot due to network disconnect', status: 'Pending review', time: '08:45' },
    { id: 2, a: 'Schedule Conflict', b: 'Dr. Omar Ali 09:30 overlaps with emergency rounds', status: 'Pending review', time: '09:15' },
    { id: 3, a: 'Patient Assistance', b: 'Needs help locating pediatric neurologist in Giza', status: 'Pending review', time: '09:40' }
  ])

  return (
    <Page title="Escalations" sub="Conversations the prototype assistant handed over to a person.">
      <ScopeNote gap="V1 exclusion" title="Prototype outside V1 scope">
        AI chat is not part of MedMind V1. These escalations are sample data for the prototype assistant.
      </ScopeNote>
      {items.every(i => i.status === 'Resolved') && (
        <Notice type="success">All escalations are resolved.</Notice>
      )}
      <Table
        rows={items}
        cols={[
          { h: 'Issue', render: i => <b>{i.a}</b> },
          { h: 'Detail', k: 'b' },
          { h: 'Logged', render: i => <span className="mono"><bdi>{i.time}</bdi></span> },
          {
            h: 'Status',
            render: i => (
              <Badge className={i.status === 'Resolved' ? 'success' : 'warn'}>
                {i.status}
              </Badge>
            )
          },
          {
            h: 'Action',
            render: i =>
              i.status !== 'Resolved' && (
                <Btn
                  o
                  size="s"
                  onClick={() => {
                    setItems(prev => prev.map(y => (y.id === i.id ? { ...y, status: 'Resolved' } : y)))
                    s.logEvent('Escalation resolved', i.a)
                  }}
                >
                  Mark resolved
                </Btn>
              )
          }
        ]}
      />
    </Page>
  )
}

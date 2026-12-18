import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Building2, Plus, TriangleAlert, ChevronRight, Search } from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import useCurrentUser from '../../hooks/useCurrentUser'
import { providers, doctors, byId, dates, catLabel } from '../../data/mockProviders'
import { DEMO_ORG_ID } from '../../data/identity'
import { patients } from '../../data/mockPatients'
import { Page, Table, Badge, Btn, Notice, Crumbs, Modal, Segmented, ScopeNote, EmptyState } from '../../components/common/ui'
import { FocusAreaChart, Distribution, HBars } from '../../components/common/Charts'
import { shiftISO } from '../../utils/dates'
import ApptTable from '../../components/common/ApptTable'
import PatientProfile from '../../components/patient/PatientProfile'
import { fmtDate, fmt12 } from '../../utils/format'
import { nextSlot, TODAY } from '../../utils/slots'

const ACTIVE = ['Confirmed', 'Checked In']

// Patients visible to a facility: their own org list plus anyone with an encounter there.
export const orgPatients = (s, orgId = DEMO_ORG_ID) =>
  patients.filter(p => p.orgIds.includes(orgId) || s.appointments.some(a => a.patientId === p.id && a.providerId === orgId))

/* A-01-web · Overview — forest focus panel (appointments in the window + daily series),
   "Needs attention" card, status distribution and visit-type breakdown.
   Every number is counted from the demo appointment/report data; nothing is invented
   (booking-success % and channel analytics need /analytics/* and are not shown). */
const WINDOWS = [
  { id: 'today', label: 'Today', from: 0, to: 0 },
  { id: 'next7', label: 'Next 7 days', from: 0, to: 6 },
  { id: 'last30', label: 'Last 30 days', from: -29, to: 0 },
  { id: 'all', label: 'All', from: null, to: null }
]
const STATUS_ROWS = [
  { key: 'Confirmed', color: 'var(--appt-confirmed)' },
  { key: 'Checked In', color: 'var(--forest-500)' },
  { key: 'Completed', color: 'var(--appt-completed)' },
  { key: 'Cancelled', color: 'var(--appt-cancelled)' }
]
const dayLabel = iso => new Date(iso + 'T00:00:00').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric' })

export function ProvDash() {
  const s = useDemo()
  const { orgId: ORG } = useCurrentUser()
  const prov = byId(providers, ORG)
  const [win, setWin] = useState('next7')
  const all = s.appointments.filter(a => a.providerId === ORG)
  const w = WINDOWS.find(x => x.id === win)
  const days = w.from == null
    ? [...new Set(all.map(a => a.date))].sort()
    : Array.from({ length: w.to - w.from + 1 }, (_, i) => shiftISO(TODAY, w.from + i))
  const inWin = w.from == null ? all : all.filter(a => a.date >= days[0] && a.date <= days[days.length - 1])
  const count = st => inWin.filter(a => a.status === st).length
  const series = days.map(d => ({ label: dayLabel(d), value: inWin.filter(a => a.date === d).length }))
  const rangeText = days.length
    ? (days.length === 1 ? fmtDate(days[0]) : `${fmtDate(days[0])} – ${fmtDate(days[days.length - 1])}`)
    : '—'
  const pendingReports = s.reports.filter(r => r.providerId === ORG && /Pending|Under Review|Uploaded/.test(r.status))
  const checkedIn = all.filter(a => a.date === TODAY && a.status === 'Checked In')
  const todays = all.filter(a => a.date === TODAY && a.status !== 'Cancelled').sort((a, b) => a.time.localeCompare(b.time))
  const attention = [
    pendingReports.length > 0 && { n: pendingReports.length, t: `diagnostic report${pendingReports.length > 1 ? 's' : ''} awaiting review`, to: '/provider/reports' },
    checkedIn.length > 0 && { n: checkedIn.length, t: `patient${checkedIn.length > 1 ? 's' : ''} checked in today`, to: '/provider/appointments' }
  ].filter(Boolean)
  const visitRows = ['In-person', 'Online'].map(v => ({ label: v.toLowerCase(), value: inWin.filter(a => a.visit === v).length }))

  return (
    <Page
      eyebrow={`Provider admin · ${prov?.name || 'All branches'}`}
      title={s.lang === 'ar' ? 'نظرة عامة' : 'Overview'}
      actions={<Segmented label="Period" options={WINDOWS.map(x => ({ id: x.id, label: x.label }))} value={win} onChange={setWin} />}
    >
      <div className="grid-2">
        <section className="focus-panel" aria-label="Appointments">
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'flex-start' }}>
            <div style={{ flex: 1, display: 'grid', gap: 4, minWidth: 200 }}>
              <p className="fp-label">Appointments · <bdi>{rangeText}</bdi></p>
              <p className="fp-hero">{inWin.length}</p>
              <p className="fp-delta">{all.length} on record across all dates</p>
            </div>
            <div style={{ display: 'flex', gap: 22, flexWrap: 'wrap' }}>
              {['Confirmed', 'Completed', 'Cancelled'].map(k => (
                <div key={k} className="fp-stat"><b>{count(k)}</b><span>{k}</span></div>
              ))}
            </div>
          </div>
          {series.length > 1 ? (
            <FocusAreaChart points={series} label={`Appointments per day: ${series.map(p => `${p.label} ${p.value}`).join(', ')}`} />
          ) : (
            <div style={{ display: 'grid', gap: 6, marginTop: 6 }}>
              {todays.length === 0 && <p className="mu">No appointments today.</p>}
              {todays.map(a => (
                <div key={a.id} className="hero-row">
                  <span className="dot" aria-hidden="true" />
                  <span className="time"><bdi>{fmt12(a.time)}</bdi></span>
                  <b>{byId(patients, a.patientId)?.name || a.patientName}</b>
                  <span className="spacer mu">{byId(doctors, a.doctorId)?.name}</span>
                  <span style={{ color: 'var(--text-on-dark-secondary)', fontSize: 12.5 }}>{a.status}</span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card raised" style={{ display: 'flex', flexDirection: 'column', gap: 12 }} aria-label="Needs attention">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h3 style={{ fontSize: 14.5 }}>Needs attention</h3>
          </div>
          {attention.length === 0 && <p className="mu">Nothing needs your attention right now.</p>}
          {attention.map(item => (
            <Link key={item.t} to={item.to} className="list-row" style={{ minHeight: 56, borderBottom: 0, padding: 0 }}>
              <TriangleAlert size={22} color="var(--warning)" aria-hidden="true" style={{ flex: 'none' }} />
              <span className="body"><b style={{ fontWeight: 600 }}>{item.n} {item.t}</b></span>
              <ChevronRight size={18} className="chev" aria-hidden="true" />
            </Link>
          ))}
          <Notice type="scope" title="Patient booking from the app">
            Patient self-booking arrives with GAP-01. Until then requests are handed to the front desk.
          </Notice>
        </section>
      </div>

      <div className="grid-split">
        <section style={{ display: 'grid', gap: 10, alignContent: 'start' }}>
          <div className="section-head"><h2>By status</h2></div>
          <Distribution rows={STATUS_ROWS.map(r => ({ label: r.key, value: count(r.key), color: r.color }))} />
        </section>
        <section style={{ display: 'grid', gap: 10, alignContent: 'start' }}>
          <div className="section-head"><h2>By visit type</h2></div>
          <HBars rows={visitRows} />
          <p className="helper">Counts include only the visit types listed.</p>
        </section>
      </div>

      <div className="section-head"><h2>Upcoming appointments</h2><Link to="/provider/appointments">All appointments</Link></div>
      <ApptTable showPatient profileBase="/provider/patients/" rows={all.filter(a => ACTIVE.includes(a.status) && a.date >= TODAY)} empty="No upcoming appointments." />

      <div className="section-head"><h2>Recent activity</h2></div>
      <Table
        rows={s.audit.slice(0, 5)}
        empty="No recorded activity yet."
        cols={[
          { h: 'Time', render: a => <span className="mono"><bdi>{a.time}</bdi></span> },
          { h: 'Actor', k: 'user' },
          { h: 'Action', k: 'action' },
          { h: 'Resource', render: a => <span className="mono">{a.resource}</span> }
        ]}
      />
    </Page>
  )
}

export function ProvAppts() {
  const s = useDemo()
  const { orgId: ORG } = useCurrentUser()
  const [f, setF] = useState({ st: '', doc: '', q: '' })
  const set = k => e => setF({ ...f, [k]: e.target.value })

  const rows = s.appointments.filter(
    a =>
      a.providerId === ORG &&
      (!f.st || a.status === f.st) &&
      (!f.doc || a.doctorId === f.doc) &&
      (!f.q || (byId(patients, a.patientId)?.name || a.patientName || '').toLowerCase().includes(f.q.toLowerCase()))
  )

  return (
    <Page title="Appointments" sub="Every appointment at your organisation, newest dates last.">
      <div className="card filters">
        <label>
          Patient
          <input value={f.q} onChange={set('q')} placeholder="Patient name..." />
        </label>
        <label>
          Status
          <select value={f.st} onChange={set('st')}>
            <option value="">All statuses</option>
            {['Confirmed', 'Checked In', 'Completed', 'Cancelled'].map(x => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <label>
          Doctor
          <select value={f.doc} onChange={set('doc')}>
            <option value="">All doctors</option>
            {doctors.filter(d => d.providerId === ORG).map(d => (
              <option key={d.id} value={d.id}>{d.name} ({d.specialty})</option>
            ))}
          </select>
        </label>
      </div>

      <ApptTable showPatient profileBase="/provider/patients/" rows={rows} empty="No appointments match these filters." />
      <p className="helper">Check-in, completion and no-show changes need the day-worklist contracts (GAP-07, GAP-08); in this demo they update local sample data only.</p>
    </Page>
  )
}

export function ProvPatients() {
  const s = useDemo()
  const { orgId: ORG } = useCurrentUser()
  const [q, setQ] = useState('')
  const [st, setSt] = useState('')

  const rows = orgPatients(s)
    .filter(p => (p.name + p.id).toLowerCase().includes(q.toLowerCase()))
    .map(p => {
      const ap = s.appointments.filter(a => a.patientId === p.id && a.providerId === ORG)
      return {
        ...p,
        nx: ap.filter(a => ACTIVE.includes(a.status)).map(a => a.date).sort()[0],
        last: ap.filter(a => a.status === 'Completed').map(a => a.date).sort().pop(),
        state: ap.some(a => a.status === 'Checked In')
          ? 'Checked In'
          : ap.some(a => a.status === 'Confirmed')
          ? 'Confirmed'
          : 'No Active Visit'
      }
    })
    .filter(p => !st || p.state === st)

  return (
    <Page title="Patients" sub={`Patients with a record or a visit at ${byId(providers, ORG)?.name || 'your organisation'}.`}>
      <div className="card filters">
        <label>
          Search
          <span className="field-box">
            <Search size={18} className="lead" aria-hidden="true" />
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Name or patient ID" />
          </span>
        </label>
        <label>
          Visit state
          <select value={st} onChange={e => setSt(e.target.value)}>
            <option value="">All</option>
            <option>Checked In</option>
            <option>Confirmed</option>
            <option>No Active Visit</option>
          </select>
        </label>
      </div>

      <Table
        rows={rows}
        empty="No patients match your search criteria."
        cols={[
          {
            h: 'Patient',
            render: p => (
              <span style={{ display: 'grid' }}>
                <Link className="pl" to={'/provider/patients/' + p.id}>{p.name}</Link>
                <span className="mu mono"><bdi>{p.id}</bdi></span>
              </span>
            )
          },
          { h: 'Next visit', render: p => <span className="mono"><bdi>{p.nx ? fmtDate(p.nx) : '—'}</bdi></span> },
          { h: 'Last visit', render: p => <span className="mono"><bdi>{p.last ? fmtDate(p.last) : '—'}</bdi></span> },
          { h: 'State', render: p => <Badge>{p.state}</Badge> },
          {
            h: '',
            render: p => <Btn o size="s" to={'/provider/patients/' + p.id}>Open record</Btn>
          }
        ]}
      />
    </Page>
  )
}

export function ProvPatient() {
  const { id } = useParams()
  const s = useDemo()
  const p = byId(patients, id)

  if (!p || !orgPatients(s).some(x => x.id === id)) {
    return (
      <div>
        <Notice type="err">
          Unauthorized: this patient does not belong to your organization. <Link to="/provider/patients">Back to Patients</Link>
        </Notice>
      </div>
    )
  }

  return (
    <Page eyebrow="Provider admin · Patient record" title={p.name}>
      <Crumbs items={[{ to: '/provider/patients', l: 'Patients' }, { l: p.name }]} />
      <PatientProfile
        patientId={id}
        viewer="staff"
        reportTo={r => `/provider/patients/${id}/reports/${r.id}`}
      />
    </Page>
  )
}

export function ProvDoctors() {
  const s = useDemo()
  const { orgId: ORG } = useCurrentUser()
  const [sp, setSp] = useState('')
  const ds = doctors.filter(d => d.providerId === ORG && (!sp || d.specialty === sp))

  return (
    <Page
      title="Doctors"
      sub={`Doctors at ${byId(providers, ORG)?.name || 'your organisation'}.`}
    >
      <label style={{ maxWidth: 320 }}>
        Specialty
        <select value={sp} onChange={e => setSp(e.target.value)}>
          <option value="">All specialties</option>
          {[...new Set(doctors.filter(d => d.providerId === ORG).map(d => d.specialty))].map(x => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>

      <Table
        rows={ds}
        cols={[
          { h: 'Doctor', render: d => <span style={{ display: 'grid' }}><b>{d.name}</b><span className="mu">{d.specialty}</span></span> },
          { h: 'Branch', k: 'branch' },
          { h: 'Experience', render: d => <span className="tn">{d.exp} years</span> },
          {
            h: 'Next available slot',
            render: d => {
              const n = nextSlot(s, d.id, dates)
              return n ? <span className="mono"><bdi>{fmtDate(n.date)} · {fmt12(n.time)}</bdi></span> : <span className="mu">None in the next 14 days</span>
            }
          }
        ]}
      />
    </Page>
  )
}

export function ProvBranches() {
  const s = useDemo()
  const { orgId: ORG } = useCurrentUser()
  const prov = byId(providers, ORG)
  const [showAdd, setShowAdd] = useState(false)
  const [newBranch, setNewBranch] = useState({ name: '', address: '', phone: '' })

  const branches = prov?.branches || []

  return (
    <Page
      title="Branches"
      sub={`Branches of ${prov?.name || 'your organisation'}.`}
      actions={
        <Btn onClick={() => setShowAdd(true)}>
          <Plus size={18} aria-hidden="true" />
          <span>Add branch</span>
        </Btn>
      }
    >
      <ScopeNote gap="GAP-10" title="Branch changes are demo-only">
        Editing branches from the provider console has no V1 backend contract. Branches added here stay in this browser's demo data.
      </ScopeNote>
      {branches.length === 0 ? (
        <div className="card"><EmptyState icon={<Building2 size={28} />} title="No branches yet" action={<Btn onClick={() => setShowAdd(true)}>Add branch</Btn>} /></div>
      ) : (
        <div className="grid">
          {branches.map(b => (
            <div key={b.id} className="card" style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
              <span className="logo-sm" aria-hidden="true"><Building2 size={20} /></span>
              <div style={{ display: 'grid', gap: 4, minWidth: 0 }}>
                <b style={{ fontSize: 15 }}>{b.name}</b>
                <span className="mu mono"><bdi>{b.id}</bdi></span>
                {b.address && <span className="mu">{b.address}</span>}
              </div>
            </div>
          ))}
        </div>
      )}

      {showAdd && (
        <Modal title="Add branch" onClose={() => setShowAdd(false)}>
          <form
            onSubmit={e => {
              e.preventDefault()
              if (!newBranch.name.trim()) return
              prov.branches.push({ id: 'b' + Date.now(), name: newBranch.name.trim(), address: newBranch.address.trim() })
              setNewBranch({ name: '', address: '', phone: '' })
              s.logEvent('New branch added to facility', newBranch.name)
              setShowAdd(false)
            }}
            style={{ display: 'grid', gap: 12 }}
          >
            <label>
              Branch name
              <input
                value={newBranch.name}
                onChange={e => setNewBranch({ ...newBranch, name: e.target.value })}
                placeholder="e.g. Sheikh Zayed"
                required
              />
            </label>
            <label>
              Address <span className="helper">optional</span>
              <input value={newBranch.address} onChange={e => setNewBranch({ ...newBranch, address: e.target.value })} />
            </label>
            <div className="dialog-actions">
              <Btn type="submit">Add branch</Btn>
              <Btn type="button" o onClick={() => setShowAdd(false)}>Cancel</Btn>
            </div>
          </form>
        </Modal>
      )}
    </Page>
  )
}

export function ProvReports() {
  const s = useDemo()
  const rows = s.reports.filter(r => orgPatients(s).some(p => p.id === r.patientId))

  return (
    <Page title="Diagnostic reports" sub="Reports and documents for patients of your organisation.">
      <Table
        rows={rows}
        empty="No reports yet."
        cols={[
          { h: 'Document', render: r => <span style={{ display: 'grid' }}><b>{r.name}</b><span className="mu">{r.category}</span></span> },
          {
            h: 'Patient',
            render: r => (
              <Link className="pl" to={'/provider/patients/' + r.patientId}>
                {byId(patients, r.patientId)?.name || 'Patient'}
              </Link>
            )
          },
          {
            h: 'Source',
            render: r => (r.source === 'patient' ? 'Patient upload' : r.source === 'ai_engine' ? 'AI draft (prototype)' : 'Issued by provider')
          },
          { h: 'Date', render: r => <span className="mono"><bdi>{fmtDate(r.date)}</bdi></span> },
          { h: 'Status', render: r => <Badge>{r.status}</Badge> }
        ]}
      />
    </Page>
  )
}

import { useState } from 'react'
import {
  BarChart3, TrendingUp, Users, Calendar, Video, Clock,
  CheckCircle2, ShieldCheck, MapPin, Building2, Activity
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import { Page, Kpi, Table, Badge, Tabs } from '../../components/common/ui'
import { providers, doctors, byId, GOVERNORATES, FACILITY_TYPES, OWNERSHIP_CATEGORIES } from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import useCurrentUser from '../../hooks/useCurrentUser'
import { TODAY } from '../../utils/slots'

export function PlatformAnalytics() {
  const s = useDemo()
  const [range, setRange] = useState('Month')

  // Platform metrics
  const totalFacilities = providers.length
  const totalPatients = patients.length
  const totalDoctors = doctors.length
  const totalAppointments = s.appointments.length
  const onlineConsultations = s.appointments.filter(a => a.visit === 'Online').length
  const todayAppointments = s.appointments.filter(a => a.date === TODAY).length
  const releasedReports = s.reports.filter(r => ['Released', 'Approved', 'Reviewed'].includes(r.status)).length
  const aiDrafts = s.reports.filter(r => r.category === 'Clinical Documentation')
  const aiDraftCount = aiDrafts.length
  const approvalRate = aiDraftCount ? Math.round((aiDrafts.filter(r => r.status === 'Approved').length / aiDraftCount) * 100) : 0
  const awaitingReview = s.reports.filter(r => ['Pending Review', 'Under Review', 'Uploaded by Patient'].includes(r.status)).length

  return (
    <Page
      eyebrow="Platform admin · Network"
      title={s.lang === 'ar' ? 'تحليلات المنصة' : 'Analytics'}
      sub="Counts across providers, governorates and appointments, from sample data."
    >
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <Tabs tabs={['Today', 'Week', 'Month', 'Year-to-Date']} value={range} onChange={setRange} />
        <span className="badge">Demo data · not measured telemetry</span>
      </div>

      {/* Top Metric Cards */}
      <div className="grid">
        <Kpi n={totalFacilities} l="Healthcare facilities" />
        <Kpi n={totalDoctors} l="Licensed physicians" />
        <Kpi n={totalAppointments} l="Total booked appointments" />
        <Kpi n={onlineConsultations} l="AI teleconsultations" />
        <Kpi n={todayAppointments} l="Appointments today" />
        <Kpi n={releasedReports} l="Released or approved reports" />
      </div>

      {/* Distribution Grids */}
      <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', gap: 20 }}>
        {/* Governorate Distribution */}
        <div className="card" style={{ display: 'grid', gap: 14 }}>
          <h3 style={{ fontSize: 16 }}>Governorate Geographic Distribution</h3>
          <div style={{ display: 'grid', gap: 10 }}>
            {GOVERNORATES.map(g => {
              const count = providers.filter(o => o.governorate === g.name).length
              const pct = Math.round((count / totalFacilities) * 100)
              return (
                <div key={g.id} style={{ display: 'grid', gap: 4 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                    <b>{g.name} ({g.nameAr})</b>
                    <span>{count} facilities ({pct}%)</span>
                  </div>
                  <div style={{ height: 8, background: '#E6DFD4', borderRadius: 4, overflow: 'hidden' }}>
                    <div style={{ width: `${pct}%`, height: '100%', background: 'var(--teal)' }} />
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        {/* Ownership Categories */}
        <div className="card" style={{ display: 'grid', gap: 14 }}>
          <h3 style={{ fontSize: 16 }}>Healthcare Ownership Categories</h3>
          <div style={{ display: 'grid', gap: 10 }}>
            {OWNERSHIP_CATEGORIES.map(o => {
              const count = providers.filter(p => p.ownership === o.id).length
              const pct = Math.round((count / totalFacilities) * 100) || 5
              return (
                <div key={o.id} style={{ display: 'grid', gap: 4 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                    <b>{o.label}</b>
                    <span>{count} facilities ({pct}%)</span>
                  </div>
                  <div style={{ height: 8, background: '#E6DFD4', borderRadius: 4, overflow: 'hidden' }}>
                    <div style={{ width: `${pct}%`, height: '100%', background: '#A24C26' }} />
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* Platform activity. These are counts from the demo data, not measured telemetry:
          no latency, uptime or accuracy figure is claimed anywhere in this prototype. */}
      <h2>Platform Activity</h2>
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
        <div className="card">
          <span className="mu">AI SOAP drafts in the demo</span>
          <b style={{ fontSize: 24, display: 'block', marginTop: 4 }}>{aiDraftCount}</b>
          <span style={{ fontSize: 11, color: 'var(--teal)' }}>Illustrative records</span>
        </div>
        <div className="card">
          <span className="mu">Physician approval rate</span>
          <b style={{ fontSize: 24, display: 'block', marginTop: 4 }}>{approvalRate}%</b>
          <span style={{ fontSize: 11, color: 'var(--teal)' }}>Derived from the demo drafts</span>
        </div>
        <div className="card">
          <span className="mu">Appointments today</span>
          <b style={{ fontSize: 24, display: 'block', marginTop: 4 }}>{todayAppointments}</b>
          <span style={{ fontSize: 11, color: 'var(--teal)' }}>Live demo state</span>
        </div>
        <div className="card">
          <span className="mu">Reports awaiting review</span>
          <b style={{ fontSize: 24, display: 'block', marginTop: 4 }}>{awaitingReview}</b>
          <span style={{ fontSize: 11, color: 'var(--teal)' }}>Live demo state</span>
        </div>
      </div>
    </Page>
  )
}

export function ProviderAnalytics() {
  const s = useDemo()
  // Scoped to the signed-in provider administrator's tenant.
  const { orgId } = useCurrentUser()
  const prov = providers.find(p => p.id === orgId)
  const appts = s.appointments.filter(a => a.providerId === orgId)

  const inPersonCount = appts.filter(a => a.visit === 'In-person').length
  const onlineCount = appts.filter(a => a.visit === 'Online').length
  const branches = [...new Set(appts.map(a => a.branch))].sort()
  const completedCount = appts.filter(a => a.status === 'Completed').length

  return (
    <Page
      title="Analytics"
      sub={`${prov?.name || 'Your organisation'} · counts from sample appointments and reports`}
    >
      <div className="grid">
        <Kpi n={appts.length} l="Total bookings" />
        <Kpi n={inPersonCount} l="In-person clinic visits" />
        <Kpi n={onlineCount} l="Teleconsultations" />
        <Kpi n={completedCount} l="Completed visits" />
      </div>

      <div className="grid" style={{ gridTemplateColumns: '1fr 1fr' }}>
        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <h3 style={{ fontSize: 16 }}>Consultation Modality Breakdown</h3>
          <div style={{ display: 'grid', gap: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
              <span>In-person clinic visits</span>
              <b>{inPersonCount} ({Math.round((inPersonCount / (appts.length || 1)) * 100)}%)</b>
            </div>
            <div style={{ height: 10, background: '#E6DFD4', borderRadius: 5, overflow: 'hidden' }}>
              <div style={{ width: `${Math.round((inPersonCount / (appts.length || 1)) * 100)}%`, height: '100%', background: 'var(--teal)' }} />
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginTop: 8 }}>
              <span>Virtual teleconsultations</span>
              <b>{onlineCount} ({Math.round((onlineCount / (appts.length || 1)) * 100)}%)</b>
            </div>
            <div style={{ height: 10, background: '#E6DFD4', borderRadius: 5, overflow: 'hidden' }}>
              <div style={{ width: `${Math.round((onlineCount / (appts.length || 1)) * 100)}%`, height: '100%', background: '#A24C26' }} />
            </div>
          </div>
        </div>

        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <h3 style={{ fontSize: 16 }}>Branch Operational Workload</h3>
          <div style={{ display: 'grid', gap: 10, fontSize: 13 }}>
            {branches.length ? (
              branches.map(b => {
                const n = appts.filter(a => a.branch === b).length
                return (
                  <div key={b}>
                    <b>{b}:</b> {n} of {appts.length} appointments ({Math.round((n / (appts.length || 1)) * 100)}%)
                  </div>
                )
              })
            ) : (
              <div className="mu">No appointments recorded for this facility yet.</div>
            )}
            <div className="mu">Patient waiting time is not tracked in this demo.</div>
          </div>
        </div>
      </div>
    </Page>
  )
}

export function DoctorAnalytics() {
  const s = useDemo()
  // Scoped to the signed-in doctor.
  const { staffId } = useCurrentUser()
  const doctor = byId(doctors, staffId)
  const myAppts = s.appointments.filter(a => a.doctorId === staffId)
  const myAIReports = s.reports.filter(r => r.doctorId === staffId)

  return (
    <Page
      title="Analytics"
      sub={`${doctor?.name || 'Doctor'} · ${doctor?.specialty || 'Clinical practice'}`}
    >
      <div className="grid">
        <Kpi n={myAppts.length} l="Total encounters" />
        <Kpi n={myAIReports.length} l="AI SOAP notes generated" />
        <Kpi n={myAIReports.filter(r => r.status === 'Approved').length} l="Approved & signed" />
        <Kpi n={myAppts.filter(a => a.status === 'Completed').length} l="Completed consultations" />
      </div>

      <div className="card" style={{ display: 'grid', gap: 12 }}>
        <h3 style={{ fontSize: 16 }}>Documentation Efficiency</h3>
        <p className="mu" style={{ fontSize: 13 }}>
          Charting-time savings from AI-assisted documentation have not been measured. A pilot would need to
          compare documentation time with and without the assistant before any figure is quoted here.
        </p>
      </div>
    </Page>
  )
}

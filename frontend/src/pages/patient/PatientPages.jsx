import { useState } from 'react'
import { Link, useParams, useNavigate, useSearchParams } from 'react-router-dom'
import {
  CalendarDays, CalendarPlus, Video, FileText, Bot, MessageCircle, Stethoscope,
  ClipboardList, FlaskConical, ChevronRight
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import useAsync from '../../hooks/useAsync'
import { listProviders, listDoctors } from '../../services/providerService'
import { providers, doctors, byId } from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import useCurrentUser from '../../hooks/useCurrentUser'
import { Page, Btn, Notice, ScopeNote, Segmented, Confirm, EmptyState } from '../../components/common/ui'
import ApptTable from '../../components/common/ApptTable'
import { fmtDate, fmt12 } from '../../utils/format'
import AIChatInterface from '../../components/chat/AIChatInterface'

/* P-07 Home — web adaptation (patient is a mobile app in V1; no web frame exists).
   Greeting + first name, one forest focus panel (next visit, else newest released result),
   quick actions, latest records, upcoming visits. */
const greeting = (ar) => {
  const h = new Date().getHours()
  if (ar) return h < 12 ? 'صباح الخير' : 'مساء الخير'
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export function PDash() {
  const s = useDemo()
  const ar = s.lang === 'ar'
  const { patientId } = useCurrentUser()
  const me = byId(patients, patientId) || { name: s.user?.name || 'Patient' }
  const first = (me.name || '').split(' ')[0]

  const mine = s.appointments.filter(a => a.patientId === patientId)
  const up = mine.filter(a => ['Confirmed', 'Checked In'].includes(a.status)).sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time))
  const rel = s.reports
    .filter(r => r.patientId === patientId && (r.status === 'Released' || r.status === 'Approved'))
    .sort((a, b) => b.date.localeCompare(a.date))
  const next = up[0]
  const nextDoc = next && byId(doctors, next.doctorId)
  const newest = rel[0]

  const quick = [
    { to: '/patient/find-care', icon: Stethoscope, l: ar ? 'ابحث عن طبيب' : 'Find a doctor' },
    { to: '/patient/book', icon: CalendarPlus, l: ar ? 'احجز موعدًا' : 'Book a visit' },
    { to: '/patient/record', icon: ClipboardList, l: ar ? 'ملفي الطبي' : 'My record' },
    { to: '/patient/reports', icon: FileText, l: ar ? 'التقارير' : 'Reports' }
  ]

  return (
    <Page eyebrow={greeting(ar)} title={first}>
      <div className="grid-2" style={{ alignItems: 'start' }}>
        <div style={{ display: 'grid', gap: 20, minWidth: 0 }}>
        {next ? (
          <section className="focus-panel" aria-label={ar ? 'زيارتك القادمة' : 'Your next visit'} style={{ padding: 28, gap: 10 }}>
            <p className="fp-label">{ar ? 'زيارتك القادمة' : 'Your next visit'}</p>
            <h2 style={{ fontSize: 32, lineHeight: '40px' }}>{nextDoc?.name}</h2>
            <p style={{ color: 'var(--text-on-dark-secondary)', fontSize: 15 }}>
              {byId(providers, next.providerId)?.name} · <bdi className="mono">{fmtDate(next.date)} · {fmt12(next.time)}</bdi> · {next.visit}
            </p>
            <div className="row" style={{ marginTop: 10 }}>
              {next.visit === 'Online'
                ? <Btn variant="onfocus" to={`/patient/teleconsult/room/${next.id}`}><Video size={18} aria-hidden="true" />{ar ? 'غرفة الانتظار' : 'Open waiting room'}</Btn>
                : <Btn variant="onfocus" to="/patient/appointments">{ar ? 'عرض التفاصيل' : 'View details'}</Btn>}
              <Btn variant="onfocus2" to="/patient/appointments">{ar ? 'كل المواعيد' : 'All appointments'}</Btn>
            </div>
          </section>
        ) : newest ? (
          <section className="focus-panel" aria-label={ar ? 'نتيجة جديدة' : 'New result'} style={{ padding: 28, gap: 10 }}>
            <p className="fp-label">{ar ? 'أحدث نتيجة' : 'Latest result'}</p>
            <h2 style={{ fontSize: 32, lineHeight: '40px' }}>{newest.name}</h2>
            <p style={{ color: 'var(--text-on-dark-secondary)', fontSize: 15 }}>{byId(providers, newest.providerId)?.name} · <bdi className="mono">{fmtDate(newest.date)}</bdi></p>
            <div className="row" style={{ marginTop: 10 }}>
              <Btn variant="onfocus" to={`/patient/reports/${newest.id}`}>{ar ? 'عرض النتيجة' : 'View result'}</Btn>
              <Btn variant="onfocus2" to="/patient/reports">{ar ? 'كل السجلات' : 'All records'}</Btn>
            </div>
          </section>
        ) : (
          <section className="card">
            <EmptyState icon={<CalendarDays size={28} />} title={ar ? 'لا توجد مواعيد بعد' : 'No appointments yet'} text={ar ? 'عندما تحجز تظهر زياراتك هنا.' : 'When you book, your visits appear here.'} action={<Btn to="/patient/find-care">{ar ? 'ابحث عن رعاية' : 'Find care'}</Btn>} />
          </section>
        )}
        <nav className="quick" aria-label={ar ? 'إجراءات سريعة' : 'Quick actions'}>
          {quick.map(q => (
            <Link key={q.to} to={q.to}>
              <span className="qi" aria-hidden="true"><q.icon size={24} strokeWidth={1.75} /></span>
              {q.l}
            </Link>
          ))}
        </nav>
        </div>

        <section className="card raised" style={{ display: 'grid', gap: 6, alignContent: 'start' }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h3>{ar ? 'أحدث السجلات' : 'Latest records'}</h3>
            <Link to="/patient/reports" style={{ fontSize: 14, fontWeight: 500, textDecoration: 'none' }}>{ar ? 'الكل' : 'All'}</Link>
          </div>
          {rel.length === 0 && <p className="mu">{ar ? 'لا توجد نتائج صادرة بعد.' : 'No released results yet.'}</p>}
          {rel.slice(0, 3).map(r => (
            <Link key={r.id} to={`/patient/reports/${r.id}`} className="list-row">
              <span className="lead" aria-hidden="true">{r.type === 'Laboratory' ? <FlaskConical size={20} /> : <FileText size={20} />}</span>
              <span className="body">
                <b>{r.name}</b>
                <span>{byId(providers, r.providerId)?.name} · <bdi>{fmtDate(r.date)}</bdi></span>
              </span>
              <ChevronRight size={18} className="chev" aria-hidden="true" />
            </Link>
          ))}
        </section>
      </div>


      <div className="section-head"><h2>{ar ? 'الزيارات القادمة' : 'Upcoming visits'}</h2><Link to="/patient/appointments">{ar ? 'كل المواعيد' : 'All appointments'}</Link></div>
      <ApptTable
        rows={up}
        empty={ar ? 'لا توجد زيارات قادمة.' : 'No upcoming visits.'}
        emptyAction={<Btn o size="s" to="/patient/find-care">{ar ? 'ابحث عن رعاية' : 'Find care'}</Btn>}
        actions={a => (
          a.visit === 'Online'
            ? <Btn size="s" to={`/patient/teleconsult/room/${a.id}`}><Video size={16} aria-hidden="true" />{ar ? 'انضم' : 'Join'}</Btn>
            : <span className="mu">—</span>
        )}
      />
    </Page>
  )
}

export function Appointments() {
  const s = useDemo()
  const [tab, setTab] = useState('Upcoming')
  const [cancel, setCancel] = useState(null)
  const { patientId } = useCurrentUser()
  const mine = s.appointments.filter(a => a.patientId === patientId)
  const groups = {
    Upcoming: mine.filter(a => ['Confirmed', 'Checked In'].includes(a.status)),
    Past: mine.filter(a => a.status === 'Completed'),
    Cancelled: mine.filter(a => a.status === 'Cancelled')
  }

  return (
    <Page
      title={s.lang === 'ar' ? 'مواعيدي' : 'Appointments'}
      actions={<Btn to="/patient/book"><CalendarPlus size={18} aria-hidden="true" /><span>Book a visit</span></Btn>}
    >
      <Segmented
        label="Appointments"
        style={{ maxWidth: 520 }}
        options={Object.keys(groups).map(k => ({ id: k, label: `${k} ${groups[k].length}` }))}
        value={tab}
        onChange={setTab}
      />

      <ApptTable
        rows={groups[tab]}
        empty={`No ${tab.toLowerCase()} appointments.`}
        emptyAction={tab === 'Upcoming' ? <Btn o size="s" to="/patient/find-care">Find care</Btn> : null}
        actions={
          tab === 'Upcoming'
            ? a => (
                <div className="row" style={{ gap: 8 }}>
                  {a.visit === 'Online' && (
                    <Btn size="s" to={`/patient/teleconsult/room/${a.id}`}>
                      <Video size={16} aria-hidden="true" />
                      <span>Join</span>
                    </Btn>
                  )}
                  {a.status === 'Confirmed' && (
                    <Btn o size="s" variant="danger" onClick={() => setCancel(a)}>Cancel…</Btn>
                  )}
                </div>
              )
            : null
        }
      />

      <ScopeNote gap="GAP-01" title="Changing a booking">
        In V1 the backend answers patient cancel and reschedule with a front-desk handoff. This demo cancels on local sample data so the flow can be reviewed.
      </ScopeNote>

      {cancel && (
        <Confirm
          destructive
          title="Cancel this appointment?"
          text={`${byId(doctors, cancel.doctorId)?.name} · ${fmtDate(cancel.date)} at ${fmt12(cancel.time)}. The slot is released for other patients.`}
          yes="Cancel appointment"
          no="Keep appointment"
          onNo={() => setCancel(null)}
          onYes={() => { s.setStatus(cancel.id, 'Cancelled'); setCancel(null) }}
        />
      )}
    </Page>
  )
}

export function Assistant() {
  const s = useDemo()
  return (
    <Page
      title={s.lang === 'ar' ? 'المساعد الذكي' : 'AI assistant'}
      sub="Prototype chat in Arabic and English, answering from your demo records and the provider catalogue."
    >
      <ScopeNote gap="V1 exclusion" title="Prototype outside V1 scope">
        MedMind V1 ships without AI features. This assistant is a demo, gives no medical advice and is not connected to a clinical service.
      </ScopeNote>
      <AIChatInterface />
    </Page>
  )
}

export function Messages() {
  const s = useDemo()
  return (
    <Page title={s.lang === 'ar' ? 'الرسائل' : 'Messages'}>
      <div className="card">
        <EmptyState
          icon={<MessageCircle size={28} />}
          title="Care-team messaging isn’t available yet"
          text="Messages to your doctor are not part of this release, so nothing can be sent from here. For questions about a visit, contact the provider’s front desk."
          action={<Btn o to="/patient/appointments">View appointments</Btn>}
        />
      </div>
    </Page>
  )
}

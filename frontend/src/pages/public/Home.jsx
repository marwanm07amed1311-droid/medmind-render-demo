import { Link } from 'react-router-dom'
import {
  CalendarCheck, Video, FileText, Bot, MessagesSquare, FlaskConical,
  ShieldCheck, Lock, ScrollText, Users, CheckCircle2, Sparkles, Stethoscope
} from 'lucide-react'
import { Btn, Wordmark } from '../../components/common/ui'
import AppFooter from '../../components/common/AppFooter'

const NAV_LINKS = [
  ['Solutions', '#solutions'],
  ['For Patients', '#solutions'],
  ['AI Healthcare', '#ai'],
  ['Security', '#security'],
  ['How it works', '#how'],
  ['Contact', '#contact']
]

const CAPS = [
  [CalendarCheck, 'Patient Engagement', 'Find providers, follow care, stay informed.'],
  [Stethoscope, 'Smart Appointment Booking', 'Provider, doctor, visit type, time. No payment step.'],
  [FileText, 'Electronic Health Records', 'History, conditions, allergies, medications, reports.'],
  [Bot, 'AI Medical Assistant', 'Plain-language explanations of released records.'],
  [MessagesSquare, 'AI Contact Center', 'Routing with human handoff to reception.'],
  [FlaskConical, 'Diagnostics & Reports', 'Reviewed and released by laboratory staff.']
]

const STEPS = [
  'Patient finds a provider',
  'Patient selects doctor and appointment',
  'Patient receives care',
  'Medical information is stored securely',
  'Reports and clinical notes join the patient record',
  'MedMind AI helps explain available information'
]

const SECURITY = [
  [Users, 'Role-based access'],
  [Lock, 'Tenant isolation'],
  [ScrollText, 'Audit logging'],
  [ShieldCheck, 'Controlled provider access']
]

export default function Home() {
  return (
    <div className="pub" dir="ltr">
      <header className="pub-h">
        <Link to="/" className="pub-brand">
          <Wordmark />
        </Link>

        <nav className="pub-nav">
          {NAV_LINKS.map(([label, href]) => (
            <a key={label} className="l" href={href}>{label}</a>
          ))}
        </nav>

        <div className="pub-actions">
          <Btn o to="/login">Sign in</Btn>
          <Btn to="/register">Get started</Btn>
        </div>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <span className="badge ai">
            <Sparkles size={13} />
            AI-powered healthcare engagement
          </span>
          <h1>Intelligent Healthcare. Connected Care.</h1>
          <p>
            MedMind connects patients, providers, medical records, diagnostics, appointments,
            and AI-powered healthcare assistance in one intelligent platform.
          </p>
          <div className="row">
            <Btn to="/register">Get Started</Btn>
            <Btn o to="/login">Explore Platform (demo portals)</Btn>
          </div>
          <span className="hero-note">
            <CheckCircle2 size={14} />
            Demonstration environment with realistic sample data
          </span>
        </div>

        <aside className="hero-panel">
          <div className="hero-panel-top">
            <span className="badge">Patient</span>
            <span className="badge">
              <Video size={12} />
              Live
            </span>
          </div>
          <h2>One record, from first search to final report</h2>
          <p>
            Providers, doctors, labs and AI assistance share the same appointment and record
            context, so nothing has to be re-explained.
          </p>
          <div className="hero-chips">
            {['Providers', 'Doctors', 'Labs', 'AI'].map(x => <span key={x}>{x}</span>)}
          </div>
          <div className="hero-rows">
            <div className="hero-row">
              <span className="dot" />
              <b>Dermatology consult</b>
              <span className="spacer" />
              <span className="time">10:15</span>
            </div>
            <div className="hero-row">
              <span className="dot" />
              <b>Lab report released</b>
              <span className="spacer" />
              <span className="time">Yesterday</span>
            </div>
          </div>
        </aside>
      </section>

      <section className="sect" id="solutions">
        <div className="sect-head">
          <h2>Platform capabilities</h2>
          <p>Six connected modules that cover the patient journey end to end.</p>
        </div>
        <div className="grid grid-3">
          {CAPS.map(([Icon, title, text]) => (
            <div className="feat" key={title}>
              <span className="feat-icon"><Icon size={18} /></span>
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="sect dark" id="ai">
        <div>
          <h2>AI that assists, never replaces</h2>
          <p>
            MedMind AI explains available information and routes requests. Clinical decisions
            stay with medical professionals.
          </p>
        </div>
        <div className="dark-points">
          {[
            'Explains released reports in plain language',
            'Routes requests to reception with a human handoff',
            'Never interprets, diagnoses or replaces a clinician'
          ].map(t => (
            <div className="dark-point" key={t}>
              <CheckCircle2 size={16} />
              <span>{t}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="sect" id="security">
        <div className="sect-head">
          <h2>Security and privacy by design</h2>
          <p>Access is scoped to the person, the role and the organisation.</p>
        </div>
        <div className="grid grid-3">
          {SECURITY.map(([Icon, title]) => (
            <div className="feat" key={title}>
              <span className="feat-icon"><Icon size={18} /></span>
              <h3>{title}</h3>
            </div>
          ))}
        </div>
        <p className="mu" style={{ marginTop: 16 }}>
          This prototype makes no compliance or certification claims.
        </p>
      </section>

      <section className="sect" id="how">
        <div className="sect-head">
          <h2>How MedMind works</h2>
          <p>The path a patient takes through the platform.</p>
        </div>
        <div className="steps">
          {STEPS.map((s, i) => (
            <div className="step-card" key={s}>
              <span className="step-num">{String(i + 1).padStart(2, '0')}</span>
              <p>{s}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="sect" id="contact">
        <div className="cta">
          <div>
            <h2>See MedMind with real screens</h2>
            <p>Demo site. hello@medmind.example</p>
          </div>
          <div className="row">
            <Btn to="/login">Request a Demo</Btn>
            <Btn o to="/register">Create an account</Btn>
          </div>
        </div>
      </section>

      <div className="pub-foot">
        <AppFooter />
      </div>
    </div>
  )
}

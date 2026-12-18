// Sign-in and access screens.
// Visual reference: ST-09 (staff sign in — web) split layout, with states ST-09-error and
// ST-09-expired; forgot password follows ST-07 (staff) and P-05 (patient); "New to MedMind?"
// follows P-46 (DEC-03 A: no public sign-up — records are created by the front desk).
// Adaptation: this demo has one sign-in for all six roles, keyed by e-mail. The organisation-code
// field of ST-09 is not shown because the demo login does not use a tenant code.
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Eye, EyeOff, ChevronDown, Search, KeyRound, IdCard, Smartphone, Building2, ArrowLeft } from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import { DEMO_ACCOUNTS } from '../../data/mockAdmin'
import { USE_MOCK } from '../../services/apiClient'
import { Notice, Btn, Modal, Wordmark } from '../../components/common/ui'

const COPY = {
  en: {
    head: 'Your workspace for appointments, patients and results.',
    lede: 'For clinics, hospitals and laboratories on MedMind. Staff access is by invitation from your administrator.',
    note: 'Patients use the MedMind app. In this demo, patient accounts sign in here too.',
    lang: 'العربية', title: 'Sign in', sub: 'Use the e-mail and password for your MedMind account.',
    email: 'E-mail', password: 'Password', show: 'Show password', hide: 'Hide password',
    remember: 'Remember me on this browser', submit: 'Sign in', submitting: 'Signing in…',
    forgot: 'Forgot password?', newTo: 'New to MedMind?',
    errTitle: "We couldn't sign you in", expiredTitle: 'Your session has ended',
    expired: 'For your security we signed you out. Sign in again to continue where you left off.',
    demoTitle: 'Demo accounts', demoHelp: 'Choose an account to fill the form. Every account and record is sample data.',
    legal: 'MedMind demo build · sample data only'
  },
  ar: {
    head: 'مساحة عملك للمواعيد والمرضى والنتائج.',
    lede: 'للعيادات والمستشفيات والمعامل على MedMind. يتم دخول الموظفين بدعوة من المسؤول.',
    note: 'يستخدم المرضى تطبيق MedMind. في هذا العرض يسجّل المرضى الدخول هنا أيضًا.',
    lang: 'English', title: 'تسجيل الدخول', sub: 'استخدم البريد الإلكتروني وكلمة المرور لحسابك.',
    email: 'البريد الإلكتروني', password: 'كلمة المرور', show: 'إظهار كلمة المرور', hide: 'إخفاء كلمة المرور',
    remember: 'تذكرني على هذا المتصفح', submit: 'تسجيل الدخول', submitting: 'جارٍ تسجيل الدخول…',
    forgot: 'نسيت كلمة المرور؟', newTo: 'جديد على MedMind؟',
    errTitle: 'تعذّر تسجيل دخولك', expiredTitle: 'انتهت جلستك',
    expired: 'لحمايتك سجّلنا خروجك. سجّل الدخول مرة أخرى للمتابعة.',
    demoTitle: 'حسابات العرض', demoHelp: 'اختر حسابًا لملء النموذج. جميع الحسابات والسجلات بيانات نموذجية.',
    legal: 'نسخة عرض MedMind · بيانات نموذجية فقط'
  }
}

/* Split layout shell: forest brand panel + form column (ST-09). */
function AuthShell({ children, lang, toggleLang, c }) {
  return (
    <div className="auth">
      <aside className="auth-brand">
        <Link to="/" aria-label="MedMind home" style={{ textDecoration: 'none' }}>
          <Wordmark onDark size="l" />
        </Link>
        <div className="spacer" style={{ flex: 1 }} />
        <h1>{c.head}</h1>
        <p className="lede-long">{c.lede}</p>
        <p className="foot-note">{c.note}</p>
      </aside>
      <div className="auth-form-col">
        <div className="auth-top">
          <button type="button" className="linkbtn" onClick={toggleLang} lang={lang === 'ar' ? 'en' : 'ar'}>{c.lang}</button>
        </div>
        <div className="auth-center">{children}</div>
        <p className="auth-legal">{c.legal}</p>
      </div>
    </div>
  )
}

export function Login() {
  const { loginWithCredentials, lang, toggleLang } = useDemo()
  const c = COPY[lang] || COPY.en
  const nav = useNavigate()
  const [sp, setSp] = useSearchParams()
  const liveMode = !USE_MOCK
  const [email, setEmail] = useState(liveMode ? '' : 'marwan@demo.med')
  const [password, setPassword] = useState(liveMode ? '' : 'Password@2026')
  const [showPass, setShowPass] = useState(false)
  const [remember, setRemember] = useState(true)
  const [err, setErr] = useState('')
  const [fieldErr, setFieldErr] = useState({})
  const [loading, setLoading] = useState(false)
  const [showForgot, setShowForgot] = useState(false)
  const expired = sp.get('reason') === 'session-expired'

  const handleSubmit = e => {
    e.preventDefault()
    setErr('')
    const fe = {}
    const identifier = email.trim()
    const isNationalId = /^\d{14}$/.test(identifier)
    if (!identifier) fe.email = lang === 'ar' ? 'أدخل بريدك الإلكتروني' : 'Enter your e-mail'
    else if (!isNationalId && !/^\S+@\S+\.\S+$/.test(identifier)) fe.email = lang === 'ar' ? 'أدخل بريدًا إلكترونيًا صالحًا' : 'Enter a valid e-mail address'
    else if (isNationalId && !liveMode) fe.email = lang === 'ar' ? 'الوضع التجريبي يستخدم البريد الإلكتروني' : 'Demo mode signs in with an e-mail address'
    if (!password) fe.password = lang === 'ar' ? 'أدخل كلمة المرور' : 'Enter your password'
    setFieldErr(fe)
    if (Object.keys(fe).length) return
    setLoading(true)
    Promise.resolve(loginWithCredentials(email, password))
      .then(res => {
        setLoading(false)
        if (res && res.ok) {
          if (expired) setSp({})
          nav(`/${res.user.roleKey}`)
        } else {
          setErr((res && res.error) || 'Check your e-mail and password.')
        }
      })
      .catch(e => {
        setLoading(false)
        setErr((e && e.message) || 'Could not reach the server.')
      })
  }

  const fillAccount = acc => {
    setEmail(acc.email)
    setPassword(acc.password)
    setErr('')
    setFieldErr({})
  }

  return (
    <AuthShell lang={lang} toggleLang={toggleLang} c={c}>
      <div className="auth-card">
        {expired && (
          <Notice type="warn" title={c.expiredTitle}>{c.expired}</Notice>
        )}
        <h2>{c.title}</h2>
        <p className="lede">{c.sub}</p>

        {err && (
          <Notice type="err" title={c.errTitle}>{err}</Notice>
        )}

        <form onSubmit={handleSubmit} noValidate style={{ display: 'grid', gap: 16 }}>
          <label>
            {c.email}
            <input
              type="email"
              dir="ltr"
              autoComplete="username"
              value={email}
              onChange={e => { setEmail(e.target.value); if (fieldErr.email) setFieldErr({ ...fieldErr, email: '' }) }}
              aria-invalid={!!fieldErr.email || !!err}
              aria-describedby={fieldErr.email ? 'email-err' : undefined}
            />
            {fieldErr.email && <span id="email-err" className="field-err">{fieldErr.email}</span>}
          </label>

          <label>
            {c.password}
            <span className="field-box">
              <input
                type={showPass ? 'text' : 'password'}
                autoComplete="current-password"
                dir="ltr"
                value={password}
                onChange={e => { setPassword(e.target.value); if (fieldErr.password) setFieldErr({ ...fieldErr, password: '' }) }}
                aria-invalid={!!fieldErr.password || !!err}
                aria-describedby={fieldErr.password ? 'pw-err' : undefined}
                style={{ paddingInlineEnd: 52 }}
              />
              <button
                type="button"
                className="trail"
                onClick={() => setShowPass(v => !v)}
                aria-label={showPass ? c.hide : c.show}
                aria-pressed={showPass}
              >
                {showPass ? <EyeOff size={20} aria-hidden="true" /> : <Eye size={20} aria-hidden="true" />}
              </button>
            </span>
            {fieldErr.password && <span id="pw-err" className="field-err">{fieldErr.password}</span>}
          </label>

          <label className="check">
            <input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} />
            <span>{c.remember}</span>
          </label>

          <Btn type="submit" size="l" full loading={loading}>
            {loading ? c.submitting : c.submit}
          </Btn>
        </form>

        <div className="auth-links">
          <button type="button" className="linkbtn" onClick={() => setShowForgot(true)}>{c.forgot}</button>
          <Link to="/register" style={{ textDecoration: 'none' }}>{c.newTo}</Link>
        </div>

        {!liveMode && (
        <details className="disclosure" open>
          <summary>
            <KeyRound size={18} aria-hidden="true" style={{ color: 'var(--forest-700)' }} />
            {c.demoTitle}
            <span className="tag" dir="ltr" style={{ marginInlineStart: 6 }}>SAMPLE DATA</span>
            <ChevronDown size={18} className="chev" aria-hidden="true" />
          </summary>
          <div className="disclosure-body">
            <p className="helper">{c.demoHelp}</p>
            <div className="demo-accounts">
              {DEMO_ACCOUNTS.map(acc => (
                <button
                  key={acc.roleKey}
                  type="button"
                  className="demo-acc"
                  aria-pressed={email === acc.email}
                  onClick={() => fillAccount(acc)}
                >
                  <span className="sb-avatar" style={{ background: 'var(--forest-50)', color: 'var(--forest-700)' }} aria-hidden="true">{acc.avatar}</span>
                  <span className="who">
                    <b>{acc.role}</b>
                    <span>{acc.name}</span>
                  </span>
                  <span className="mono" dir="ltr">{acc.email}</span>
                </button>
              ))}
            </div>
          </div>
        </details>
        )}
      </div>

      {showForgot && <ForgotPassword lang={lang} onClose={() => setShowForgot(false)} />}
    </AuthShell>
  )
}

/* Forgot password. Staff: ST-07 guidance (no staff reset contract — GAP-16).
   Patients: P-05 request; in this demo no message is actually sent. */
function ForgotPassword({ lang, onClose }) {
  const ar = lang === 'ar'
  const [who, setWho] = useState('staff')
  const [value, setValue] = useState('')
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')

  const submit = e => {
    e.preventDefault()
    if (!/^\d{14}$/.test(value.trim())) {
      setError(ar ? 'أدخل الرقم القومي المكوّن من 14 رقمًا' : 'Enter your 14-digit national ID')
      return
    }
    setError('')
    setSent(true)
  }

  return (
    <Modal title={ar ? 'نسيت كلمة المرور' : 'Forgot password'} onClose={onClose} closeLabel={ar ? 'إغلاق' : 'Close'}>
      <div className="seg" role="tablist" aria-label={ar ? 'نوع الحساب' : 'Account type'}>
        <button type="button" role="tab" aria-selected={who === 'staff'} onClick={() => { setWho('staff'); setSent(false) }}>{ar ? 'موظف' : 'Staff'}</button>
        <button type="button" role="tab" aria-selected={who === 'patient'} onClick={() => { setWho('patient'); setSent(false) }}>{ar ? 'مريض' : 'Patient'}</button>
      </div>

      {who === 'staff' ? (
        <>
          <h3>{ar ? 'تواصل مع المسؤول' : 'Ask your administrator'}</h3>
          <p className="mu" style={{ fontSize: 14.5, lineHeight: 1.65 }}>
            {ar
              ? 'تدير منشأتك كلمات مرور الموظفين. يمكن للمسؤول إرسال دعوة جديدة لتعيين كلمة المرور.'
              : "Staff passwords are managed by your organisation. Your administrator can send you a new invitation to set a password again."}
          </p>
          <dl className="kv" style={{ margin: 0 }}>
            <div><dt>{ar ? 'بمن تتصل' : 'Who to contact'}</dt><dd className="text">{ar ? 'مسؤول MedMind في منشأتك' : "Your organisation's MedMind administrator"}</dd></div>
            <div><dt>{ar ? 'ماذا تخبره' : 'What to tell them'}</dt><dd className="text">{ar ? 'بريدك الإلكتروني للعمل' : 'Your work e-mail'}</dd></div>
          </dl>
          <p className="helper">{ar ? 'إعادة تعيين كلمة مرور الموظفين غير متاحة في الإصدار الأول.' : 'Self-service staff password reset is not available in V1.'} <span className="tag dep">GAP-16</span></p>
          <div className="dialog-actions"><Btn o onClick={onClose}><ArrowLeft size={16} aria-hidden="true" className="dir-icon" />{ar ? 'العودة لتسجيل الدخول' : 'Back to sign in'}</Btn></div>
        </>
      ) : sent ? (
        <>
          <Notice type="success" title={ar ? 'تم استلام الطلب' : 'Request received'}>
            {ar
              ? 'إذا كان هناك حساب بهذا الرقم فسيصل رمز إلى الهاتف المسجّل.'
              : 'If an account matches this national ID, a reset code is sent to the registered phone.'}
          </Notice>
          <p className="helper">{ar ? 'عرض توضيحي: لم تُرسل أي رسالة.' : 'Demo build: no message was actually sent.'}</p>
          <div className="dialog-actions"><Btn onClick={onClose}>{ar ? 'العودة لتسجيل الدخول' : 'Back to sign in'}</Btn></div>
        </>
      ) : (
        <form onSubmit={submit} noValidate style={{ display: 'grid', gap: 14 }}>
          <p className="mu" style={{ fontSize: 14.5, lineHeight: 1.65 }}>
            {ar ? 'أدخل رقمك القومي وسنرسل رمزًا إلى هاتفك المسجّل.' : "Enter your national ID and we'll send a code to your registered phone."}
          </p>
          <label>
            {ar ? 'الرقم القومي' : 'National ID'}
            <input inputMode="numeric" dir="ltr" className="mono-input" value={value} onChange={e => { setValue(e.target.value.replace(/\D/g, '').slice(0, 14)); setError('') }} aria-invalid={!!error} aria-describedby="nid-help" />
            <span id="nid-help" className="helper">{ar ? '14 رقمًا كما في بطاقتك' : '14 digits, as on your ID card'}</span>
            {error && <span className="field-err" role="alert">{error}</span>}
          </label>
          <div className="dialog-actions">
            <Btn type="submit">{ar ? 'أرسل الرمز' : 'Send code'}</Btn>
            <Btn type="button" o onClick={onClose}>{ar ? 'إلغاء' : 'Cancel'}</Btn>
          </div>
        </form>
      )}
    </Modal>
  )
}

/* ------------------------------------------------------------------------
   Registration. V1 has no public sign-up (DEC-03 A): P-46 explains how to get access.
   The earlier demo self-registration form is preserved below a clearly labelled
   disclosure because it is an existing working demo flow; it only writes local demo data.
   ------------------------------------------------------------------------ */
function Field({ id, label, hint, error, children }) {
  return (
    <label htmlFor={id}>
      <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
        <span>{label}</span>
        {hint && <span className="helper" style={{ whiteSpace: 'nowrap' }}>{hint}</span>}
      </span>
      {children}
      {error && <span className="field-err" role="alert" id={id + '-err'}>{error}</span>}
    </label>
  )
}

const P46 = {
  en: {
    title: 'New to MedMind?',
    lede: 'In this release your record is created by the provider itself, at your first visit, by the front desk. Then you activate your account in the app.',
    steps: [
      ['Choose a provider', 'A clinic, hospital or laboratory on MedMind.'],
      ['Visit the front desk with your national ID card', 'Staff register you and add your phone number to your record.'],
      ['Activate your account in the app', 'With your national ID and registered phone number, then a code sent to your phone.']
    ],
    browse: 'You can browse doctors, labs and available times without an account.',
    find: 'Find a provider', back: 'Back to sign in',
    demo: 'Demo-only self-registration (prototype)',
    demoNote: 'This form exists only in the demo. It does not reach a backend: MedMind V1 does not create patient accounts online. It writes a local sample record so the patient portal can be explored.'
  },
  ar: {
    title: 'جديد على MedMind؟',
    lede: 'في هذا الإصدار يُنشأ ملفك لدى مقدم الخدمة نفسه، في أول زيارة، عن طريق مكتب الاستقبال. بعدها تفعّل حسابك في التطبيق.',
    steps: [
      ['اختر مقدم خدمة', 'عيادة أو مستشفى أو معمل على MedMind.'],
      ['زُر مكتب الاستقبال ومعك بطاقتك القومية', 'يسجّلك الموظف ويضيف رقم هاتفك إلى ملفك.'],
      ['فعّل حسابك في التطبيق', 'برقمك القومي ورقم الهاتف المسجّل، ثم رمز يصلك على هاتفك.']
    ],
    browse: 'يمكنك تصفّح الأطباء والمعامل والمواعيد المتاحة دون حساب.',
    find: 'ابحث عن مقدم خدمة', back: 'العودة لتسجيل الدخول',
    demo: 'تسجيل ذاتي للعرض فقط (نموذج أولي)',
    demoNote: 'هذا النموذج موجود في العرض فقط ولا يصل إلى أي خادم؛ الإصدار الأول لا ينشئ حسابات المرضى عبر الإنترنت.'
  }
}

export function Register() {
  const { registerPatient, lang, toggleLang } = useDemo()
  const c = COPY[lang] || COPY.en
  const p = P46[lang] || P46.en
  const nav = useNavigate()
  const [f, setF] = useState({
    name: '', nationalId: '', email: '', phone: '', dob: '', gender: '',
    governorate: 'Cairo', district: 'Maadi', allergies: '', conditions: '',
    password: '', confirm: '', terms: false
  })
  const [e, setE] = useState({})

  const set = k => ev => setF(prev => ({ ...prev, [k]: ev.target.type === 'checkbox' ? ev.target.checked : ev.target.value }))

  // Patient passwords: ≥ 10 characters with a strength meter (doc 16 §7).
  const passScore = (pass => {
    let score = 0
    if (pass.length >= 10) score++
    if (/[A-Z]/.test(pass)) score++
    if (/[a-z]/.test(pass)) score++
    if (/[0-9]/.test(pass) || /[^A-Za-z0-9]/.test(pass)) score++
    return score
  })(f.password)

  const submit = ev => {
    ev.preventDefault()
    const x = {}
    if (!f.name.trim()) x.name = 'Enter your full name as on your national ID'
    if (!/^\d{14}$/.test(f.nationalId)) x.nationalId = 'Enter the 14 digits of your national ID'
    if (!/^\S+@\S+\.\S+$/.test(f.email)) x.email = 'Enter a valid e-mail address'
    if (!/^\+?20\d{10}$/.test(f.phone) && !/^01\d{9}$/.test(f.phone)) x.phone = 'Enter an 11-digit Egyptian mobile number'
    if (!f.dob) x.dob = 'Enter your date of birth'
    if (!f.gender) x.gender = 'Select an option'
    if (f.password.length < 10) x.password = 'Use at least 10 characters'
    if (f.confirm !== f.password) x.confirm = 'Passwords do not match'
    if (!f.terms) x.terms = 'Accept the terms to continue'
    setE(x)
    if (Object.keys(x).length === 0) {
      registerPatient(f)
      nav('/patient')
    }
  }

  const inp = (k, type = 'text', extra = {}) => (
    <input id={'r-' + k} type={type} value={f[k]} onChange={set(k)} aria-invalid={!!e[k]} aria-describedby={e[k] ? 'r-' + k + '-err' : undefined} {...extra} />
  )
  const sectionTitle = text => (
    <h3 style={{ gridColumn: '1 / -1', fontSize: 15, borderTop: '1px solid var(--border-subtle)', paddingTop: 14, marginTop: 4 }}>{text}</h3>
  )

  return (
    <AuthShell lang={lang} toggleLang={toggleLang} c={c}>
      <div className="auth-card auth-wide" style={{ maxWidth: 560 }}>
        <h2>{p.title}</h2>
        <p className="lede">{p.lede}</p>

        <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4 }}>
          {p.steps.map(([title, body], i) => {
            const Icon = [Building2, IdCard, Smartphone][i]
            return (
              <li key={title} className="list-row" style={{ minHeight: 72 }}>
                <span className="lead" aria-hidden="true"><Icon size={20} /></span>
                <span className="body"><b>{i + 1}. {title}</b><span>{body}</span></span>
              </li>
            )
          })}
        </ol>

        <Notice>{p.browse}</Notice>

        <div className="row">
          <Btn to="/login" size="l"><ArrowLeft size={18} aria-hidden="true" className="dir-icon" />{p.back}</Btn>
        </div>

        <details className="disclosure">
          <summary>
            {p.demo}
            <span className="tag dep" style={{ marginInlineStart: 6 }}>DEC-03 A</span>
            <ChevronDown size={18} className="chev" aria-hidden="true" />
          </summary>
          <div className="disclosure-body">
            <Notice type="scope">{p.demoNote}</Notice>
            <form onSubmit={submit} noValidate style={{ display: 'grid', gap: 14, gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', alignItems: 'start' }}>
              {sectionTitle('Identity')}
              <Field id="r-name" label="Full name (as on national ID)" error={e.name}>{inp('name', 'text', { autoComplete: 'name' })}</Field>
              <Field id="r-nationalId" label="National ID" hint="14 digits" error={e.nationalId}>{inp('nationalId', 'text', { inputMode: 'numeric', dir: 'ltr', className: 'mono-input' })}</Field>
              <Field id="r-dob" label="Date of birth" error={e.dob}>{inp('dob', 'date')}</Field>
              <Field id="r-gender" label="Gender" error={e.gender}>
                <select id="r-gender" value={f.gender} onChange={set('gender')} aria-invalid={!!e.gender}>
                  <option value="">Select</option>
                  <option value="Male">Male</option>
                  <option value="Female">Female</option>
                </select>
              </Field>

              {sectionTitle('Contact')}
              <Field id="r-email" label="E-mail" error={e.email}>{inp('email', 'email', { dir: 'ltr', autoComplete: 'email' })}</Field>
              <Field id="r-phone" label="Mobile number" hint="01x xxxx xxxx" error={e.phone}>{inp('phone', 'tel', { dir: 'ltr', inputMode: 'tel' })}</Field>
              <Field id="r-governorate" label="Governorate">
                <select id="r-governorate" value={f.governorate} onChange={set('governorate')}>
                  <option value="Cairo">Cairo (القاهرة)</option>
                  <option value="Giza">Giza (الجيزة)</option>
                  <option value="Alexandria">Alexandria (الإسكندرية)</option>
                </select>
              </Field>
              <Field id="r-district" label="District">{inp('district')}</Field>

              {sectionTitle('Health background (optional)')}
              <Field id="r-allergies" label="Known allergies">{inp('allergies')}</Field>
              <Field id="r-conditions" label="Chronic conditions">{inp('conditions')}</Field>

              {sectionTitle('Password')}
              <Field id="r-password" label="Password" hint="10+ characters" error={e.password}>
                {inp('password', 'password', { autoComplete: 'new-password', dir: 'ltr' })}
                {f.password && (
                  <span style={{ display: 'grid', gap: 4 }}>
                    <span className={'meter' + (passScore <= 2 ? ' weak' : '')} aria-hidden="true">
                      {[1, 2, 3, 4].map(n => <i key={n} className={passScore >= n ? 'on' : ''} />)}
                    </span>
                    <span className="helper" aria-live="polite">
                      {passScore <= 1 ? 'Weak' : passScore === 2 ? 'Fair' : passScore === 3 ? 'Good' : 'Strong'} password
                    </span>
                  </span>
                )}
              </Field>
              <Field id="r-confirm" label="Confirm password" error={e.confirm}>{inp('confirm', 'password', { autoComplete: 'new-password', dir: 'ltr' })}</Field>

              <div style={{ gridColumn: '1 / -1', display: 'grid', gap: 6 }}>
                <label className="check">
                  <input type="checkbox" checked={f.terms} onChange={set('terms')} aria-invalid={!!e.terms} />
                  <span>I agree to the Terms and the Privacy notice (demo drafts — DEC-13 legal review pending).</span>
                </label>
                {e.terms && <span className="field-err" role="alert">{e.terms}</span>}
              </div>

              <div style={{ gridColumn: '1 / -1' }} className="row">
                <Btn type="submit">Create demo patient</Btn>
              </div>
            </form>
          </div>
        </details>
      </div>
    </AuthShell>
  )
}

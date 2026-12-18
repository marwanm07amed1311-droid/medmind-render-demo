import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, Link, Navigate, useNavigate, useLocation } from 'react-router-dom'
import {
  Globe, User as UserIcon, LogOut, RefreshCw, ChevronsUpDown,
  MoreHorizontal, Lock
} from 'lucide-react'
import { useDemo } from '../context/DemoContext'
import { NAV } from '../utils/nav'
import { Badge, Btn, Modal, Notice, PortalCtx, Wordmark, useDialogFocus } from '../components/common/ui'
import NavItem, { ICONS } from '../components/navigation/NavItem'
import { providers, byId } from '../data/mockProviders'

const T = {
  en: {
    demo: 'Demo · sample data', account: 'Account', profile: 'Profile & account', lang: 'العربية',
    langLabel: 'Switch to Arabic', switch: 'Switch demo account', signout: 'Sign out', more: 'More',
    menu: 'Menu', skip: 'Skip to content', platform: 'Platform admin · web', patientWeb: 'Patient · web',
    foot: 'MedMind · demo build · all records are sample data', close: 'Close'
  },
  ar: {
    demo: 'عرض توضيحي · بيانات نموذجية', account: 'الحساب', profile: 'الملف والحساب', lang: 'English',
    langLabel: 'التبديل إلى الإنجليزية', switch: 'تبديل حساب العرض', signout: 'تسجيل الخروج', more: 'المزيد',
    menu: 'القائمة', skip: 'تخطَّ إلى المحتوى', platform: 'إدارة المنصة · ويب', patientWeb: 'المريض · ويب',
    foot: 'MedMind · نسخة عرض توضيحي · جميع السجلات بيانات نموذجية', close: 'إغلاق'
  }
}

const initials = n => (n || '').replace(/^(Dr\.|Prof\.)\s*/i, '').replace(/\(.*?\)/g, '').trim()
  .split(/\s+/).slice(0, 2).map(w => w[0] || '').join('').toUpperCase()

/* ST-08 pattern — signed in, but this workspace belongs to another role. */
function AccessDenied({ user, cfg, lang }) {
  const ar = lang === 'ar'
  return (
    <div className="auth" style={{ alignItems: 'center', justifyContent: 'center', padding: 20 }}>
      <div className="card raised" style={{ maxWidth: 520, width: '100%', padding: 32, display: 'grid', gap: 14, textAlign: 'center', justifyItems: 'center' }}>
        <span className="ei" style={{ width: 72, height: 72, borderRadius: 999, display: 'grid', placeItems: 'center', background: 'radial-gradient(circle at 50% 30%, #FFFEFB, #EFE9E0)', boxShadow: 'inset 0 0 0 1px var(--border-subtle)', color: 'var(--forest-700)' }}>
          <Lock size={28} aria-hidden="true" />
        </span>
        <p className="eyebrow">403 · {ar ? 'غير مصرح' : 'Not authorised'}</p>
        <h1 style={{ fontSize: 26 }}>{ar ? 'هذه المساحة غير متاحة لحسابك' : 'This workspace isn’t available to your account'}</h1>
        <p className="mu" style={{ fontSize: 15, lineHeight: 1.6 }}>
          {ar
            ? `أنت مسجل الدخول بصفة ${user.role}. هذا القسم مخصص لـ ${cfg.labelAr}.`
            : `You are signed in as ${user.role}. This area is for ${cfg.label} accounts.`}
        </p>
        <div className="row" style={{ justifyContent: 'center', marginTop: 6 }}>
          <Btn to={'/' + user.roleKey}>{ar ? 'الذهاب إلى مساحة عملي' : 'Go to my workspace'}</Btn>
          <Btn o to="/login">{ar ? 'تسجيل الدخول بحساب آخر' : 'Sign in with another account'}</Btn>
        </div>
      </div>
    </div>
  )
}

/* Bottom sheet used for "More" on the tab bar. */
function Sheet({ onClose, label, children }) {
  const ref = useDialogFocus(onClose)
  return (
    <div className="modal-overlay sheet-overlay" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <div ref={ref} className="sheet" role="dialog" aria-modal="true" aria-label={label}>
        <div className="grabber" aria-hidden="true" />
        {children}
      </div>
    </div>
  )
}

export default function PortalLayout({ portal }) {
  const { user, logout, lang, toggleLang, updateUserProfile, booting, liveMode } = useDemo()
  const [showProfile, setShowProfile] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [profilePhone, setProfilePhone] = useState(user?.phone || '+20 100 000 0002')
  const [profileSaved, setProfileSaved] = useState(false)
  const nav = useNavigate()
  const location = useLocation()
  const menuRef = useRef(null)
  const isFullScreenRoom = location.pathname.includes('/teleconsult/room/')
  const t = T[lang] || T.en
  const ar = lang === 'ar'

  const cfg = NAV[portal]

  // Close menus on route change and on outside click / Esc.
  useEffect(() => { setMenuOpen(false); setSheetOpen(false) }, [location.pathname])
  useEffect(() => {
    if (!menuOpen) return
    const onDown = e => { if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false) }
    const onKey = e => { if (e.key === 'Escape') setMenuOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [menuOpen])

  // Live builds rebuild the session from the stored token before deciding anyone is signed out.
  if (booting) {
    return (
      <div className="main" style={{ padding: 48 }} role="status" aria-live="polite">
        <p className="helper">{ar ? 'جارٍ استعادة الجلسة…' : 'Restoring your session…'}</p>
      </div>
    )
  }
  if (!user) return <Navigate to="/login" replace />
  if (user.roleKey !== portal) return <AccessDenied user={user} cfg={cfg} lang={lang} />

  const org = user.orgId ? byId(providers, user.orgId) : null
  const orgLine = portal === 'admin' ? t.platform : portal === 'patient' ? t.patientWeb : (org?.name || user.role)
  const tenantLine = org?.tenantId || null
  const label = item => (ar ? item[3] || item[0] : item[0])
  const items = cfg.items
  const tabItems = items.filter(i => i[4]).slice(0, items.length > 5 ? 4 : 5)
  const needsMore = items.length > tabItems.length
  // Routes that read the live API in this build. Everything else still renders demo data.
  const LIVE_ROUTES = {
    patient: ['/patient', '/patient/record', '/patient/reports']
  }
  const liveHere =
    liveMode &&
    (LIVE_ROUTES[user.roleKey] || []).some(
      r => location.pathname === r || location.pathname.startsWith(r + '/')
    )
  const dataFlag = liveHere ? (ar ? 'مباشر · من الـ API' : 'Live · from the API') : t.demo

  const isPatient = portal === 'patient'
  const isAdmin = portal === 'admin'
  const colCls = 'sb-col' + (isAdmin ? ' sb-admin-col' : isPatient ? ' sb-patient-col' : '')
  const mainCls = 'main ' + (isAdmin ? 'main-admin' : isPatient ? 'main-patient' : 'main-pro')
  const endFor = to => to.split('/').length < 3

  const signOut = () => { setMenuOpen(false); setSheetOpen(false); logout(); nav('/login') }
  const openProfile = () => { setMenuOpen(false); setSheetOpen(false); setProfilePhone(user.phone || '+20 100 000 0002'); setShowProfile(true) }

  const handleProfileSave = e => {
    e.preventDefault()
    updateUserProfile({ phone: profilePhone })
    setProfileSaved(true)
    setTimeout(() => setProfileSaved(false), 2500)
  }

  const accountActions = (
    <>
      <button type="button" onClick={openProfile}><UserIcon size={18} aria-hidden="true" />{t.profile}</button>
      <button type="button" onClick={() => { toggleLang(); setMenuOpen(false) }} lang={ar ? 'en' : 'ar'}>
        <Globe size={18} aria-hidden="true" />{t.lang}
      </button>
      <Link to="/login"><RefreshCw size={18} aria-hidden="true" />{t.switch}</Link>
      <hr />
      <button type="button" className="danger-item" onClick={signOut}><LogOut size={18} aria-hidden="true" />{t.signout}</button>
    </>
  )

  return (
    <PortalCtx.Provider value={{ eyebrow: ar ? cfg.eyebrowAr : cfg.eyebrow, lang, demo: true }}>
      <a className="skip-link" href="#main">{t.skip}</a>
      <div className={'app app-' + portal}>
        {/* Sidebar (≥ 1280) / rail (1024–1279) */}
        <div className={colCls}>
          <nav className="sb" aria-label={ar ? cfg.labelAr : cfg.label}>
            <Link to={'/' + portal} className="sb-brand" aria-label={'MedMind — ' + orgLine}>
              <Wordmark />
              <span className="sb-org">{orgLine}</span>
              {tenantLine && <span className="sb-org-sub" dir="ltr">{tenantLine}</span>}
            </Link>
            <span className="demo-flag">{dataFlag}</span>

            <div className="sb-nav">
              {items.map(item => (
                <NavItem key={item[1]} to={item[1]} label={label(item)} icon={item[2]} end={endFor(item[1])} />
              ))}
            </div>

            <div className="sb-foot" ref={menuRef}>
              {menuOpen && <div className="menu" role="menu" aria-label={t.account}>{accountActions}</div>}
              <div className="sb-tools">
                <button type="button" className="sb-tool" onClick={toggleLang} title={t.langLabel} aria-label={t.langLabel}>
                  <Globe size={16} aria-hidden="true" /><span className="lbl" lang={ar ? 'en' : 'ar'}>{t.lang}</span>
                </button>
                <button type="button" className="sb-tool icon" onClick={signOut} title={t.signout} aria-label={t.signout}>
                  <LogOut size={16} aria-hidden="true" />
                </button>
              </div>
              <button
                type="button"
                className="sb-user"
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen(o => !o)}
                title={user.name}
              >
                <span className="sb-avatar" aria-hidden="true">{user.avatar || initials(user.name)}</span>
                <span className="who">
                  <b>{user.name}</b>
                  <span>{user.role}</span>
                </span>
                <ChevronsUpDown size={16} className="chev" aria-hidden="true" />
              </button>
            </div>
          </nav>
        </div>

        {/* Compact app bar (≤ 1023) */}
        <header className={'appbar' + (isAdmin || isPatient ? '' : ' on-dark')}>
          <Link to={'/' + portal} className="ab-brand">
            <Wordmark />
            <span className="ab-org">{orgLine}</span>
          </Link>
          <span className="grow" />
          <button type="button" className="btn o s ab-lang" onClick={toggleLang} aria-label={t.langLabel}>
            <Globe size={16} aria-hidden="true" /><span className="lbl" lang={ar ? 'en' : 'ar'}>{t.lang}</span>
          </button>
          <button type="button" className="icon-btn ghost" onClick={() => setSheetOpen(true)} aria-label={t.account}>
            <span className="sb-avatar" style={{ width: 32, height: 32, background: 'var(--forest-50)', color: 'var(--forest-700)' }} aria-hidden="true">
              {user.avatar || initials(user.name)}
            </span>
          </button>
        </header>

        <main id="main" className={mainCls} tabIndex={-1}>
          <div className="main-inner">
            <div key={location.pathname} className="page-transition">
              <Outlet />
            </div>
            {!isFullScreenRoom && <footer className="console-foot"><span>{t.foot}</span></footer>}
          </div>
        </main>

        {/* Bottom tab bar (≤ 1023): 4 items + More, or all items when there are ≤ 5 */}
        <nav className="tabbar" aria-label={t.menu}>
          {tabItems.map(item => {
            const I = ICONS[item[2]]
            return (
              <NavLink key={item[1]} to={item[1]} end={endFor(item[1])}>
                {({ isActive }) => (<><I size={22} strokeWidth={isActive ? 2 : 1.75} aria-hidden="true" /><span>{label(item)}</span></>)}
              </NavLink>
            )
          })}
          {needsMore && (
            <button type="button" onClick={() => setSheetOpen(true)} aria-haspopup="dialog">
              <MoreHorizontal size={22} strokeWidth={1.75} aria-hidden="true" /><span>{t.more}</span>
            </button>
          )}
        </nav>

        {sheetOpen && (
          <Sheet onClose={() => setSheetOpen(false)} label={t.menu}>
            <nav aria-label={ar ? cfg.labelAr : cfg.label}>
              {items.map(item => {
                const I = ICONS[item[2]]
                return (
                  <NavLink key={item[1]} to={item[1]} end={endFor(item[1])}>
                    <I size={20} strokeWidth={1.75} aria-hidden="true" />{label(item)}
                  </NavLink>
                )
              })}
            </nav>
            <hr />
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '6px 12px 10px' }}>
              <span className="av" style={{ width: 40, height: 40, fontSize: 14 }} aria-hidden="true">{user.avatar || initials(user.name)}</span>
              <span style={{ display: 'grid' }}><b style={{ fontSize: 14 }}>{user.name}</b><span className="mu" style={{ fontSize: 12.5 }}>{user.role} · {orgLine}</span></span>
            </div>
            <div className="sheet-list">{accountActions}</div>
          </Sheet>
        )}

        {showProfile && (
          <Modal title={ar ? 'الملف والحساب' : 'Profile & account'} onClose={() => setShowProfile(false)} closeLabel={t.close}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
              <div className="av" aria-hidden="true">{user.avatar || initials(user.name)}</div>
              <div style={{ display: 'grid', gap: 4 }}>
                <h3>{user.name}</h3>
                <p className="mu" dir="ltr" style={{ textAlign: 'start' }}><bdi>{user.email}</bdi></p>
                <div className="row" style={{ gap: 6 }}><Badge className="type">{user.role}</Badge></div>
              </div>
            </div>
            <dl className="kv" style={{ margin: 0 }}>
              <div><dt>{ar ? 'الدور' : 'Role'}</dt><dd>{user.roleKey}</dd></div>
              {user.nationalId && <div><dt>{ar ? 'الرقم القومي' : 'National ID'}</dt><dd><bdi>{user.nationalId}</bdi></dd></div>}
              {org && <div><dt>{ar ? 'المنشأة' : 'Organisation'}</dt><dd className="text">{org.name}</dd></div>}
              {tenantLine && <div><dt>{ar ? 'رمز المستأجر' : 'Tenant'}</dt><dd>{tenantLine}</dd></div>}
            </dl>
            {isPatient ? (
              <>
                <dl className="kv" style={{ margin: 0 }}>
                  <div><dt>{ar ? 'رقم الهاتف' : 'Phone'}</dt><dd><bdi>{user.phone || '+20 100 •••• 002'}</bdi></dd></div>
                </dl>
                <Notice title={ar ? 'تعديل الاسم أو الهاتف يتم في مكتب الاستقبال' : 'Name and phone changes are made at the front desk'}>
                  {ar ? 'لا يدعم الإصدار الأول تعديل الملف من التطبيق.' : 'V1 does not support editing your profile from the app (GAP-15).'}
                </Notice>
              </>
            ) : (
              <form onSubmit={handleProfileSave} style={{ display: 'grid', gap: 12 }}>
                <label>
                  {ar ? 'رقم الهاتف المسجل' : 'Registered phone number'}
                  <input type="tel" dir="ltr" value={profilePhone} onChange={e => setProfilePhone(e.target.value)} />
                  <span className="helper">{ar ? 'يُحفظ في بيانات العرض المحلية فقط.' : 'Saved to local demo data only.'}</span>
                </label>
                {profileSaved && (
                  <Notice type="success">{ar ? 'تم حفظ التعديلات' : 'Profile updated'}</Notice>
                )}
                <div className="dialog-actions">
                  <Btn type="submit">{ar ? 'حفظ التغييرات' : 'Save changes'}</Btn>
                  <Btn type="button" o onClick={() => setShowProfile(false)}>{t.close}</Btn>
                </div>
              </form>
            )}
          </Modal>
        )}
      </div>
    </PortalCtx.Provider>
  )
}

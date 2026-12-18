import { useState } from 'react'
import { Link, useParams, useSearchParams, useNavigate } from 'react-router-dom'
import {
  Building2, Users, ShieldCheck, ScrollText, Plus, BarChart3, Search, Check, ChevronLeft, ChevronRight
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import {
  providers, doctors, byId, FACILITY_TYPES, OWNERSHIP_CATEGORIES,
  GOVERNORATES, catLabel
} from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import { roles, permissions, defaultGrants } from '../../data/mockAdmin'
import { mergeOrgs } from '../../utils/orgs'
import { Page, Kpi, Btn, Table, Badge, Notice, Crumbs, Modal, Confirm, Tabs, EmptyState, ScopeNote } from '../../components/common/ui'

const orgs = s => mergeOrgs(providers, s)
const usersOf = (s, id) => s.users.filter(u => u.orgId === id)

const seedAudit = [
  { time: '14:09', user: 'Reception 01', role: 'Receptionist', action: 'Unauthorized access blocked', resource: 'Patient record', result: 'Blocked' },
  { time: '14:05', user: 'Lab Staff 02', role: 'Laboratory Staff', action: 'Diagnostic report released', resource: 'R-1', result: 'Success' },
  { time: '13:50', user: 'Dr. Salma Hassan', role: 'Doctor', action: 'AI SOAP note approved and signed', resource: 'REP-AI-801', result: 'Success' }
]

const auditRows = s => [...s.audit, ...seedAudit].map((a, i) => ({ ...a, id: i }))

const acols = [
  { h: 'Time', render: a => <span className="mono"><bdi>{a.time}</bdi></span> },
  { h: 'Actor', render: a => <span style={{ display: 'grid' }}><span>{a.user}</span><span className="mu">{a.role}</span></span> },
  { h: 'Action', k: 'action' },
  { h: 'Resource', render: a => <span className="mono"><bdi>{a.resource}</bdi></span> },
  { h: 'Result', render: a => <Badge className={a.result === 'Blocked' ? 'err' : 'success'}>{a.result}</Badge> }
]

export function AdminOv() {
  const s = useDemo()
  const o = orgs(s)
  const hub = [
    { to: '/admin/providers', icon: Building2, t: 'Providers', d: `${o.length} organisations · ${o.filter(x => x.status === 'Active').length} active` },
    { to: '/admin/users', icon: Users, t: 'Users', d: `${s.users.length} accounts` },
    { to: '/admin/roles', icon: ShieldCheck, t: 'Roles & permissions', d: `${roles.length} roles` },
    { to: '/admin/audit', icon: ScrollText, t: 'Audit log', d: `${auditRows(s).length} events` }
  ]

  return (
    <Page
      eyebrow="Platform admin · Network"
      title={s.lang === 'ar' ? 'نظرة عامة على المنصة' : 'Overview'}
      actions={<Btn o to="/admin/analytics"><BarChart3 size={18} aria-hidden="true" /><span>Analytics</span></Btn>}
    >
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
        {hub.map(h => (
          <Link key={h.to} to={h.to} className="card raised card-interactive" style={{ display: 'grid', gap: 8, textDecoration: 'none', color: 'inherit', padding: 22 }}>
            <h.icon size={24} color="var(--forest-700)" strokeWidth={1.75} aria-hidden="true" />
            <h3 style={{ marginTop: 10 }}>{h.t}</h3>
            <span className="mu">{h.d}</span>
          </Link>
        ))}
      </div>

      <div className="grid">
        <Kpi n={patients.length} l="Patients (sample)" />
        <Kpi n={doctors.length} l="Doctors" />
        <Kpi n={s.appointments.length} l="Appointments" />
      </div>

      <div className="section-head"><h2>Recent audit events</h2><Link to="/admin/audit">Audit log</Link></div>
      <Table cols={acols} rows={auditRows(s).slice(0, 6)} foot={<span>Showing <b>1–{Math.min(6, auditRows(s).length)}</b></span>} />

      <Notice title="Tenant boundaries">
        Platform admins manage providers and accounts. Patient records stay with each provider and are not readable from the platform console.
      </Notice>
    </Page>
  )
}

/* PA-01 · Providers list — lifecycle tabs with counts, search, table, limit/offset paging. */
const LIFECYCLE = [
  { id: 'all', label: 'All', test: () => true },
  { id: 'Active', label: 'Active', test: o => o.status === 'Active' },
  { id: 'Pending', label: 'Pending verification', test: o => /Pending/.test(o.status) },
  { id: 'Suspended', label: 'Suspended', test: o => /Suspend|Inactive/.test(o.status) }
]
const PAGE_SIZE = 8

export function AdminProviders() {
  const s = useDemo()
  const nav = useNavigate()
  const [cat, setCat] = useState('')
  const [own, setOwn] = useState('')
  const [q, setQ] = useState('')
  const [tab, setTab] = useState('all')
  const [offset, setOffset] = useState(0)
  const [open, setOpen] = useState(false)
  const [nf, setNf] = useState({ name: '', category: 'general_hospital', ownership: 'private', governorate: 'Cairo', location: '', phone: '' })
  const [err, setErr] = useState({})

  const base = orgs(s).filter(
    o =>
      (!cat || o.category === cat) &&
      (!own || o.ownership === own) &&
      (o.name + ' ' + o.tenantId + ' ' + o.id).toLowerCase().includes(q.toLowerCase())
  )
  const lc = LIFECYCLE.find(x => x.id === tab)
  const list = base.filter(lc.test)
  const pageRows = list.slice(offset, offset + PAGE_SIZE)
  const resetPage = fn => v => { fn(v); setOffset(0) }

  const create = e => {
    e.preventDefault()
    const x = {}
    if (!nf.name.trim()) x.name = 'Enter the provider’s legal name'
    if (!nf.location.trim()) x.location = 'Enter the address'
    setErr(x)
    if (Object.keys(x).length) return
    const id = s.createOrg(nf)
    setOpen(false)
    nav('/admin/providers/' + id)
  }

  return (
    <Page
      eyebrow="Platform admin · Network"
      title="Providers"
      actions={
        <>
          <span className="field-box" style={{ width: 300, maxWidth: '100%' }}>
            <Search size={18} className="lead" aria-hidden="true" />
            <input aria-label="Search providers" value={q} onChange={e => resetPage(setQ)(e.target.value)} placeholder="Search name or tenant key" />
          </span>
          <Btn onClick={() => { setErr({}); setOpen(true) }}>
            <Plus size={18} aria-hidden="true" />
            <span>Create provider</span>
          </Btn>
        </>
      }
    >
      <Tabs
        label="Lifecycle"
        tabs={LIFECYCLE.map(l => ({ id: l.id, label: l.label, count: base.filter(l.test).length }))}
        value={tab}
        onChange={resetPage(setTab)}
      />

      <div className="row" style={{ gap: 12 }}>
        <label style={{ minWidth: 220 }}>
          <span className="sr-only">Type</span>
          <select value={cat} onChange={e => resetPage(setCat)(e.target.value)} aria-label="Type">
            <option value="">All types</option>
            {FACILITY_TYPES.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
        </label>
        <label style={{ minWidth: 220 }}>
          <span className="sr-only">Ownership</span>
          <select value={own} onChange={e => resetPage(setOwn)(e.target.value)} aria-label="Ownership">
            <option value="">All ownership sectors</option>
            {OWNERSHIP_CATEGORIES.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}
          </select>
        </label>
      </div>

      <Table
        rows={pageRows}
        empty="No providers match these filters."
        emptyAction={(q || cat || own || tab !== 'all') ? <Btn o size="s" onClick={() => { setQ(''); setCat(''); setOwn(''); setTab('all'); setOffset(0) }}>Clear filters</Btn> : null}
        onRowClick={o => nav('/admin/providers/' + o.id)}
        cols={[
          {
            h: 'Provider',
            render: o => (
              <span style={{ display: 'grid' }}>
                <Link className="pl" to={'/admin/providers/' + o.id}>{o.name}</Link>
                <span className="mu">{o.location}</span>
              </span>
            )
          },
          { h: 'Tenant key', render: o => <span className="mono"><bdi>{o.tenantId}</bdi></span> },
          { h: 'Type', render: o => catLabel(o.category) },
          { h: 'Ownership', render: o => <Badge className="type">{OWNERSHIP_CATEGORIES.find(x => x.id === o.ownership)?.label || 'Private'}</Badge> },
          { h: 'Doctors', num: true, render: o => doctors.filter(d => d.providerId === o.id).length },
          { h: 'Lifecycle', render: o => <Badge>{o.status}</Badge> }
        ]}
        foot={
          <>
            <span>Showing <b className="tn">{list.length ? offset + 1 : 0}–{Math.min(offset + PAGE_SIZE, list.length)}</b> of <b className="tn">{list.length}</b></span>
            <span className="grow" />
            <Btn o size="s" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} aria-label="Previous page"><ChevronLeft size={18} className="dir-icon" aria-hidden="true" /></Btn>
            <span className="mono tn" aria-live="polite">{Math.floor(offset / PAGE_SIZE) + 1} / {Math.max(1, Math.ceil(list.length / PAGE_SIZE))}</span>
            <Btn o size="s" disabled={offset + PAGE_SIZE >= list.length} onClick={() => setOffset(offset + PAGE_SIZE)} aria-label="Next page"><ChevronRight size={18} className="dir-icon" aria-hidden="true" /></Btn>
          </>
        }
      />

      {open && (
        <Modal title="Create provider" onClose={() => setOpen(false)} wide>
          <form noValidate onSubmit={create} style={{ display: 'grid', gap: 14, gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))' }}>
            <label style={{ gridColumn: '1 / -1' }}>
              Legal name
              <input value={nf.name} onChange={e => setNf({ ...nf, name: e.target.value })} aria-invalid={!!err.name} placeholder="e.g. Fictiva Eye Centre" />
              {err.name && <span className="field-err" role="alert">{err.name}</span>}
            </label>
            <label>
              Type
              <select value={nf.category} onChange={e => setNf({ ...nf, category: e.target.value })}>
                {FACILITY_TYPES.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}
              </select>
            </label>
            <label>
              Ownership
              <select value={nf.ownership} onChange={e => setNf({ ...nf, ownership: e.target.value })}>
                {OWNERSHIP_CATEGORIES.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}
              </select>
            </label>
            <label>
              Governorate
              <select value={nf.governorate} onChange={e => setNf({ ...nf, governorate: e.target.value })}>
                {GOVERNORATES.map(g => <option key={g.id} value={g.name}>{g.name} ({g.nameAr})</option>)}
              </select>
            </label>
            <label>
              Phone <span className="helper">optional</span>
              <input type="tel" dir="ltr" value={nf.phone} onChange={e => setNf({ ...nf, phone: e.target.value })} placeholder="+20 2 …" />
            </label>
            <label style={{ gridColumn: '1 / -1' }}>
              Address
              <input value={nf.location} onChange={e => setNf({ ...nf, location: e.target.value })} aria-invalid={!!err.location} placeholder="Street, district, city" />
              {err.location && <span className="field-err" role="alert">{err.location}</span>}
            </label>
            <div className="dialog-actions" style={{ gridColumn: '1 / -1' }}>
              <Btn type="submit">Create provider</Btn>
              <Btn type="button" o onClick={() => setOpen(false)}>Cancel</Btn>
            </div>
          </form>
        </Modal>
      )}
    </Page>
  )
}

/* PA-03 · Provider detail — lifecycle chip, Activate / Suspend… (reason required), tabs, ledger. */
export function AdminOrg() {
  const { id } = useParams()
  const s = useDemo()
  const o = orgs(s).find(x => x.id === id)
  const [tab, setTab] = useState('details')
  const [activate, setActivate] = useState(false)
  const [suspend, setSuspend] = useState(null)
  const [ed, setEd] = useState(null)

  if (!o) {
    return (
      <div className="card">
        <EmptyState icon={<Building2 size={28} />} title="Provider not found" text="It may have been removed, or the link is wrong." action={<Btn to="/admin/providers">Back to providers</Btn>} />
      </div>
    )
  }

  const ds = doctors.filter(d => d.providerId === id)
  const us = usersOf(s, id)
  const active = o.status === 'Active'
  const own = OWNERSHIP_CATEGORIES.find(x => x.id === o.ownership)?.label || 'Private'

  return (
    <Page
      eyebrow="Platform admin · Provider"
      title={o.name}
      actions={
        <>
          <Badge>{o.status}</Badge>
          <Btn o onClick={() => setEd({ name: o.name, location: o.location || '', phone: o.phone || '' })}>Edit details</Btn>
          {active
            ? <Btn o variant="danger" onClick={() => setSuspend({ reason: '', err: '' })}>Suspend…</Btn>
            : <Btn onClick={() => setActivate(true)}><Check size={18} aria-hidden="true" />Activate</Btn>}
        </>
      }
    >
      <Crumbs items={[{ to: '/admin/providers', l: 'Providers' }, { l: o.name }]} />

      <Tabs
        label="Provider sections"
        tabs={[
          { id: 'details', label: 'Details' },
          { id: 'branches', label: 'Branches', count: o.branches?.length || 0 },
          { id: 'doctors', label: 'Doctors', count: ds.length },
          { id: 'users', label: 'Users', count: us.length },
          { id: 'activity', label: 'Activity' }
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === 'details' && (
        <>
          <div className="card raised" style={{ maxWidth: 760, padding: '6px 24px' }}>
            <dl className="kv" style={{ margin: 0 }}>
              <div><dt>Tenant key</dt><dd><bdi>{o.tenantId}</bdi></dd></div>
              <div><dt>Provider ID</dt><dd><bdi>{o.id}</bdi></dd></div>
              <div><dt>Type</dt><dd className="text">{catLabel(o.category)}</dd></div>
              <div><dt>Ownership</dt><dd className="text">{own}</dd></div>
              <div><dt>Address</dt><dd className="text">{o.location || '—'}</dd></div>
              <div><dt>Phone</dt><dd><bdi>{o.phone || '—'}</bdi></dd></div>
              <div><dt>Timezone</dt><dd>Africa/Cairo</dd></div>
              <div><dt>Branches</dt><dd>{o.branches?.length || 0}</dd></div>
              {o.suspendReason && o.status !== 'Active' && <div><dt>Suspension reason</dt><dd className="text">{o.suspendReason}</dd></div>}
            </dl>
          </div>
          {!active && (
            <Notice title="Activating sets the provider to verified and active">
              It then appears in patient search and booking.
            </Notice>
          )}
        </>
      )}

      {tab === 'branches' && (
        <Table rows={o.branches || []} empty="No branches yet." cols={[{ h: 'Branch', k: 'name' }, { h: 'Branch ID', render: b => <span className="mono"><bdi>{b.id}</bdi></span> }]} />
      )}
      {tab === 'doctors' && (
        <Table
          rows={ds}
          empty="No doctors registered."
          cols={[
            { h: 'Doctor', render: d => <span style={{ display: 'grid' }}><b>{d.name}</b><span className="mu">{d.specialty}</span></span> },
            { h: 'Branch', k: 'branch' }
          ]}
        />
      )}
      {tab === 'users' && (
        <Table
          rows={us}
          empty="No user accounts for this provider."
          emptyAction={<Btn o size="s" to={'/admin/users?org=' + id}>Open users</Btn>}
          cols={[
            { h: 'User', render: u => <span style={{ display: 'grid' }}><b>{u.name}</b><span className="mu mono"><bdi>{u.email}</bdi></span></span> },
            { h: 'Role', k: 'role' },
            { h: 'Status', render: u => <Badge>{u.status}</Badge> }
          ]}
        />
      )}
      {tab === 'activity' && (
        <Table rows={auditRows(s).filter(a => a.resource === id)} empty="No audit events for this provider yet." cols={acols} />
      )}

      {activate && (
        <Confirm
          title={`Activate ${o.name}?`}
          text="The provider becomes active and appears in patient search. This change is recorded in the audit log."
          yes="Activate"
          onNo={() => setActivate(false)}
          onYes={() => { s.setOrgStatus(id, 'Active'); setActivate(false) }}
        />
      )}

      {suspend && (
        <Modal title={`Suspend ${o.name}?`} onClose={() => setSuspend(null)}>
          <form
            noValidate
            style={{ display: 'grid', gap: 14 }}
            onSubmit={e => {
              e.preventDefault()
              if (!suspend.reason.trim()) { setSuspend({ ...suspend, err: 'Enter a reason for the suspension' }); return }
              s.suspendOrg(id, suspend.reason.trim())
              setSuspend(null)
            }}
          >
            <p className="mu" style={{ fontSize: 14.5, lineHeight: 1.65 }}>
              Suspended providers are hidden from patient search and booking. Staff sign-in is blocked until the provider is activated again.
            </p>
            <label>
              Reason
              <textarea value={suspend.reason} onChange={e => setSuspend({ reason: e.target.value, err: '' })} aria-invalid={!!suspend.err} />
              {suspend.err && <span className="field-err" role="alert">{suspend.err}</span>}
            </label>
            <div className="dialog-actions">
              <Btn type="submit" variant="danger">Suspend provider</Btn>
              <Btn type="button" o onClick={() => setSuspend(null)}>Cancel</Btn>
            </div>
          </form>
        </Modal>
      )}

      {ed && (
        <Modal title="Edit provider details" onClose={() => setEd(null)}>
          <form
            noValidate
            style={{ display: 'grid', gap: 14 }}
            onSubmit={e => {
              e.preventDefault()
              if (!ed.name.trim()) { setEd({ ...ed, err: 'Enter the provider’s legal name' }); return }
              const { err, ...patch } = ed
              s.editOrg(id, patch)
              setEd(null)
            }}
          >
            <label>
              Legal name
              <input value={ed.name} onChange={e => setEd({ ...ed, name: e.target.value, err: '' })} aria-invalid={!!ed.err} />
              {ed.err && <span className="field-err" role="alert">{ed.err}</span>}
            </label>
            <label>
              Address
              <input value={ed.location} onChange={e => setEd({ ...ed, location: e.target.value })} />
            </label>
            <label>
              Phone
              <input type="tel" dir="ltr" value={ed.phone} onChange={e => setEd({ ...ed, phone: e.target.value })} />
            </label>
            <div className="dialog-actions">
              <Btn type="submit">Save changes</Btn>
              <Btn type="button" o onClick={() => setEd(null)}>Cancel</Btn>
            </div>
          </form>
        </Modal>
      )}
    </Page>
  )
}

export function AdminUsers() {
  const s = useDemo()
  const [sp] = useSearchParams()
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const [org, setOrg] = useState(sp.get('org') || '')

  const rows = s.users.filter(
    u =>
      (!role || u.role === role) &&
      (!org || u.orgId === org) &&
      (u.name + u.email).toLowerCase().includes(q.toLowerCase())
  )

  return (
    <Page eyebrow="Platform admin · Accounts" title="Users" sub="Accounts, roles and the provider each account belongs to.">
      <div className="card filters">
        <label>
          Search
          <span className="field-box">
            <Search size={18} className="lead" aria-hidden="true" />
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Name or e-mail" />
          </span>
        </label>
        <label>
          Role
          <select value={role} onChange={e => setRole(e.target.value)}>
            <option value="">All roles</option>
            {roles.map(r => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </label>
        <label>
          Provider
          <select value={org} onChange={e => setOrg(e.target.value)}>
            <option value="">All providers</option>
            {orgs(s).map(o => (
              <option key={o.id} value={o.id}>{o.name}</option>
            ))}
          </select>
        </label>
      </div>

      <Table
        rows={rows}
        empty="No user accounts match your filters."
        cols={[
          {
            h: 'User',
            render: u => (
              <span style={{ display: 'grid' }}>
                <b>{u.name}</b>
                <span className="mu mono"><bdi>{u.email}</bdi></span>
              </span>
            )
          },
          {
            h: 'Role',
            render: u => (
              <select
                aria-label={'Role for ' + u.name}
                value={u.role}
                onChange={e => s.setUserRole(u.id, e.target.value)}
                style={{ minHeight: 40, fontSize: 14, width: 'auto', minWidth: 170 }}
              >
                {roles.map(r => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            )
          },
          {
            h: 'Provider',
            render: u => byId(orgs(s), u.orgId)?.name || <span className="mu">Platform</span>
          },
          {
            h: 'Status',
            render: u => (
              <Badge className={u.status === 'Active' ? 'badge success' : 'badge err'}>
                {u.status}
              </Badge>
            )
          },
          {
            h: 'Actions',
            render: u => (
              <Btn
                o
                size="s"
                variant={u.status === 'Active' ? 'danger' : undefined}
                onClick={() =>
                  s.setUserStatus(u.id, u.status === 'Active' ? 'Suspended' : 'Active')
                }
              >
                {u.status === 'Active' ? 'Suspend' : 'Activate'}
              </Btn>
            )
          }
        ]}
      />
    </Page>
  )
}

export function AdminRoles() {
  const s = useDemo()
  const [selectedRole, setSelectedRole] = useState(roles[1])
  const [grants, setGrants] = useState(defaultGrants)

  const togglePermission = perm => {
    setGrants(prev => ({
      ...prev,
      [selectedRole]: (prev[selectedRole] || []).includes(perm)
        ? prev[selectedRole].filter(p => p !== perm)
        : [...(prev[selectedRole] || []), perm]
    }))
    s.logEvent('RBAC permission modified: ' + perm, selectedRole)
  }

  const roleUsers = s.users.filter(u => u.role === selectedRole)

  return (
    <Page
      eyebrow="Platform admin · Access"
      title="Roles & permissions"
      sub="What each of the six roles can do."
    >
      <ScopeNote title="Demo-only permission editing">
        Permissions are enforced by the backend from the staff token. Changes here update this demo's local matrix and the audit log only.
      </ScopeNote>

      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 260px), 1fr))' }}>
        {/* Roles List */}
        <div className="card" style={{ display: 'grid', gap: 8 }}>
          {roles.map(r => (
            <button
              key={r}
              className={'opt' + (r === selectedRole ? ' sel' : '')}
              onClick={() => setSelectedRole(r)}
            >
              <b>{r}</b>
              <div className="mu" style={{ fontSize: 12 }}>
                {s.users.filter(u => u.role === r).length} active users
              </div>
            </button>
          ))}
        </div>

        {/* Permissions Checkbox Matrix */}
        <div className="card" style={{ display: 'grid', gap: 14 }}>
          <h3>Permissions · {selectedRole}</h3>
          <div style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))' }}>
            {permissions.map(p => {
              const checked = (grants[selectedRole] || []).includes(p)
              return (
                <label
                  key={p}
                  style={{
                    display: 'flex',
                    gap: 10,
                    alignItems: 'center',
                    padding: '8px 12px',
                    border: '1px solid var(--line)',
                    borderRadius: 12,
                    minHeight: 48,
                    borderColor: checked ? 'var(--selected-border)' : 'var(--border-subtle)',
                    background: checked ? 'var(--selected-bg)' : 'var(--surface)',
                    cursor: 'pointer'
                  }}
                >
                  <input
                    style={{ width: 'auto' }}
                    type="checkbox"
                    checked={checked}
                    onChange={() => togglePermission(p)}
                  />
                  <span className="mono" style={{ fontSize: 13, fontWeight: checked ? 600 : 400 }}>{p}</span>
                </label>
              )
            })}
          </div>
        </div>
      </div>

      <div className="section-head"><h2>Users with this role</h2></div>
      <Table
        rows={roleUsers}
        empty="No users currently assigned to this role."
        cols={[
          { h: 'User', k: 'name' },
          { h: 'E-mail', render: u => <span className="mono"><bdi>{u.email}</bdi></span> },
          { h: 'Provider', render: u => byId(orgs(s), u.orgId)?.name || <span className="mu">Platform</span> },
          { h: 'Status', render: u => <Badge>{u.status}</Badge> }
        ]}
      />
    </Page>
  )
}

export function AdminAudit() {
  const s = useDemo()
  const [q, setQ] = useState('')
  const [r, setR] = useState('')

  const rows = auditRows(s).filter(
    a =>
      (!r || a.result === r) &&
      (a.action + a.user + a.resource + a.role).toLowerCase().includes(q.toLowerCase())
  )

  return (
    <Page
      eyebrow="Platform admin · Compliance"
      title="Audit log"
      sub="Sign-in, booking, clinical-review and administration events, newest first."
    >
      <div className="card filters">
        <label>
          Search
          <span className="field-box">
            <Search size={18} className="lead" aria-hidden="true" />
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Actor, action or resource" />
          </span>
        </label>
        <label>
          Result
          <select value={r} onChange={e => setR(e.target.value)}>
            <option value="">All results</option>
            <option>Success</option>
            <option>Blocked</option>
          </select>
        </label>
      </div>

      <Table cols={acols} rows={rows} empty="No audit events match these filters." foot={<span>Showing <b className="tn">{rows.length}</b> events</span>} />
    </Page>
  )
}

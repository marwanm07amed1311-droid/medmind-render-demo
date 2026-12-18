// Connectivity check for a running MedMind backend. Run it before opening the frontend:
//
//   MM_BASE=http://127.0.0.1:8000/api/v1 MM_TENANT=clinic-001 \
//   MM_EMAIL=you@example.com MM_PASSWORD=... node scripts/smoke-live.mjs
//
// It checks, in order: staff login, /auth/me, /providers/current, /doctors, /branches,
// and the refresh exchange. Nothing is written to the database.

const BASE = (process.env.MM_BASE || 'http://127.0.0.1:8000/api/v1').replace(/\/+$/, '')
const TENANT = process.env.MM_TENANT || ''
const EMAIL = process.env.MM_EMAIL || ''
const PASSWORD = process.env.MM_PASSWORD || ''

let failed = 0
const step = async (name, fn) => {
  try {
    const out = await fn()
    console.log('OK   ' + name + (out ? '  ' + out : ''))
  } catch (e) {
    failed++
    console.log('FAIL ' + name + '  ' + e.message)
  }
}

const call = async (method, path, { token, body, tenant = true } = {}) => {
  const headers = { Accept: 'application/json' }
  if (body) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = 'Bearer ' + token
  if (tenant && TENANT) headers['X-Tenant-ID'] = TENANT
  const res = await fetch(BASE + path, { method, headers, body: body ? JSON.stringify(body) : undefined })
  const text = await res.text()
  let json = null
  try {
    json = text ? JSON.parse(text) : null
  } catch {
    json = text
  }
  if (!res.ok) {
    const detail = json && json.detail ? (typeof json.detail === 'string' ? json.detail : JSON.stringify(json.detail)) : text
    throw new Error(`HTTP ${res.status} ${detail}`)
  }
  return json
}

console.log('Base: ' + BASE + '   Tenant: ' + (TENANT || '(none)') + '\n')

if (!EMAIL || !PASSWORD) {
  console.log('Set MM_EMAIL and MM_PASSWORD to a real staff account, then run again.')
  process.exit(2)
}

let tokens = null
await step('POST /auth/login', async () => {
  tokens = await call('POST', '/auth/login', { body: { email: EMAIL, password: PASSWORD } })
  if (tokens.mfaEnrollmentRequired || tokens.mfaVerified === false) {
    throw new Error('account needs MFA; the frontend has no MFA screen yet')
  }
  return 'role=' + tokens.role + ' provider=' + tokens.providerId
})

if (tokens) {
  await step('GET /auth/me', async () => {
    const me = await call('GET', '/auth/me', { token: tokens.accessToken })
    return 'role=' + me.role + ' doctor=' + (me.doctorId || '-')
  })
  await step('GET /providers/current (tenant header)', async () => {
    const p = await call('GET', '/providers/current', { token: tokens.accessToken })
    return p.name + ' / ' + p.tenantKey
  })
  await step('GET /doctors', async () => {
    const d = await call('GET', '/doctors', { token: tokens.accessToken })
    return (Array.isArray(d) ? d.length : 0) + ' doctors'
  })
  await step('GET /branches', async () => {
    const b = await call('GET', '/branches', { token: tokens.accessToken })
    return (Array.isArray(b) ? b.length : 0) + ' branches'
  })
  await step('POST /auth/refresh (rotating)', async () => {
    const r = await call('POST', '/auth/refresh', { body: { refresh_token: tokens.refreshToken }, tenant: false })
    return r.accessToken ? 'new access token issued' : 'no token in response'
  })
}

await step('GET /public/providers (no auth)', async () => {
  const p = await call('GET', '/public/providers', { tenant: false })
  return (Array.isArray(p) ? p.length : 0) + ' public providers'
})

console.log(failed ? `\n${failed} check(s) failed` : '\nAll checks passed')
process.exit(failed ? 1 : 0)

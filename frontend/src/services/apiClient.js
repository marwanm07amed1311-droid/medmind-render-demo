// MedMind API Client Adapter
// Handles communication with the FastAPI backend when VITE_USE_MOCK=false.
//
// One place owns:
//   - the access/refresh token pair (stored where it is read: localStorage)
//   - the multi-tenant routing header (X-Tenant-ID)
//   - request timeouts (AbortController)
//   - 401 handling: one single-flight refresh, then retry; a failed refresh ends the session
//   - Idempotency-Key on the booking-type writes
//   - error surfacing: the API's { detail } body becomes the Error message
//   - the single snake_case <-> camelCase mapping layer every service relies on
//
// The backend contract is the FastAPI schema in openapi.json. Paths below are relative to the
// API root (…/api/v1), which is what VITE_API_BASE_URL points at.

// import.meta.env is undefined outside Vite (for example when the test suite imports this module).
const ENV = import.meta.env || {}

// Boolean flag from an environment string. Demo mode is the fallback for anything unrecognised,
// so a deployment that mistypes the value stays on the demo instead of half-wiring itself.
const flag = (value, fallback) => {
  if (value === undefined || value === null || value === '') return fallback
  const v = String(value).trim().toLowerCase()
  if (['false', '0', 'no', 'off'].includes(v)) return false
  if (['true', '1', 'yes', 'on'].includes(v)) return true
  return fallback
}

export const USE_MOCK = flag(ENV.VITE_USE_MOCK, true)

const trimBase = url => String(url || '').trim().replace(/\/+$/, '')

// VITE_API_BASE_URL may be given with or without the /api/v1 suffix. One shape reaches the services.
const normalizeBase = url => {
  const base = trimBase(url)
  if (!base) return ''
  return /\/api\/v1$/i.test(base) ? base : base + '/api/v1'
}

const ORIGIN =
  typeof window !== 'undefined' && window.location ? window.location.origin : 'http://localhost:5173'

// Local FastAPI default from the integration answers. A production build without a configured base
// calls the origin that served the page, never the visitor's own machine.
export const DEFAULT_API_BASE = 'http://127.0.0.1:8000/api/v1'
const CONFIGURED_BASE = normalizeBase(ENV.VITE_API_BASE_URL)
export const API_BASE = CONFIGURED_BASE || (ENV.PROD ? ORIGIN + '/api/v1' : DEFAULT_API_BASE)
export const API_BASE_CONFIGURED = Boolean(CONFIGURED_BASE)

// Tenant routing header. Every provider-scoped route needs it, including staff login.
export const TENANT_HEADER = (ENV.VITE_TENANT_HEADER || 'X-Tenant-ID').trim()
let tenantId = (ENV.VITE_TENANT_ID || '').trim()
export const getTenantId = () => tenantId
export const setTenantId = value => {
  tenantId = String(value || '').trim()
}

export const REQUEST_TIMEOUT_MS = 15000

if (!USE_MOCK && typeof console !== 'undefined') {
  if (!API_BASE_CONFIGURED) {
    console.warn('[MedMind] VITE_USE_MOCK is off but VITE_API_BASE_URL is not set. API calls go to ' + API_BASE)
  }
  if (!tenantId) {
    console.warn('[MedMind] No VITE_TENANT_ID set. Provider-scoped routes will fail with 403 STAFF_TENANT_MISMATCH.')
  }
}

export const TOKEN_KEY = 'medmind_token'
export const REFRESH_KEY = 'medmind_refresh_token'
export const SESSION_KIND_KEY = 'medmind_session_kind'

const hasStorage = () => typeof localStorage !== 'undefined'

const readKey = key => {
  try {
    return hasStorage() ? localStorage.getItem(key) : null
  } catch {
    return null
  }
}

const writeKey = (key, value) => {
  try {
    if (!hasStorage()) return
    if (value) localStorage.setItem(key, value)
    else localStorage.removeItem(key)
  } catch {
    // Private-mode / quota failures must never break a login.
  }
}

// The token lives in localStorage so every caller reads the same value that login wrote.
export const getToken = () => readKey(TOKEN_KEY)
export const setToken = token => writeKey(TOKEN_KEY, token)

export const getRefreshToken = () => readKey(REFRESH_KEY)
export const setRefreshToken = token => writeKey(REFRESH_KEY, token)

// 'staff' uses /auth/refresh, 'patient' uses /patient-auth/refresh.
export const getSessionKind = () => readKey(SESSION_KIND_KEY) || 'staff'
export const setSessionKind = kind => writeKey(SESSION_KIND_KEY, kind)

export const setSession = ({ accessToken, refreshToken, kind = 'staff' }) => {
  setToken(accessToken || null)
  setRefreshToken(refreshToken || null)
  setSessionKind(kind)
}

export const clearSession = () => {
  setToken(null)
  setRefreshToken(null)
  writeKey(SESSION_KIND_KEY, null)
}

let unauthorizedHandler = null
// Registered by the session owner (context/DemoContext.jsx): logs out and redirects to /login.
export const setUnauthorizedHandler = fn => {
  unauthorizedHandler = typeof fn === 'function' ? fn : null
}

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, body = null, code = 'http' } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.body = body
    this.code = code
  }
}

// ---------------------------------------------------------------------------
// Key mapping: the API speaks snake_case, the UI speaks camelCase.
// Services call the api* helpers and get camelCase back; request bodies are
// converted back to snake_case on the way out.
// ---------------------------------------------------------------------------

export const toCamel = key => key.replace(/_([a-z0-9])/g, (_, c) => c.toUpperCase())
export const toSnake = key =>
  key
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .replace(/^_/, '')
    .toLowerCase()

const mapKeys = (value, fn) => {
  if (Array.isArray(value)) return value.map(v => mapKeys(v, fn))
  if (value && typeof value === 'object' && !(value instanceof Date) && !(typeof FormData !== 'undefined' && value instanceof FormData)) {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [fn(k), mapKeys(v, fn)]))
  }
  return value
}

export const camelize = value => mapKeys(value, toCamel)
export const snakeize = value => mapKeys(value, toSnake)

// ---------------------------------------------------------------------------
// Headers
// ---------------------------------------------------------------------------

const isFormData = body => typeof FormData !== 'undefined' && body instanceof FormData

export const getHeaders = ({ json = true, idempotencyKey = null, tenant = true } = {}) => {
  const headers = { Accept: 'application/json' }
  if (json) headers['Content-Type'] = 'application/json'
  const token = getToken()
  if (token) headers['Authorization'] = `Bearer ${token}`
  if (tenant && tenantId) headers[TENANT_HEADER] = tenantId
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey
  return headers
}

// A fresh key per booking write. Reusing a key on a retry is what makes the write idempotent,
// so callers mint one key and hand it to every attempt of the same request.
export const newIdempotencyKey = () => {
  try {
    if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  } catch {
    // fall through to the timestamp form
  }
  return `mm-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`
}

// ---------------------------------------------------------------------------
// Errors
// ---------------------------------------------------------------------------

const detailToMessage = detail => {
  if (!detail) return null
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map(d => (d && typeof d === 'object' ? d.msg || d.message || JSON.stringify(d) : String(d)))
      .filter(Boolean)
      .join('; ')
  }
  if (typeof detail === 'object') return detail.message || detail.code || JSON.stringify(detail)
  return String(detail)
}

async function buildError(response, method, path) {
  let body = null
  try {
    body = await response.json()
  } catch {
    // Non-JSON error body (proxy page, empty 502...): fall back to the status line.
  }
  const detail = body && typeof body === 'object' ? body.detail ?? body.message ?? body.error ?? null : null
  const message = detailToMessage(detail) || `${method} ${path} failed with status ${response.status}`
  const unauthorized = response.status === 401 || response.status === 403
  return new ApiError(message, {
    status: response.status,
    detail,
    body,
    code: unauthorized ? 'unauthorized' : 'http'
  })
}

// ---------------------------------------------------------------------------
// Refresh (single flight: concurrent 401s share one refresh call)
// ---------------------------------------------------------------------------

let refreshInFlight = null

const refreshPath = () => (getSessionKind() === 'patient' ? '/patient-auth/refresh' : '/auth/refresh')

const doRefresh = async () => {
  const refreshToken = getRefreshToken()
  if (!refreshToken) throw new ApiError('No refresh token', { status: 401, code: 'unauthorized' })
  const response = await fetch(API_BASE + refreshPath(), {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refreshToken })
  })
  if (!response.ok) throw await buildError(response, 'POST', refreshPath())
  const data = camelize(await response.json())
  // Refresh tokens rotate: the old one is dead after this call.
  setToken(data.accessToken || null)
  if (data.refreshToken) setRefreshToken(data.refreshToken)
  return data
}

export const refreshSession = () => {
  if (!refreshInFlight) {
    refreshInFlight = doRefresh().finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}

const endSession = error => {
  clearSession()
  if (unauthorizedHandler) {
    try {
      unauthorizedHandler(error, error && error.status)
    } catch {
      // The handler owns its own failures; the caller still gets the ApiError.
    }
  }
}

// ---------------------------------------------------------------------------
// Request core
// ---------------------------------------------------------------------------

const AUTH_PATHS = ['/auth/login', '/auth/refresh', '/patient-auth/login', '/patient-auth/refresh', '/patient-auth/verify']

async function send(method, path, { body, params, timeoutMs = REQUEST_TIMEOUT_MS, signal, idempotencyKey, tenant } = {}) {
  const url = new URL(API_BASE + (path.startsWith('/') ? path : '/' + path))
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(toSnake(k), v)
    })
  }

  const form = isFormData(body)
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null
  let timedOut = false
  const timer = controller
    ? setTimeout(() => {
        timedOut = true
        controller.abort()
      }, timeoutMs)
    : null

  if (controller && signal) {
    if (signal.aborted) controller.abort()
    else signal.addEventListener('abort', () => controller.abort(), { once: true })
  }

  try {
    return await fetch(url.toString(), {
      method,
      headers: getHeaders({ json: !form, idempotencyKey, tenant }),
      body: body === undefined ? undefined : form ? body : JSON.stringify(snakeize(body)),
      signal: controller ? controller.signal : undefined
    })
  } catch (error) {
    if (timedOut) {
      throw new ApiError(`${method} ${path} timed out after ${timeoutMs} ms`, { code: 'timeout' })
    }
    if (error && error.name === 'AbortError') {
      throw new ApiError(`${method} ${path} was cancelled`, { code: 'aborted' })
    }
    throw new ApiError(`${method} ${path} could not reach the server (${(error && error.message) || 'network error'})`, {
      code: 'network'
    })
  } finally {
    if (timer) clearTimeout(timer)
  }
}

async function parseResponse(response, method, path) {
  if (!response.ok) throw await buildError(response, method, path)
  if (response.status === 204) return null
  const text = await response.text()
  if (!text) return null
  try {
    return camelize(JSON.parse(text))
  } catch {
    return text
  }
}

async function request(method, path, options = {}) {
  let response = await send(method, path, options)
  let refreshed = false

  // One refresh, one retry. Auth endpoints never refresh themselves.
  if (response.status === 401 && getRefreshToken() && !AUTH_PATHS.includes(path)) {
    try {
      await refreshSession()
      refreshed = true
      response = await send(method, path, options)
    } catch (refreshError) {
      const error = await buildError(response, method, path)
      endSession(error)
      throw error
    }
  }

  if (response.status === 401 || response.status === 403) {
    const error = await buildError(response, method, path)
    // A 403 is a tenant/permission refusal, not an expired session: keep the session, surface it.
    // A 401 straight after a successful refresh means the endpoint is not open to this principal,
    // not that the session died, so it must not sign the user out either.
    if (response.status === 401 && !refreshed) endSession(error)
    throw error
  }

  return parseResponse(response, method, path)
}

// ---------------------------------------------------------------------------
// Verbs
// ---------------------------------------------------------------------------

export const apiGet = (path, params = {}, options = {}) => request('GET', path, { ...options, params })
export const apiPost = (path, body = {}, options = {}) => request('POST', path, { ...options, body })
export const apiPut = (path, body = {}, options = {}) => request('PUT', path, { ...options, body })
export const apiPatch = (path, body = {}, options = {}) => request('PATCH', path, { ...options, body })
export const apiDelete = (path, options = {}) => request('DELETE', path, options)

// Multipart uploads bypass the JSON body mapping and let the browser set the boundary.
export const apiUpload = (path, formData, options = {}) => request('POST', path, { ...options, body: formData })

export const delay = (val, ms = 250) => new Promise(res => setTimeout(() => res(val), ms))

// MedMind Authentication Service Adapter
//
// Demo mode: the seeded demo accounts in data/mockAdmin.js, no network.
// Live mode: the FastAPI contract from openapi.json.
//   POST /auth/login              (staff: email + password, X-Tenant-ID required)
//   POST /auth/refresh            (staff token rotation)
//   POST /auth/logout             (204)
//   GET  /auth/me                 (user_id, membership_id, provider_id, role, doctor_id)
//   POST /patient-auth/login      (national_id + password)
//   POST /patient-auth/refresh
//   POST /patient-auth/logout
//   GET  /patients/me             (patient identity for the session)
//
// Staff and patient sessions are separate token families on the backend, so the client stores
// which one is active and refreshes against the matching endpoint (services/apiClient.js).

import {
  apiGet,
  apiPost,
  setSession,
  clearSession,
  getToken,
  getSessionKind,
  USE_MOCK,
  delay
} from './apiClient.js'
import { DEMO_ACCOUNTS } from '../data/mockAdmin.js'

// Backend role -> the portal the frontend routes to.
const ROLE_TO_KEY = {
  doctor: 'doctor',
  receptionist: 'reception',
  lab_staff: 'lab',
  provider_admin: 'provider',
  platform_admin: 'admin',
  super_admin: 'admin',
  admin: 'admin'
}

const ROLE_LABEL = {
  doctor: 'Doctor',
  reception: 'Receptionist',
  lab: 'Laboratory Staff',
  provider: 'Provider Admin',
  admin: 'Platform Admin',
  patient: 'Patient'
}

const initials = name =>
  String(name || '')
    .split(/\s+/)
    .filter(Boolean)
    .map(x => x[0])
    .join('')
    .slice(0, 2)
    .toUpperCase() || 'MM'

// The session user shape the UI reads its identity from (hooks/useCurrentUser.js).
// Accepts either casing because the API may still answer in snake_case.
export const sessionUser = user => {
  if (!user) return null
  return {
    ...user,
    patientId: user.patientId ?? user.patient_id ?? null,
    staffId: user.staffId ?? user.staff_id ?? null,
    orgId: user.orgId ?? user.org_id ?? null
  }
}

const buildStaffUser = ({ email, me, providerName, doctorName }) => {
  const roleKey = ROLE_TO_KEY[me.role] || 'provider'
  const name = doctorName || providerName || email || 'Staff user'
  return sessionUser({
    roleKey,
    role: ROLE_LABEL[roleKey] || me.role,
    backendRole: me.role,
    name,
    email,
    patientId: null,
    // doctor_id is the doctor record the clinical screens open; membership_id identifies the staff row.
    staffId: me.doctorId || null,
    orgId: me.providerId || null,
    userId: me.userId || null,
    membershipId: me.membershipId || null,
    providerName: providerName || '',
    avatar: initials(name)
  })
}

// Best-effort display name: the provider name, and for a doctor their own record. Neither is part of
// the login response, and a missing name must never block a sign-in.
const resolveDisplay = async me => {
  let providerName = ''
  let doctorName = ''
  try {
    const provider = await apiGet('/providers/current')
    providerName = provider && provider.name ? provider.name : ''
  } catch {
    // The tenant header may not be set yet; the session still works without a display name.
  }
  if (me.doctorId) {
    try {
      const doctors = await apiGet('/doctors')
      const own = Array.isArray(doctors) ? doctors.find(d => d.id === me.doctorId) : null
      if (own) doctorName = own.fullNameEn || own.fullNameAr || ''
    } catch {
      // Same: display only.
    }
  }
  return { providerName, doctorName }
}

const mfaMessage = error => {
  const code = error && error.detail && typeof error.detail === 'object' ? error.detail.code : null
  if (code === 'MFA_REQUIRED') {
    return 'This account requires an authenticator code (MFA). This frontend has no MFA screen yet, so the sign-in cannot continue here.'
  }
  return null
}

// ---------------------------------------------------------------------------
// Live sign-in
// ---------------------------------------------------------------------------

export async function loginStaff(email, password) {
  const res = await apiPost('/auth/login', { email, password })
  if (res.mfaEnrollmentRequired || res.mfaVerified === false) {
    // The API answered but the session is not usable until MFA is done.
    if (!res.accessToken) {
      throw new Error(
        'This account requires MFA enrolment before it can sign in. This frontend has no MFA screen yet.'
      )
    }
  }
  setSession({ accessToken: res.accessToken, refreshToken: res.refreshToken, kind: 'staff' })
  const me = await apiGet('/auth/me')
  const display = await resolveDisplay(me)
  return buildStaffUser({ email, me, ...display })
}

export async function loginPatient(nationalId, password) {
  const res = await apiPost('/patient-auth/login', { nationalId, password })
  setSession({ accessToken: res.accessToken, refreshToken: res.refreshToken, kind: 'patient' })
  const me = await apiGet('/patients/me')
  const name = me.displayName || me.displayNameEn || 'Patient'
  return sessionUser({
    roleKey: 'patient',
    role: 'Patient',
    backendRole: 'patient',
    name,
    email: '',
    patientId: me.patientId || null,
    staffId: null,
    orgId: null,
    identityState: me.identityState || '',
    maskedNationalId: me.maskedNationalId || '',
    avatar: initials(name)
  })
}

const looksLikeNationalId = value => /^\d{14}$/.test(String(value || '').trim())

// One entry point for the sign-in form: a 14-digit identifier is a patient national ID,
// anything else is a staff e-mail.
export async function login(identifier, password) {
  if (USE_MOCK) {
    await delay(null, 300)
    const user = DEMO_ACCOUNTS.find(a => a.email.toLowerCase() === String(identifier).trim().toLowerCase())
    if (!user) throw new Error('Invalid email or account does not exist')
    setSession({ accessToken: `mock-jwt-${user.roleKey}-${Date.now()}`, kind: 'staff' })
    return { user: sessionUser(user) }
  }
  try {
    const user = looksLikeNationalId(identifier)
      ? await loginPatient(String(identifier).trim(), password)
      : await loginStaff(String(identifier).trim(), password)
    return { user }
  } catch (error) {
    const mfa = mfaMessage(error)
    if (mfa) throw new Error(mfa)
    throw error
  }
}

// Rebuilds the session user from a stored token, for a page reload. Staff and patient tokens are
// different families, so the active kind decides which endpoint answers.
export async function restoreSession() {
  if (USE_MOCK) return null
  if (!getToken()) return null
  if (getSessionKind() === 'patient') {
    const me = await apiGet('/patients/me')
    const name = me.displayName || me.displayNameEn || 'Patient'
    return sessionUser({
      roleKey: 'patient',
      role: 'Patient',
      backendRole: 'patient',
      name,
      email: '',
      patientId: me.patientId || null,
      staffId: null,
      orgId: null,
      identityState: me.identityState || '',
      maskedNationalId: me.maskedNationalId || '',
      avatar: initials(name)
    })
  }
  const me = await apiGet('/auth/me')
  const display = await resolveDisplay(me)
  return buildStaffUser({ email: '', me, ...display })
}

export async function getCurrentUser() {
  if (USE_MOCK) return sessionUser(DEMO_ACCOUNTS[0])
  if (!getToken()) return null
  const me = await apiGet('/auth/me')
  return sessionUser({
    roleKey: ROLE_TO_KEY[me.role] || 'provider',
    role: ROLE_LABEL[ROLE_TO_KEY[me.role] || 'provider'] || me.role,
    backendRole: me.role,
    name: me.role,
    email: '',
    patientId: null,
    staffId: me.doctorId || null,
    orgId: me.providerId || null,
    userId: me.userId || null,
    membershipId: me.membershipId || null
  })
}

export async function logout() {
  if (!USE_MOCK && getToken()) {
    try {
      await apiPost(getSessionKind() === 'patient' ? '/patient-auth/logout' : '/auth/logout', {})
    } catch {
      // A failed server-side logout must still end the local session.
    }
  }
  clearSession()
  return { status: 'signed-out' }
}

// Registration is still demo-only: the backend flow is register -> SMS code -> verify -> login,
// and the register form collects a different set of fields (see DEPLOY.md).
export async function register(formData) {
  if (USE_MOCK) {
    await delay(null, 400)
    return {
      status: 'success',
      patientId: 'P-' + Math.floor(1000 + Math.random() * 9000),
      message: 'Patient registered successfully in demo mode'
    }
  }
  throw new Error('Self-registration is not wired yet: the backend needs a phone verification step this form does not collect.')
}

export async function forgotPassword(email) {
  if (USE_MOCK) {
    await delay(null, 300)
    return { status: 'success', message: 'Reset token dispatched to ' + email }
  }
  return apiPost('/patient-auth/password-reset/request', { email })
}

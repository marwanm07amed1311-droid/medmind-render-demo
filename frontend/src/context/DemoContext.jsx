import { createContext, useContext, useEffect, useState } from 'react'
import { seedAppointments } from '../data/mockAppointments'
import { seedReports } from '../data/mockReports'
import { seedAvailability } from '../data/mockAvailability'
import { seedUsers, DEMO_ACCOUNTS, roles } from '../data/mockAdmin'
import { providers as initialProviders } from '../data/mockProviders'
import { patients as initialPatients } from '../data/mockPatients'
import { m, conflicts, freeSlots, TODAY } from '../utils/slots'
import { todayISO } from '../utils/dates'
import { DEMO_PATIENT_ID } from '../data/identity'
import { setToken, setUnauthorizedHandler, clearSession, getToken, USE_MOCK } from '../services/apiClient'
import { restoreSession, login as apiLogin, logout as apiLogout } from '../services/authService'
import { getMyProfile, listMyReports } from '../services/patientService'

// Bumped to v5: the seed is now anchored on the real current date, so a stored v4 snapshot
// (frozen on 2026-10-09) must not be reused.
const STORAGE_KEY = 'medmind-demo-v5'

const initialSeed = {
  // Day the demo state was seeded. Stored state from an earlier day is discarded so
  // "today's appointments" and the bookable dates stay true.
  seedDate: TODAY,
  appointments: seedAppointments,
  reports: seedReports,
  notes: [],
  audit: [
    { id: 1, time: '09:00', user: 'System', role: 'Platform', action: 'Platform initialized', resource: 'Core services', result: 'Success' }
  ],
  // Demo mode starts signed in as the demo patient. A live build starts signed out: the only
  // identity it may show is one the backend has authenticated.
  user: USE_MOCK ? DEMO_ACCOUNTS[0] : null,
  token: USE_MOCK ? 'mock-jwt-token-medmind-marwan-2026' : null,
  availability: seedAvailability,
  blocked: [],
  users: seedUsers,
  patients: initialPatients,
  customOrgs: [],
  orgEdits: {},
  lang: 'en' // 'en' (LTR) or 'ar' (RTL)
}

const Ctx = createContext(null)
export const useDemo = () => useContext(Ctx)

const log = (st, action, resource, result = 'Success') => ({
  ...st,
  audit: [
    {
      id: Date.now() + Math.random(),
      time: new Date().toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit' }),
      user: st.user?.name || 'Guest User',
      role: st.user?.role || 'Guest',
      action,
      resource: String(resource || '-'),
      result
    },
    ...st.audit
  ]
})

const ovl = (a, b) =>
  a.kind === b.kind &&
  a.doctorId === b.doctorId &&
  a.enabled &&
  b.enabled &&
  a.days.some(d => b.days.includes(d)) &&
  m(a.start) < m(b.end) &&
  m(b.start) < m(a.end)

const checkRule = (r, list, ignore) => {
  if (!r.days || !r.days.length) return 'Select at least one day'
  if (m(r.end) <= m(r.start)) return 'End time must be after start time'
  if (r.kind === 'work') {
    if (!(r.duration >= 10 && r.duration <= 120)) return 'Duration must be 10-120 minutes'
    if (m(r.end) - m(r.start) < r.duration) return 'Window is shorter than one appointment'
  }
  if (list.some(x => x.id !== ignore && ovl(x, r))) return 'Overlaps an existing ' + r.kind + ' rule'
  return null
}

export function DemoProvider({ children }) {
  const [s, setS] = useState(() => {
    try {
      const stored = localStorage.getItem(STORAGE_KEY)
      if (stored) {
        const parsed = JSON.parse(stored)
        if (parsed.seedDate === TODAY) {
          return { ...initialSeed, ...parsed }
        }
        // Seeded on another day: keep the language choice, refresh the demo data.
        console.info('MedMind demo data re-seeded for', TODAY)
        return { ...initialSeed, lang: parsed.lang === 'ar' ? 'ar' : 'en' }
      }
    } catch (e) {
      console.warn('Failed to load MedMind storage:', e)
    }
    return initialSeed
  })

  // Live mode only: rebuild the session from the stored token, then load the patient's own data.
  // Until this settles, the portals must not treat "no user yet" as "signed out".
  const [booting, setBooting] = useState(!USE_MOCK)
  const [liveError, setLiveError] = useState('')

  const hydratePatient = async user => {
    // The patient token can read the record and its reports, but the backend lists appointments
    // only through the staff route, so a patient session starts with an empty appointment list.
    const [profile, reports] = await Promise.all([getMyProfile(), listMyReports()])
    setS(st => ({ ...st, patients: [profile], reports, appointments: [] }))
  }

  useEffect(() => {
    if (USE_MOCK) return
    let alive = true
    const boot = async () => {
      if (!getToken()) {
        setBooting(false)
        return
      }
      try {
        const user = await restoreSession()
        if (!alive) return
        if (!user) {
          setBooting(false)
          return
        }
        setS(st => ({ ...st, user, token: getToken() }))
        if (user.roleKey === 'patient') await hydratePatient(user)
      } catch (e) {
        if (!alive) return
        setLiveError(e && e.message ? e.message : 'Could not reach the backend.')
        clearSession()
        setS(st => ({ ...st, user: null, token: null }))
      } finally {
        if (alive) setBooting(false)
      }
    }
    boot()
    return () => {
      alive = false
    }
  }, [])

  // The API client reads the token from localStorage; keep both in step.
  useEffect(() => {
    if (!USE_MOCK) return
    setToken(s.token)
  }, [s.token])

  // 401/403 from the API ends the session and sends the user back to the sign-in screen.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      setS(st => ({ ...st, user: null, token: null }))
      if (typeof window !== 'undefined') window.location.assign('/login?reason=session-expired')
    })
    return () => setUnauthorizedHandler(null)
  }, [])

  // Sync RTL / LTR document attributes when language changes
  useEffect(() => {
    const dir = s.lang === 'ar' ? 'rtl' : 'ltr'
    document.documentElement.dir = dir
    document.documentElement.lang = s.lang
  }, [s.lang])

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(s))
    } catch (e) {
      // Storage quota exceeded fallback: strip fileUrl data
      try {
        const stripped = {
          ...s,
          reports: s.reports.map(r => ({ ...r, fileUrl: '' }))
        }
        localStorage.setItem(STORAGE_KEY, JSON.stringify(stripped))
      } catch (err) {
        console.error('Storage quota error:', err)
      }
    }
  }, [s])

  const upd = (fn, action, res, result) => setS(st => log(fn(st), action, res, result))

  const tryChange = (next, action, res) => {
    const before = conflicts(s)
    const nw = conflicts({ ...s, ...next }).filter(x => !before.includes(x))
    if (nw.length) {
      return {
        ok: false,
        error: 'This would leave booked appointments without availability (' + nw.join(', ') + '). Reschedule or cancel them first.'
      }
    }
    setS(st => log({ ...st, ...next }, action, res))
    return { ok: true }
  }

  const api = {
    ...s,
    // True when the build talks to the real backend, so screens can label their data honestly.
    liveMode: !USE_MOCK,
    booting,
    liveError,

    // Language switcher
    toggleLang: () => {
      const next = s.lang === 'en' ? 'ar' : 'en'
      setS(st => ({ ...st, lang: next }))
    },
    setLang: lang => setS(st => ({ ...st, lang })),

    // Authentication methods
    loginWithRole: roleKey => {
      if (!USE_MOCK) {
        return { ok: false, error: 'The demo role shortcuts only work in demo mode. Sign in with a real account.' }
      }
      const found = DEMO_ACCOUNTS.find(a => a.roleKey === roleKey) || {
        roleKey,
        role: roleKey,
        name: 'User (' + roleKey + ')',
        email: `${roleKey}@demo.med`,
        avatar: roleKey.slice(0, 2).toUpperCase()
      }
      const token = `mock-jwt-token-${found.roleKey}-${Date.now()}`
      setToken(token)
      setS(st => log({
        ...st,
        user: found,
        token
      }, 'User login (demo role)', found.email))
      return found
    },

    loginWithCredentials: async (email, password) => {
      if (!USE_MOCK) {
        try {
          const res = await apiLogin(email, password)
          const user = res.user
          setS(st => ({ ...st, user, token: getToken() }))
          if (user.roleKey === 'patient') await hydratePatient(user)
          return { ok: true, user }
        } catch (e) {
          return { ok: false, error: e && e.message ? e.message : 'Sign-in failed.' }
        }
      }
      const found = DEMO_ACCOUNTS.find(a => a.email.toLowerCase() === email.trim().toLowerCase())
      if (!found) {
        return { ok: false, error: 'Invalid email address or account not found' }
      }
      if (password && password.length < 6) {
        return { ok: false, error: 'Password must be at least 6 characters' }
      }
      const token = `mock-jwt-token-${found.roleKey}-${Date.now()}`
      setToken(token)
      setS(st => log({
        ...st,
        user: found,
        token
      }, 'Authenticated with credentials', found.email))
      return { ok: true, user: found }
    },

    registerPatient: formData => {
      const newId = 'P-' + (1000 + s.patients.length + 1)
      const newPatient = {
        id: newId,
        name: formData.name,
        nationalId: formData.nationalId || '30101010100000',
        dob: formData.dob,
        gender: formData.gender,
        bloodType: formData.bloodType || 'Unknown',
        governorate: formData.governorate || 'Cairo',
        district: formData.district || 'Downtown',
        phone: formData.phone,
        email: formData.email,
        orgIds: ['pr1'],
        allergies: formData.allergies ? [formData.allergies] : ['None recorded'],
        conditions: formData.conditions ? [formData.conditions] : [],
        medications: [],
        insurance: {
          provider: 'Egyptian Universal Health Insurance',
          policyNumber: 'UHI-NEW-' + Math.floor(10000 + Math.random() * 90000),
          status: 'Active'
        },
        history: [{ date: todayISO(), text: 'Account registered on MedMind platform' }]
      }

      const userAccount = {
        roleKey: 'patient',
        role: 'Patient',
        name: formData.name,
        email: formData.email,
        nationalId: formData.nationalId,
        phone: formData.phone,
        // The new patient's own record, so the portal opens on their EHR, not a demo patient's.
        patientId: newId,
        staffId: null,
        orgId: null,
        avatar: formData.name.split(' ').map(x => x[0]).join('').slice(0, 2).toUpperCase()
      }

      const token = 'mock-jwt-token-patient-' + newId
      setToken(token)
      setS(st => log({
        ...st,
        patients: [...st.patients, newPatient],
        users: [...st.users, {
          id: 'U-' + (st.users.length + 1),
          name: formData.name,
          email: formData.email,
          role: 'Patient',
          orgId: null,
          status: 'Active',
          last: 'Just now'
        }],
        user: userAccount,
        token
      }, 'Patient self-registration', newId))

      return { ok: true, user: userAccount, patient: newPatient }
    },

    logout: () => {
      if (!USE_MOCK) {
        // Fire and forget: the local session ends immediately either way.
        apiLogout().catch(() => {})
        setS(st => ({ ...st, user: null, token: null }))
        return
      }
      setToken(null)
      setS(st => log({ ...st, user: null, token: null }, 'User logged out', 'Session terminated'))
    },

    updateUserProfile: updates => {
      setS(st => {
        const updatedUser = { ...st.user, ...updates }
        return log({ ...st, user: updatedUser }, 'Profile updated', st.user?.email)
      })
    },

    // Appointment Booking & Management
    book: a => {
      // Validate slot availability
      if (a.doctorId && a.date && a.time) {
        const available = freeSlots(s, a.doctorId, a.date)
        if (!available.includes(a.time)) {
          return null
        }
      }
      const n = s.appointments.length
      const id = 'APT-' + (20500 + n)
      const encounter = '#ENC-' + (1050 + n)
      const teleRoom = a.visit === 'Online' ? `room-medmind-tele-${id.toLowerCase()}` : null

      const newAppt = {
        ...a,
        id,
        encounter,
        patientId: a.patientId || s.user?.patientId || DEMO_PATIENT_ID,
        patientName: a.patientName || s.user?.name || 'Marwan Mohamed',
        status: 'Confirmed',
        teleconsultRoom: teleRoom,
        recordingConsent: a.visit === 'Online' ? 'Accepted' : null,
        recordingStatus: a.visit === 'Online' ? 'Ready' : null
      }

      upd(
        st => ({ ...st, appointments: [...st.appointments, newAppt] }),
        'Appointment created (13-stage booking)',
        id
      )
      return id
    },

    setStatus: (id, status) =>
      upd(
        st => ({
          ...st,
          appointments: st.appointments.map(a => (a.id === id ? { ...a, status } : a))
        }),
        'Appointment status changed to ' + status,
        id
      ),

    rescheduleAppointment: (id, newDate, newTime) =>
      upd(
        st => ({
          ...st,
          appointments: st.appointments.map(a =>
            a.id === id ? { ...a, date: newDate, time: newTime, status: 'Confirmed' } : a
          )
        }),
        'Appointment rescheduled',
        `${id} to ${newDate} ${newTime}`
      ),

    // Online Teleconsultation Suite
    updateRecordingConsent: (appointmentId, consentStatus) =>
      upd(
        st => ({
          ...st,
          appointments: st.appointments.map(a =>
            a.id === appointmentId ? { ...a, recordingConsent: consentStatus } : a
          )
        }),
        'Recording consent updated: ' + consentStatus,
        appointmentId
      ),

    setRecordingStatus: (appointmentId, recordingStatus) =>
      upd(
        st => ({
          ...st,
          appointments: st.appointments.map(a =>
            a.id === appointmentId ? { ...a, recordingStatus } : a
          )
        }),
        'Recording state changed to ' + recordingStatus,
        appointmentId
      ),

    // AI Clinical Documentation & Doctor Approval
    approveAIDraft: (reportId, doctorSignoff) => {
      upd(
        st => ({
          ...st,
          reports: st.reports.map(r =>
            r.id === reportId
              ? {
                  ...r,
                  status: 'Approved',
                  doctorApproval: {
                    approvedBy: doctorSignoff.name || 'Dr. Salma Hassan',
                    approvedAt: new Date().toISOString(),
                    digitalSignature: 'SIG-VERIFIED-' + Math.floor(100000 + Math.random() * 900000),
                    doctorNotes: doctorSignoff.notes || 'Approved following clinical review.'
                  }
                }
              : r
          )
        }),
        'AI Clinical Documentation Approved by Physician',
        reportId
      )
    },

    rejectAIDraft: (reportId, reason) => {
      upd(
        st => ({
          ...st,
          reports: st.reports.map(r =>
            r.id === reportId
              ? {
                  ...r,
                  status: 'Rejected',
                  rejectionReason: reason,
                  rejectedAt: new Date().toISOString()
                }
              : r
          )
        }),
        'AI Clinical Documentation Rejected',
        reportId,
        'Rejected'
      )
    },

    updateSOAPNote: (reportId, soapUpdates) => {
      upd(
        st => ({
          ...st,
          reports: st.reports.map(r =>
            r.id === reportId
              ? {
                  ...r,
                  soap: { ...r.soap, ...soapUpdates },
                  version: (r.version || 1) + 1,
                  status: 'Under Review'
                }
              : r
          )
        }),
        'SOAP Note Updated by Doctor',
        reportId
      )
    },

    // Lab & Reports
    setReportStatus: (id, status) =>
      upd(
        st => ({ ...st, reports: st.reports.map(r => (r.id === id ? { ...r, status } : r)) }),
        'Report status changed to ' + status,
        id
      ),

    updateReport: (id, patch, action) =>
      upd(
        st => ({ ...st, reports: st.reports.map(r => (r.id === id ? { ...r, ...patch } : r)) }),
        action || 'Report updated',
        id
      ),

    reviewReport: (id, { reviewNote, status }, reviewer) =>
      upd(
        st => ({
          ...st,
          reports: st.reports.map(r =>
            r.id === id
              ? {
                  ...r,
                  reviewNote,
                  status,
                  reviewedBy: reviewer,
                  reviewedAt: new Date().toISOString()
                }
              : r
          )
        }),
        'Report review saved',
        id
      ),

    addReport: r =>
      upd(
        st => ({
          ...st,
          reports: [
            ...st.reports,
            {
              ...r,
              id: 'R-' + (st.reports.length + 1),
              source: 'provider',
              status: 'Under Review',
              results: r.results || [],
              notes: r.notes || ''
            }
          ]
        }),
        'Diagnostic report added by laboratory',
        r.name
      ),

    uploadReport: r => {
      const id = 'R-' + (s.reports.length + 1)
      upd(
        st => ({
          ...st,
          reports: [
            ...st.reports,
            {
              ...r,
              id,
              name: r.title,
              type: r.category === 'Laboratory Test' ? 'Laboratory' : r.category === 'Radiology / Imaging' ? 'Radiology' : 'Other',
              source: 'patient',
              status: 'Uploaded by Patient',
              uploadedAt: new Date().toISOString().split('T')[0],
              results: [],
              notes: ''
            }
          ]
        }),
        'Report uploaded by patient',
        id
      )
      return id
    },

    // Clinical Notes
    saveNote: n =>
      upd(
        st => ({
          ...st,
          notes: [...st.notes, { ...n, id: 'N-' + (st.notes.length + 1), date: todayISO() }]
        }),
        'Clinical note created',
        n.patientId
      ),

    updateNote: (id, n) =>
      upd(
        st => ({ ...st, notes: st.notes.map(x => (x.id === id ? { ...x, ...n } : x)) }),
        'Clinical note updated',
        id
      ),

    // Doctor Availability Rules
    addRule: r => {
      const e = checkRule(r, s.availability)
      if (e) return { ok: false, error: e }
      return tryChange(
        { availability: [...s.availability, { ...r, id: 'AV-' + Date.now(), enabled: true }] },
        'Doctor availability rule added',
        r.doctorId
      )
    },

    updateRule: (id, patch) => {
      const old = s.availability.find(x => x.id === id)
      const nr = { ...old, ...patch }
      const e = checkRule(nr, s.availability, id)
      if (e) return { ok: false, error: e }
      return tryChange(
        { availability: s.availability.map(x => (x.id === id ? nr : x)) },
        'Doctor availability rule updated',
        old.doctorId
      )
    },

    removeRule: id =>
      tryChange(
        { availability: s.availability.filter(x => x.id !== id) },
        'Doctor availability rule removed',
        id
      ),

    blockDate: b => {
      if (s.blocked.some(x => x.doctorId === b.doctorId && x.date === b.date)) {
        return { ok: false, error: 'This date is already blocked' }
      }
      const bk = s.appointments.filter(
        a => a.doctorId === b.doctorId && a.date === b.date && ['Confirmed', 'Checked In'].includes(a.status)
      )
      if (bk.length) {
        return {
          ok: false,
          error:
            'Booked appointments exist on this date (' +
            bk.map(a => a.id).join(', ') +
            '). Reschedule or cancel them first.'
        }
      }
      return tryChange(
        { blocked: [...s.blocked, { ...b, id: 'BL-' + Date.now() }] },
        'Doctor date blocked',
        b.doctorId
      )
    },

    unblock: id => tryChange({ blocked: s.blocked.filter(x => x.id !== id) }, 'Date unblocked', id),

    // Multi-tenant Facilities & Orgs
    setOrgStatus: (id, status) =>
      upd(
        st => ({
          ...st,
          orgEdits: { ...st.orgEdits, [id]: { ...st.orgEdits[id], status } }
        }),
        'Organization status changed to ' + status,
        id
      ),

    // PA-03: suspending needs a reason; it is kept with the organisation and in the audit trail.
    suspendOrg: (id, reason) =>
      upd(
        st => ({
          ...st,
          orgEdits: { ...st.orgEdits, [id]: { ...st.orgEdits[id], status: 'Suspended', suspendReason: reason } }
        }),
        'Organization suspended: ' + reason,
        id
      ),

    editOrg: (id, patch) =>
      upd(
        st => ({
          ...st,
          orgEdits: { ...st.orgEdits, [id]: { ...st.orgEdits[id], ...patch } }
        }),
        'Organization details edited',
        id
      ),

    createOrg: o => {
      const n = s.customOrgs.length + 1
      const id = 'pr' + (100 + n)
      const newOrg = {
        ...o,
        id,
        tenantId: 'TNT-' + (300 + n),
        status: 'Active',
        branches: [{ id: 'b' + id, name: o.location + ' Main Branch' }],
        specialties: o.specialties || ['Internal Medicine'],
        services: o.services || ['Outpatient Consultation'],
        visits: ['In-person', 'Online'],
        hours: o.hours || 'Daily 09:00 - 21:00',
        next: 'Today',
        availableToday: true
      }
      upd(
        st => ({ ...st, customOrgs: [...st.customOrgs, newOrg] }),
        'Healthcare organization created',
        id
      )
      return id
    },

    // User & RBAC Management
    setUserRole: (id, role) =>
      upd(
        st => ({
          ...st,
          users: st.users.map(u => (u.id === id ? { ...u, role } : u))
        }),
        'User role modified',
        `${id} -> ${role}`
      ),

    setUserStatus: (id, status) =>
      upd(
        st => ({
          ...st,
          users: st.users.map(u => (u.id === id ? { ...u, status } : u))
        }),
        'User status modified',
        `${id} -> ${status}`
      ),

    logEvent: (action, res, result) => upd(st => st, action, res, result),

    reset: () => {
      localStorage.removeItem(STORAGE_KEY)
      setToken(null)
      clearSession()
      setS(initialSeed)
    }
  }

  return <Ctx.Provider value={api}>{children}</Ctx.Provider>
}

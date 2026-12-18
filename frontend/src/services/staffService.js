// MedMind Staff Service Adapter
// Everything the staff portals read from provider-scoped routes. Every call needs the tenant
// header, which services/apiClient.js attaches from VITE_TENANT_ID.
//
//   GET  /staff/patients/{id}/medical-history     conditions + allergies + medications
//   GET  /staff/patients/{id}/visits              encounters
//   GET  /staff/patients/{id}/reports             released + draft reports
//   GET  /staff/patients/{id}/reports/lab/{rid}   one lab report with results
//   GET  /staff/patients/{id}/clinical-notes      notes
//   POST /staff/patients/{id}/clinical-notes      create a note
//   POST /staff/patients/{id}/clinical-notes/{nid}/sign
//   GET  /patients?q=                             patient directory search
//   POST /staff/patients/lookup                   national-id lookup
//   GET  /lab-orders?status_filter=               worklist
//   POST /lab-orders | POST /lab-results          order and result entry
//   GET  /diagnostic-reports/{report_id}          report view
//   GET  /encounters/{id} | POST /encounters
//   GET  /time-off | POST /time-off | DELETE /time-off/{id}
//   GET  /admin/working-hours | POST /admin/working-hours
//   GET  /admin/providers | GET/PATCH /admin/providers/{id} | POST …/suspend
//   POST /admin/doctors | PATCH /admin/doctors/{id}
//   POST /staff/invitations
//   GET  /users | /roles | /audit-events
//   GET  /analytics/appointments
//
// Demo mode: these all return the seeded demo data, so the screens keep working with no backend.

import { apiGet, apiPost, apiPatch, apiDelete, USE_MOCK, delay, newIdempotencyKey } from './apiClient.js'
import { patients as demoPatients } from '../data/mockPatients.js'
import { seedReports } from '../data/mockReports.js'
import { seedAppointments } from '../data/mockAppointments.js'
import { seedUsers } from '../data/mockAdmin.js'

const asArray = value => (Array.isArray(value) ? value : [])
const day = value => String(value || '').slice(0, 10)

// ---------------------------------------------------------------------------
// Patient record (staff view)
// ---------------------------------------------------------------------------

export const mapStaffPatient = ({ directory, history, visits }) => {
  const h = history || {}
  return {
    id: (directory && directory.patientId) || h.patientId || '',
    name: (directory && directory.displayName) || '',
    nationalId: (directory && directory.maskedNationalId) || '',
    phone: (directory && directory.phone) || '',
    patientCode: (directory && directory.patientCode) || '',
    dob: '',
    gender: '',
    bloodType: '',
    governorate: '',
    district: '',
    email: '',
    orgIds: [],
    allergies: asArray(h.allergies).map(a => a.allergen || a.name),
    conditions: asArray(h.conditions).map(c => c.conditionName || c.name),
    medications: asArray(h.medications).map(m =>
      [m.medicationName, m.dosage, m.frequency].filter(Boolean).join(' ')
    ),
    insurance: null,
    history: asArray(visits).map(v => ({
      date: day(v.startedAt),
      text: [v.encounterType, v.doctorNameEn || v.doctorNameAr, v.branchNameEn].filter(Boolean).join(' · ')
    })),
    visitCount: asArray(visits).length
  }
}

export async function getStaffPatientRecord(patientId) {
  if (USE_MOCK) {
    await delay(null, 120)
    return demoPatients.find(p => p.id === patientId) || null
  }
  const [history, visits, directory] = await Promise.all([
    apiGet(`/staff/patients/${patientId}/medical-history`).catch(() => null),
    apiGet(`/staff/patients/${patientId}/visits`, { limit: 50 }).catch(() => null),
    apiGet('/patients', { q: patientId }).catch(() => null)
  ])
  const found = asArray(directory).find(p => p.patientId === patientId) || asArray(directory)[0] || null
  return mapStaffPatient({ directory: found, history, visits: asArray(visits && visits.items) })
}

export const mapStaffReport = s => ({
  id: s.reportId,
  name: s.category || (s.reportType === 'radiology' ? 'Radiology report' : 'Laboratory report'),
  category: s.reportType === 'radiology' ? 'Radiology / Imaging' : 'Laboratory Test',
  type: s.reportType === 'radiology' ? 'Radiology' : 'Laboratory',
  source: 'provider',
  patientId: s.patientId || '',
  encounter: s.encounterId || '',
  date: day(s.createdAt),
  status: s.status || '',
  results: [],
  notes: ''
})

export async function listStaffPatientReports(patientId) {
  if (USE_MOCK) {
    await delay(null, 150)
    return seedReports.filter(r => r.patientId === patientId)
  }
  const res = await apiGet(`/staff/patients/${patientId}/reports`, { limit: 50 })
  return asArray(res && res.items).map(mapStaffReport)
}

// One lab report with its result rows, mapped to the shared result-table shape.
export async function getLabReport(patientId, reportId) {
  if (USE_MOCK) {
    await delay(null, 120)
    return seedReports.find(r => r.id === reportId) || null
  }
  const detail = await apiGet(`/staff/patients/${patientId}/reports/lab/${reportId}`)
  return {
    id: detail.reportId,
    name: detail.documentType || 'Laboratory report',
    patientId: detail.patientId,
    encounter: detail.encounterId || '',
    date: day(detail.createdAt),
    status: detail.status,
    unreadableFields: asArray(detail.unreadableFields),
    results: asArray(detail.results).map(r => ({
      test: r.canonicalName || r.rawName || r.panel || 'Result',
      value: r.value === null || r.value === undefined ? '' : String(r.value),
      unit: r.unit || '',
      range: r.referenceText || [r.referenceMin, r.referenceMax].filter(x => x !== null && x !== undefined).join(' - '),
      flag: r.flag || ''
    })),
    notes: ''
  }
}

// ---------------------------------------------------------------------------
// Clinical notes
// ---------------------------------------------------------------------------

export const mapNote = n => ({
  id: n.noteId,
  patientId: n.patientId,
  encounterId: n.encounterId,
  doctorId: n.doctorId,
  doctorName: n.doctorNameEn || n.doctorNameAr || '',
  type: n.noteType,
  title: n.title || '',
  text: n.noteText || '',
  status: n.status,
  signedAt: n.signedAt || null,
  date: day(n.createdAt)
})

export async function listClinicalNotes(patientId, { encounterId } = {}) {
  if (USE_MOCK) return delay([])
  const res = await apiGet(`/staff/patients/${patientId}/clinical-notes`, { encounterId, limit: 50 })
  return asArray(res && res.items).map(mapNote)
}

export async function createClinicalNote(patientId, note) {
  if (USE_MOCK) return delay({ ...note, id: 'N-' + Date.now() })
  const res = await apiPost(`/staff/patients/${patientId}/clinical-notes`, {
    encounterId: note.encounterId,
    noteType: note.noteType || 'progress',
    title: note.title || null,
    noteText: note.text,
    sign: Boolean(note.sign)
  })
  return mapNote(res)
}

export async function signClinicalNote(patientId, noteId) {
  if (USE_MOCK) return delay({ id: noteId, status: 'signed' })
  return mapNote(await apiPost(`/staff/patients/${patientId}/clinical-notes/${noteId}/sign`, {}))
}

// ---------------------------------------------------------------------------
// Directory and lookup
// ---------------------------------------------------------------------------

export async function searchPatients(query) {
  if (USE_MOCK) {
    const q = String(query || '').toLowerCase()
    return delay(
      demoPatients
        .filter(p => !q || p.name.toLowerCase().includes(q) || String(p.id).toLowerCase().includes(q))
        .map(p => ({
          patientId: p.id,
          patientCode: p.id,
          displayName: p.name,
          maskedNationalId: String(p.nationalId || '').slice(0, 4) + '**********',
          phone: p.phone
        }))
    )
  }
  return asArray(await apiGet('/patients', { q: query }))
}

export async function lookupPatient(nationalId) {
  if (USE_MOCK) {
    const found = demoPatients.find(p => p.nationalId === nationalId)
    return delay({ found: Boolean(found), patient: found || null })
  }
  return apiPost('/staff/patients/lookup', { nationalId })
}

// ---------------------------------------------------------------------------
// Lab worklist
// ---------------------------------------------------------------------------

export async function listLabOrders(statusFilter) {
  if (USE_MOCK) {
    await delay(null, 150)
    return seedReports
      .filter(r => r.category === 'Laboratory Test')
      .map(r => ({
        id: r.id,
        accessionNo: r.encounter || r.id,
        status: r.status,
        priority: 'routine',
        clinicalQuestion: r.notes || '',
        patientName: demoPatients.find(p => p.id === r.patientId)?.name || '',
        patientId: r.patientId,
        createdAt: r.date,
        items: []
      }))
  }
  return asArray(await apiGet('/lab-orders', { statusFilter }))
}

export async function createLabOrder(order) {
  if (USE_MOCK) return delay({ labOrderId: 'LAB-' + Date.now(), status: 'ordered' })
  return apiPost('/lab-orders', order)
}

export async function enterLabResults(payload) {
  if (USE_MOCK) return delay({ status: 'draft' })
  return apiPost('/lab-results', payload)
}

export async function getDiagnosticReport(reportId) {
  if (USE_MOCK) return delay(seedReports.find(r => r.id === reportId) || null)
  return apiGet(`/diagnostic-reports/${reportId}`)
}

// ---------------------------------------------------------------------------
// Encounters
// ---------------------------------------------------------------------------

export async function createEncounter({ patientId, appointmentId, encounterType = 'outpatient' }) {
  if (USE_MOCK) return delay({ id: 'ENC-' + Date.now(), patientId, encounterType, status: 'open' })
  // The backend refuses a walk-in encounter without an appointment (OD-CN-25).
  return apiPost('/encounters', { patientId, appointmentId, encounterType })
}

export async function getEncounter(encounterId) {
  if (USE_MOCK) return delay(null)
  return apiGet(`/encounters/${encounterId}`)
}

// ---------------------------------------------------------------------------
// Time off and working hours
// ---------------------------------------------------------------------------

export const mapTimeOff = t => ({
  id: t.id,
  doctorId: t.doctorId,
  branchId: t.branchId,
  date: t.exceptionDate,
  type: t.exceptionType,
  start: t.startTime ? String(t.startTime).slice(0, 5) : '',
  end: t.endTime ? String(t.endTime).slice(0, 5) : '',
  reason: t.reason || '',
  blockedSlots: t.blockedSlots || 0
})

export async function listTimeOff({ doctorId, dateFrom, dateTo } = {}) {
  if (USE_MOCK) return delay([])
  return asArray(await apiGet('/time-off', { doctorId, dateFrom, dateTo })).map(mapTimeOff)
}

export async function createTimeOff(payload) {
  if (USE_MOCK) return delay({ ...payload, id: 'BL-' + Date.now() })
  return mapTimeOff(await apiPost('/time-off', payload))
}

export async function cancelTimeOff(exceptionId) {
  if (USE_MOCK) return delay(null)
  return apiDelete(`/time-off/${exceptionId}`)
}

export async function listWorkingHours({ doctorId, branchId } = {}) {
  if (USE_MOCK) return delay([])
  return asArray(await apiGet('/admin/working-hours', { doctorId, branchId }))
}

export async function createWorkingHour(payload) {
  if (USE_MOCK) return delay(payload)
  return apiPost('/admin/working-hours', payload)
}

// ---------------------------------------------------------------------------
// Platform / provider administration
// ---------------------------------------------------------------------------

export const mapAdminProvider = p => ({
  id: p.id,
  tenantId: p.tenantKey,
  name: p.name,
  nameAr: p.name,
  category: p.orgType,
  orgType: p.orgType,
  verification: p.verificationStatus,
  status: p.isActive ? 'Active' : 'Suspended',
  location: p.address || '',
  phone: p.phone || '',
  email: p.email || '',
  currency: p.currencyCode,
  timezone: p.timezone,
  createdAt: day(p.createdAt)
})

export async function listAdminProviders({ orgType, isActive } = {}) {
  if (USE_MOCK) return delay([])
  return asArray(await apiGet('/admin/providers', { orgType, isActive })).map(mapAdminProvider)
}

export async function getAdminProvider(providerId) {
  if (USE_MOCK) return delay(null)
  return mapAdminProvider(await apiGet(`/admin/providers/${providerId}`))
}

export async function updateAdminProvider(providerId, patch) {
  if (USE_MOCK) return delay(patch)
  return mapAdminProvider(await apiPatch(`/admin/providers/${providerId}`, patch))
}

export async function suspendAdminProvider(providerId, reason) {
  if (USE_MOCK) return delay({ id: providerId, status: 'Suspended' })
  return mapAdminProvider(await apiPost(`/admin/providers/${providerId}/suspend`, { reason }))
}

export async function createAdminDoctor(payload) {
  if (USE_MOCK) return delay({ id: 'd' + Date.now(), ...payload })
  return apiPost('/admin/doctors', payload, { idempotencyKey: newIdempotencyKey() })
}

export async function updateAdminDoctor(doctorId, patch) {
  if (USE_MOCK) return delay(patch)
  return apiPatch(`/admin/doctors/${doctorId}`, patch)
}

export async function inviteStaff(payload) {
  if (USE_MOCK) return delay({ status: 'invited' })
  return apiPost('/staff/invitations', payload)
}

export async function listUsers() {
  if (USE_MOCK) return delay(seedUsers)
  return asArray(await apiGet('/users'))
}

export async function listRoles() {
  if (USE_MOCK) return delay([])
  return asArray(await apiGet('/roles'))
}

export const mapAuditEvent = e => ({
  id: e.id,
  time: String(e.createdAt || '').slice(11, 16),
  date: day(e.createdAt),
  userId: e.userId,
  action: e.action,
  resource: [e.resourceType, e.resourceId].filter(Boolean).join(' '),
  result: e.outcome,
  patientId: e.patientId || null
})

export async function listAuditEvents({ createdFrom, createdTo, action, userId, limit = 100 } = {}) {
  if (USE_MOCK) return delay([])
  return asArray(await apiGet('/audit-events', { createdFrom, createdTo, action, userId, limit })).map(mapAuditEvent)
}

export async function appointmentAnalytics(dateFrom, dateTo) {
  if (USE_MOCK) {
    await delay(null, 120)
    return { appointments: seedAppointments }
  }
  return apiGet('/analytics/appointments', { dateFrom, dateTo })
}

// MedMind Patient Service Adapter (patient portal)
//
// Demo mode returns the seeded EHR data; the interactive demo state is owned by
// context/DemoContext.jsx.
//
// Live mode uses the patient session token (see services/authService.js):
//   GET /patients/me                      identity of the signed-in patient
//   GET /patients/me/reports              released report list
//   GET /patients/me/reports/{report_id}  one report with its content
//   GET /patients/me/timeline             chronological record events
//   GET /patients/me/consents             sharing consents
//   PUT /patients/me/consents             grant or revoke one consent
//   GET /patients/{patient_id}/conditions | allergies | medications
//   GET /appointments?patient_id=         the patient's own appointments
//
// Everything is mapped into the shapes the screens already render, so no page changes are needed.

import { apiGet, apiPut, USE_MOCK, delay } from './apiClient.js'
import { mapAppointment } from './appointmentService.js'
import { patients } from '../data/mockPatients.js'
import { seedReports } from '../data/mockReports.js'
import { seedAppointments } from '../data/mockAppointments.js'

const asArray = value => (Array.isArray(value) ? value : [])

// Best effort: a patient session may not be allowed to read the clinical lists directly.
const tryGet = async (path, params) => {
  try {
    return await apiGet(path, params)
  } catch {
    return null
  }
}

export const mapReport = (summary, detail) => {
  const content = (detail && detail.content) || {}
  const rawResults = asArray(content.results)
  const reportType = (detail && detail.reportType) || summary.reportType || ''
  return {
    id: (detail && detail.id) || summary.reportId,
    name: (detail && detail.title) || content.title || summary.category || (reportType === 'radiology' ? 'Radiology report' : 'Laboratory report'),
    category: reportType === 'radiology' ? 'Radiology / Imaging' : 'Laboratory Test',
    type: reportType === 'radiology' ? 'Radiology' : 'Laboratory',
    source: 'provider',
    patientId: (detail && detail.patientId) || summary.patientId || '',
    providerId: (detail && detail.providerId) || '',
    encounter: (detail && detail.encounterId) || summary.encounterId || '',
    date: String((detail && detail.releasedAt) || summary.createdAt || '').slice(0, 10),
    status: (detail && detail.status) || summary.status || '',
    results: rawResults.map(r => ({
      test: r.canonicalName || r.rawName || r.panel || 'Result',
      value: r.value === null || r.value === undefined ? '' : String(r.value),
      unit: r.unit || '',
      range: r.referenceText || [r.referenceMin, r.referenceMax].filter(x => x !== null && x !== undefined).join(' - ')
    })),
    notes: content.notes || content.impression || '',
    doctorApproval: detail && detail.releasedAt
      ? { approvedAt: detail.releasedAt, approvedBy: content.approvedBy || '' }
      : null,
    revision: detail ? detail.revisionNo : null,
    released: Boolean(detail && detail.releasedAt)
  }
}

const mapPatient = (me, extra = {}) => ({
  id: me.patientId,
  name: me.displayName || me.displayNameEn || 'Patient',
  nationalId: me.maskedNationalId || '',
  dob: me.dateOfBirth || '',
  gender: '',
  bloodType: '',
  governorate: '',
  district: '',
  phone: '',
  email: '',
  orgIds: asArray(me.providers).map(p => (typeof p === 'object' ? p.providerId || p.id : p)).filter(Boolean),
  allergies: asArray(extra.allergies).map(a => a.allergen || a.name || String(a)),
  conditions: asArray(extra.conditions).map(c => c.conditionName || c.name || String(c)),
  medications: asArray(extra.medications).map(m =>
    [m.medicationName || m.name, m.dosage, m.frequency].filter(Boolean).join(' ')
  ),
  insurance: null,
  history: asArray(extra.history).map(h => ({ date: String(h.date || h.createdAt || '').slice(0, 10), text: h.text || h.summary || '' })),
  identityState: me.identityState || ''
})

export async function getMyProfile() {
  if (USE_MOCK) {
    await delay(null, 120)
    return patients[0]
  }
  const me = await apiGet('/patients/me')
  const [conditions, allergies, medications, timeline] = await Promise.all([
    tryGet(`/patients/${me.patientId}/conditions`),
    tryGet(`/patients/${me.patientId}/allergies`),
    tryGet(`/patients/${me.patientId}/medications`),
    tryGet('/patients/me/timeline', { limit: 50 })
  ])
  return mapPatient(me, {
    conditions: conditions || [],
    allergies: allergies || [],
    medications: medications || [],
    history: asArray(timeline && timeline.items).map(item => ({
      date: String(item.occurredAt || item.createdAt || '').slice(0, 10),
      text: item.title || item.summary || item.eventType || ''
    }))
  })
}

export async function listMyReports() {
  if (USE_MOCK) {
    await delay(null, 150)
    return seedReports.filter(r => r.patientId === patients[0].id)
  }
  const rows = await apiGet('/patients/me/reports').catch(e => {
    // A patient with no released reports answers 404 PATIENT_NOT_FOUND on some backends; an empty
    // list is the honest reading for the screen.
    if (e && e.status === 404) return []
    throw e
  })
  return asArray(rows).map(r => mapReport(r))
}

export async function getMyReport(reportId) {
  if (USE_MOCK) {
    await delay(null, 120)
    return seedReports.find(r => r.id === reportId) || null
  }
  const detail = await apiGet(`/patients/me/reports/${reportId}`)
  return mapReport({ reportId, reportType: detail.reportType, status: detail.status }, detail)
}

export async function listMyConsents() {
  if (USE_MOCK) return delay([])
  const rows = await apiGet('/patients/me/consents')
  return asArray(rows)
}

export async function setMyConsent({ providerId, consentType, status }) {
  if (USE_MOCK) return delay({ status })
  return apiPut('/patients/me/consents', { providerId, consentType, status })
}

export async function listPatientAppointments(patientId) {
  if (USE_MOCK) {
    await delay(null, 150)
    return seedAppointments.filter(a => a.patientId === patientId)
  }
  const res = await apiGet('/appointments', { patientId })
  return asArray(res && res.appointments).map(mapAppointment)
}

export async function getPatient(patientId) {
  if (USE_MOCK) {
    await delay(null, 120)
    return patients.find(p => p.id === patientId) || null
  }
  const { getStaffPatientRecord } = await import('./staffService.js')
  return getStaffPatientRecord(patientId)
}

export async function listPatientReports(patientId) {
  if (USE_MOCK) {
    await delay(null, 150)
    return seedReports.filter(r => r.patientId === patientId)
  }
  const { listStaffPatientReports } = await import('./staffService.js')
  return listStaffPatientReports(patientId)
}

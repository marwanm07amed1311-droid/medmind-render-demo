// MedMind Clinical AI Documentation Service Adapter
//
// The backend schema has no /ai/reports group. The AI surface it does expose is:
//   POST /ai/sessions | POST /ai/chat | POST /ai/voice/session | POST /ai/sessions/close
//   POST /consultations | POST /consultations/{id}/transcript | POST /consultations/{id}/generate-soap
//   GET  /soap-drafts/{id}/evidence | POST /soap-drafts/{id}/submit | POST /soap-drafts/{id}/decision
// None of those returns the draft shape these screens render (SOAP fields, confidence, transcript,
// warnings), and the doctor sign-off screen would need a decision flow the schema does not define
// for it. So this service stays demo-only and says so, rather than calling a guessed path.
//
// The screens (/doctor/ai-reports, /doctor/ai-reports/:id) stay on demo data.

import { USE_MOCK, delay } from './apiClient.js'
import { seedReports } from '../data/mockReports.js'

const NOT_AVAILABLE =
  'AI documentation is not available: the backend exposes consultations and SOAP drafts, but no route returns the draft this screen renders.'

export async function getAIDrafts(doctorId) {
  if (USE_MOCK) {
    await delay(null, 200)
    return seedReports.filter(r => r.category === 'Clinical Documentation')
  }
  throw new Error(NOT_AVAILABLE)
}

export async function getAIDraftById(reportId) {
  if (USE_MOCK) {
    await delay(null, 150)
    return seedReports.find(r => r.id === reportId)
  }
  throw new Error(NOT_AVAILABLE)
}

export async function saveSOAPEdits(reportId, soapPayload) {
  if (USE_MOCK) {
    await delay(null, 250)
    return { status: 'saved', version: 2 }
  }
  throw new Error(NOT_AVAILABLE)
}

export async function approveAndSignReport(reportId, doctorSignoff) {
  if (USE_MOCK) {
    await delay(null, 350)
    return { status: 'approved', digitalSignature: 'SIG-VERIFIED-MOCK-' + Date.now(), publishedToEHR: true }
  }
  throw new Error(NOT_AVAILABLE)
}

export async function rejectAIDraft(reportId, reason) {
  if (USE_MOCK) {
    await delay(null, 250)
    return { status: 'rejected', reason }
  }
  throw new Error(NOT_AVAILABLE)
}

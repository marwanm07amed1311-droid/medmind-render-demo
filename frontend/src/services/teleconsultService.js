// MedMind Teleconsultation Service Adapter
//
// There is no teleconsultation route in the backend schema (openapi.json has no /teleconsult
// group, and the frontend captures no audio or video), so this service is demo-only. In live mode
// every call reports the gap instead of calling an invented path.
//
// The screens that use it (/patient/teleconsult, /doctor/teleconsult, the room) stay on demo data.

import { USE_MOCK, delay } from './apiClient.js'
import { seedAppointments } from '../data/mockAppointments.js'

const NOT_AVAILABLE =
  'Teleconsultation is not available: the backend has no teleconsultation route yet, and this build captures no audio or video.'

export async function getUpcomingSessions(patientId) {
  if (USE_MOCK) {
    await delay(null, 200)
    return seedAppointments.filter(a => a.visit === 'Online' && a.status === 'Confirmed')
  }
  throw new Error(NOT_AVAILABLE)
}

export async function joinTeleconsultRoom(appointmentId) {
  if (USE_MOCK) {
    await delay(null, 300)
    return {
      roomId: `room-medmind-${appointmentId}`,
      signalingUrl: 'wss://telehealth.medmind.demo/ws',
      iceServers: [{ urls: 'stun:stun.l.google.com:19302' }],
      status: 'Ready'
    }
  }
  throw new Error(NOT_AVAILABLE)
}

export async function recordConsent(appointmentId, consentGranted) {
  if (USE_MOCK) {
    await delay(null, 150)
    return { status: 'recorded', consent: consentGranted ? 'Accepted' : 'Declined' }
  }
  throw new Error(NOT_AVAILABLE)
}

export async function endTeleconsultation(appointmentId, durationSeconds) {
  if (USE_MOCK) {
    await delay(null, 250)
    return { status: 'ended', appointmentId, duration: durationSeconds, aiPipelineTriggered: true }
  }
  throw new Error(NOT_AVAILABLE)
}

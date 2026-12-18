// MedMind Appointment Service Adapter
//
// Demo mode reads the seeded appointments and echoes writes; the interactive demo state is owned by
// context/DemoContext.jsx (availability rules and conflict checks live there).
//
// Live mode uses the FastAPI contract. An appointment is created from a slot id and a service id,
// never from a date and time string, and the booking writes carry an Idempotency-Key:
//   POST /appointments                      {national_id, slot_id, service_id, channel, notes}
//   POST /appointments/{ref}/cancel         {national_id, reason}
//   POST /appointments/{ref}/reschedule     {national_id, new_slot_id, reason}
//   POST /staff/appointments                {patient_id, slot_id, service_id, notes}
//   POST /staff/appointments/{ref}/cancel   {reason}
//   POST /staff/appointments/{ref}/reschedule {new_slot_id, reason}
//   GET  /appointments?patient_id=          the patient's own list
//   GET  /appointments/{ref}                one appointment
//
// There is no provider-wide or doctor-wide appointment list in the schema, so the staff dashboards
// keep using demo data (see DEPLOY.md).

import { apiGet, apiPost, USE_MOCK, delay, newIdempotencyKey } from './apiClient.js'
import { seedAppointments } from '../data/mockAppointments.js'

export const mapAppointment = a => ({
  id: a.appointmentReference || a.id,
  reference: a.appointmentReference || '',
  patientId: a.patientId || '',
  patientName: a.patientName || '',
  providerId: a.providerId || '',
  doctorId: a.doctorId || '',
  doctorName: a.doctorName || '',
  date: a.scheduledDate || '',
  time: String(a.startTime || '').slice(0, 5),
  endTime: String(a.endTime || '').slice(0, 5),
  visit: a.channel === 'web' || a.channel === 'mobile' ? 'In-person' : a.channel || '',
  specialty: a.specialtyName || '',
  branch: a.branchName || '',
  status: a.status || '',
  symptoms: a.notes || '',
  encounter: a.encounterId || '',
  slotId: a.slotId || '',
  serviceId: a.serviceId || '',
  rescheduleCount: a.rescheduleCount || 0,
  cancellationReason: a.cancellationReason || '',
  teleconsultRoom: null
})

const matches = (a, { patientId, doctorId, status }) =>
  (!patientId || a.patientId === patientId) && (!doctorId || a.doctorId === doctorId) && (!status || a.status === status)

export async function listAppointments(filters = {}) {
  if (USE_MOCK) {
    await delay(null, 200)
    return seedAppointments.filter(a => matches(a, filters))
  }
  if (!filters.patientId) {
    throw new Error('The backend lists appointments per patient only. A patient id is required.')
  }
  const res = await apiGet('/appointments', { patientId: filters.patientId, includeCancelled: true })
  return (res && res.appointments ? res.appointments : []).map(mapAppointment)
}

export async function getAppointment(reference) {
  if (USE_MOCK) {
    await delay(null, 120)
    return seedAppointments.find(a => a.id === reference) || null
  }
  return mapAppointment(await apiGet(`/appointments/${reference}`))
}

// Patient-initiated booking. The wizard must have a slot id by this point.
export async function createAppointment({ nationalId, slotId, serviceId, channel = 'web', notes }) {
  if (USE_MOCK) {
    await delay(null, 250)
    return { nationalId, slotId, serviceId, channel, notes, id: 'APT-DEMO-' + Date.now(), status: 'Confirmed' }
  }
  return mapAppointment(
    await apiPost(
      '/appointments',
      { nationalId, slotId, serviceId, channel, notes },
      { idempotencyKey: newIdempotencyKey() }
    )
  )
}

export async function createStaffAppointment({ patientId, slotId, serviceId, notes }) {
  if (USE_MOCK) {
    await delay(null, 250)
    return { id: 'APT-DEMO-' + Date.now(), status: 'Confirmed' }
  }
  return mapAppointment(
    await apiPost('/staff/appointments', { patientId, slotId, serviceId, notes }, { idempotencyKey: newIdempotencyKey() })
  )
}

export async function cancelAppointment(reference, { nationalId, reason, staff = false } = {}) {
  if (USE_MOCK) {
    await delay(null, 150)
    return { reference, status: 'Cancelled' }
  }
  const path = staff ? `/staff/appointments/${reference}/cancel` : `/appointments/${reference}/cancel`
  const body = staff ? { reason } : { nationalId, reason }
  return apiPost(path, body, { idempotencyKey: newIdempotencyKey() })
}

export async function rescheduleAppointment(reference, { nationalId, newSlotId, reason, staff = false } = {}) {
  if (USE_MOCK) {
    await delay(null, 150)
    return { reference, status: 'Confirmed' }
  }
  const path = staff ? `/staff/appointments/${reference}/reschedule` : `/appointments/${reference}/reschedule`
  const body = staff ? { newSlotId, reason } : { nationalId, newSlotId, reason }
  return apiPost(path, body, { idempotencyKey: newIdempotencyKey() })
}

// Kept for the demo screens that change status locally.
export async function updateAppointmentStatus(id, status) {
  if (USE_MOCK) {
    await delay(null, 150)
    return { id, status }
  }
  if (status === 'Cancelled') return cancelAppointment(id, { staff: true })
  throw new Error(`The backend has no route to set the status "${status}". It exposes confirm, cancel and reschedule only.`)
}

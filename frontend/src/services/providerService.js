// MedMind Catalogue Service Adapter
// Facility catalogue, doctors, specialties, services and slots.
//
// Demo mode returns the seeded catalogue from data/mockProviders.js.
// Live mode uses the FastAPI contract (openapi.json):
//   GET /public/providers                          (no auth)
//   GET /public/providers/{provider_id}/branches   (no auth)
//   GET /search/doctors                            (no auth, cross-provider)
//   GET /search/providers                          (no auth)
//   GET /search/availability                       (no auth)
//   GET /providers/current                         (tenant)
//   GET /branches | /specialties | /services       (tenant)
//   GET /doctors?specialty_id=&branch_id=&service_id=   (tenant)
//   GET /slots?slot_date=&doctor_id=&branch_id=    (tenant)
//
// The API model is thinner than the demo model: it has no ownership sector, opening hours,
// provider phone or "next available" text. Fields the API does not expose are left empty here
// rather than filled with invented values.

import { apiGet, USE_MOCK, delay } from './apiClient.js'
import { providers as demoProviders, doctors as demoDoctors } from '../data/mockProviders.js'

const ORG_TYPE_TO_CATEGORY = {
  clinic: 'clinic',
  hospital: 'general_hospital',
  diagnostic_lab: 'lab',
  pharmacy: 'pharmacy'
}

const mapBranch = b => ({
  id: b.id,
  name: b.nameEn || b.nameAr || b.code || b.id,
  nameAr: b.nameAr || '',
  governorate: b.governorate || '',
  address: b.addressEn || b.addressAr || ''
})

const mapProvider = (p, branches = [], doctors = []) => {
  const first = branches[0] || {}
  const specialties = [...new Set(doctors.map(d => d.specialtyNameEn).filter(Boolean))]
  return {
    id: p.id,
    category: ORG_TYPE_TO_CATEGORY[p.orgType] || 'clinic',
    ownership: '', // not exposed by the public provider schema
    tenantId: '',
    name: p.name,
    nameAr: p.name, // the public schema carries one name only
    governorate: first.governorate || '',
    district: '',
    location: first.address || '',
    availableToday: false,
    next: '',
    visits: [],
    hours: '',
    phone: '',
    rating: '',
    branches: branches.map(mapBranch),
    specialties,
    services: [],
    status: 'Active',
    slug: p.slug || ''
  }
}

export const mapDoctor = d => ({
  id: d.id,
  name: d.fullNameEn || d.fullNameAr || d.id,
  nameAr: d.fullNameAr || '',
  title: d.specialtyNameEn || '',
  specialty: d.specialtyNameEn || '',
  specialtyId: d.specialtyId || '',
  providerId: d.providerId || '',
  providerName: d.providerName || '',
  branch: '',
  exp: d.experienceYears ?? '',
  rating: d.ratingAvg ?? '',
  fee: d.consultationFee ?? '',
  onlineFee: '',
  languages: [],
  about: '',
  acceptingNewPatients: d.acceptingNewPatients,
  verificationStatus: d.verificationStatus || ''
})

// ---------------------------------------------------------------------------
// Demo branches
// ---------------------------------------------------------------------------

const demo = () => ({
  providers: demoProviders,
  doctors: demoDoctors
})

export const listProviders = async () => {
  if (USE_MOCK) return delay(demoProviders)
  const list = await apiGet('/public/providers')
  if (!Array.isArray(list)) return []
  const withBranches = await Promise.all(
    list.map(async p => {
      let branches = []
      try {
        branches = await apiGet(`/public/providers/${p.id}/branches`)
      } catch {
        // A provider with no readable branches still belongs in the list.
      }
      return mapProvider(p, Array.isArray(branches) ? branches : [])
    })
  )
  return withBranches
}

// Cross-provider doctor search, the only doctor list the public (unauthenticated) app can read.
export const searchDoctors = async ({ q, specialtyCode, governorate, providerId, limit } = {}) => {
  if (USE_MOCK) {
    const all = demoDoctors
    return delay(
      all.filter(
        d =>
          (!providerId || d.providerId === providerId) &&
          (!q || d.name.toLowerCase().includes(String(q).toLowerCase()))
      )
    )
  }
  const rows = await apiGet('/search/doctors', { q, specialtyCode, governorate, providerId, limit })
  return Array.isArray(rows) ? rows.map(mapDoctor) : []
}

export const searchProviders = async ({ q, orgType, governorate, specialtyCode, limit } = {}) => {
  if (USE_MOCK) return delay(demoProviders)
  const rows = await apiGet('/search/providers', { q, orgType, governorate, specialtyCode, limit })
  return Array.isArray(rows) ? rows.map(p => mapProvider(p)) : []
}

export const getCurrentProvider = async () => {
  if (USE_MOCK) return delay(demoProviders[0])
  return apiGet('/providers/current')
}

export const listBranches = async () => {
  if (USE_MOCK) return delay(demoProviders.flatMap(p => p.branches))
  const rows = await apiGet('/branches')
  return Array.isArray(rows) ? rows.map(mapBranch) : []
}

export const listSpecialties = async () => {
  if (USE_MOCK) return delay([...new Set(demoProviders.flatMap(p => p.specialties))])
  const rows = await apiGet('/specialties')
  return Array.isArray(rows) ? rows.map(s => s.nameEn || s.nameAr || s.code) : []
}

// The specialty records themselves, for callers that need ids (filters, doctor creation).
export const listSpecialtyRecords = async () => {
  if (USE_MOCK) return delay([])
  const rows = await apiGet('/specialties')
  return Array.isArray(rows) ? rows : []
}

export const listServices = async () => {
  if (USE_MOCK) return delay([...new Set(demoProviders.flatMap(p => p.services))])
  const rows = await apiGet('/services')
  return Array.isArray(rows) ? rows : []
}

export const listDoctors = async (filters = {}) => {
  if (USE_MOCK) {
    return delay(
      demoDoctors.filter(
        d =>
          (!filters.specialtyId || d.specialtyId === filters.specialtyId) &&
          (!filters.branchId || d.branch === filters.branchId)
      )
    )
  }
  const rows = await apiGet('/doctors', {
    specialtyId: filters.specialtyId,
    branchId: filters.branchId,
    serviceId: filters.serviceId
  })
  return Array.isArray(rows) ? rows.map(mapDoctor) : []
}

// Slots are the bookable unit on the backend: an appointment is created from a slot id, not from
// a date and time string.
export const listSlots = async ({ slotDate, doctorId, branchId, limit } = {}) => {
  if (USE_MOCK) return delay(['09:00', '09:30', '10:00', '10:30', '16:00', '16:30', '17:00'], 250)
  const rows = await apiGet('/slots', { slotDate, doctorId, branchId, limit })
  return Array.isArray(rows) ? rows : []
}

export const searchAvailability = async (query = {}) => {
  if (USE_MOCK) return delay([])
  const rows = await apiGet('/search/availability', query)
  return Array.isArray(rows) ? rows : []
}

// Kept for the demo booking screen, which asks for a plain list of "HH:MM" strings.
export const getSlots = slotDate => listSlots({ slotDate })

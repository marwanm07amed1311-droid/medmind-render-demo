// MedMind verification suite.
// Every check below asserts something real and the process exits non-zero if any check fails.
// Run with: npm test

import { readFileSync, readdirSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

import { providers, doctors, dates, OWNERSHIP_CATEGORIES, SPECIALTIES, GOVERNORATES, byId } from './src/data/mockProviders.js'
import { seedAppointments } from './src/data/mockAppointments.js'
import { seedReports } from './src/data/mockReports.js'
import { patients } from './src/data/mockPatients.js'
import { DEMO_ACCOUNTS, roles } from './src/data/mockAdmin.js'
import { seedAvailability } from './src/data/mockAvailability.js'
import { TODAY, offered, freeSlots, conflicts } from './src/utils/slots.js'
import { todayISO, isWorkday, workdayOnOrAfter, shiftISO } from './src/utils/dates.js'
import { resolveIdentity } from './src/utils/identity.js'
import * as apiClient from './src/services/apiClient.js'
import * as appointmentService from './src/services/appointmentService.js'
import * as patientService from './src/services/patientService.js'
import { tone } from './src/utils/status.js'
import { NAV } from './src/utils/nav.js'

const ROOT = fileURLToPath(new URL('.', import.meta.url))

let passed = 0
const failures = []

async function test(name, fn) {
  try {
    await fn()
    passed++
    console.log(`PASS  ${name}`)
  } catch (error) {
    failures.push({ name, message: error.message })
    console.log(`FAIL  ${name}\n      ${error.message}`)
  }
}

const assert = (condition, message) => {
  if (!condition) throw new Error(message)
}

const assertEqual = (actual, expected, message) => {
  if (actual !== expected) throw new Error(`${message} (expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)})`)
}

const walk = dir => {
  const out = []
  for (const entry of readdirSync(dir)) {
    const full = path.join(dir, entry)
    if (statSync(full).isDirectory()) out.push(...walk(full))
    else out.push(full)
  }
  return out
}

const sourceFiles = walk(path.join(ROOT, 'src'))
const readSource = file => readFileSync(file, 'utf8')

console.log('=== MedMind core verification ===\n')

// ---------------------------------------------------------------------------
// Catalogue and demo accounts
// ---------------------------------------------------------------------------

await test('Provider catalogue has at least 20 facilities', () => {
  assert(providers.length >= 20, `only ${providers.length} providers`)
})

await test('All six ownership sectors are represented', () => {
  const counts = {}
  providers.forEach(p => {
    counts[p.ownership] = (counts[p.ownership] || 0) + 1
  })
  const missing = OWNERSHIP_CATEGORIES.filter(c => !counts[c.id]).map(c => c.id)
  assertEqual(missing.length, 0, `ownership sectors with no facility: ${missing.join(', ')}`)
})

await test('Facilities cover Cairo, Giza and Alexandria', () => {
  const covered = [...new Set(providers.map(p => p.governorate))]
  const missing = GOVERNORATES.filter(g => !covered.includes(g.name)).map(g => g.name)
  assertEqual(missing.length, 0, `governorates with no facility: ${missing.join(', ')}`)
})

await test('Ten clinical specialties are defined', () => {
  assertEqual(SPECIALTIES.length, 10, 'specialty count')
})

await test('Every doctor belongs to a real facility', () => {
  const orphans = doctors.filter(d => !providers.some(p => p.id === d.providerId))
  assertEqual(orphans.length, 0, `orphaned doctors: ${orphans.map(d => d.id).join(', ')}`)
})

await test('Six demo accounts cover all six roles', () => {
  assertEqual(DEMO_ACCOUNTS.length, 6, 'demo account count')
  const missing = roles.filter(r => !DEMO_ACCOUNTS.some(a => a.role === r))
  assertEqual(missing.length, 0, `roles without a demo account: ${missing.join(', ')}`)
})

// ---------------------------------------------------------------------------
// Session identity (no hardcoded ME / DOC)
// ---------------------------------------------------------------------------

await test('Each demo account carries the ids its portal needs', () => {
  DEMO_ACCOUNTS.forEach(a => {
    if (a.roleKey === 'patient') {
      assert(a.patientId, `${a.roleKey} account has no patientId`)
      assert(byId(patients, a.patientId), `${a.roleKey} patientId ${a.patientId} is not a seeded patient`)
    } else {
      assert(a.staffId, `${a.roleKey} account has no staffId`)
    }
  })
  const doctorAccount = DEMO_ACCOUNTS.find(a => a.roleKey === 'doctor')
  assert(byId(doctors, doctorAccount.staffId), `doctor staffId ${doctorAccount.staffId} is not in the doctor directory`)
})

await test('A patient session resolves to that patient', () => {
  const patientAccount = DEMO_ACCOUNTS.find(a => a.roleKey === 'patient')
  const identity = resolveIdentity(patientAccount)
  assertEqual(identity.patientId, patientAccount.patientId, 'patient id')
  assertEqual(identity.staffId, null, 'a patient session must not resolve a staff id')
})

await test('A doctor session resolves to that doctor and their tenant', () => {
  const doctorAccount = DEMO_ACCOUNTS.find(a => a.roleKey === 'doctor')
  const identity = resolveIdentity(doctorAccount)
  assertEqual(identity.staffId, doctorAccount.staffId, 'staff id')
  assertEqual(identity.doctorId, doctorAccount.staffId, 'doctor id alias')
  assertEqual(identity.orgId, doctorAccount.orgId, 'tenant id')
})

await test('A newly registered patient resolves to their own record', () => {
  const identity = resolveIdentity({ roleKey: 'patient', name: 'New Patient', patientId: 'P-9001' })
  assertEqual(identity.patientId, 'P-9001', 'registered patient id')
  assertEqual(identity.staffId, null, 'registered patient staff id')
})

await test('A session with no user still opens the demo as the demo patient', () => {
  const identity = resolveIdentity(null)
  assert(identity.patientId, 'demo fallback patient id is missing')
})

await test('No source file imports the old hardcoded patient or doctor id', () => {
  const offenders = []
  sourceFiles.forEach(file => {
    const source = readSource(file)
    if (/import\s*\{[^}]*\bME\b[^}]*\}\s*from\s*'[^']*mockPatients'/.test(source)) offenders.push(path.relative(ROOT, file))
    if (/export\s+const\s+DOC\s*=/.test(source)) offenders.push(path.relative(ROOT, file))
  })
  assertEqual(offenders.length, 0, `files still hardcoding identity: ${offenders.join(', ')}`)
})

// ---------------------------------------------------------------------------
// Dates: everything derives from the real current date
// ---------------------------------------------------------------------------

await test('TODAY is the real local date', () => {
  assertEqual(TODAY, todayISO(), 'TODAY must equal the current local date')
})

await test('No source file hardcodes the old frozen date', () => {
  const offenders = sourceFiles.filter(file => /['"]2026-10-09['"]/.test(readSource(file))).map(f => path.relative(ROOT, f))
  assertEqual(offenders.length, 0, `files with a frozen 2026-10-09 literal: ${offenders.join(', ')}`)
})

await test('Booking dates start today and run for 14 days', () => {
  assertEqual(dates.length, 14, 'booking date count')
  assertEqual(dates[0], TODAY, 'first bookable date')
  assertEqual(dates[13], shiftISO(TODAY, 13), 'last bookable date')
})

await test('Active seed appointments are today or later and use slots the doctor offers', () => {
  const state = { appointments: seedAppointments, availability: seedAvailability, blocked: [] }
  const active = seedAppointments.filter(a => ['Confirmed', 'Checked In'].includes(a.status))
  assert(active.length > 0, 'no active seed appointments')
  active.forEach(a => {
    assert(a.date >= TODAY, `${a.id} is active but dated ${a.date}, before today ${TODAY}`)
    assert(offered(state, a.doctorId, a.date).includes(a.time), `${a.id} books ${a.time} on ${a.date}, which ${a.doctorId} does not offer`)
  })
})

await test('Seed appointments raise no availability conflicts', () => {
  const state = { appointments: seedAppointments, availability: seedAvailability, blocked: [] }
  assertEqual(conflicts(state).length, 0, 'conflicting seed appointments')
})

await test('The seed has appointments on the current clinic day', () => {
  const anchor = workdayOnOrAfter(TODAY)
  const todays = seedAppointments.filter(a => a.date === anchor)
  assert(todays.length > 0, `no seeded appointment on ${anchor}`)
  if (isWorkday(TODAY)) assertEqual(anchor, TODAY, 'anchor day on a working day')
})

await test('Slot maths excludes booked times and breaks', () => {
  const state = { appointments: seedAppointments, availability: seedAvailability, blocked: [] }
  const anchor = workdayOnOrAfter(TODAY)
  const offeredToday = offered(state, 'd1', anchor)
  assert(!offeredToday.includes('11:30'), '11:30 falls inside the seeded 11:30-12:00 break')
  const booked = seedAppointments.filter(a => a.doctorId === 'd1' && a.date === anchor && a.status !== 'Cancelled').map(a => a.time)
  const free = freeSlots(state, 'd1', anchor)
  booked.forEach(t => assert(!free.includes(t), `${t} is booked but still offered as free`))
})

await test('Seed report dates are in the past and recent', () => {
  seedReports.forEach(r => {
    assert(r.date <= TODAY, `${r.id} is dated ${r.date}, after today`)
    assert(r.date >= shiftISO(TODAY, -400), `${r.id} is dated ${r.date}, more than a year ago`)
  })
})

// ---------------------------------------------------------------------------
// API client and services
// ---------------------------------------------------------------------------

await test('apiClient exposes the verbs and helpers the services use', () => {
  ;['apiGet', 'apiPost', 'apiPut', 'apiPatch', 'apiDelete', 'getToken', 'setToken', 'setUnauthorizedHandler', 'camelize', 'snakeize', 'ApiError', 'USE_MOCK'].forEach(name => {
    assert(name in apiClient, `apiClient is missing ${name}`)
  })
})

await test('Every service import resolves against apiClient exports', () => {
  const servicesDir = path.join(ROOT, 'src', 'services')
  const broken = []
  readdirSync(servicesDir).forEach(file => {
    const source = readFileSync(path.join(servicesDir, file), 'utf8')
    const re = /import\s*\{([^}]+)\}\s*from\s*'\.\/apiClient'/g
    let match
    while ((match = re.exec(source))) {
      match[1]
        .split(',')
        .map(x => x.trim().split(/\s+as\s+/)[0])
        .filter(Boolean)
        .forEach(name => {
          if (!(name in apiClient)) broken.push(`${file}: ${name}`)
        })
    }
  })
  assertEqual(broken.length, 0, `unknown apiClient imports: ${broken.join(', ')}`)
})

await test('apiClient maps snake_case to camelCase and back', () => {
  const mapped = apiClient.camelize({
    patient_id: 'P-1',
    nested_thing: { staff_id: 'd1', items: [{ org_id: 'pr1' }] }
  })
  assertEqual(mapped.patientId, 'P-1', 'top-level key')
  assertEqual(mapped.nestedThing.staffId, 'd1', 'nested key')
  assertEqual(mapped.nestedThing.items[0].orgId, 'pr1', 'array item key')
  assertEqual(apiClient.snakeize({ staffId: 'd1', orgId: 'pr1' }).staff_id, 'd1', 'snakeize key')
  assertEqual(apiClient.toSnake('appointmentId'), 'appointment_id', 'toSnake')
  assertEqual(apiClient.toCamel('appointment_id'), 'appointmentId', 'toCamel')
})

await test('Token helpers are safe without browser storage', () => {
  assertEqual(apiClient.getToken(), null, 'no token before login')
  apiClient.setToken('unit-test-token') // must not throw in Node
  apiClient.setToken(null)
  assertEqual(apiClient.getToken(), null, 'token cleared')
})

await test('ApiError carries status and the API detail body', () => {
  const error = new apiClient.ApiError('Invalid slot', { status: 422, detail: 'Slot is already booked', code: 'http' })
  assert(error instanceof Error, 'ApiError must be an Error')
  assertEqual(error.status, 422, 'status')
  assertEqual(error.detail, 'Slot is already booked', 'detail')
})

await test('Appointment service reads seeded appointments in demo mode', async () => {
  const list = await appointmentService.listAppointments({ patientId: 'P-1002' })
  assert(list.length > 0, 'no appointments returned')
  assert(list.every(a => a.patientId === 'P-1002'), 'patient filter leaked other patients')
})

await test('Patient service reads the seeded record in demo mode', async () => {
  const record = await patientService.getPatient('P-1002')
  assert(record && record.id === 'P-1002', 'patient record not returned')
  assertEqual(await patientService.getPatient('P-0000'), null, 'unknown patient')
})

// ---------------------------------------------------------------------------
// Routes
// ---------------------------------------------------------------------------

await test('App.jsx declares no duplicate routes', () => {
  const source = readFileSync(path.join(ROOT, 'src', 'App.jsx'), 'utf8')
  const routes = []
  let portal = null
  source.split('\n').forEach(raw => {
    const line = raw.trim()
    const portalMatch = line.match(/element=\{<PortalLayout portal="(\w+)" \/>\}/)
    if (portalMatch) {
      portal = portalMatch[1]
      routes.push('/' + portal)
      return
    }
    if (line === '</Route>') {
      portal = null
      return
    }
    const child = line.match(/^<Route path="([^"]*)" element=/)
    if (!child || !portal) return
    if (child[1]) routes.push(`/${portal}/${child[1]}`)
  })
  const seen = new Set()
  const duplicates = routes.filter(r => (seen.has(r) ? true : (seen.add(r), false)))
  assertEqual(duplicates.length, 0, `duplicate routes: ${duplicates.join(', ')}`)
  assert(routes.length >= 40, `only ${routes.length} portal routes parsed`)
})

await test('Every sidebar link points at a declared route', () => {
  const source = readFileSync(path.join(ROOT, 'src', 'App.jsx'), 'utf8')
  const declared = new Set()
  let portal = null
  source.split('\n').forEach(raw => {
    const line = raw.trim()
    const portalMatch = line.match(/element=\{<PortalLayout portal="(\w+)" \/>\}/)
    if (portalMatch) {
      portal = portalMatch[1]
      declared.add('/' + portal)
      return
    }
    if (line === '</Route>') {
      portal = null
      return
    }
    const child = line.match(/^<Route path="([^"]*)" element=/)
    if (!child || !portal) return
    if (child[1] && !child[1].includes(':')) declared.add(`/${portal}/${child[1]}`)
  })
  const navSource = readFileSync(path.join(ROOT, 'src', 'utils', 'nav.js'), 'utf8')
  const links = [...navSource.matchAll(/'(\/[^']*)'/g)].map(m => m[1])
  const dead = links.filter(link => !declared.has(link))
  assertEqual(dead.length, 0, `sidebar links with no route: ${dead.join(', ')}`)
})


// ---------------------------------------------------------------------------
// Design system and V1 scope (UI correction pass, Dec 2026)
// ---------------------------------------------------------------------------

const css = readFileSync(path.join(ROOT, 'src', 'styles', 'global.css'), 'utf8')
const read = (...p) => readFileSync(path.join(ROOT, 'src', ...p), 'utf8')

// Values copied from the handoff tokens.json (primitive + key semantic roles).
const HANDOFF_TOKENS = {
  '--limestone-0': '#FFFEFB', '--limestone-50': '#FBF8F3', '--limestone-100': '#F5F1EA', '--limestone-150': '#EFE9E0',
  '--limestone-200': '#E6DFD4', '--limestone-300': '#D6CDBF', '--limestone-400': '#ADA598', '--limestone-500': '#827C72',
  '--limestone-600': '#635F59', '--limestone-700': '#48504B', '--limestone-800': '#2D3532', '--limestone-900': '#18201D',
  '--forest-50': '#EEF5F1', '--forest-100': '#DCEBE4', '--forest-200': '#B8D5C9', '--forest-300': '#8DB9A8',
  '--forest-400': '#5F9885', '--forest-500': '#3D7A67', '--forest-600': '#2B6151', '--forest-700': '#1F4D42',
  '--forest-800': '#183D35', '--forest-900': '#112D27', '--forest-950': '#0B1F1B',
  '--terracotta-50': '#FCF1EA', '--terracotta-100': '#F7E2D5', '--terracotta-200': '#EFC4AA', '--terracotta-300': '#E4A27F',
  '--terracotta-400': '#D38259', '--terracotta-500': '#BC5F35', '--terracotta-600': '#A24C26', '--terracotta-700': '#853D1F',
  '--terracotta-800': '#67301A', '--terracotta-900': '#4B2414',
  '--success': '#3C6B1F', '--success-bg': '#E8F0DC', '--warning': '#8A5A00', '--warning-bg': '#FBF0D6',
  '--error': '#A3213F', '--error-bg': '#F8E3E8', '--info': '#2D5A86', '--info-bg': '#E3ECF5', '--action-destructive': '#A3213F'
}

await test('global.css defines every handoff colour token with the approved value', () => {
  const bad = Object.entries(HANDOFF_TOKENS).filter(([k, v]) => !new RegExp(`${k}:\\s*${v};`, 'i').test(css))
  assertEqual(bad.length, 0, `tokens missing or changed: ${bad.map(b => b[0]).join(', ')}`)
})

await test('Approved type families and radius/elevation tokens are wired', () => {
  ;['Alexandria', 'IBM Plex Sans', 'IBM Plex Mono', 'Noto Sans Arabic'].forEach(f => assert(css.includes(`'${f}'`), `font ${f} missing from global.css`))
  ;['--radius-m: 12px', '--radius-l: 16px', '--radius-xl: 24px'].forEach(t => assert(css.includes(t), `${t} missing`))
  assert(css.includes('0 1px 0 rgba(255, 255, 255, .8) inset, 0 1px 2px rgba(24, 32, 29, .06)'), 'elevation.1 value changed')
  const html = readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  ;['Alexandria', 'IBM+Plex+Sans', 'IBM+Plex+Mono', 'Noto+Sans+Arabic'].forEach(f => assert(html.includes(f), `index.html does not load ${f}`))
})

await test('Appointment statuses map to the backend-enum chip tones', () => {
  assertEqual(tone('Confirmed'), 'confirmed', 'Confirmed')
  assertEqual(tone('Pending'), 'pending', 'Pending')
  assertEqual(tone('Completed'), 'completed', 'Completed')
  assertEqual(tone('Cancelled'), 'cancelled', 'Cancelled')
  assertEqual(tone('no_show'), 'noshow', 'no_show')
  assertEqual(tone('Active'), 'success', 'Active')
  assertEqual(tone('Suspended'), 'info', 'Suspended')
  assertEqual(tone('Pending Review'), 'warn', 'Pending Review')
  assertEqual(tone('No Active Visit'), 'neutral', '"No Active Visit" must not read as success')
})

await test('Every portal nav item has an Arabic label and a known icon', () => {
  const navItem = read('components', 'navigation', 'NavItem.jsx')
  Object.entries(NAV).forEach(([portal, cfg]) => {
    assert(cfg.labelAr && cfg.eyebrowAr, `${portal} has no Arabic portal label`)
    cfg.items.forEach(([en, to, icon, ar]) => {
      assert(ar && ar.trim(), `${portal} ${en} has no Arabic label`)
      assert(new RegExp(`\\b${icon}\\b`).test(navItem), `${portal} ${en} uses unknown icon ${icon}`)
    })
    assert(cfg.items.some(i => i[4]), `${portal} has no tab-bar items`)
  })
})

await test('KPI numbers are not animated (doc 16 §4: no count-up)', () => {
  const ui = read('components', 'common', 'ui.jsx')
  assert(!/AnimatedCounter/.test(ui), 'ui.jsx still uses AnimatedCounter for KPIs')
})

await test('No ratings or reviews are shown to patients (DEC-15)', () => {
  const findCare = read('pages', 'patient', 'FindCarePages.jsx')
  assert(!/\.rating\b|Highest Rated|★/.test(findCare), 'FindCarePages still renders ratings')
})

await test('Patient booking never claims a confirmed provider booking (GAP-01)', () => {
  const findCare = read('pages', 'patient', 'FindCarePages.jsx')
  assert(!/Confirmed Successfully|registered and verified/i.test(findCare), 'booking result still claims a confirmed booking')
  assert(/handed to the front desk/i.test(findCare), 'booking result does not explain the front-desk handoff')
})

await test('Out-of-V1 demo features carry a scope note', () => {
  const need = [
    ['pages', 'patient', 'PatientPages.jsx'],
    ['pages', 'patient', 'FindCarePages.jsx'],
    ['pages', 'teleconsult', 'TeleconsultPages.jsx'],
    ['pages', 'doctor', 'DoctorAIReports.jsx'],
    ['pages', 'receptionist', 'ReceptionPages.jsx']
  ]
  const missing = need.filter(p => !/<ScopeNote/.test(read(...p))).map(p => p.join('/'))
  assertEqual(missing.length, 0, `no scope note in: ${missing.join(', ')}`)
})

await test('Lab values render through the shared ink-only result table', () => {
  const rt = read('components', 'common', 'ResultTable.jsx')
  assert(!/#A3213F|var\(--error\)|color:\s*'red'/i.test(rt), 'result table colours flags red')
  ;[['pages', 'laboratory', 'LabPages.jsx'], ['pages', 'patient', 'RecordPages.jsx']].forEach(p =>
    assert(/<ResultTable/.test(read(...p)), `${p.join('/')} does not use ResultTable`))
})

await test('Pages do not hardcode another organisation name', () => {
  const offenders = sourceFiles
    .filter(f => f.includes(`${path.sep}pages${path.sep}`))
    .filter(f => /Al Salam International Hospital|Nile Diagnostic Labs/.test(readFileSync(f, 'utf8')))
    .map(f => path.relative(ROOT, f))
  assertEqual(offenders.length, 0, `hardcoded organisation names in: ${offenders.join(', ')}`)
})

await test('Pages do not nest a second .main layout wrapper', () => {
  const offenders = sourceFiles
    .filter(f => f.includes(`${path.sep}pages${path.sep}`) && f.endsWith('.jsx'))
    .filter(f => /className="main"/.test(readFileSync(f, 'utf8')))
    .map(f => path.relative(ROOT, f))
  assertEqual(offenders.length, 0, `nested .main in: ${offenders.join(', ')}`)
})

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------

console.log('')
if (failures.length) {
  console.log(`=== ${failures.length} check(s) failed, ${passed} passed ===`)
  failures.forEach(f => console.log(` - ${f.name}: ${f.message}`))
  process.exitCode = 1
} else {
  console.log(`=== All ${passed} checks passed ===`)
}

// MedMind User Accounts, RBAC Roles, and Permissions

import { DEMO_PATIENT_ID, DEMO_DOCTOR_ID, DEMO_ORG_ID } from './identity.js'

// Each demo account carries the ids the app resolves its session identity from
// (see hooks/useCurrentUser.js): patientId for a patient session, staffId for a staff
// session, and orgId for the tenant scope.
export const DEMO_ACCOUNTS = [
  {
    roleKey: 'patient',
    role: 'Patient',
    name: 'Marwan Mohamed',
    email: 'marwan@demo.med',
    password: 'Password@2026',
    patientId: DEMO_PATIENT_ID,
    staffId: null,
    orgId: null,
    avatar: 'MM',
    description: 'Registered Patient with EHR & Active Teleconsultations'
  },
  {
    roleKey: 'doctor',
    role: 'Doctor',
    name: 'Dr. Salma Hassan',
    email: 'salma@demo.med',
    password: 'Password@2026',
    patientId: null,
    staffId: DEMO_DOCTOR_ID,
    orgId: DEMO_ORG_ID,
    avatar: 'SH',
    description: 'Consultant Dermatologist at Al Salam International Hospital'
  },
  {
    roleKey: 'reception',
    role: 'Receptionist',
    name: 'Reception 01 (Dalia Nabil)',
    email: 'rec1@demo.med',
    password: 'Password@2026',
    patientId: null,
    staffId: 'stf-rec-01',
    orgId: DEMO_ORG_ID,
    avatar: 'DN',
    description: 'Front Desk & Patient Triage Officer'
  },
  {
    roleKey: 'provider',
    role: 'Provider Admin',
    name: 'Provider Admin (Karim Fouad)',
    email: 'padmin@demo.med',
    password: 'Password@2026',
    patientId: null,
    staffId: 'stf-adm-01',
    orgId: DEMO_ORG_ID,
    avatar: 'KF',
    description: 'Hospital Administrator (Al Salam International Hospital)'
  },
  {
    roleKey: 'lab',
    role: 'Laboratory Staff',
    name: 'Lab Staff 02 (Ahmed Rashed)',
    email: 'lab2@demo.med',
    password: 'Password@2026',
    patientId: null,
    staffId: 'stf-lab-01',
    orgId: 'pr4',
    avatar: 'AR',
    description: 'Clinical Laboratory Specialist (Nile Diagnostic Labs)'
  },
  {
    roleKey: 'admin',
    role: 'Platform Admin',
    name: 'Platform Admin (System Supervisor)',
    email: 'admin@demo.med',
    password: 'Password@2026',
    patientId: null,
    staffId: 'stf-sys-01',
    orgId: null,
    avatar: 'PA',
    description: 'Platform Super Administrator with Multi-Tenant Governance'
  }
]

export const seedUsers = [
  { id: 'U-1', name: 'Marwan Mohamed', email: 'marwan@demo.med', role: 'Patient', orgId: null, status: 'Active', last: 'Just now' },
  { id: 'U-2', name: 'Dr. Salma Hassan', email: 'salma@demo.med', role: 'Doctor', orgId: 'pr1', status: 'Active', last: '10 min ago' },
  { id: 'U-3', name: 'Dr. Omar Ali', email: 'omar@demo.med', role: 'Doctor', orgId: 'pr2', status: 'Active', last: 'Yesterday' },
  { id: 'U-4', name: 'Reception 01 (Dalia Nabil)', email: 'rec1@demo.med', role: 'Receptionist', orgId: 'pr1', status: 'Active', last: '5 min ago' },
  { id: 'U-5', name: 'Lab Staff 02 (Ahmed Rashed)', email: 'lab2@demo.med', role: 'Laboratory Staff', orgId: 'pr4', status: 'Active', last: '30 min ago' },
  { id: 'U-6', name: 'Provider Admin (Karim Fouad)', email: 'padmin@demo.med', role: 'Provider Admin', orgId: 'pr1', status: 'Active', last: '1 hour ago' },
  { id: 'U-7', name: 'Platform Admin (System Supervisor)', email: 'admin@demo.med', role: 'Platform Admin', orgId: null, status: 'Active', last: 'Just now' },
  { id: 'U-8', name: 'Dr. Hana Fouad', email: 'hana@demo.med', role: 'Doctor', orgId: 'pr5', status: 'Active', last: '3 days ago' },
  { id: 'U-9', name: 'Dr. Ahmed Khaled', email: 'ahmed@demo.med', role: 'Doctor', orgId: 'pr1', status: 'Active', last: '4 hours ago' }
]

export const roles = [
  'Patient',
  'Doctor',
  'Receptionist',
  'Provider Admin',
  'Laboratory Staff',
  'Platform Admin'
]

export const permissions = [
  'View Patients',
  'View Medical Records',
  'Create Clinical Notes',
  'Review AI Documentation Drafts',
  'Approve Clinical Reports',
  'Release Laboratory Reports',
  'Manage Appointments',
  'Patient Check-In',
  'Conduct Teleconsultations',
  'Manage Doctors',
  'Manage Healthcare Facilities',
  'View Operational Analytics',
  'View Audit Logs'
]

export const defaultGrants = {
  Patient: [
    'View Medical Records',
    'Manage Appointments',
    'Conduct Teleconsultations'
  ],
  Doctor: [
    'View Patients',
    'View Medical Records',
    'Create Clinical Notes',
    'Review AI Documentation Drafts',
    'Approve Clinical Reports',
    'Conduct Teleconsultations'
  ],
  Receptionist: [
    'View Patients',
    'Manage Appointments',
    'Patient Check-In'
  ],
  'Laboratory Staff': [
    'Release Laboratory Reports',
    'Review AI Documentation Drafts'
  ],
  'Provider Admin': [
    'View Patients',
    'Manage Appointments',
    'Manage Doctors',
    'View Operational Analytics'
  ],
  'Platform Admin': [
    'Manage Healthcare Facilities',
    'Manage Doctors',
    'View Operational Analytics',
    'View Audit Logs'
  ]
}

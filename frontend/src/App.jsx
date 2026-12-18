import { Routes, Route } from 'react-router-dom'
import NotFound from './pages/public/NotFound'
import PortalLayout from './layouts/PortalLayout'
import Home from './pages/public/Home'
import { Login, Register } from './pages/auth/Auth'
import { PDash, Appointments, Assistant, Messages } from './pages/patient/PatientPages'
import { FindCare, ProviderDetails, Book } from './pages/patient/FindCarePages'
import { Record, Reports, ReportDetail } from './pages/patient/RecordPages'
import {
  ProvDash, ProvAppts, ProvPatients, ProvPatient,
  ProvDoctors, ProvBranches, ProvReports
} from './pages/provider/ProviderPages'
import { DocDash, DocPatients, DocChart } from './pages/doctor/DoctorPages'
import Schedule from './pages/doctor/SchedulePage'
import StaffReport from './pages/doctor/StaffReport'
import { DoctorAIReportsList, DoctorAIReportDetail } from './pages/doctor/DoctorAIReports'
import { Reception, Escalations } from './pages/receptionist/ReceptionPages'
import { LabDash, LabQueue, LabReview } from './pages/laboratory/LabPages'
import {
  AdminOv, AdminProviders, AdminOrg, AdminUsers,
  AdminRoles, AdminAudit
} from './pages/admin/AdminPages'
import { TeleconsultHub, TeleconsultRoom } from './pages/teleconsult/TeleconsultPages'
import { PlatformAnalytics, ProviderAnalytics, DoctorAnalytics } from './pages/analytics/AnalyticsPages'

export default function App() {
  return (
    <Routes>
      {/* Public Pages */}
      <Route path="/" element={<Home />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />

      {/* Patient Portal */}
      <Route path="/patient" element={<PortalLayout portal="patient" />}>
        <Route index element={<PDash />} />
        <Route path="find-care" element={<FindCare />} />
        <Route path="providers/:id" element={<ProviderDetails />} />
        <Route path="book" element={<Book />} />
        <Route path="appointments" element={<Appointments />} />
        <Route path="teleconsult" element={<TeleconsultHub role="patient" />} />
        <Route path="teleconsult/room/:id" element={<TeleconsultRoom role="patient" />} />
        <Route path="record" element={<Record />} />
        <Route path="reports" element={<Reports />} />
        <Route path="reports/:id" element={<ReportDetail />} />
        <Route path="assistant" element={<Assistant />} />
        <Route path="messages" element={<Messages />} />
      </Route>

      {/* Provider Administrator Portal */}
      <Route path="/provider" element={<PortalLayout portal="provider" />}>
        <Route index element={<ProvDash />} />
        <Route path="appointments" element={<ProvAppts />} />
        <Route path="patients" element={<ProvPatients />} />
        <Route path="patients/:id" element={<ProvPatient />} />
        <Route path="patients/:id/reports/:rid" element={<StaffReport role="provider" />} />
        <Route path="doctors" element={<ProvDoctors />} />
        <Route path="branches" element={<ProvBranches />} />
        <Route path="reports" element={<ProvReports />} />
        <Route path="analytics" element={<ProviderAnalytics />} />
      </Route>

      {/* Doctor Portal */}
      <Route path="/doctor" element={<PortalLayout portal="doctor" />}>
        <Route index element={<DocDash />} />
        <Route path="schedule" element={<Schedule />} />
        <Route path="patients" element={<DocPatients />} />
        <Route path="patients/:id" element={<DocChart />} />
        <Route path="patients/:id/reports/:rid" element={<StaffReport role="doctor" />} />
        <Route path="teleconsult" element={<TeleconsultHub role="doctor" />} />
        <Route path="teleconsult/room/:id" element={<TeleconsultRoom role="doctor" />} />
        <Route path="ai-reports" element={<DoctorAIReportsList />} />
        <Route path="ai-reports/:id" element={<DoctorAIReportDetail />} />
        <Route path="analytics" element={<DoctorAnalytics />} />
      </Route>

      {/* Receptionist Portal */}
      <Route path="/reception" element={<PortalLayout portal="reception" />}>
        {/* Check-in happens on the desk page itself; there is no separate alias route. */}
        <Route index element={<Reception />} />
        <Route path="escalations" element={<Escalations />} />
      </Route>

      {/* Laboratory Staff Portal */}
      <Route path="/lab" element={<PortalLayout portal="lab" />}>
        <Route index element={<LabDash />} />
        <Route path="queue" element={<LabQueue />} />
        <Route path="review/:id" element={<LabReview />} />
        {/* Result upload is part of the queue page; there is no separate alias route. */}
      </Route>

      {/* Platform Administrator Portal */}
      <Route path="/admin" element={<PortalLayout portal="admin" />}>
        <Route index element={<AdminOv />} />
        <Route path="providers" element={<AdminProviders />} />
        <Route path="providers/:id" element={<AdminOrg />} />
        <Route path="users" element={<AdminUsers />} />
        <Route path="roles" element={<AdminRoles />} />
        <Route path="analytics" element={<PlatformAnalytics />} />
        <Route path="audit" element={<AdminAudit />} />
      </Route>

      {/* 404 Fallback */}
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}

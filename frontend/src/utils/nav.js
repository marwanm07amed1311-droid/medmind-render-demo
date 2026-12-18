// Navigation for the six MedMind role workspaces.
// Item tuple: [label EN, route, icon, label AR, tab?]. `tab: true` items fill the bottom tab bar
// (≤ 1023 px, max 4 + "More"); everything stays reachable from the sidebar, rail and the More sheet.
// Labels use sentence case to match the web frames (A-01-web, PA-01).
import { DEMO_ACCOUNTS } from '../data/mockAdmin.js'

export const NAV = {
  patient: {
    label: 'Patient',
    labelAr: 'المريض',
    eyebrow: 'Patient',
    eyebrowAr: 'المريض',
    items: [
      ['Home', '/patient', 'Home', 'الرئيسية', true],
      ['Find care', '/patient/find-care', 'Search', 'ابحث عن رعاية', true],
      ['Book a visit', '/patient/book', 'CalendarPlus', 'احجز موعدًا'],
      ['Appointments', '/patient/appointments', 'CalendarDays', 'مواعيدي', true],
      ['Video visits', '/patient/teleconsult', 'Video', 'الزيارات المرئية'],
      ['Medical record', '/patient/record', 'ClipboardList', 'ملفي الطبي'],
      ['Reports', '/patient/reports', 'FileText', 'التقارير', true],
      ['AI assistant', '/patient/assistant', 'Bot', 'المساعد الذكي'],
      ['Messages', '/patient/messages', 'MessageCircle', 'الرسائل']
    ]
  },
  provider: {
    label: 'Provider admin',
    labelAr: 'إدارة المنشأة',
    eyebrow: 'Provider admin',
    eyebrowAr: 'إدارة المنشأة',
    items: [
      ['Overview', '/provider', 'BarChart3', 'نظرة عامة', true],
      ['Appointments', '/provider/appointments', 'CalendarDays', 'المواعيد', true],
      ['Patients', '/provider/patients', 'Users', 'المرضى', true],
      ['Doctors', '/provider/doctors', 'Stethoscope', 'الأطباء', true],
      ['Branches', '/provider/branches', 'Building', 'الفروع'],
      ['Diagnostic reports', '/provider/reports', 'FileText', 'التقارير التشخيصية'],
      ['Analytics', '/provider/analytics', 'Activity', 'التحليلات']
    ]
  },
  doctor: {
    label: 'Doctor',
    labelAr: 'الطبيب',
    eyebrow: 'Doctor',
    eyebrowAr: 'الطبيب',
    items: [
      ['Today', '/doctor', 'Home', 'اليوم', true],
      ['Schedule', '/doctor/schedule', 'CalendarClock', 'الجدول', true],
      ['Patients', '/doctor/patients', 'Users', 'المرضى', true],
      ['Video clinic', '/doctor/teleconsult', 'Video', 'العيادة المرئية'],
      ['AI report review', '/doctor/ai-reports', 'Sparkles', 'مراجعة تقارير الذكاء الاصطناعي', true],
      ['Analytics', '/doctor/analytics', 'Activity', 'التحليلات']
    ]
  },
  reception: {
    label: 'Front desk',
    labelAr: 'الاستقبال',
    eyebrow: 'Front desk',
    eyebrowAr: 'الاستقبال',
    items: [
      ['Front desk', '/reception', 'Home', 'مكتب الاستقبال', true],
      ['AI escalations', '/reception/escalations', 'TriangleAlert', 'التصعيدات', true]
    ]
  },
  lab: {
    label: 'Laboratory',
    labelAr: 'المختبر',
    eyebrow: 'Laboratory',
    eyebrowAr: 'المختبر',
    items: [
      ['Workbench', '/lab', 'FlaskConical', 'منصة المختبر', true],
      ['Report queue', '/lab/queue', 'ClipboardList', 'قائمة التقارير', true]
    ]
  },
  admin: {
    label: 'Platform admin',
    labelAr: 'إدارة المنصة',
    eyebrow: 'Platform admin',
    eyebrowAr: 'إدارة المنصة',
    items: [
      ['Overview', '/admin', 'LayoutGrid', 'نظرة عامة', true],
      ['Providers', '/admin/providers', 'Building2', 'مقدمو الخدمة', true],
      ['Users', '/admin/users', 'Users', 'المستخدمون', true],
      ['Roles & permissions', '/admin/roles', 'ShieldCheck', 'الأدوار والصلاحيات'],
      ['Analytics', '/admin/analytics', 'BarChart3', 'التحليلات'],
      ['Audit log', '/admin/audit', 'ScrollText', 'سجل التدقيق', true]
    ]
  }
}

export const DEMO = DEMO_ACCOUNTS.map(a => [
  a.roleKey,
  a.role,
  a.name,
  `/${a.roleKey}`
])

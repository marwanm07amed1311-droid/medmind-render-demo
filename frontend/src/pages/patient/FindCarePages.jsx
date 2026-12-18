import { useState, useMemo } from 'react'
import { Link, useParams, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Hospital, Sparkles, Stethoscope, FlaskConical, ScanLine, HeartHandshake,
  MapPin, Phone, Clock, Calendar, CheckCircle, Video, User, FileText,
  Star, ChevronRight, AlertCircle, ArrowLeft, ShieldCheck
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import useAsync from '../../hooks/useAsync'
import { listProviders } from '../../services/providerService'
import {
  providers, doctors, byId, dates, FACILITY_TYPES, OWNERSHIP_CATEGORIES,
  SPECIALTIES, GOVERNORATES, catLabel
} from '../../data/mockProviders'
import { mergeOrgs } from '../../utils/orgs'
import { freeSlots, nextSlot, TODAY } from '../../utils/slots'
import { Page, Btn, Notice, Async, KV, Table, Crumbs, Badge, ScopeNote } from '../../components/common/ui'
import { fmtDate, fmt12 } from '../../utils/format'

const ICON_MAP = {
  Hospital,
  Sparkles,
  Stethoscope,
  FlaskConical,
  ScanLine,
  HeartHandshake
}

const docsOf = (o, docList = doctors) => docList.filter(d => d.providerId === o.id)

export function FindCare() {
  const s = useDemo()
  const st = useAsync(listProviders, [])
  const [params] = useSearchParams()

  const blank = {
    cat: params.get('cat') || '',
    ownership: '',
    gov: '',
    dist: '',
    sp: params.get('sp') || '',
    visit: '',
    q: '',
    sort: 'name'
  }

  const [f, setF] = useState(blank)
  const set = k => e => setF({ ...f, [k]: e.target.value })

  return (
    <Page
      title={s.lang === 'ar' ? 'ابحث عن رعاية' : 'Find care'}
      sub={s.lang === 'ar' ? 'المستشفيات والعيادات والمعامل ومراكز الأشعة على MedMind' : 'Hospitals, clinics, laboratories and imaging centres on MedMind.'}
    >
      <Async state={st}>
        {base => {
          const all = mergeOrgs(base, s).filter(o => o.status === 'Active')

          // Available districts based on selected governorate
          const currentGov = GOVERNORATES.find(g => g.name === f.gov)
          const availableDistricts = currentGov ? currentGov.districts : []

          const filtered = all.filter(o => {
            if (f.cat && o.category !== f.cat) return false
            if (f.ownership && o.ownership !== f.ownership) return false
            if (f.gov && o.governorate !== f.gov) return false
            if (f.dist && o.district !== f.dist) return false
            if (f.sp && !o.specialties.includes(f.sp)) return false
            if (f.visit && !o.visits.includes(f.visit)) return false
            if (f.q) {
              const query = f.q.toLowerCase()
              const matchName = o.name.toLowerCase().includes(query) || (o.nameAr && o.nameAr.includes(query))
              const matchLoc = o.location.toLowerCase().includes(query)
              const matchDocs = docsOf(o).some(d => d.name.toLowerCase().includes(query) || (d.nameAr && d.nameAr.includes(query)))
              if (!matchName && !matchLoc && !matchDocs) return false
            }
            return true
          }).sort((a, b) => {
            if (f.sort === 'doctors') return docsOf(b).length - docsOf(a).length
            return a.name.localeCompare(b.name)
          })

          const isFiltered = JSON.stringify(f) !== JSON.stringify(blank)

          return (
            <>
              {/* Facility Category Badges */}
              <div className="grid" role="group" aria-label="Facility types" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 12 }}>
                <button
                  type="button"
                  className={'cat' + (!f.cat ? ' on' : '')}
                  onClick={() => setF({ ...f, cat: '' })}
                >
                  <Hospital size={22} color="var(--teal)" />
                  <b>{all.length}</b>
                  <span>{s.lang === 'ar' ? 'جميع المنشآت الطبية' : 'All Facilities'}</span>
                </button>
                {FACILITY_TYPES.map(c => {
                  const IconComp = ICON_MAP[c.icon] || Hospital
                  const count = all.filter(o => o.category === c.id).length
                  return (
                    <button
                      key={c.id}
                      type="button"
                      className={'cat' + (f.cat === c.id ? ' on' : '')}
                      onClick={() => setF({ ...f, cat: c.id })}
                    >
                      <IconComp size={22} color="var(--teal)" />
                      <b>{count}</b>
                      <span>{s.lang === 'ar' ? c.labelAr : c.label}</span>
                    </button>
                  )
                })}
              </div>

              {/* Advanced Multi-Facet Filter Bar */}
              <div className="card filters">
                <label>
                  {s.lang === 'ar' ? 'بحث بالاسم أو الطبيب' : 'Search Facility or Doctor'}
                  <input
                    value={f.q}
                    onChange={set('q')}
                    placeholder={s.lang === 'ar' ? 'مثال: السلام، قصر العيني، د. سلمى...' : 'e.g. Al Salam, Kasr Al-Aini, Dr. Salma...'}
                  />
                </label>

                <label>
                  {s.lang === 'ar' ? 'المحافظة' : 'Governorate'}
                  <select value={f.gov} onChange={e => setF({ ...f, gov: e.target.value, dist: '' })}>
                    <option value="">{s.lang === 'ar' ? 'جميع المحافظات' : 'All Governorates'}</option>
                    {GOVERNORATES.map(g => (
                      <option key={g.id} value={g.name}>
                        {s.lang === 'ar' ? g.nameAr : g.name}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  {s.lang === 'ar' ? 'المنطقة / الحي' : 'District'}
                  <select value={f.dist} onChange={set('dist')} disabled={!f.gov}>
                    <option value="">{s.lang === 'ar' ? 'جميع المناطق' : 'All Districts'}</option>
                    {availableDistricts.map(d => (
                      <option key={d} value={d}>{d}</option>
                    ))}
                  </select>
                </label>

                <label>
                  {s.lang === 'ar' ? 'التخصص الطبي' : 'Medical Specialty'}
                  <select value={f.sp} onChange={set('sp')}>
                    <option value="">{s.lang === 'ar' ? 'جميع التخصصات' : 'All Specialties'}</option>
                    {SPECIALTIES.map(sp => (
                      <option key={sp.id} value={sp.id}>
                        {s.lang === 'ar' ? sp.labelAr : sp.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  {s.lang === 'ar' ? 'تبعية المنشأة' : 'Ownership Category'}
                  <select value={f.ownership} onChange={set('ownership')}>
                    <option value="">{s.lang === 'ar' ? 'جميع القطاعات' : 'All Ownership Types'}</option>
                    {OWNERSHIP_CATEGORIES.map(o => (
                      <option key={o.id} value={o.id}>
                        {s.lang === 'ar' ? o.labelAr : o.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  {s.lang === 'ar' ? 'نوع الاستشارة' : 'Consultation Mode'}
                  <select value={f.visit} onChange={set('visit')}>
                    <option value="">{s.lang === 'ar' ? 'أي وسيلة' : 'Any Mode'}</option>
                    <option value="In-person">{s.lang === 'ar' ? 'كشف بالعيادة (حضوري)' : 'In-person Clinic'}</option>
                    <option value="Online">{s.lang === 'ar' ? 'استشارة مرئية (عن بُعد)' : 'Online Teleconsultation'}</option>
                  </select>
                </label>

                <label>
                  {s.lang === 'ar' ? 'ترتيب حسب' : 'Sort By'}
                  <select value={f.sort} onChange={set('sort')}>
                    <option value="name">{s.lang === 'ar' ? 'الاسم أبجدياً' : 'Name (A–Z)'}</option>
                    <option value="doctors">{s.lang === 'ar' ? 'عدد الأطباء' : 'Most doctors'}</option>
                  </select>
                </label>

                {isFiltered && (
                  <div style={{ display: 'flex', alignItems: 'flex-end' }}>
                    <Btn o onClick={() => setF(blank)}>
                      {s.lang === 'ar' ? 'إعادة ضبط الفلاتر' : 'Clear Filters'}
                    </Btn>
                  </div>
                )}
              </div>

              {/* Providers Results Grid */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span className="mu">
                  {s.lang === 'ar' ? `تم العثور على ${filtered.length} منشأة طبية` : `Found ${filtered.length} healthcare facilities`}
                </span>
              </div>

              {filtered.length ? (
                <div className="grid">
                  {filtered.map(o => {
                    const ds = docsOf(o)
                    const ownershipObj = OWNERSHIP_CATEGORIES.find(x => x.id === o.ownership)
                    return (
                      <div key={o.id} className="card" style={{ display: 'grid', gap: 12, minWidth: 0, overflowWrap: 'anywhere', alignContent: 'start' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                          <div style={{ display: 'flex', gap: 12 }}>
                            <span className="logo-sm">{o.name[0]}</span>
                            <div>
                              <h3 style={{ fontSize: 16 }}>{s.lang === 'ar' && o.nameAr ? o.nameAr : o.name}</h3>
                              <div className="row" style={{ marginTop: 4 }}>
                                <span className="badge type">{catLabel(o.category)}</span>
                                {ownershipObj && (
                                  <span className="badge navy" style={{ fontSize: 11 }}>
                                    {s.lang === 'ar' ? ownershipObj.labelAr : ownershipObj.label}
                                  </span>
                                )}
                              </div>
                            </div>
                          </div>
                        </div>

                        <div className="mu" style={{ fontSize: 12, display: 'grid', gap: 4 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <MapPin size={14} color="var(--teal)" />
                            <span>{o.location}</span>
                          </div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <Phone size={14} color="var(--teal)" />
                            <span>{o.phone}</span>
                          </div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <Clock size={14} color="var(--teal)" />
                            <span>{o.hours}</span>
                          </div>
                        </div>

                        <div style={{ fontSize: 13 }}>
                          <b>{s.lang === 'ar' ? 'التخصصات:' : 'Specialties:'}</b>{' '}
                          <span className="mu">{o.specialties.slice(0, 4).join(', ') + (o.specialties.length > 4 ? '...' : '')}</span>
                        </div>

                        <div style={{ fontSize: 13 }}>
                          <b>{s.lang === 'ar' ? 'الأطباء:' : 'Doctors:'}</b>{' '}
                          <span className="mu">
                            {ds.length > 0 ? ds.map(d => s.lang === 'ar' && d.nameAr ? d.nameAr : d.name).join(', ') : (s.lang === 'ar' ? 'غير مسجل أطباء' : 'No doctors listed')}
                          </span>
                        </div>

                        <div className="row" style={{ marginTop: 4 }}>
                          <Btn o to={'/patient/providers/' + o.id}>
                            {s.lang === 'ar' ? 'تفاصيل المنشأة' : 'View Facility'}
                          </Btn>
                          {ds.length > 0 && (
                            <Btn to={'/patient/book?provider=' + o.id}>
                              {s.lang === 'ar' ? 'حجز موعد' : 'Book Appointment'}
                            </Btn>
                          )}
                        </div>
                      </div>
                    )
                  })}
                </div>
              ) : (
                <div className="card" style={{ textAlign: 'center', padding: 40, display: 'grid', gap: 12, justifyItems: 'center' }}>
                  <AlertCircle size={36} color="var(--mu)" />
                  <h3>{s.lang === 'ar' ? 'لا توجد منشآت مطابقة للفلاتر المختارة' : 'No healthcare providers match your filters'}</h3>
                  <p className="mu">Try clearing some filter criteria to see more available options.</p>
                  <Btn o onClick={() => setF(blank)}>
                    {s.lang === 'ar' ? 'مسح الفلاتر' : 'Reset Filters'}
                  </Btn>
                </div>
              )}
            </>
          )
        }}
      </Async>
    </Page>
  )
}

export function ProviderDetails() {
  const { id } = useParams()
  const s = useDemo()
  const o = mergeOrgs(providers, s).find(x => x.id === id)

  if (!o || o.status !== 'Active') {
    return (
      <Notice type="err">
        Facility not found or unavailable. <Link to="/patient/find-care">Back to Find Care</Link>
      </Notice>
    )
  }

  const ds = docsOf(o)
  const ownershipObj = OWNERSHIP_CATEGORIES.find(x => x.id === o.ownership)

  return (
    <Page
      eyebrow={catLabel(o.category)}
      title={s.lang === 'ar' && o.nameAr ? o.nameAr : o.name}
      sub={`${ownershipObj?.label || 'Healthcare provider'} · ${o.location}`}
      actions={
        ds.length > 0 && (
          <Btn to={'/patient/book?provider=' + o.id}>
            {s.lang === 'ar' ? 'حجز موعد الآن' : 'Book Appointment'}
          </Btn>
        )
      }
    >
      <Crumbs
        items={[
          { to: '/patient/find-care', l: s.lang === 'ar' ? 'البحث عن رعاية' : 'Find Care' },
          { l: catLabel(o.category) },
          { l: o.name }
        ]}
      />

      <div className="grid">
        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <h3 style={{ fontSize: 16 }}>{s.lang === 'ar' ? 'بيانات الاتصال والموقع' : 'Contact & Geographic Information'}</h3>
          <div style={{ display: 'grid', gap: 8, fontSize: 13 }}>
            <div><b>Governorate:</b> {o.governorate}</div>
            <div><b>District:</b> {o.district}</div>
            <div><b>Address:</b> {o.location}</div>
            <div><b>Hotline / Telephone:</b> {o.phone}</div>
            <div><b>Working Hours:</b> {o.hours}</div>
            <div><b>Consultation Options:</b> {o.visits.join(', ')}</div>
          </div>
        </div>

        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <h3 style={{ fontSize: 16 }}>{s.lang === 'ar' ? 'الفروع والأقسام التابعة' : 'Branches & Key Services'}</h3>
          <div style={{ display: 'grid', gap: 8, fontSize: 13 }}>
            <div>
              <b>Branches in Egypt:</b>
              <ul style={{ margin: '4px 0 0 16px', padding: 0 }}>
                {o.branches.map(b => (
                  <li key={b.id}>{b.name}</li>
                ))}
              </ul>
            </div>
            <div><b>Specialties:</b> {o.specialties.join(', ')}</div>
            <div><b>Services:</b> {o.services.join(', ')}</div>
          </div>
        </div>
      </div>

      <h2>{s.lang === 'ar' ? 'الأطباء والعيادات المتاحة' : 'Associated Doctors & Clinical Schedule'}</h2>
      <Table
        rows={ds}
        empty="No doctors currently registered for online booking. Contact facility reception directly."
        cols={[
          {
            h: 'Doctor',
            render: d => (
              <div>
                <b>{s.lang === 'ar' && d.nameAr ? d.nameAr : d.name}</b>
                <div className="mu" style={{ fontSize: 12 }}>{d.title}</div>
              </div>
            )
          },
          { h: 'Specialty', k: 'specialty' },
          { h: 'Branch', k: 'branch' },
          { h: 'Experience', render: d => `${d.exp} years` },
          {
            h: 'Consultation Fee',
            render: d => (
              <div>
                <div>Clinic: <b>{d.fee} EGP</b></div>
                {d.onlineFee && <div className="mu">Online: {d.onlineFee} EGP</div>}
              </div>
            )
          },
          {
            h: 'Next Slot',
            render: d => {
              const n = nextSlot(s, d.id, dates)
              return n ? `${fmtDate(n.date)} at ${fmt12(n.time)}` : <span className="mu">Call facility</span>
            }
          },
          {
            h: '',
            render: d => (
              <Btn o to={`/patient/book?provider=${o.id}&doctor=${d.id}`}>
                {s.lang === 'ar' ? 'حجز' : 'Book'}
              </Btn>
            )
          }
        ]}
      />
    </Page>
  )
}

// 13-Stage Comprehensive Appointment Booking Wizard
const BOOKING_STEPS = [
  { id: 'governorate', label: '1. Governorate' },
  { id: 'district', label: '2. District' },
  { id: 'facility', label: '3. Healthcare Facility' },
  { id: 'specialty', label: '4. Specialty' },
  { id: 'doctor', label: '5. Doctor' },
  { id: 'visitType', label: '6. Visit Mode' },
  { id: 'date', label: '7. Date' },
  { id: 'time', label: '8. Time Slot' },
  { id: 'patientInfo', label: '9. Patient Info' },
  { id: 'symptoms', label: '10. Symptoms' },
  { id: 'review', label: '11. Summary' },
  { id: 'confirm', label: '12. Confirm' },
  { id: 'success', label: '13. Success' }
]

export function Book() {
  const s = useDemo()
  const [params] = useSearchParams()
  const nav = useNavigate()

  // Initial State derived from URL query parameters if present
  const initDocId = params.get('doctor')
  const initDoc = initDocId ? byId(doctors, initDocId) : null
  const initProvId = params.get('provider') || (initDoc ? initDoc.providerId : '')
  const initProv = initProvId ? byId(providers, initProvId) : null

  const [booking, setBooking] = useState({
    governorate: initProv ? initProv.governorate : 'Cairo',
    district: initProv ? initProv.district : '',
    facilityId: initProvId || '',
    specialty: initDoc ? initDoc.specialty : '',
    doctorId: initDocId || '',
    visitType: 'In-person', // 'In-person' or 'Online'
    date: dates[0] || TODAY,
    time: '',
    patientName: s.user?.name || 'Marwan Mohamed',
    patientPhone: s.user?.phone || '+20 100 000 0002',
    nationalId: s.user?.nationalId || '30106180102456',
    symptoms: '',
    emergencyDisclaimer: false
  })

  const [currentStepIndex, setCurrentStepIndex] = useState(initDoc ? 5 : initProv ? 3 : 0)
  const [completedApptId, setCompletedApptId] = useState(null)
  const [errorMsg, setErrorMsg] = useState('')

  // Derived filtered entities
  const allFacilities = mergeOrgs(providers, s).filter(o => o.status === 'Active')
  const facilitiesInGov = allFacilities.filter(o => !booking.governorate || o.governorate === booking.governorate)
  const selectedFacility = allFacilities.find(o => o.id === booking.facilityId)
  const facilitySpecialties = selectedFacility ? selectedFacility.specialties : SPECIALTIES.map(x => x.id)
  const facilityDoctors = doctors.filter(d =>
    (!booking.facilityId || d.providerId === booking.facilityId) &&
    (!booking.specialty || d.specialty === booking.specialty)
  )
  const selectedDoctor = byId(doctors, booking.doctorId)
  const availableSlots = selectedDoctor && booking.date ? freeSlots(s, selectedDoctor.id, booking.date) : []

  const updateBooking = patch => {
    setErrorMsg('')
    setBooking(prev => ({ ...prev, ...patch }))
  }

  const handleNext = () => {
    setErrorMsg('')
    // Validation per step
    if (currentStepIndex === 0 && !booking.governorate) {
      setErrorMsg('Please select a governorate.')
      return
    }
    if (currentStepIndex === 2 && !booking.facilityId) {
      setErrorMsg('Please select a healthcare facility.')
      return
    }
    if (currentStepIndex === 4 && !booking.doctorId) {
      setErrorMsg('Please choose an attending doctor.')
      return
    }
    if (currentStepIndex === 7 && !booking.time) {
      setErrorMsg('Please select an available appointment slot.')
      return
    }
    if (currentStepIndex === 8 && (!booking.patientName || !booking.patientPhone)) {
      setErrorMsg('Please confirm patient name and contact phone number.')
      return
    }
    if (currentStepIndex === 9 && !booking.symptoms.trim()) {
      setErrorMsg('Please enter symptoms or reason for visit.')
      return
    }

    if (currentStepIndex < BOOKING_STEPS.length - 1) {
      setCurrentStepIndex(prev => prev + 1)
    }
  }

  const handleBack = () => {
    setErrorMsg('')
    if (currentStepIndex > 0) {
      setCurrentStepIndex(prev => prev - 1)
    }
  }

  const handleFinalConfirm = () => {
    const apptId = s.book({
      providerId: booking.facilityId,
      branch: selectedDoctor?.branch || selectedFacility?.branches[0]?.name || 'Main Branch',
      doctorId: booking.doctorId,
      patientName: booking.patientName,
      patientPhone: booking.patientPhone,
      nationalId: booking.nationalId,
      date: booking.date,
      time: booking.time,
      visit: booking.visitType,
      specialty: booking.specialty,
      symptoms: booking.symptoms
    })

    if (!apptId) {
      setErrorMsg('Sorry, this time slot was just booked by another patient. Please choose another time slot.')
      setCurrentStepIndex(7) // Go back to time slot step
      return
    }

    setCompletedApptId(apptId)
    setCurrentStepIndex(12) // Success step
  }

  // Success Screen
  if (completedApptId) {
    return (
      <Page
        title={s.lang === 'ar' ? 'تم حفظ حجز العرض' : 'Demo booking saved'}
        sub={s.lang === 'ar' ? 'في الإصدار الأول يُحوَّل الطلب إلى مكتب الاستقبال للتأكيد.' : 'In V1 this request is handed to the front desk to confirm.'}
      >
        <div className="card raised" style={{ display: 'grid', gap: 18, padding: 28, maxWidth: 640, width: '100%', margin: '0 auto' }}>
          <Notice title={s.lang === 'ar' ? 'الحجز يتم عن طريق مكتب الاستقبال' : 'Booking is done by the front desk'}>
            {s.lang === 'ar'
              ? 'لم يُحجز أي موعد لدى مقدم الخدمة. اتصل بالفرع أو زُره لتأكيد الموعد. تم حفظ هذا الحجز في بيانات العرض المحلية فقط.'
              : 'Nothing was booked with the provider. Call or visit the branch to confirm a time. This booking is saved in local demo data only.'}
          </Notice>
          <dl className="kv" style={{ margin: 0 }}>
            <div><dt>{s.lang === 'ar' ? 'مرجع العرض' : 'Demo reference'}</dt><dd><bdi>{completedApptId}</bdi></dd></div>
            <div><dt>{s.lang === 'ar' ? 'مقدم الخدمة' : 'Provider'}</dt><dd className="text">{selectedFacility?.name}</dd></div>
            <div><dt>{s.lang === 'ar' ? 'الطبيب' : 'Doctor'}</dt><dd className="text">{selectedDoctor?.name} · {selectedDoctor?.specialty}</dd></div>
            <div><dt>{s.lang === 'ar' ? 'نوع الزيارة' : 'Visit'}</dt><dd className="text">{booking.visitType}</dd></div>
            <div><dt>{s.lang === 'ar' ? 'الموعد المطلوب' : 'Requested time'}</dt><dd><bdi>{fmtDate(booking.date)} · {fmt12(booking.time)}</bdi></dd></div>
            <div><dt>{s.lang === 'ar' ? 'المريض' : 'Patient'}</dt><dd className="text">{booking.patientName}</dd></div>
          </dl>
          <div className="row">
            <Btn to="/patient/appointments">{s.lang === 'ar' ? 'عرض المواعيد' : 'View appointments'}</Btn>
            <Btn o to="/patient">{s.lang === 'ar' ? 'العودة للرئيسية' : 'Back to home'}</Btn>
          </div>
        </div>
      </Page>
    )
  }

  return (
    <Page
      title={s.lang === 'ar' ? 'احجز موعدًا' : 'Book a visit'}
      sub={s.lang === 'ar' ? 'اختر مقدم الخدمة والطبيب والموعد. الدفع لدى مقدم الخدمة.' : 'Choose a provider, doctor and time. Price is paid at the provider.'}
    >
      <ScopeNote gap="GAP-01" title="Patient booking ends with a front-desk handoff in V1">
        This wizard walks through the full flow on sample data. The final step saves a demo booking only; nothing is sent to a provider.
      </ScopeNote>
      {/* Visual Stepper */}
      <div className="row" style={{ overflowX: 'auto', paddingBottom: 8 }}>
        {BOOKING_STEPS.slice(0, 12).map((st, i) => (
          <span
            key={st.id}
            className={'step' + (i === currentStepIndex ? ' on' : i < currentStepIndex ? ' done' : '')}
            style={{
              cursor: i < currentStepIndex ? 'pointer' : 'default',
              whiteSpace: 'nowrap',
              background: i < currentStepIndex ? 'var(--mint)' : undefined,
              color: i < currentStepIndex ? 'var(--teal-d)' : undefined
            }}
            onClick={() => {
              if (i < currentStepIndex) setCurrentStepIndex(i)
            }}
          >
            {st.label}
          </span>
        ))}
      </div>

      {errorMsg && (
        <div className="notice err" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <AlertCircle size={18} />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* STEP 1: Governorate */}
      {currentStepIndex === 0 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 1: Select Egyptian Governorate</h3>
          <p className="mu">Choose the administrative governorate to filter local healthcare facilities:</p>
          <div className="grid">
            {GOVERNORATES.map(g => (
              <button
                key={g.id}
                type="button"
                className={'opt' + (booking.governorate === g.name ? ' sel' : '')}
                onClick={() => {
                  updateBooking({ governorate: g.name, district: '', facilityId: '' })
                  setCurrentStepIndex(1)
                }}
              >
                <div style={{ fontSize: 18, fontWeight: 700 }}>{g.name}</div>
                <div className="mu">{g.nameAr}</div>
                <div style={{ fontSize: 12, marginTop: 6, color: 'var(--teal)' }}>
                  {g.districts.length} districts covered
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* STEP 2: District */}
      {currentStepIndex === 1 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 2: Select District in {booking.governorate}</h3>
          <p className="mu">Choose a specific district, or proceed with all districts:</p>
          <div className="grid">
            <button
              type="button"
              className={'opt' + (!booking.district ? ' sel' : '')}
              onClick={() => {
                updateBooking({ district: '' })
                setCurrentStepIndex(2)
              }}
            >
              <b>All Districts in {booking.governorate}</b>
              <div className="mu">Show facilities across the whole governorate</div>
            </button>
            {(GOVERNORATES.find(g => g.name === booking.governorate)?.districts || []).map(dist => (
              <button
                key={dist}
                type="button"
                className={'opt' + (booking.district === dist ? ' sel' : '')}
                onClick={() => {
                  updateBooking({ district: dist })
                  setCurrentStepIndex(2)
                }}
              >
                <b>{dist}</b>
                <div className="mu">{booking.governorate}</div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* STEP 3: Facility */}
      {currentStepIndex === 2 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 3: Select Healthcare Facility</h3>
          <p className="mu">
            Showing facilities in {booking.governorate} {booking.district ? `(${booking.district})` : ''}:
          </p>
          <div className="grid">
            {facilitiesInGov
              .filter(o => !booking.district || o.district === booking.district)
              .map(o => (
                <button
                  key={o.id}
                  type="button"
                  className={'opt' + (booking.facilityId === o.id ? ' sel' : '')}
                  onClick={() => {
                    updateBooking({ facilityId: o.id, doctorId: '', specialty: '' })
                    setCurrentStepIndex(3)
                  }}
                  style={{ display: 'grid', gap: 6 }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <b>{o.name}</b>
                    <span className="badge" style={{ fontSize: 10 }}>{catLabel(o.category)}</span>
                  </div>
                  <div className="mu" style={{ fontSize: 12 }}>{o.location}</div>
                  <div style={{ fontSize: 11, color: 'var(--teal)' }}>
                    {docsOf(o).length} doctors available
                  </div>
                </button>
              ))}
          </div>
        </div>
      )}

      {/* STEP 4: Specialty */}
      {currentStepIndex === 3 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 4: Select Clinical Specialty</h3>
          <p className="mu">Specialties available at {selectedFacility?.name}:</p>
          <div className="grid">
            {(selectedFacility?.specialties || SPECIALTIES.map(x => x.id)).map(sp => {
              const spObj = SPECIALTIES.find(x => x.id === sp)
              return (
                <button
                  key={sp}
                  type="button"
                  className={'opt' + (booking.specialty === sp ? ' sel' : '')}
                  onClick={() => {
                    updateBooking({ specialty: sp, doctorId: '' })
                    setCurrentStepIndex(4)
                  }}
                >
                  <b>{sp}</b>
                  <div className="mu">{spObj?.labelAr}</div>
                </button>
              )
            })}
          </div>
        </div>
      )}

      {/* STEP 5: Doctor */}
      {currentStepIndex === 4 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 5: Select Attending Physician</h3>
          <p className="mu">Doctors for {booking.specialty} at {selectedFacility?.name}:</p>
          {facilityDoctors.length ? (
            <div className="grid">
              {facilityDoctors.map(d => {
                const nx = nextSlot(s, d.id, dates)
                return (
                  <button
                    key={d.id}
                    type="button"
                    className={'opt' + (booking.doctorId === d.id ? ' sel' : '')}
                    onClick={() => {
                      updateBooking({ doctorId: d.id })
                      setCurrentStepIndex(5)
                    }}
                    style={{ display: 'grid', gap: 8 }}
                  >
                    <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                      <div className="av" style={{ width: 44, height: 44, fontSize: 16 }}>
                        {d.name.split(' ').map(x => x[0]).join('').slice(0, 2)}
                      </div>
                      <div>
                        <b>{d.name}</b>
                        <div className="mu" style={{ fontSize: 12 }}>{d.title}</div>
                      </div>
                    </div>
                    <div style={{ fontSize: 12 }}>
                      <span>Experience: <b>{d.exp} yrs</b></span>
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--teal)' }}>
                      Next available: {nx ? `${fmtDate(nx.date)} ${fmt12(nx.time)}` : 'Call clinic'}
                    </div>
                  </button>
                )
              })}
            </div>
          ) : (
            <Notice type="warn">
              No doctors currently listed for this specialty at this branch. Please choose another specialty or facility.
            </Notice>
          )}
        </div>
      )}

      {/* STEP 6: Visit Mode (Matches UI Mockup in image) */}
      {currentStepIndex === 5 && (
        <div className="card" style={{ display: 'grid', gap: 18 }}>
          <h3>Step 6: Select Consultation Type</h3>
          <p className="mu">Choose how you wish to consult with {selectedDoctor?.name}:</p>
          <div className="grid" style={{ gridTemplateColumns: '1fr 1fr' }}>
            <button
              type="button"
              className={'opt' + (booking.visitType === 'In-person' ? ' sel' : '')}
              onClick={() => {
                updateBooking({ visitType: 'In-person' })
                setCurrentStepIndex(6)
              }}
              style={{ padding: 24, display: 'grid', gap: 10 }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Hospital size={28} color="var(--teal)" />
                {booking.visitType === 'In-person' && <span className="badge">Selected</span>}
              </div>
              <div style={{ fontSize: 18, fontWeight: 800 }}>IN-PERSON</div>
              <p className="mu" style={{ fontSize: 13 }}>At a clinic or hospital examination room.</p>
              <div style={{ fontSize: 14, fontWeight: 700, marginTop: 4 }}>
                Fee: {selectedDoctor?.fee || 400} EGP
              </div>
            </button>

            <button
              type="button"
              className={'opt' + (booking.visitType === 'Online' ? ' sel' : '')}
              onClick={() => {
                updateBooking({ visitType: 'Online' })
                setCurrentStepIndex(6)
              }}
              style={{ padding: 24, display: 'grid', gap: 10 }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <Video size={28} color="var(--teal)" />
                {booking.visitType === 'Online' && <span className="badge">Selected</span>}
              </div>
              <div style={{ fontSize: 18, fontWeight: 800 }}>ONLINE</div>
              <p className="mu" style={{ fontSize: 13 }}>Scheduled virtual teleconsultation with AI clinical documentation.</p>
              <div style={{ fontSize: 14, fontWeight: 700, marginTop: 4 }}>
                Fee: {selectedDoctor?.onlineFee || 300} EGP
              </div>
            </button>
          </div>
        </div>
      )}

      {/* STEP 7: Date */}
      {currentStepIndex === 6 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 7: Select Appointment Date</h3>
          <p className="mu">Available dates for {selectedDoctor?.name}:</p>
          <div className="row">
            {dates.map(d => {
              const count = selectedDoctor ? freeSlots(s, selectedDoctor.id, d).length : 0
              return (
                <button
                  key={d}
                  type="button"
                  className={'tab' + (booking.date === d ? ' on' : '')}
                  disabled={count === 0}
                  onClick={() => {
                    updateBooking({ date: d, time: '' })
                    setCurrentStepIndex(7)
                  }}
                  style={{ minWidth: 100, textAlign: 'center', opacity: count === 0 ? 0.4 : 1 }}
                >
                  <div style={{ fontSize: 12 }}>{fmtDate(d)}</div>
                  <div style={{ fontSize: 11, marginTop: 4 }}>
                    {count > 0 ? `${count} slots` : 'Full'}
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      )}

      {/* STEP 8: Time Slot */}
      {currentStepIndex === 7 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 8: Select Available Time Slot</h3>
          <p className="mu">Available slots on {fmtDate(booking.date)} with {selectedDoctor?.name}:</p>
          {availableSlots.length ? (
            <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(110px, 1fr))' }}>
              {availableSlots.map(t => (
                <button
                  key={t}
                  type="button"
                  className={'opt' + (booking.time === t ? ' sel' : '')}
                  style={{ textAlign: 'center', padding: '12px 6px' }}
                  onClick={() => {
                    updateBooking({ time: t })
                    setCurrentStepIndex(8)
                  }}
                >
                  <b>{fmt12(t)}</b>
                </button>
              ))}
            </div>
          ) : (
            <Notice type="warn">
              No slots available on this date. Please go back and select a different date.
            </Notice>
          )}
        </div>
      )}

      {/* STEP 9: Patient Information */}
      {currentStepIndex === 8 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 9: Confirm Patient Identification</h3>
          <div className="grid">
            <label>
              Patient Legal Name
              <input
                value={booking.patientName}
                onChange={e => updateBooking({ patientName: e.target.value })}
                required
              />
            </label>
            <label>
              Contact Mobile Phone (+20)
              <input
                value={booking.patientPhone}
                onChange={e => updateBooking({ patientPhone: e.target.value })}
                required
              />
            </label>
            <label>
              Egyptian National ID (14 Digits)
              <input
                value={booking.nationalId}
                onChange={e => updateBooking({ nationalId: e.target.value })}
              />
            </label>
          </div>
        </div>
      )}

      {/* STEP 10: Symptoms */}
      {currentStepIndex === 9 && (
        <div className="card" style={{ display: 'grid', gap: 16 }}>
          <h3>Step 10: Describe Symptoms & Chief Complaint</h3>
          <p className="mu">
            This information will be pre-loaded into the doctor's clinical workspace prior to consultation:
          </p>
          <label>
            Symptoms / Reason for Consultation
            <textarea
              rows={4}
              value={booking.symptoms}
              onChange={e => updateBooking({ symptoms: e.target.value })}
              placeholder="e.g. Skin redness and rash on face for 3 days, mild itching..."
            />
          </label>
        </div>
      )}

      {/* STEP 11: Summary Review */}
      {currentStepIndex === 10 && (
        <div className="card" style={{ display: 'grid', gap: 18 }}>
          <h3>Step 11: Review Booking Summary</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 300px), 1fr))', gap: 20 }}>
            <KV
              items={{
                Facility: selectedFacility?.name || '-',
                Branch: selectedDoctor?.branch || selectedFacility?.branches[0]?.name || '-',
                Specialty: booking.specialty,
                Doctor: `${selectedDoctor?.name} (${selectedDoctor?.title})`,
                'Visit Mode': booking.visitType === 'Online' ? 'Online Teleconsultation' : 'In-Person Hospital Visit',
                'Appointment Date': fmtDate(booking.date),
                'Appointment Time': fmt12(booking.time),
                Patient: `${booking.patientName} (Tel: ${booking.patientPhone})`,
                'National ID': booking.nationalId || '-',
                Symptoms: booking.symptoms || 'Routine follow-up'
              }}
            />

            <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 16, background: '#FBF8F3', display: 'grid', gap: 10, height: 'fit-content' }}>
              <h4>Appointment Summary</h4>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                <span className="mu">Consultation Fee</span>
                <b>{booking.visitType === 'Online' ? selectedDoctor?.onlineFee || 300 : selectedDoctor?.fee || 400} EGP</b>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                <span className="mu">Platform & AI Services</span>
                <span style={{ color: 'var(--teal)', fontWeight: 700 }}>Free (Included)</span>
              </div>
              <div style={{ borderTop: '1px solid var(--line)', paddingTop: 10, display: 'flex', justifyContent: 'space-between', fontSize: 16, fontWeight: 800 }}>
                <span>Total Due at Facility</span>
                <span>{booking.visitType === 'Online' ? selectedDoctor?.onlineFee || 300 : selectedDoctor?.fee || 400} EGP</span>
              </div>
              <p className="mu" style={{ fontSize: 11, marginTop: 4 }}>
                Payment is settled directly with the clinic or during teleconsultation check-in.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* STEP 12: Confirmation Action */}
      {currentStepIndex === 11 && (
        <div className="card" style={{ display: 'grid', gap: 16, textAlign: 'center', padding: 32 }}>
          <ShieldCheck size={48} color="var(--teal)" style={{ margin: '0 auto' }} />
          <h3>Step 12: Ready to Confirm Appointment</h3>
          <p className="mu" style={{ maxWidth: 540, margin: '0 auto' }}>
            By confirming, you authorize MedMind to schedule this appointment slot and synchronize clinical preparation data with {selectedFacility?.name}.
          </p>
          <div className="row" style={{ justifyContent: 'center', marginTop: 12 }}>
            <button className="btn" onClick={handleFinalConfirm}>
              Confirm and Finalize Booking
            </button>
          </div>
        </div>
      )}

      {/* Navigation Buttons */}
      <div className="row" style={{ marginTop: 10 }}>
        {currentStepIndex > 0 && currentStepIndex < 12 && (
          <Btn o onClick={handleBack}>
            <ArrowLeft size={16} />
            Back
          </Btn>
        )}
        {currentStepIndex < 11 && (
          <Btn onClick={handleNext}>
            Continue to Next Step
            <ChevronRight size={16} />
          </Btn>
        )}
      </div>
    </Page>
  )
}

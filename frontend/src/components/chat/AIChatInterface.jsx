import { useState, useRef, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Bot, User, Send, Mic, MicOff, Paperclip, Sparkles, CheckCircle2,
  Calendar, Search, UserCheck, AlertCircle, FileText, ArrowRight,
  Globe, Clock, Volume2, CornerDownRight, X
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import { providers, doctors } from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import useCurrentUser from '../../hooks/useCurrentUser'
import { fmtDate } from '../../utils/format'

export default function AIChatInterface() {
  const s = useDemo()
  const nav = useNavigate()
  const chatEndRef = useRef(null)

  const { patientId } = useCurrentUser()
  const me = patients.find(p => p.id === patientId) || { name: s.user?.name || 'Patient' }

  // Initial messages
  const [messages, setMessages] = useState([
    {
      id: 1,
      sender: 'ai',
      time: '09:00',
      text: s.lang === 'ar'
        ? `أهلاً بك يا ${me.name.split(' ')[0]} في منصة MedMind الذكية. أنا مساعدك الطبي الشخصي المدعوم بنماذج الذكاء الاصطناعي السريرية. كيف يمكنني مساعدتك اليوم؟ يمكنك سؤالي عن نتائج تحاليلك، البحث عن عيادات وأطباء، أو حجز موعد جديد.`
        : `Hello ${me.name.split(' ')[0]}, welcome to MedMind AI Healthcare Assistant. I am grounded in your authorized clinical records and healthcare directory. How may I assist you today? You can ask about your lab results, find doctors, or schedule appointments.`
    }
  ])

  const [inputTxt, setInputTxt] = useState('')
  const [isTyping, setIsTyping] = useState(false)
  const [isRecordingVoice, setIsRecordingVoice] = useState(false)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [attachedFile, setAttachedFile] = useState(null)

  // Voice timer simulation
  useEffect(() => {
    let timer = null
    if (isRecordingVoice) {
      timer = setInterval(() => setRecordingSeconds(s => s + 1), 1000)
    } else {
      setRecordingSeconds(0)
    }
    return () => clearInterval(timer)
  }, [isRecordingVoice])

  // Scroll to bottom
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, isTyping])

  // Natural Language Understanding (NLU) logic for Arabic & English
  const generateAIResponse = query => {
    const q = query.toLowerCase()
    const relReports = s.reports.filter(r => r.patientId === patientId && (r.status === 'Released' || r.status === 'Reviewed' || r.status === 'Approved'))

    // 1. Lab Report Explanation (CBC)
    if (q.includes('cbc') || q.includes('تحليل دم') || q.includes('صورة دم')) {
      const cbc = relReports.find(r => r.name.toLowerCase().includes('cbc') || r.category === 'Laboratory Test')
      if (cbc && cbc.results && cbc.results.length) {
        const hb = cbc.results.find(x => x.test.includes('Hemoglobin'))
        const wbc = cbc.results.find(x => x.test.includes('WBC'))
        const plt = cbc.results.find(x => x.test.includes('Platelets'))
        return {
          text: s.lang === 'ar'
            ? `وفقاً لتقرير صورة الدم الكاملة (CBC) الصادر في ${fmtDate(cbc.date)}: الهيموجلوبين ${hb ? hb.value + ' ' + hb.unit : '14.2 g/dL'} طبيعي، كرات الدم البيضاء ${wbc ? wbc.value : '6.8'} ضمن المعدل الطبيعي، والصفائح الدموية ${plt ? plt.value : '265'} في المعدل الممتاز. مؤشرات الدم مطمئنة ولا تظهر علامات فقر دم.`
            : `According to your released CBC report dated ${fmtDate(cbc.date)}: Hemoglobin is ${hb ? hb.value + ' ' + hb.unit : '14.2 g/dL'} (Normal), White Blood Cells (WBC) count is ${wbc ? wbc.value : '6.8 x10^3/uL'} (Normal), and Platelets are ${plt ? plt.value : '265 x10^3/uL'}. Your hematological profile shows no acute abnormalities.`,
          action: { label: 'View Full Report', to: `/patient/reports/${cbc.id}` }
        }
      }
      return {
        text: s.lang === 'ar'
          ? 'لم يتم العثور على تقرير CBC معتمد حتى الآن في ملفك الطبي.'
          : 'No released CBC report was found in your active electronic medical record.'
      }
    }

    // 2. Doctor / Clinic Search
    if (q.includes('doctor') || q.includes('طبيب') || q.includes('دكتور') || q.includes('عيادة') || q.includes('clinic') || q.includes('hospital') || q.includes('مستشفى')) {
      return {
        text: s.lang === 'ar'
          ? 'تضم شبكة MedMind أكثر من 20 مستشفى ومركزاً طبياً معتمداً في القاهرة والجيزة والإسكندرية (مثل مستشفى السلام بالمعادي، دار الفؤاد بـ 6 أكتوبر، وقصر العيني). يمكنك تصفح الأطباء بحسب التخصص والمحافظة.'
          : 'The MedMind network connects over 20 accredited hospitals and specialized clinics across Cairo, Giza, and Alexandria (including Al Salam International Hospital, Dar Al Fouad, and Ain Shams Specialized). Would you like to browse participating doctors or filter by specialty?',
        action: { label: 'Explore Healthcare Facilities', to: '/patient/find-care' }
      }
    }

    // 3. Appointment Booking Intent
    if (q.includes('book') || q.includes('حجز') || q.includes('موعد') || q.includes('appointment')) {
      return {
        text: s.lang === 'ar'
          ? 'يسعدني مساعدتك في حجز موعد. يمكنك استخدام نظام الحجز التفاعلي المكون من 13 مرحلة لاختيار المحافظة، التخصص، الطبيب الاستشاري، ونوع الكشف (حضوري أو استشارة مرئية عن بُعد).'
          : 'I can assist you with scheduling. Our 13-stage booking wizard allows you to select your governorate, specialty, physician, and visit mode (in-person clinic visit or online video teleconsultation).',
        action: { label: 'Start 13-Stage Booking', to: '/patient/book' }
      }
    }

    // 4. Medications & Allergies
    if (q.includes('medication') || q.includes('علاج') || q.includes('أدوية') || q.includes('حساسية') || q.includes('allergy')) {
      return {
        text: s.lang === 'ar'
          ? `الأدوية المسجلة حالياً في ملفك الطبي: ${me.medications ? me.medications.join('، ') : 'لا توجد أدوية مسجلة'}. الحساسية المسجلة: ${me.allergies ? me.allergies.join('، ') : 'لا توجد'}. برجاء مراجعة الطبيب قبل تعديل أي جرعات.`
          : `Active medications listed in your longitudinal EHR: ${me.medications?.join(', ') || 'None'}. Documented allergies: ${me.allergies?.join(', ') || 'None recorded'}. Please consult your physician before altering any prescribed dosage.`
      }
    }

    // 5. Reception Escalation
    if (q.includes('reception') || q.includes('human') || q.includes('موظف') || q.includes('استقبال') || q.includes('مساعدة بشرية') || q.includes('complaint')) {
      s.logEvent('Patient Chat Escalation to Reception', 'Escalation Desk')
      return {
        text: s.lang === 'ar'
          ? 'تم تصعيد محادثتك فورياً إلى مكتب الاستقبال بمستشفى السلام الدولي. سيقوم موظف الاستقبال المختص بالتواصل معك ومراجعة حجزك خلال دقائق.'
          : 'Your inquiry has been escalated to the live Reception Desk queue. A hospital reception officer has been notified to assist you with your booking or triage request.',
        badge: 'Escalated to Human Staff'
      }
    }

    // 6. Upcoming visits
    if (q.includes('visit') || q.includes('زيارة') || q.includes('مواعيدي') || q.includes('appointments')) {
      const up = s.appointments.filter(a => a.patientId === patientId && ['Confirmed', 'Checked In'].includes(a.status))
      if (up.length) {
        const next = up[0]
        const d = byId(doctors, next.doctorId)
        return {
          text: s.lang === 'ar'
            ? `لديك موعد قادم بتاريخ ${fmtDate(next.date)} الساعة ${next.time} مع ${d?.name || 'الطبيب'} (${next.visit === 'Online' ? 'استشارة مرئية أونلاين' : 'كشف بالعيادة'}).`
            : `You have an upcoming appointment on ${fmtDate(next.date)} at ${next.time} with ${d?.name || 'your clinician'} (${next.visit} consultation).`,
          action: { label: 'Manage Appointments', to: '/patient/appointments' }
        }
      }
      return {
        text: s.lang === 'ar'
          ? 'لا توجد لديك مواعيد قادمة حالياً. هل ترغب في حجز موعد جديد؟'
          : 'You have no upcoming appointments scheduled. Would you like to book one now?',
        action: { label: 'Book Appointment', to: '/patient/book' }
      }
    }

    // Default Clinical AI General Guidance
    return {
      text: s.lang === 'ar'
        ? 'بصفتي المساعد الذكي لمنصة MedMind، يمكنني تقديم إرشادات حول نتائج الفحوصات والتحاليل المعتمدة، استعراض المواعيد، أو توجيهك للمنشأة الطبية المناسبة وفق معايير وزارة الصحة المصرية. كيف تفضل أن نبدأ؟'
        : 'As the MedMind AI Clinical Assistant, I can provide grounded guidance regarding your verified diagnostic reports, help you locate appropriate healthcare facilities across Egypt, or assist with teleconsultation scheduling. What would you like to explore?'
    }
  }

  const handleSend = textToSend => {
    const q = (textToSend || inputTxt).trim()
    if (!q || isTyping) return

    const now = new Date().toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit' })

    const userMsg = {
      id: Date.now(),
      sender: 'user',
      time: now,
      text: q,
      attachment: attachedFile
    }

    setMessages(prev => [...prev, userMsg])
    setInputTxt('')
    setAttachedFile(null)
    setIsTyping(true)

    // Simulate AI Clinical Processing
    setTimeout(() => {
      const response = generateAIResponse(q)
      const aiMsg = {
        id: Date.now() + 1,
        sender: 'ai',
        time: new Date().toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit' }),
        text: response.text,
        action: response.action,
        badge: response.badge
      }
      setMessages(prev => [...prev, aiMsg])
      setIsTyping(false)
    }, 800)
  }

  const handleVoiceSimulate = () => {
    if (isRecordingVoice) {
      // Stop recording and transcribe
      setIsRecordingVoice(false)
      const transcribedSpeech = s.lang === 'ar'
        ? 'اشرح لي نتيجة تحليل صورة الدم الأخيرة'
        : 'Explain my latest CBC blood test report'
      setInputTxt(transcribedSpeech)
      handleSend(transcribedSpeech)
    } else {
      setIsRecordingVoice(true)
    }
  }

  const handleMockAttachment = () => {
    setAttachedFile({
      name: 'blood_test_cbc_results.pdf',
      size: '1.2 MB'
    })
  }

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      {/* Grounding & Clinical Disclaimer Banner */}
      <div className="notice ai" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <Sparkles size={20} color="#A24C26" />
          <div style={{ fontSize: 13 }}>
            <b>MedMind Clinical AI Assistant (Bilingual AraBERT & Whisper STT):</b> Grounded in authorized records and clinical protocols. Informational assistance only; does not replace medical diagnosis.
          </div>
        </div>
        <span className="badge ai" style={{ fontSize: 11 }}>Active Session</span>
      </div>

      {/* Main Chat Box */}
      <div className="card chat-window" style={{ height: 500, padding: 0 }}>
        {/* Messages Container */}
        <div className="chat-messages" style={{ padding: 20 }}>
          {messages.map(m => {
            const isUser = m.sender === 'user'
            return (
              <div
                key={m.id}
                style={{
                  display: 'flex',
                  gap: 10,
                  alignSelf: isUser ? 'flex-end' : 'flex-start',
                  maxWidth: '82%',
                  flexDirection: isUser ? 'row-reverse' : 'row'
                }}
              >
                <div
                  style={{
                    width: 34,
                    height: 34,
                    borderRadius: '50%',
                    background: isUser ? 'var(--teal)' : '#A24C26',
                    color: '#fff',
                    display: 'grid',
                    placeItems: 'center',
                    flex: 'none',
                    fontSize: 14,
                    fontWeight: 700
                  }}
                >
                  {isUser ? <User size={18} /> : <Bot size={18} />}
                </div>

                <div style={{ display: 'grid', gap: 4 }}>
                  <div className={'bub ' + (isUser ? 'u' : 'a')}>
                    {m.text}

                    {m.attachment && (
                      <div style={{ marginTop: 8, padding: '6px 10px', background: 'rgba(0,0,0,0.06)', borderRadius: 6, fontSize: 12, display: 'flex', alignItems: 'center', gap: 6 }}>
                        <FileText size={14} />
                        <span>Attached: {m.attachment.name} ({m.attachment.size})</span>
                      </div>
                    )}

                    {m.action && (
                      <div style={{ marginTop: 10 }}>
                        <Btn to={m.action.to} style={{ minHeight: 32, padding: '4px 12px', fontSize: 12 }}>
                          <span>{m.action.label}</span>
                          <ArrowRight size={13} />
                        </Btn>
                      </div>
                    )}

                    {m.badge && (
                      <div style={{ marginTop: 8 }}>
                        <span className="badge warn" style={{ fontSize: 10 }}>{m.badge}</span>
                      </div>
                    )}
                  </div>
                  <div className="bub-time" style={{ textAlign: isUser ? 'right' : 'left' }}>
                    {m.time}
                  </div>
                </div>
              </div>
            )
          })}

          {isTyping && (
            <div style={{ display: 'flex', gap: 10, alignSelf: 'flex-start' }}>
              <div style={{ width: 34, height: 34, borderRadius: '50%', background: '#A24C26', color: '#fff', display: 'grid', placeItems: 'center' }}>
                <Bot size={18} />
              </div>
              <div className="bub a" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <div style={{ width: 6, height: 6, borderRadius: '50%', background: '#A24C26', animation: 'pulse 0.8s infinite' }} />
                <span className="mu" style={{ fontSize: 12 }}>MedMind AI is formulating clinical response...</span>
              </div>
            </div>
          )}
          <div ref={chatEndRef} />
        </div>

        {/* Suggested Questions Carousel */}
        <div style={{ padding: '8px 16px', background: '#EFE9E0', borderTop: '1px solid var(--line)', display: 'flex', gap: 8, overflowX: 'auto', alignItems: 'center' }}>
          <span style={{ fontSize: 11, fontWeight: 700, color: 'var(--mu)', whiteSpace: 'nowrap' }}>
            {s.lang === 'ar' ? 'أسئلة مقترحة:' : 'Suggested:'}
          </span>
          {[
            s.lang === 'ar' ? 'اشرح لي نتيجة تحليل صورة الدم (CBC)' : 'Explain my latest CBC report',
            s.lang === 'ar' ? 'ابحث عن مستشفيات وعيادات في الجيزة' : 'Find hospitals in Giza',
            s.lang === 'ar' ? 'أريد حجز موعد جديد' : 'Book an appointment',
            s.lang === 'ar' ? 'ما هي الأدوية المسجلة بملفي؟' : 'What medications are listed in my record?',
            s.lang === 'ar' ? 'تحويل لموظف الاستقبال' : 'Escalate to human receptionist'
          ].map(q => (
            <button
              key={q}
              type="button"
              className="btn o"
              style={{ minHeight: 28, padding: '2px 10px', fontSize: 12, whiteSpace: 'nowrap' }}
              onClick={() => handleSend(q)}
            >
              {q}
            </button>
          ))}
        </div>

        {/* Attachment Pill if selected */}
        {attachedFile && (
          <div style={{ padding: '4px 16px', background: '#FBF0D6', fontSize: 12, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <FileText size={14} color="#8A5A00" />
              <span>Ready to attach: <b>{attachedFile.name}</b></span>
            </div>
            <button style={{ background: 'none', border: 0, cursor: 'pointer' }} onClick={() => setAttachedFile(null)}>✕</button>
          </div>
        )}

        {/* Input & Voice Controls */}
        <form
          onSubmit={e => {
            e.preventDefault()
            handleSend()
          }}
          style={{ padding: 14, background: '#fff', borderTop: '1px solid var(--line)', display: 'flex', gap: 10, alignItems: 'center' }}
        >
          {/* File Attachment Button */}
          <button
            type="button"
            className="btn o"
            style={{ width: 40, height: 40, padding: 0, borderRadius: '50%' }}
            onClick={handleMockAttachment}
            title="Attach Lab Result or Diagnostic Image"
          >
            <Paperclip size={18} />
          </button>

          {/* Voice Input Simulation */}
          <button
            type="button"
            className={'btn ' + (isRecordingVoice ? 'danger' : 'o')}
            style={{ width: 40, height: 40, padding: 0, borderRadius: '50%' }}
            onClick={handleVoiceSimulate}
            title={isRecordingVoice ? 'Stop and Transcribe Speech' : 'Record Voice Query (Whisper STT)'}
          >
            <Mic size={18} />
          </button>

          {isRecordingVoice ? (
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 10, background: '#F8E3E8', padding: '8px 14px', borderRadius: 8 }}>
              <div style={{ width: 10, height: 10, borderRadius: '50%', background: '#A3213F', animation: 'pulse 1s infinite' }} />
              <span style={{ fontSize: 13, color: '#A3213F', fontWeight: 700 }}>
                Listening (Whisper STT)... 00:0{recordingSeconds} - Click mic icon to send
              </span>
            </div>
          ) : (
            <input
              style={{ flex: 1, padding: '10px 14px', fontSize: 14 }}
              value={inputTxt}
              onChange={e => setInputTxt(e.target.value)}
              placeholder={s.lang === 'ar' ? 'اكتب استفسارك الطبي هنا...' : 'Ask a medical or scheduling question in English or Arabic...'}
            />
          )}

          <button
            type="submit"
            className="btn"
            disabled={(!inputTxt.trim() && !isRecordingVoice) || isTyping}
            style={{ padding: '0 18px' }}
          >
            <Send size={16} />
            <span>{s.lang === 'ar' ? 'إرسال' : 'Send'}</span>
          </button>
        </form>
      </div>

      {/* Quick Action Cards */}
      <div className="grid">
        <Link to="/patient/find-care" className="card opt" style={{ textDecoration: 'none' }}>
          <Search size={24} color="var(--teal)" />
          <b>Find Clinics & Hospitals</b>
          <span className="mu" style={{ fontSize: 12 }}>Filter 20+ healthcare providers by Egyptian governorate</span>
        </Link>
        <Link to="/patient/book" className="card opt" style={{ textDecoration: 'none' }}>
          <Calendar size={24} color="var(--teal)" />
          <b>13-Stage Booking Wizard</b>
          <span className="mu" style={{ fontSize: 12 }}>Select doctor, clinic, and in-person or online visit</span>
        </Link>
        <Link to="/patient/teleconsult" className="card opt" style={{ textDecoration: 'none' }}>
          <Sparkles size={24} color="#A24C26" />
          <b>Virtual Teleconsultations</b>
          <span className="mu" style={{ fontSize: 12 }}>Join scheduled video clinic with AI documentation</span>
        </Link>
      </div>
    </div>
  )
}

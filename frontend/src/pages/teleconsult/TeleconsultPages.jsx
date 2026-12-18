import { useState, useEffect } from 'react'
import { Link, useParams, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Video, VideoOff, Mic, MicOff, PhoneOff, MonitorUp, MessageSquare,
  Users, Settings, ShieldCheck, CheckCircle2, Clock, AlertCircle,
  FileText, Sparkles, Star, ArrowRight, Play, Check
} from 'lucide-react'
import { useDemo } from '../../context/DemoContext'
import { Page, Btn, Notice, Badge, Crumbs, ScopeNote } from '../../components/common/ui'
import { byId, doctors, providers } from '../../data/mockProviders'
import { patients } from '../../data/mockPatients'
import useCurrentUser from '../../hooks/useCurrentUser'
import { fmtDate, fmt12 } from '../../utils/format'

export function TeleconsultHub({ role = 'patient' }) {
  const s = useDemo()
  const { patientId, staffId } = useCurrentUser()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const sessionId = params.get('session')

  const mine = s.appointments.filter(a =>
    a.visit === 'Online' && (role === 'patient' ? a.patientId === patientId : a.doctorId === staffId)
  )

  const activeOrUpcoming = mine.filter(a => ['Confirmed', 'Checked In'].includes(a.status))
  const completed = mine.filter(a => a.status === 'Completed')

  return (
    <Page
      title={s.lang === 'ar' ? 'الزيارات المرئية' : 'Video visits'}
      sub="Workflow demo: no audio or video is captured or transmitted."
    >
      <ScopeNote gap="DEC-15" title="Prototype outside V1 scope">
        Video consultations are excluded from MedMind V1. These screens demonstrate the planned flow on sample appointments.
      </ScopeNote>
      <div className="notice ai" style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <Sparkles size={24} color="#A24C26" />
        <div>
          <b>AI Clinical Documentation (planned):</b> the intended pipeline sends consented consultation audio through MedMind Whisper STT and AraBERT NLU to draft structured SOAP notes for physician review. This demo captures no audio and runs no model.
        </div>
      </div>

      <h2>{s.lang === 'ar' ? 'الجلسات المرئية القادمة' : 'Upcoming Online Sessions'}</h2>
      {activeOrUpcoming.length ? (
        <div className="grid">
          {activeOrUpcoming.map(a => {
            const doc = byId(doctors, a.doctorId)
            const prov = byId(providers, a.providerId)
            const pat = byId(patients, a.patientId)
            return (
              <div key={a.id} className="card" style={{ display: 'grid', gap: 12, border: '1px solid var(--teal)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="badge" style={{ background: '#EEF5F1', color: 'var(--teal-d)' }}>
                    <Video size={13} />
                    <span>Teleconsultation</span>
                  </span>
                  <span className="badge success">{a.status}</span>
                </div>

                <div>
                  <h3 style={{ fontSize: 17 }}>
                    {role === 'patient' ? doc?.name : pat?.name}
                  </h3>
                  <p className="mu" style={{ fontSize: 13 }}>
                    {role === 'patient' ? `${doc?.title} - ${a.specialty}` : `Patient ID: ${pat?.id} (Age: 25)`}
                  </p>
                </div>

                <div className="mu" style={{ fontSize: 13, display: 'grid', gap: 4 }}>
                  <div><b>Facility:</b> {prov?.name}</div>
                  <div><b>Date & Time:</b> {fmtDate(a.date)} at {fmt12(a.time)}</div>
                  <div><b>Encounter:</b> {a.encounter}</div>
                  <div>
                    <b>Recording Consent:</b>{' '}
                    <span className="badge" style={{ fontSize: 11 }}>{a.recordingConsent || 'Awaiting Consent'}</span>
                  </div>
                </div>

                <div className="row" style={{ marginTop: 6 }}>
                  <Btn to={`/${role}/teleconsult/room/${a.id}`}>
                    <Video size={16} />
                    <span>Enter Waiting Room</span>
                  </Btn>
                  {role === 'doctor' && (
                    <Btn o to={`/doctor/patients/${a.patientId}`}>
                      Open Chart
                    </Btn>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <div className="card" style={{ textAlign: 'center', padding: 36, display: 'grid', gap: 10, justifyItems: 'center' }}>
          <Video size={36} color="var(--mu)" />
          <h3>No upcoming online consultations</h3>
          <p className="mu">You can schedule a virtual consultation with any participating doctor.</p>
          {role === 'patient' && (
            <Btn to="/patient/book">Book Online Consultation</Btn>
          )}
        </div>
      )}

      <h2 style={{ marginTop: 24 }}>{s.lang === 'ar' ? 'سجل الجلسات السابقة والتقارير' : 'Past Consultations & AI Reports'}</h2>
      <div className="card tw">
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Encounter</th>
              <th>{role === 'patient' ? 'Doctor' : 'Patient'}</th>
              <th>Recording Status</th>
              <th>AI Documentation</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {completed.map(a => {
              const doc = byId(doctors, a.doctorId)
              const pat = byId(patients, a.patientId)
              const rep = s.reports.find(r => r.encounter === a.encounter)
              return (
                <tr key={a.id}>
                  <td>{fmtDate(a.date)}</td>
                  <td><b>{a.encounter}</b></td>
                  <td>{role === 'patient' ? doc?.name : pat?.name}</td>
                  <td>
                    <span className="badge">{a.recordingStatus || 'Completed'}</span>
                  </td>
                  <td>
                    {rep ? (
                      <span className="badge ai" style={{ fontSize: 11 }}>
                        <Sparkles size={11} />
                        <span>{rep.status} ({rep.confidenceScore ? `${rep.confidenceScore}% illustrative` : 'illustrative'})</span>
                      </span>
                    ) : (
                      <span className="mu">Not generated</span>
                    )}
                  </td>
                  <td>
                    {rep && (
                      <Btn o to={role === 'doctor' ? `/doctor/ai-reports/${rep.id}` : `/patient/reports/${rep.id}`}>
                        View Report
                      </Btn>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </Page>
  )
}

// Teleconsultation Room: Pre-call Waiting Room, Active Call with WebRTC Controls, and End-call Screen
export function TeleconsultRoom({ role = 'patient' }) {
  const { id } = useParams()
  const s = useDemo()
  const nav = useNavigate()

  const { patientId, staffId } = useCurrentUser()
  const appt = s.appointments.find(a => a.id === id)
  const doc = appt ? byId(doctors, appt.doctorId) : byId(doctors, staffId)
  const pat = appt ? byId(patients, appt.patientId) : byId(patients, patientId)

  // Stage: 'waiting' | 'in_call' | 'ended'
  const [stage, setStage] = useState('waiting')

  // Pre-call Hardware Tests & Consent
  const [micTested, setMicTested] = useState(true)
  const [camTested, setCamTested] = useState(true)
  const [consentAccepted, setConsentAccepted] = useState(appt?.recordingConsent === 'Accepted')

  // In-call Controls
  const [isMuted, setIsMuted] = useState(false)
  const [isVideoOff, setIsVideoOff] = useState(false)
  const [isScreenSharing, setIsScreenSharing] = useState(false)
  const [showChat, setShowChat] = useState(true)
  const [callDuration, setCallDuration] = useState(0)

  // In-call Chat Messages
  const [chatMessages, setChatMessages] = useState([
    { sender: 'System', text: 'Demo session opened. No audio or video leaves this browser tab.' },
    { sender: 'Doctor', text: 'Good day! I have reviewed your symptoms and prior medical history.' }
  ])
  const [newMsg, setNewMsg] = useState('')

  // Post-call AI Documentation Progress
  const [aiPipelineStep, setAiPipelineStep] = useState(0)
  const [rating, setRating] = useState(5)

  // Timer for active call
  useEffect(() => {
    let interval = null
    if (stage === 'in_call') {
      interval = setInterval(() => {
        setCallDuration(prev => prev + 1)
      }, 1000)
    }
    return () => clearInterval(interval)
  }, [stage])

  // Trigger post-call simulated AI documentation pipeline
  const handleEndCall = () => {
    setStage('ended')
    s.setStatus(appt?.id || id, 'Completed')
    s.setRecordingStatus(appt?.id || id, 'Processing')

    // Simulate pipeline progression
    setTimeout(() => setAiPipelineStep(1), 1200) // Audio Extraction
    setTimeout(() => setAiPipelineStep(2), 2600) // Transcription
    setTimeout(() => setAiPipelineStep(3), 4000) // SOAP Generation
    setTimeout(() => {
      setAiPipelineStep(4) // Draft Ready
      s.setRecordingStatus(appt?.id || id, 'Completed')
    }, 5500)
  }

  const formatSeconds = sec => {
    const m = Math.floor(sec / 60)
    const s = sec % 60
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  }

  const handleSendMessage = e => {
    e.preventDefault()
    if (!newMsg.trim()) return
    setChatMessages(prev => [
      ...prev,
      { sender: role === 'patient' ? pat?.name : doc?.name, text: newMsg.trim() }
    ])
    setNewMsg('')
  }

  if (!appt) {
    return (
      <div>
        <Notice type="err">Appointment not found. <Link to={`/${role}/teleconsult`}>Back to Teleconsultations</Link></Notice>
      </div>
    )
  }

  // SCREEN 1: Waiting Room & Consent
  if (stage === 'waiting') {
    return (
      <Page
        title="Waiting room"
        sub={`${appt.encounter} | ${doc?.name} & ${pat?.name}`}
      >
        <Crumbs
          items={[
            { to: `/${role}/teleconsult`, l: 'Teleconsultations' },
            { l: 'Waiting Room' }
          ]}
        />

        <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))' }}>
          {/* Camera Preview Box */}
          <div className="card" style={{ display: 'grid', gap: 16 }}>
            <h3>Device & Connection Check</h3>
            <div
              style={{
                height: 280,
                borderRadius: 12,
                background: '#2D3532',
                display: 'grid',
                placeItems: 'center',
                color: '#fff',
                position: 'relative'
              }}
            >
              <div style={{ textAlign: 'center' }}>
                <div style={{ width: 64, height: 64, borderRadius: '50%', background: 'var(--teal)', display: 'grid', placeItems: 'center', margin: '0 auto 12px' }}>
                  <Video size={32} />
                </div>
                <div style={{ fontWeight: 700 }}>Camera preview placeholder</div>
                <div style={{ fontSize: 12, color: '#635F59' }}>Camera: not connected in this demo</div>
              </div>
              <div style={{ position: 'absolute', bottom: 12, left: 16, display: 'flex', gap: 8 }}>
                <span className="badge" style={{ fontSize: 11 }}>Latency: not measured</span>
                <span className="badge" style={{ fontSize: 11 }}>Bandwidth: not measured</span>
              </div>
            </div>

            <div className="row" style={{ justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className={'btn ' + (micTested ? 'o' : 'danger')}
                  onClick={() => setMicTested(!micTested)}
                >
                  {micTested ? <Mic size={16} /> : <MicOff size={16} />}
                  <span>{micTested ? 'Microphone Active' : 'Muted'}</span>
                </button>
                <button
                  type="button"
                  className={'btn ' + (camTested ? 'o' : 'danger')}
                  onClick={() => setCamTested(!camTested)}
                >
                  {camTested ? <Video size={16} /> : <VideoOff size={16} />}
                  <span>{camTested ? 'Camera Enabled' : 'Camera Off'}</span>
                </button>
              </div>
            </div>
          </div>

          {/* Consent and Session Info */}
          <div className="card" style={{ display: 'grid', gap: 16 }}>
            <h3>Session Recording & AI Consent</h3>
            <p className="mu" style={{ fontSize: 13, lineHeight: 1.5 }}>
              MedMind is built for Egypt's Personal Data Protection Law (PDPL 151/2020). This demo records nothing: no consultation audio is captured or stored, and the documentation pipeline shown after a call is a planned feature.
            </p>

            <div style={{ border: '1px solid var(--line)', borderRadius: 10, padding: 14, background: '#FBF8F3', display: 'grid', gap: 8 }}>
              <label style={{ display: 'flex', alignItems: 'flex-start', gap: 10, cursor: 'pointer', margin: 0 }}>
                <input
                  type="checkbox"
                  style={{ width: 'auto', marginTop: 3 }}
                  checked={consentAccepted}
                  onChange={e => {
                    setConsentAccepted(e.target.checked)
                    s.updateRecordingConsent(appt.id, e.target.checked ? 'Accepted' : 'Declined')
                  }}
                />
                <span style={{ fontSize: 13 }}>
                  <b>I grant informed consent</b> to the recording of this consultation for physician documentation and AI SOAP note generation. In this demo nothing is recorded.
                </span>
              </label>
            </div>

            <div style={{ fontSize: 13, display: 'grid', gap: 4 }}>
              <div><b>Attending Doctor:</b> {doc?.name}</div>
              <div><b>Patient:</b> {pat?.name}</div>
              <div><b>Scheduled Time:</b> {fmtDate(appt.date)} at {fmt12(appt.time)}</div>
              <div><b>Chief Complaint:</b> {appt.symptoms || 'General dermatological consultation'}</div>
            </div>

            <button
              className="btn"
              style={{ width: '100%', marginTop: 8 }}
              onClick={() => {
                setStage('in_call')
                s.setRecordingStatus(appt.id, 'Recording')
              }}
            >
              <Video size={18} />
              <span>Join Video Consultation Room</span>
            </button>
          </div>
        </div>
      </Page>
    )
  }

  // SCREEN 2: Active Call Room
  if (stage === 'in_call') {
    return (
      <div style={{ display: 'grid', gap: 16, height: 'calc(100vh - 120px)' }}>
        {/* Call Header Bar */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: '#2D3532', padding: '12px 20px', borderRadius: 12, color: '#fff' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            <div style={{ width: 10, height: 10, borderRadius: '50%', background: '#3D7A67' }} />
            <div>
              <b style={{ fontSize: 15 }}>{role === 'patient' ? doc?.name : pat?.name}</b>
              <span className="mu" style={{ color: '#635F59', fontSize: 12, marginLeft: 8 }}>({appt.encounter})</span>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            {consentAccepted && (
              <div className="rec-badge">
                <div className="rec-dot" />
                <span>● REC {formatSeconds(callDuration)}</span>
              </div>
            )}
            <div style={{ fontSize: 14, fontFamily: 'monospace', color: '#E6DFD4' }}>
              Duration: {formatSeconds(callDuration)}
            </div>
            <span className="badge" style={{ background: 'rgba(255,255,255,0.1)', color: '#fff' }}>
              Demo session
            </span>
          </div>
        </div>

        {/* Video Grid & Chat Panel */}
        <div style={{ display: 'grid', gridTemplateColumns: showChat ? '1fr 340px' : '1fr', gap: 16, flex: 1, minHeight: 0 }}>
          {/* Main Video Screen */}
          <div className="video-box" style={{ position: 'relative' }}>
            {/* Main Speaker Feed */}
            <div style={{ textAlign: 'center' }}>
              <div className="av" style={{ width: 88, height: 88, fontSize: 32, margin: '0 auto 16px' }}>
                {role === 'patient' ? 'SH' : 'MM'}
              </div>
              <h2 style={{ fontSize: 20 }}>{role === 'patient' ? doc?.name : pat?.name}</h2>
              <p style={{ color: '#635F59', fontSize: 13, marginTop: 4 }}>
                {isVideoOff ? 'Camera paused by participant' : 'Demo session: no live media is streamed'}
              </p>
            </div>

            {/* Self PIP View */}
            <div className="video-pip">
              <div style={{ fontSize: 12, fontWeight: 700, color: '#fff' }}>
                You ({role === 'patient' ? pat?.name : doc?.name})
              </div>
              <div style={{ fontSize: 10, color: '#635F59' }}>
                {isMuted ? 'Muted' : 'Mic Active'}
              </div>
            </div>

            {/* Bottom Controls Bar */}
            <div style={{ position: 'absolute', bottom: 20, left: '50%', transform: 'translateX(-50%)', display: 'flex', gap: 14 }}>
              <button
                type="button"
                className={'video-btn ' + (isMuted ? 'danger' : '')}
                onClick={() => setIsMuted(!isMuted)}
                title={isMuted ? 'Unmute microphone' : 'Mute microphone'}
              >
                {isMuted ? <MicOff size={20} /> : <Mic size={20} />}
              </button>

              <button
                type="button"
                className={'video-btn ' + (isVideoOff ? 'danger' : '')}
                onClick={() => setIsVideoOff(!isVideoOff)}
                title={isVideoOff ? 'Turn camera on' : 'Turn camera off'}
              >
                {isVideoOff ? <VideoOff size={20} /> : <Video size={20} />}
              </button>

              <button
                type="button"
                className={'video-btn ' + (isScreenSharing ? 'active' : '')}
                onClick={() => setIsScreenSharing(!isScreenSharing)}
                title="Share screen"
              >
                <MonitorUp size={20} />
              </button>

              <button
                type="button"
                className={'video-btn ' + (showChat ? 'active' : '')}
                onClick={() => setShowChat(!showChat)}
                title="Toggle in-call chat"
              >
                <MessageSquare size={20} />
              </button>

              <button
                type="button"
                className="video-btn danger"
                onClick={handleEndCall}
                title="End Consultation"
                style={{ padding: '0 20px', borderRadius: 99, width: 'auto', gap: 8, fontWeight: 700 }}
              >
                <PhoneOff size={20} />
                <span>End Call</span>
              </button>
            </div>
          </div>

          {/* In-Call Chat Sidebar */}
          {showChat && (
            <div className="card" style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: 16 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--line)', paddingBottom: 10 }}>
                <b>In-Call Messages & Notes</b>
                <span className="badge" style={{ fontSize: 10 }}>Demo</span>
              </div>

              <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10, padding: '12px 0' }}>
                {chatMessages.map((m, i) => (
                  <div
                    key={i}
                    style={{
                      padding: '8px 12px',
                      borderRadius: 8,
                      background: m.sender === 'System' ? '#EFE9E0' : '#EEF5F1',
                      fontSize: 13
                    }}
                  >
                    <div style={{ fontWeight: 700, fontSize: 11, color: 'var(--teal-d)', marginBottom: 2 }}>
                      {m.sender}
                    </div>
                    <div>{m.text}</div>
                  </div>
                ))}
              </div>

              <form onSubmit={handleSendMessage} className="row" style={{ marginTop: 8 }}>
                <input
                  style={{ flex: 1, padding: 8, fontSize: 13 }}
                  value={newMsg}
                  onChange={e => setNewMsg(e.target.value)}
                  placeholder="Type a message or note..."
                />
                <button className="btn" type="submit" style={{ minHeight: 34, padding: '0 12px', fontSize: 13 }}>
                  Send
                </button>
              </form>
            </div>
          )}
        </div>
      </div>
    )
  }

  // SCREEN 3: Call Ended & AI Clinical Pipeline Progress
  return (
    <Page
      title="Consultation ended"
      sub={`Session Duration: ${formatSeconds(callDuration)} | Encounter ${appt.encounter}`}
    >
      <div style={{ maxWidth: 760, margin: '0 auto', display: 'grid', gap: 20 }}>
        {/* Summary Card */}
        <div className="card" style={{ textAlign: 'center', padding: 28, display: 'grid', gap: 12 }}>
          <div style={{ width: 56, height: 56, borderRadius: '50%', background: '#E8F0DC', color: '#3C6B1F', display: 'grid', placeItems: 'center', margin: '0 auto' }}>
            <Check size={32} />
          </div>
          <h2>Session Completed Successfully</h2>
          <p className="mu">
            Thank you for participating in this MedMind teleconsultation.
          </p>

          <div style={{ display: 'flex', justifyContent: 'center', gap: 8, marginTop: 8 }}>
            {[1, 2, 3, 4, 5].map(star => (
              <button
                key={star}
                type="button"
                onClick={() => setRating(star)}
                style={{ background: 'none', border: 0, cursor: 'pointer', padding: 4 }}
              >
                <Star
                  size={26}
                  fill={star <= rating ? '#BC5F35' : 'none'}
                  stroke={star <= rating ? '#BC5F35' : '#D6CDBF'}
                />
              </button>
            ))}
          </div>
        </div>

        {/* AI Documentation Processing Stepper */}
        {consentAccepted ? (
          <div className="card" style={{ display: 'grid', gap: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <Sparkles size={20} color="#A24C26" />
              <h3 style={{ fontSize: 17 }}>AI Clinical Documentation Pipeline</h3>
            </div>

            <div style={{ display: 'grid', gap: 12 }}>
              {[
                { step: 1, label: 'Audio Extraction (planned)', desc: 'Audio stream isolated from the call channel' },
                { step: 2, label: 'Whisper STT Bilingual Transcription', desc: 'Egyptian Arabic & English dialogue transcribing with speaker diarization' },
                { step: 3, label: 'AraBERT Clinical NLU & Entity Extraction', desc: 'Symptoms, chief complaints, vitals, and diagnostic suggestions extracted' },
                { step: 4, label: 'Structured SOAP Note Draft Generated', desc: 'Formatted for physician review and EHR sign-off (illustrative confidence score)' }
              ].map(st => {
                const isDone = aiPipelineStep >= st.step
                const isCurrent = aiPipelineStep === st.step - 1
                return (
                  <div
                    key={st.step}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 14,
                      padding: 12,
                      borderRadius: 8,
                      background: isDone ? '#FCF1EA' : '#FBF8F3',
                      border: isDone ? '1px solid #EFC4AA' : '1px solid var(--line)'
                    }}
                  >
                    <div
                      style={{
                        width: 28,
                        height: 28,
                        borderRadius: '50%',
                        background: isDone ? '#A24C26' : isCurrent ? '#E6DFD4' : '#EFE9E0',
                        color: isDone ? '#fff' : 'var(--navy)',
                        display: 'grid',
                        placeItems: 'center',
                        fontWeight: 700,
                        fontSize: 12
                      }}
                    >
                      {isDone ? <Check size={16} /> : st.step}
                    </div>
                    <div style={{ flex: 1 }}>
                      <div style={{ fontWeight: 700, fontSize: 14, color: isDone ? '#853D1F' : 'var(--navy)' }}>
                        {st.label}
                      </div>
                      <div className="mu" style={{ fontSize: 12 }}>{st.desc}</div>
                    </div>
                    {isDone && <span className="badge ai" style={{ fontSize: 10 }}>Complete</span>}
                    {isCurrent && <span className="badge warn" style={{ fontSize: 10 }}>Processing...</span>}
                  </div>
                )
              })}
            </div>

            {aiPipelineStep >= 4 ? (
              <div className="notice ai" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <b>Draft SOAP Note Ready:</b> Report REP-AI-802 is now available for Doctor Review & Sign-Off.
                </div>
                <Btn to={role === 'doctor' ? '/doctor/ai-reports' : '/patient/reports'}>
                  {role === 'doctor' ? 'Review & Approve SOAP' : 'View Patient Portal'}
                </Btn>
              </div>
            ) : (
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: '#A24C26', fontSize: 13 }}>
                <div style={{ width: 8, height: 8, borderRadius: '50%', background: '#A24C26', animation: 'pulse 1s infinite' }} />
                <span>Running MedMind Clinical Intelligence Models...</span>
              </div>
            )}
          </div>
        ) : (
          <div className="notice">
            Recording consent was declined for this consultation. No AI transcription or automated SOAP note was generated.
          </div>
        )}

        <div className="row" style={{ justifyContent: 'center' }}>
          <Btn to={`/${role}/teleconsult`}>Back to Teleconsultations</Btn>
          <Btn o to={`/${role}`}>Back to Dashboard</Btn>
        </div>
      </div>
    </Page>
  )
}

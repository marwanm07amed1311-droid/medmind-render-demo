import {useState} from 'react'
import {Link,useParams,useNavigate} from 'react-router-dom'
import {useDemo} from '../../context/DemoContext'
import {providers,doctors,byId} from '../../data/mockProviders'
import {patients} from '../../data/mockPatients'
import {Page,Btn,Badge,KV,Notice,Crumbs} from '../../components/common/ui'
import FilePreview,{ReviewSummary} from '../../components/common/FilePreview'
import {fmtDate} from '../../utils/format'
import useCurrentUser from '../../hooks/useCurrentUser'
import {orgPatients} from '../provider/ProviderPages'
// Report details for staff. Doctors may review patient uploads; provider admins get a read-only view.
export default function StaffReport({role}){
  const {id,rid}=useParams();const s=useDemo();const nav=useNavigate();const {staffId,orgId}=useCurrentUser();const p=byId(patients,id);const r=s.reports.find(x=>x.id===rid&&x.patientId===id)
  const [note,setNote]=useState(r?.reviewNote||'');const [status,setStatus]=useState(r?.status==='Reviewed'?'Reviewed':'Pending Review');const [err,setErr]=useState('');const [ok,setOk]=useState('')
  const base=`/${role}/patients/${id}`
  const allowed=!!p&&(role==='doctor'?s.appointments.some(a=>a.doctorId===staffId&&a.patientId===id):orgPatients(s,orgId).some(x=>x.id===id))
  if(!allowed)return <Notice type="err">Unauthorized: this patient is not in your authorized list. <Link to={`/${role}/patients`}>Back</Link></Notice>
  if(!r)return <Notice type="err">Report not found for this patient. <Link to={base}>Back to patient</Link></Notice>
  const can=role==='doctor'&&r.source==='patient';const doc=byId(doctors,staffId)
  const save=e=>{e.preventDefault();if(!note.trim()){setErr('Enter a review note before saving');return}setErr('');s.reviewReport(r.id,{reviewNote:note,status},`${doc?.name||'Attending doctor'} (${staffId})`);setOk('Review saved (demo). The report is not verified or released by this action.')}
  return <Page title={r.name} sub={r.category}>
    <Crumbs items={[{to:`/${role}/patients`,l:'Patients'},{to:base,l:p.name},{l:r.name}]}/>
    <div className="row"><Badge>{r.status}</Badge><span className="badge navy">{r.source==='patient'?'Uploaded by patient':'Issued by provider'}</span></div>
    <KV items={{'Report title':r.name,'Report ID':r.id,Patient:p.name+' ('+p.id+')',Category:r.category,'Report date':fmtDate(r.date),'Uploaded on':r.uploadedAt?fmtDate(r.uploadedAt):'-',Provider:byId(providers,r.providerId)?.name||'Not specified',Encounter:r.encounter||'-','File name':r.fileName||'-','File type':r.fileType||'-',...(r.description?{Description:r.description}:{})}}/>
    <div><Link className="btn o" to={base}>Open patient profile</Link></div>
    {r.source==='patient'?<FilePreview report={r}/>:<Notice>Official provider report. Review and release are handled in the laboratory workflow.</Notice>}
    {can?<form className="card grid" style={{gridTemplateColumns:'1fr'}} onSubmit={save} noValidate>
      <h2>Doctor Review</h2>
      <p className="mu">Reviewer: {doc?.name||'Attending doctor'} ({staffId}) | Last review: {r.reviewedAt?new Date(r.reviewedAt).toLocaleString('en-GB'):'Not reviewed yet'} | Current status: {r.status}</p>
      <label>Review note<textarea rows={5} value={note} onChange={e=>setNote(e.target.value)}/></label>{err&&<span className="field-err" role="alert">{err}</span>}
      <label style={{maxWidth:260}}>Review status<select value={status} onChange={e=>setStatus(e.target.value)}><option>Pending Review</option><option>Reviewed</option></select></label>
      {ok&&<Notice>{ok}</Notice>}
      <div className="row"><button className="btn">Save Review</button><Btn type="button" o onClick={()=>nav(base)}>Close</Btn></div></form>
    :<ReviewSummary r={r}/>}
  </Page>
}

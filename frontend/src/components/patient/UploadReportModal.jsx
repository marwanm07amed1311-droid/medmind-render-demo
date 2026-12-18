import {useState} from 'react'
import {useDemo} from '../../context/DemoContext'
import {uploadReport} from '../../services/reportService'
import {Modal,Btn,Notice} from '../common/ui'
import useCurrentUser from '../../hooks/useCurrentUser'
import {providers,byId} from '../../data/mockProviders'
import {TODAY} from '../../utils/slots'
import {fmtDate} from '../../utils/format'
export const CATS=['Laboratory Test','Radiology / Imaging','Medical Report','Prescription','Other']
const OK={'application/pdf':1,'image/jpeg':1,'image/png':1};const MAX=1.5*1024*1024
export default function UploadReportModal({onClose,onDone}){
  const s=useDemo();const {patientId}=useCurrentUser();const mine=s.appointments.filter(a=>a.patientId===patientId)
  const [f,setF]=useState({title:'',category:CATS[0],date:'',providerId:'',encounter:'',description:''});const [file,setFile]=useState(null);const [url,setUrl]=useState('')
  const [err,setErr]=useState({});const [busy,setBusy]=useState(false);const [fail,setFail]=useState('')
  const set=k=>e=>setF({...f,[k]:e.target.value})
  const pick=e=>{const x=e.target.files[0];setUrl('');setFile(null);if(!x)return
    const msg=!OK[x.type]?'Unsupported file type. Use PDF, JPG, JPEG or PNG.':x.size>MAX?'File is too large (max 1.5 MB in demo mode).':''
    setErr(o=>({...o,file:msg}));if(msg)return;setFile(x);const r=new FileReader();r.onload=()=>setUrl(r.result);r.readAsDataURL(x)}
  const submit=async e=>{e.preventDefault();const x={}
    if(!f.title.trim())x.title='Report title is required';if(!f.date)x.date='Report date is required';else if(f.date>TODAY)x.date='Report date cannot be in the future'
    if(!file)x.file=err.file||'Select a file to upload';setErr(x);if(Object.keys(x).length)return
    setBusy(true);setFail('')
    try{const dataUrl=url||await new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>res(r.result);r.onerror=()=>rej(new Error('Could not read the selected file.'));r.readAsDataURL(file)});const meta=await uploadReport({...f,file,dataUrl,patientId});const id=s.uploadReport(meta);onDone(id,meta.title)}catch(ex){setFail(ex.message);setBusy(false)}}
  const L=(k,l,el)=><label>{l}{el}{err[k]&&<span className="field-err" role="alert">{err[k]}</span>}</label>
  return <Modal title="Upload Report" onClose={busy?()=>{}:onClose}>
    <Notice type="warn">Demo mode: the file stays in this browser only. Uploaded documents are not verified by a provider and are not a diagnosis.</Notice>
    <form className="grid" style={{marginTop:12,gridTemplateColumns:'1fr'}} onSubmit={submit} noValidate>
      {L('title','Report title',<input value={f.title} onChange={set('title')}/>)}
      {L('category','Report category',<select value={f.category} onChange={set('category')}>{CATS.map(c=><option key={c}>{c}</option>)}</select>)}
      {L('date','Report date',<input type="date" value={f.date} onChange={set('date')} max={TODAY}/>)}
      {L('providerId','Healthcare provider or facility (optional)',<select value={f.providerId} onChange={set('providerId')}><option value="">Not applicable</option>{providers.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select>)}
      {L('encounter','Related appointment or encounter (optional)',<select value={f.encounter} onChange={set('encounter')}><option value="">None</option>{mine.map(a=><option key={a.id} value={a.encounter}>{a.encounter} ({fmtDate(a.date)}, {byId(providers,a.providerId)?.name})</option>)}</select>)}
      {L('description','Description (optional)',<textarea rows={2} value={f.description} onChange={set('description')}/>)}
      {L('file','File (PDF, JPG, JPEG or PNG, max 1.5 MB)',<input type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" onChange={pick}/>)}
      {file&&url&&(file.type==='application/pdf'?<iframe title="PDF preview" src={url} style={{width:'100%',height:260,border:'1px solid var(--line)',borderRadius:8}}/>:<img alt="Preview of selected file" src={url} style={{maxWidth:'100%',maxHeight:260,borderRadius:8}}/>)}
      {fail&&<Notice type="err">{fail}</Notice>}
      <div className="row"><button className="btn" disabled={busy}>{busy?'Uploading...':'Upload'}</button><Btn type="button" o onClick={onClose} disabled={busy}>Cancel</Btn></div>
    </form></Modal>
}

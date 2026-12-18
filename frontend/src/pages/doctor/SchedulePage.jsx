import {useState} from 'react'
import {Link} from 'react-router-dom'
import {useDemo} from '../../context/DemoContext'
import {patients} from '../../data/mockPatients'
import {byId} from '../../data/mockProviders'
import {Page,Btn,Table,Notice,Tabs,Badge,Confirm, ScopeNote } from '../../components/common/ui'
import {offered,bookedTimes,addDays,conflicts,dow,TODAY} from '../../utils/slots'
import {fmtDate,fmt12} from '../../utils/format'
import useCurrentUser from '../../hooks/useCurrentUser'
const D=['Sun','Mon','Tue','Wed','Thu','Fri','Sat']
const blank={kind:'work',days:[0,1,2,3,4],start:'09:00',end:'12:00',duration:30}
export default function Schedule(){
  const s=useDemo();const {staffId}=useCurrentUser();const [view,setView]=useState('Week');const [day,setDay]=useState(TODAY);const [f,setF]=useState(blank);const [edit,setEdit]=useState(null);const [msg,setMsg]=useState(null);const [conf,setConf]=useState(null);const [bl,setBl]=useState({date:'',reason:''})
  const rules=s.availability.filter(r=>r.doctorId===staffId);const blocked=s.blocked.filter(b=>b.doctorId===staffId);const bad=conflicts(s).filter(id=>s.appointments.find(a=>a.id===id)?.doctorId===staffId)
  const range=addDays(day,view==='Day'?1:view==='Week'?7:30)
  const res=r=>setMsg(r.ok?{ok:true,t:'Schedule updated (demo).'}:{ok:false,t:r.error})
  const submit=e=>{e.preventDefault();const r=edit?s.updateRule(edit,{...f,duration:+f.duration}):s.addRule({...f,doctorId:staffId,duration:+f.duration});res(r);if(r.ok){setF(blank);setEdit(null)}}
  const tg=d=>setF({...f,days:f.days.includes(d)?f.days.filter(x=>x!==d):[...f.days,d]})
  const info=d=>{const o=offered(s,staffId,d);const b=bookedTimes(s,staffId,d);return {id:d,o,b,blocked:blocked.some(x=>x.date===d)}}
  const dayRows=()=>{const i=info(day);const times=[...new Set([...i.o,...i.b])].sort();return times.map(t=>{const ap=s.appointments.find(a=>a.doctorId===staffId&&a.date===day&&a.time===t&&a.status!=='Cancelled');return {id:t,t,ap,off:i.o.includes(t)}})}
  return <Page title="Schedule" sub="Your availability drives what patients can book. Booked slots are never overwritten." actions={<Link className="btn o" to="/doctor">Today</Link>}>
    <ScopeNote gap="GAP-09">Editing working hours from the doctor app needs the schedule contract (D-13, D-14). Rules here change local demo availability only.</ScopeNote>
    {bad.length>0&&<Notice type="err">Booked appointments outside your availability: {bad.join(', ')}</Notice>}
    {msg&&<Notice type={msg.ok?'':'err'}>{msg.t}</Notice>}
    <div className="row"><Tabs tabs={['Day','Week','Month']} value={view} onChange={setView}/><label style={{maxWidth:200}}>Start date<input type="date" value={day} onChange={e=>e.target.value&&setDay(e.target.value)}/></label></div>
    {view==='Day'?<Table rows={dayRows()} empty={info(day).blocked?'This date is blocked':'No availability on this date'} cols={[{h:'Time',render:r=>fmt12(r.t)},{h:'Status',render:r=>r.ap?<Badge>Booked</Badge>:<Badge>Available</Badge>},{h:'Patient',render:r=>r.ap?<Link className="pl" to={'/doctor/patients/'+r.ap.patientId}>{byId(patients,r.ap.patientId).name}</Link>:'-'},{h:'Note',render:r=>r.ap&&!r.off?'Outside current availability (conflict)':''}]}/>
    :<Table rows={range.map(info)} cols={[{h:'Date',render:r=>D[dow(r.id)]+' '+fmtDate(r.id)},{h:'Available slots',render:r=>Math.max(0,r.o.length-r.b.filter(t=>r.o.includes(t)).length)},{h:'Booked',render:r=>r.b.length},{h:'Status',render:r=>r.blocked?<Badge>Blocked</Badge>:r.o.length?<Badge>Open</Badge>:<span className="mu">No availability</span>}]}/>}
    <h2>Availability rules</h2>
    <Table rows={rules} empty="No rules yet" cols={[{h:'Type',render:r=>r.kind==='work'?'Working hours':'Break'},{h:'Days',render:r=>r.days.map(d=>D[d]).join(', ')},{h:'Time',render:r=>r.start+' - '+r.end},{h:'Slot',render:r=>r.kind==='work'?r.duration+' min':'-'},{h:'Status',render:r=><Badge>{r.enabled?'Enabled':'Disabled'}</Badge>},{h:'Actions',render:r=><div className="row"><Btn o onClick={()=>{setEdit(r.id);setF({kind:r.kind,days:r.days,start:r.start,end:r.end,duration:r.duration})}}>Edit</Btn><Btn o onClick={()=>res(s.updateRule(r.id,{enabled:!r.enabled}))}>{r.enabled?'Disable':'Enable'}</Btn><Btn o onClick={()=>setConf(r.id)}>Remove</Btn></div>}]}/>
    <h2>{edit?'Edit rule':'Add availability or break'}</h2>
    <form className="card grid" onSubmit={submit}><label>Type<select value={f.kind} onChange={e=>setF({...f,kind:e.target.value})}><option value="work">Working hours</option><option value="break">Break / unavailable</option></select></label>
      <label>Start<input type="time" value={f.start} onChange={e=>setF({...f,start:e.target.value})}/></label><label>End<input type="time" value={f.end} onChange={e=>setF({...f,end:e.target.value})}/></label>
      {f.kind==='work'&&<label>Appointment duration (min)<input type="number" value={f.duration} onChange={e=>setF({...f,duration:e.target.value})}/></label>}
      <fieldset style={{border:0,padding:0}}><legend className="mu">Days</legend><div className="row">{D.map((d,i)=><label key={d} style={{display:'flex',gap:4,alignItems:'center'}}><input style={{width:'auto'}} type="checkbox" checked={f.days.includes(i)} onChange={()=>tg(i)}/>{d}</label>)}</div></fieldset>
      <div className="row"><button className="btn">{edit?'Save changes':'Add'}</button>{edit&&<Btn type="button" o onClick={()=>{setEdit(null);setF(blank)}}>Cancel edit</Btn>}</div></form>
    <h2>Blocked dates</h2>
    <form className="card row" onSubmit={e=>{e.preventDefault();if(!bl.date||bl.date<TODAY)return setMsg({ok:false,t:'Choose a valid future date to block'});const r=s.blockDate({doctorId:staffId,...bl});res(r);if(r.ok)setBl({date:'',reason:''})}}><label>Date<input type="date" value={bl.date} onChange={e=>setBl({...bl,date:e.target.value})}/></label><label>Reason<input value={bl.reason} onChange={e=>setBl({...bl,reason:e.target.value})}/></label><button className="btn">Block date</button></form>
    <Table rows={blocked} empty="No blocked dates" cols={[{h:'Date',render:b=>fmtDate(b.date)},{h:'Reason',k:'reason'},{h:'',render:b=><Btn o onClick={()=>res(s.unblock(b.id))}>Unblock</Btn>}]}/>
    {conf&&<Confirm title="Remove this rule?" text="Patients will no longer see slots from this rule. This is blocked if it would orphan booked appointments." yes="Remove" onNo={()=>setConf(null)} onYes={()=>{res(s.removeRule(conf));setConf(null)}}/>}</Page>
}

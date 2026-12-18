import {providers,doctors,byId} from '../data/mockProviders.js'
// Patient-visible timeline from shared state. viewer 'patient': provider reports only when Released; own uploads always. 'staff': all.
export const visibleReports=(s,pid,viewer)=>s.reports.filter(r=>r.patientId===pid&&(viewer==='staff'||r.status==='Released'||r.source==='patient'))
export function buildRecord(s,pid,viewer='patient'){
  const rows=[]
  s.appointments.filter(a=>a.patientId===pid&&['Completed','Checked In'].includes(a.status)).forEach(a=>rows.push({date:a.date,type:'Visit',provider:byId(providers,a.providerId)?.name,doctor:byId(doctors,a.doctorId)?.name,encounter:a.encounter,status:a.status}))
  visibleReports(s,pid,viewer).forEach(r=>rows.push({date:r.date,type:r.name+(r.source==='patient'?' (patient upload)':''),provider:byId(providers,r.providerId)?.name||'-',doctor:'-',encounter:r.encounter||'-',status:r.status}))
  s.notes.filter(n=>n.patientId===pid).forEach(n=>rows.push({date:n.date,type:'Clinical Note',provider:byId(providers,n.providerId)?.name,doctor:byId(doctors,n.doctorId)?.name,encounter:n.encounter,status:'Saved'}))
  return rows.sort((a,b)=>b.date.localeCompare(a.date)).map((r,i)=>({...r,id:i}))
}

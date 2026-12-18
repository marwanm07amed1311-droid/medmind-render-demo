import {useEffect,useState} from 'react'
import {Notice} from './ui'
const IMG=['image/jpeg','image/png']
// Data URLs are converted to a blob URL so PDFs and large images open reliably (new tab, download, iframe).
function useBlobUrl(src){
  const [st,set]=useState({url:'',err:'',busy:!!src})
  useEffect(()=>{
    if(!src){set({url:'',err:'',busy:false});return}
    if(!src.startsWith('data:')){set({url:src,err:'',busy:false});return}
    let dead=false,u='';set({url:'',err:'',busy:true})
    fetch(src).then(r=>r.blob()).then(b=>{if(dead)return;u=URL.createObjectURL(b);set({url:u,err:'',busy:false})}).catch(()=>{if(!dead)set({url:'',err:'The stored file could not be opened.',busy:false})})
    return()=>{dead=true;if(u)URL.revokeObjectURL(u)}
  },[src])
  return st
}
export default function FilePreview({report:r}){
  const {url,err,busy}=useBlobUrl(r.fileUrl)
  if(!r.fileUrl)return <Notice type="warn">No preview available for this demo report.{r.fileName?` The file "${r.fileName}" is listed, but its contents are not stored in this demo (placeholder record, or the browser storage limit was reached).`:''}</Notice>
  if(busy)return <Notice>Loading file...</Notice>
  if(err)return <Notice type="err">{err}</Notice>
  const img=IMG.includes(r.fileType)
  const act=<div className="row" style={{marginTop:10}}><a className="btn o" href={url} target="_blank" rel="noopener noreferrer">{img?'Open larger':'Open'}</a><a className="btn o" href={url} download={r.fileName||'report'}>Download</a></div>
  if(img)return <div className="card"><img alt={'Uploaded file for '+r.name} src={url} style={{maxWidth:'100%',maxHeight:520,borderRadius:8,display:'block'}}/>{act}</div>
  if(r.fileType==='application/pdf')return <div className="card"><iframe title={'PDF preview of '+r.name} src={url} style={{width:'100%',height:520,border:'1px solid var(--line)',borderRadius:8}}/>{act}</div>
  return <div className="card"><Notice type="warn">Preview is not supported for this file type ({r.fileType||'unknown'}).</Notice>{act}</div>
}
export function ReviewSummary({r}){
  if(!r.reviewedAt)return null
  return <div className="card" style={{display:'grid',gap:6}}><h3>Doctor review</h3><p className="mu">Reviewer: {r.reviewedBy} | {new Date(r.reviewedAt).toLocaleString('en-GB')} | Status: {r.status}</p><p style={{whiteSpace:'pre-wrap'}}>{r.reviewNote}</p><p className="mu">A review note is not a verified diagnosis and does not release the report.</p></div>
}

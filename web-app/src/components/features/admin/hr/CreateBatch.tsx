import { useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight, Check, LockKeyhole } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { DialogTitle } from '@/components/ui/dialog';
import BatchFields, { auditInputClass as input, createInitialBatchState, toBatchParams } from '../sessions/SessionAuditBatchFields';
import { type Preview, type Batch, errorText, preview, manage, scopes, localDate } from './api';

const steps=['Thông tin','Chọn mẫu','Xác nhận'];
const date=(days:number)=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh'}).format(Date.now()+days*86400000);

export default function CreateBatch({onCreated,sessionId}:{onCreated:(id:string)=>void;sessionId?:string}) {
  const [step,setStep]=useState(0);
  const [form,setForm]=useState(()=>({title:'',reviewer:'',email:'',deadline:date(7),notes:'',scope:(sessionId?'INTERVIEW':'BOTH') as Batch['scope']}));
  const [filters,setFilters]=useState(()=>({...createInitialBatchState(),statusFilter:'COMPLETED'}));
  const [anon,setAnon]=useState(true);
  const [docs,setDocs]=useState(false);
  const [sample,setSample]=useState<Preview>();
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const scope=form.scope==='CV'?'PROFILES':'SESSIONS';
  const field=(k:'title'|'reviewer'|'email'|'deadline'|'notes')=>({
    value:form[k],className:input,onChange:(e:{target:{value:string}})=>setForm({...form,[k]:e.target.value}),
  });
  async function next(e:FormEvent) {
    e.preventDefault();
    setError('');
    if(step===0) return setStep(1);
    if(filters.from && filters.to && filters.from>filters.to) return setError('Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.');
    setBusy(true);
    try {
      if(step===1) {
        setSample(await preview({...form,filters:{...(sessionId?{id:sessionId}:toBatchParams(filters,scope)),scope,dataset:'HR_WORKBOOK',
          anonymize:anon,includeDocuments:docs,excludePendingTurns:true,includeAuditColumns:true}}));
        setStep(2);
      } else if(sample) {
        await manage(sample.id,'publish');
        onCreated(sample.id);
      }
    } catch(ex) { setError(errorText(ex)); } finally { setBusy(false); }
  }
  return <form onSubmit={next} className="grid min-w-0 gap-4 text-sm">
    <DialogTitle>Tạo đợt kiểm định</DialogTitle>
    <ol className="flex gap-2">{steps.map((name,i)=><li key={name} className={'flex-1 border-b-2 pb-2 text-xs font-medium '+(step>=i?'border-emerald-text text-emerald-text':'border-border-subtle text-text-secondary')}>{i+1}. {name}</li>)}</ol>
    <fieldset disabled={busy} className="grid max-h-[60dvh] min-w-0 gap-3 overflow-y-auto px-1 py-1">
      {step===0 && <div className="grid gap-3 text-xs text-text-secondary sm:grid-cols-2 [&_label]:grid [&_label]:gap-1">
        <label className="sm:col-span-2">Tên đợt<input required maxLength={160} placeholder="Ví dụ · Java Backend – tháng 12" {...field('title')}/></label>
        <label>Chuyên gia<input required maxLength={100} placeholder="Họ và tên" {...field('reviewer')}/></label>
        <label>Email nhận mã xác minh<input required type="email" maxLength={254} placeholder="hr@example.com" {...field('email')}/></label>
        <label>Phạm vi<select className={input} value={form.scope} onChange={e=>setForm({...form,scope:e.target.value as Batch['scope']})}>
          {Object.entries(scopes).filter(([k])=>!sessionId||k!=='CV').map(([k,v])=><option value={k} key={k}>{v}</option>)}
        </select></label>
        <label>Hạn nộp<input type="date" required min={date(0)} {...field('deadline')}/></label>
        <label className="sm:col-span-2">Lời nhắn cho chuyên gia (tùy chọn)<textarea rows={2} maxLength={1200} {...field('notes')}/></label>
      </div>}
      {step===1 && <>
        {sessionId?<p className="rounded-lg bg-recessed p-3">Phiên được chọn · {sessionId}</p>:<BatchFields scope={scope} state={filters} onChange={p=>setFilters({...filters,...p})}/> }
        <div className="grid gap-2 border-t border-border-subtle pt-3">
          <label className="flex gap-2"><input type="checkbox" checked={anon} onChange={e=>setAnon(e.target.checked)}/>Ẩn thông tin nhận diện ứng viên</label>
          <label className="flex gap-2"><input type="checkbox" checked={docs} onChange={e=>setDocs(e.target.checked)}/>Kèm toàn văn CV và JD trong tệp ZIP riêng</label>
        </div>
      </>}
      {step===2 && sample && <>
        <div className="break-words"><strong>{form.title}</strong><p>{form.reviewer} · {form.email}</p>
          <p className="text-text-secondary">{scopes[form.scope]} · Hạn {localDate(form.deadline)}</p></div>
        <div className="grid grid-cols-3 gap-2">{Object.entries({'Hồ sơ':sample.profiles,'Phiên':sample.sessions,'Kỹ năng':sample.skills,'Điều kiện':sample.conditions,'Lượt hỏi':sample.turns,'Dòng cần chấm':sample.total}).map(([name,value])=>
          <div key={name} className="rounded-lg bg-recessed p-3"><p className="text-lg font-semibold">{value}</p><span className="text-xs text-text-secondary">{name}</span></div>)}</div>
        <p className="flex gap-2 text-xs text-text-secondary"><LockKeyhole className="size-4 shrink-0"/>Mẫu được giữ trong 30 phút. Tạo đợt để cố định mẫu và nhận liên kết gửi chuyên gia.</p>
        {sample.warnings.map(w=><p key={w} className="text-orange-soft-text">{w}</p>)}
      </>}
    </fieldset>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    <div className="flex justify-end gap-2">{step>0 && <Button type="button" variant="ghost" disabled={busy} onClick={()=>{setStep(step-1);setError('');}}><ArrowLeft/>Quay lại</Button>}
      <Button type="submit" disabled={busy}>{busy?'Đang xử lý…':step===2?'Tạo đợt':step===1?'Xem trước':'Tiếp tục'}{step===2?<Check/>:<ArrowRight/>}</Button></div>
  </form>;
}

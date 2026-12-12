'use client';

import { useState, type FormEvent } from 'react';
import { ShieldCheck, Mail, ArrowRight, BadgeCheck } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { auditInputClass } from '@/components/features/admin/sessions/SessionAuditBatchFields';
import { type Batch, errorText, info, verify, localDate, scopes } from '@/components/features/admin/hr/api';
import ReviewFiles from '@/components/features/admin/hr/ReviewFiles';

export default function ReviewPage() {
  const [batch,setBatch]=useState<Batch>();
  const [key,setKey]=useState('');
  const [sent,setSent]=useState(false);
  const [code,setCode]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [done,setDone]=useState(false);
  async function authenticate(event?:FormEvent) {
    event?.preventDefault();
    const [id,link]=window.location.hash.slice(1).split('.');
    if (!/^[a-f0-9-]{36}$/.test(id) || !link) return setError('Liên kết chưa đầy đủ. Vui lòng mở lại liên kết từ quản trị viên.');
    setBusy(true);
    setError('');
    try {
      if(sent && event) {
        const token = await verify(id,link,code);
        setBatch(await info(id,token));
        setKey(token);
      } else {
        await verify(id,link);
        setSent(true);
        setCode('');
      }
    } catch(e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  return <main className="mx-auto flex min-h-dvh w-full max-w-xl flex-col justify-center gap-5 px-4 py-10 text-text-primary">
    <div className="flex items-center gap-2 font-semibold"><ShieldCheck className="text-emerald-text"/>Smile Interview <span className="font-normal text-text-secondary">/ Kiểm định AI</span></div>
    <section className="grid min-w-0 gap-5 rounded-2xl border border-border-subtle bg-surface p-5 shadow-sm sm:p-7">
      {done ? <div className="grid justify-items-center gap-3 py-6 text-center"><BadgeCheck className="size-12 text-emerald-text"/>
        <h1 className="text-xl font-semibold">Đã nhận kết quả</h1><p>Cảm ơn bạn đã hoàn thành đợt kiểm định.</p></div>
        : batch ? <>
          <div><p className="mb-1 text-xs text-emerald-text">{scopes[batch.scope]} · Hạn {localDate(batch.deadline)}</p>
            <h1 className="break-words text-xl font-semibold">{batch.title}</h1>
            <p className="mt-1 text-sm text-text-secondary">{batch.reviewer} · {batch.revision?'Đã lưu '+batch.reviewed+'/'+batch.total:batch.total+' dòng cần chấm'}</p>
          </div>
          {batch.notes && <p className="whitespace-pre-wrap break-words rounded-lg bg-recessed p-3 text-sm">{batch.notes}</p>}
          <ReviewFiles batch={batch} session={key} onSaved={(final,check)=>{
            setDone(final); setBatch({...batch,revision:check.revision,reviewed:check.reviewed});
          }}/>
        </> : <form className="grid gap-4" onSubmit={authenticate}>
          <h1 className="text-xl font-semibold">{sent?'Kiểm tra email của bạn':'Xác minh chuyên gia'}</h1>
          <p className="text-sm leading-relaxed text-text-secondary">{sent?'Nhập 6 chữ số đã gửi đến email được chỉ định. Mã có hiệu lực trong 5 phút.':'Nhận mã qua email đã đăng ký với quản trị viên để tải phiếu chấm và nộp kết quả.'}</p>
          {sent && <input aria-label="Mã xác minh" required className={auditInputClass+' text-center text-xl tracking-[0.4em]'} inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" value={code} onChange={e=>setCode(e.target.value)}/>}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <Button size="lg" disabled={busy} type="submit">{sent?<><ArrowRight/>Mở phiếu kiểm định</>:<><Mail/>Gửi mã xác minh</>}</Button>
          {sent && <Button type="button" variant="ghost" disabled={busy} onClick={()=>void authenticate()}>Gửi lại mã</Button>}
        </form>}
    </section>
    {!done && <p className="text-center text-xs text-text-secondary">Chỉ dùng tài liệu cho đợt kiểm định này. Không chia sẻ liên kết hay mã xác minh.</p>}
  </main>;
}

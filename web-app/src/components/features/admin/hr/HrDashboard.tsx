'use client';

import { useCallback, useEffect, useState } from 'react';
import { BarChart3, CalendarPlus, ChevronRight, ClipboardList, Copy, Link2Off, Link2, Plus, Search, ShieldCheck, XCircle } from 'lucide-react';
import { toast } from 'sonner';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { auditInputClass as input } from '../sessions/SessionAuditBatchFields';
import { errorText, listBatches, localDate, manage, scopes, states, type Batch } from './api';
import CreateBatch from './CreateBatch';
import Reports from './Reports';
import ReviewFiles from './ReviewFiles';

function State({batch:b}:{batch:Batch}) {
  const color=b.status==='DONE'?'text-emerald-text bg-emerald-500/10':b.status==='EXPIRED' || b.status==='CANCELLED'?'text-destructive bg-destructive-soft':'text-status-info bg-status-info/10';
  return <span className={'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium '+color}><span className="size-1.5 rounded-full bg-current"/>{states[b.status]}</span>;
}

function Detail({batch:b,refresh}:{batch:Batch;refresh:()=>void}) {
  const [date,setDate]=useState('');
  const [busy,setBusy]=useState(false);
  const [fallback,setFallback]=useState('');
  const active=!['DONE','CANCELLED'].includes(b.status);
  async function act(action:string) {
    if(['cancel','revoke'].includes(action) && !window.confirm(action==='cancel'?'Hủy đợt và đóng quyền nộp kết quả?':'Thu hồi liên kết và kết thúc phiên truy cập của chuyên gia?')) return;
    setBusy(true);
    setFallback('');
    try {
      const key=await manage(b.id,action,action==='extend'?date:undefined);
      if(action==='link') {
        const url=location.origin+'/hr-review#'+b.id+'.'+key;
        try { await navigator.clipboard.writeText(url);toast.success('Đã sao chép liên kết dành cho chuyên gia.'); }
        catch { setFallback(url); }
      } else {toast.success('Đã cập nhật đợt kiểm định.');refresh();}
    } catch(e) { toast.error(errorText(e)); } finally { setBusy(false); }
  }
  return <div className="grid min-w-0 gap-4 text-sm">
    <DialogTitle className="break-words pr-6">{b.title}</DialogTitle>
    <div className="flex flex-wrap items-center gap-2"><State batch={b}/><span className="text-text-secondary">{scopes[b.scope]} · Hạn {localDate(b.deadline)}</span></div>
    <div className="grid gap-1 break-words rounded-xl bg-recessed p-3">
      <strong>{b.reviewer} · {b.email}</strong>
      <p className="text-text-secondary">{b.profiles} hồ sơ · {b.sessions} phiên · Đã chấm {b.reviewed}/{b.total} dòng</p>
      {b.notes && <p className="whitespace-pre-wrap">{b.notes}</p>}
      <p className="text-xs text-text-secondary">{b.anonymized?'Đã bật ẩn danh':'Chưa bật ẩn danh'} · Mã đợt {b.id.slice(0,8)}</p>
    </div>
    {active && <fieldset disabled={busy} className="grid min-w-0 gap-2">
      {b.status!=='EXPIRED' && <>
        <div className="flex flex-wrap gap-2">
          {b.revoked?<Button onClick={()=>act('renew')}><Link2/>Cấp liên kết mới</Button>:<>
            <Button onClick={()=>act('link')}><Copy/>Sao chép liên kết HR</Button>
            <Button variant="ghost" onClick={()=>act('revoke')}><Link2Off/>Thu hồi</Button>
          </>}
        </div>
        {fallback && <input aria-label="Liên kết HR" className={input} readOnly value={fallback} onFocus={e=>e.target.select()}/>}
        <p className="text-xs text-text-secondary">{b.revoked?'Đã thu hồi quyền truy cập.':'Gửi liên kết cho chuyên gia. Hệ thống gửi mã xác minh khi họ yêu cầu.'}</p>
      </>}
      <details><summary className="cursor-pointer py-1 text-text-secondary">Gia hạn hoặc hủy đợt</summary>
        <div className="mt-2 flex flex-wrap gap-2"><input aria-label="Hạn mới" className={input+' max-w-44'} type="date" min={b.deadline} value={date} onChange={e=>setDate(e.target.value)}/>
          <Button variant="outline" disabled={date<=b.deadline} onClick={()=>act('extend')}><CalendarPlus/>Gia hạn</Button>
          <Button variant="ghostDestructive" onClick={()=>act('cancel')}><XCircle/>Hủy đợt</Button></div>
      </details>
    </fieldset>}
    {b.status!=='CANCELLED' && <div className="grid gap-3 border-t border-border-subtle pt-4">
      {active && b.status!=='EXPIRED' && <h3 className="font-semibold">Nộp thay chuyên gia</h3>}
      <ReviewFiles batch={b} onSaved={()=>refresh()}/>
    </div>}
    {b.status==='DONE' && <Reports batches={[b]} id={b.id}/>}
  </div>;
}

export default function HrDashboard() {
  const [batches,setBatches]=useState<Batch[]>();
  const [sessionId,setSessionId]=useState(()=>{
    if(typeof window==='undefined') return;
    const value=new URLSearchParams(window.location.search).get('session');
    return value && /^[a-f0-9-]{36}$/i.test(value)?value:undefined;
  });
  const [selected,setSelected]=useState(sessionId?'new':'');
  const clearSession=()=>{
    if(sessionId) window.history.replaceState(null,'','/admin?section=kiem-dinh-ai');
    setSessionId(undefined);
  };
  const [search,setSearch]=useState('');
  const [report,setReport]=useState(false);
  const [error,setError]=useState('');
  const refresh=useCallback(async()=>{
    try { setBatches(await listBatches());setError(''); }
    catch(e) {setError(errorText(e));}
  },[]);
  useEffect(()=>{void refresh();},[refresh]);
  const rows=batches?.filter(b=>(b.title+' '+b.reviewer+' '+b.email).toLowerCase().includes(search.trim().toLowerCase()));
  const current=batches?.find(b=>b.id===selected);
  return <div className="grid min-w-0 gap-5 text-sm text-text-primary">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-2xl font-semibold tracking-tight">Kiểm định AI</h1>
        <p className="mt-1 text-text-secondary">Giao phiếu chấm và theo dõi đánh giá của chuyên gia.</p></div>
      <Button size="lg" onClick={()=>setSelected('new')}><Plus/>Tạo đợt kiểm định</Button>
    </header>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="inline-flex rounded-xl border border-border-subtle bg-recessed p-1">
        <Button variant={report?'ghost':'outline'} onClick={()=>setReport(false)}><ClipboardList/>Đợt kiểm định</Button>
        <Button variant={report?'outline':'ghost'} onClick={()=>setReport(true)}><BarChart3/>Báo cáo</Button>
      </div>
      {!report && <label className="flex items-center gap-2 rounded-lg border border-border-control bg-control px-3 py-2"><Search className="size-4 text-text-secondary"/>
        <input aria-label="Tìm đợt" placeholder="Tìm đợt hoặc chuyên gia" className="min-w-0 bg-transparent outline-none" value={search} onChange={e=>setSearch(e.target.value)}/></label>}
    </div>
    {error ? <div role="alert">{error} <Button variant="outline" onClick={refresh}>Thử lại</Button></div>
      : !rows || !batches ? <p>Đang tải…</p> : report ? <Reports batches={batches}/> :
    <section className="min-w-0 overflow-hidden rounded-2xl border border-border-subtle bg-surface">
      {rows.length===0?<div className="grid justify-items-center gap-2 px-5 py-14 text-center">
        <ShieldCheck className="mb-2 size-9 text-emerald-text"/><h2 className="font-semibold">{search?'Không tìm thấy đợt phù hợp':'Chưa có đợt kiểm định'}</h2>
        <p className="max-w-md text-text-secondary">{search?'Thử tên đợt hoặc email khác.':'Tạo đợt đầu tiên để chọn mẫu, tải Excel và gửi liên kết riêng cho chuyên gia.'}</p>
      </div>:<>
        <div className="hidden grid-cols-[1.5fr_1fr_1fr_1fr_1.1fr_1rem] gap-3 bg-recessed px-5 py-3 text-xs font-medium text-text-secondary lg:grid">
          <span>Đợt kiểm định</span><span>Chuyên gia</span><span>Hạn nộp</span><span>Tiến độ</span><span>Trạng thái</span></div>
        {rows.map(b=><button key={b.id} onClick={()=>setSelected(b.id)} className="grid w-full cursor-pointer grid-cols-2 items-center gap-3 border-t border-border-subtle px-5 py-4 text-left hover:bg-control-hover lg:grid-cols-[1.5fr_1fr_1fr_1fr_1.1fr_1rem]">
          <span className="col-span-2 grid min-w-0 gap-1 lg:col-span-1"><strong className="truncate">{b.title}</strong><span className="text-xs text-text-secondary">{scopes[b.scope]} · {b.scope==='CV'?b.profiles+' hồ sơ':b.sessions+' phiên'}</span></span>
          <span className="truncate">{b.reviewer}</span><span>{localDate(b.deadline)}</span>
          <span className="grid gap-1 text-xs text-text-secondary">{b.reviewed}/{b.total} dòng<span className="h-1 rounded-full bg-recessed"><span className="block h-1 rounded-full bg-emerald-500" style={{width:b.reviewed*100/b.total+'%'}}/></span></span>
          <span><State batch={b}/>{b.revoked && b.status!=='DONE' && <span className="block text-xs text-text-secondary">Đã thu hồi</span>}</span>
          <ChevronRight className="hidden size-4 text-text-secondary lg:block"/>
        </button>)}
      </>}
    </section>}
    <Dialog open={!!selected} onOpenChange={open=>{if(!open){setSelected('');clearSession();}}}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-2xl">
        {selected==='new'?<CreateBatch sessionId={sessionId} onCreated={id=>{clearSession();setReport(false);setSearch('');setSelected(id);void refresh();}}/>
          :current?<Detail key={current.id} batch={current} refresh={refresh}/>:<DialogTitle>{error||'Đang tải…'}</DialogTitle>}
      </DialogContent>
    </Dialog>
  </div>;
}

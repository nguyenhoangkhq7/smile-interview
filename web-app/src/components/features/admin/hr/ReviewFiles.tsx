'use client';

import { useState } from 'react';
import { FileArchive, FileSpreadsheet, FileUp, Save, Send, CircleCheck } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { files, errorText, type Batch, type Check } from './api';

type Props = { batch: Batch; session?: string; onSaved: (final:boolean, check:Check)=>void };

export default function ReviewFiles({batch,session,onSaved}:Props) {
  const [file,setFile]=useState<File>();
  const [check,setCheck]=useState<Check>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const io = files(batch.id,session);
  async function run(action:()=>Promise<void>) {
    setBusy(true);
    setError('');
    try { await action(); } catch(e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  function choose(next?:File) {
    if(busy || !next) return;
    setFile(next);
    setCheck(undefined);
    void run(async()=>setCheck(await io.submit(next,'preview',batch.revision)));
  }
  function save(final:boolean) {
    if(!file || !check) return;
    void run(async()=>{
      const result=await io.submit(file,final?'final':'draft',check.revision);
      setCheck(undefined);
      setFile(undefined);
      toast.success(final?'Đã nộp kết quả.':'Đã lưu nháp. Bạn có thể tải lại để chấm tiếp.');
      onSaved(final,result);
    });
  }
  const open = !['CANCELLED','EXPIRED','DONE'].includes(batch.status);
  return <fieldset disabled={busy} className="grid min-w-0 gap-3 text-sm">
    <div className="flex flex-wrap gap-2">
      <Button variant="outline" onClick={()=>void run(()=>io.download(false))}><FileSpreadsheet className="text-emerald-text"/> Tải mẫu Excel</Button>
      {batch.revision>0 && <Button variant="outline" onClick={()=>void run(()=>io.download(false,true))}><FileSpreadsheet className="text-emerald-text"/>{batch.status==='DONE'?'Tải kết quả Excel':'Tải bản nháp'}</Button>}
      {batch.documents && <Button variant="outline" onClick={()=>void run(()=>io.download(true))}><FileArchive/> CV & JD (.zip)</Button>}
    </div>
    {open && <>
      <p className="text-text-secondary">Điền các ô vàng có dấu * rồi nộp lại Excel. {batch.revision>0?'Tải bản nháp để tiếp tục. Bản nộp mới thay thế bản nháp.':'Bạn có thể lưu nháp khi chưa chấm xong.'}</p>
      <label className="relative grid cursor-pointer justify-items-center gap-1 rounded-xl border border-dashed border-border-control bg-recessed p-5 text-center hover:border-emerald-text focus-within:ring-2"
        onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();choose(e.dataTransfer.files[0]);}}>
        <FileUp className="mb-1 size-6 text-emerald-text"/>
        <span className="max-w-full truncate font-medium">{busy?'Đang xử lý…':file?.name || 'Chọn hoặc kéo thả phiếu đã chấm'}</span>
        <span className="text-xs text-text-secondary">Excel .xlsx · Tối đa 15 MB</span>
        <input type="file" className="sr-only" accept=".xlsx" onChange={e=>{choose(e.target.files?.[0]);e.target.value='';}}/>
      </label>
      {check && <div className="grid gap-2">
        <div className="flex items-center gap-2 font-medium"><CircleCheck className="size-4 text-emerald-text"/>Đã chấm đủ {check.reviewed}/{check.total} dòng</div>
        {check.missing.length>0 ? <p className="text-xs text-text-secondary">Còn thiếu {check.total-check.reviewed} dòng. {check.missing.join(' · ')}</p>
          : <p className="text-xs text-text-secondary">Nộp chính thức sẽ đóng đợt và khóa kết quả.</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="outline" onClick={()=>save(false)}><Save/>Lưu nháp</Button>
          <Button disabled={check.reviewed!==check.total} onClick={()=>save(true)}><Send/>Nộp chính thức</Button>
        </div>
      </div>}
    </>}
    {error && <p role="alert" className="text-destructive">{error}</p>}
  </fieldset>;
}

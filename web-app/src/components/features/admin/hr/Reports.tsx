import { useEffect, useState } from 'react';
import { BarChart3 } from 'lucide-react';
import { getReports, errorText, type Batch, type Report } from './api';

function Bars({title,data}:{title:string;data:Record<string,number>}) {
  const values=Object.entries(data).sort((a,b)=>b[1]-a[1]).slice(0,8);
  const max=Math.max(1,...Object.values(data));
  return <div className="min-w-0 rounded-xl border border-border-subtle bg-surface p-4">
    <h3 className="mb-3 font-semibold">{title}</h3>
    {!values.length && <p className="text-xs text-text-secondary">Chưa có dữ liệu</p>}
    {values.map(([label,count])=><div key={label} className="mb-2 grid gap-1 text-xs">
      <div className="flex justify-between gap-2"><span className="truncate" title={label}>{label}</span><b>{count}</b></div>
      <div className="h-1.5 rounded-full bg-recessed"><div className="h-full rounded-full bg-emerald-500" style={{width:100*count/max+'%'}}/></div>
    </div>)}
  </div>;
}
function tally(keys:string[]) {
  const counts=new Map<string,number>();
  for(const k of keys) counts.set(k,(counts.get(k)||0)+1);
  return Object.fromEntries(counts);
}
export default function Reports({batches,id}:{batches:Batch[];id?:string}) {
  const [data,setData]=useState<Report[]>();
  const [error,setError]=useState('');
  useEffect(()=>{
    let live=true;
    getReports(id).then(r=>{if(live)setData(r);}).catch(e=>{if(live)setError(errorText(e));});
    return ()=>{live=false;};
  },[id]);
  if(!data) return <p>{error||'Đang tổng hợp…'}</p>;
  if(!data.length) return <p className="rounded-xl border border-dashed border-border-control p-8 text-center text-text-secondary">Báo cáo sẽ hiển thị khi có đợt hoàn thành.</p>;
  const rows=data.flatMap(r=>r.rows);
  const turns=rows.filter(r=>r.section==='Phỏng vấn');
  const skills=rows.filter(r=>r.section==='CV-JD');
  const rate=(count:number,total=turns.length)=>total ? (100*count/total).toLocaleString('vi-VN',{maximumFractionDigits:1})+'%' : '—';
  const fairness=(v:string)=>rate(turns.filter(t=>t.answers[2]===v).length);
  const done=batches.filter(b=>data.some(d=>d.id===b.id));
  const metrics={
    'Phiên kiểm định':done.reduce((n,b)=>n+b.sessions,0),
    'Lượt hỏi đáp':turns.length,
    'Đồng ý với AI':fairness('Đồng ý'),
    'Điểm câu hỏi':turns.length?(turns.reduce((n,t)=>n+parseInt(t.answers[0],10),0)/turns.length).toFixed(2)+'/5':'—',
    'Chấm quá gắt':fairness('Chấm quá gắt'),'Chấm quá dễ':fairness('Chấm quá dễ'),
    'Bịa căn cứ':fairness('Bịa căn cứ'),'Trích xuất đúng':rate(skills.filter(r=>r.answers[0]==='Đúng').length,skills.length),
  };
  return <div className="grid min-w-0 gap-3 text-sm">
    <h2 className="flex items-center gap-2 font-semibold"><BarChart3 className="size-4 text-emerald-text"/>{data.length} đợt hoàn thành · {rows.length} dòng đánh giá</h2>
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">{Object.entries(metrics).map(([k,v])=>
      <div key={k} className="rounded-xl border border-border-subtle bg-surface p-3"><p className="text-xs text-text-secondary">{k}</p><b className="text-lg">{v}</b></div>)}</div>
    <p className="text-xs text-text-secondary">Tỷ lệ chấm dựa trên từng lượt hỏi đáp. Tỷ lệ trích xuất dựa trên {skills.length} kỹ năng CV–JD. Các đợt có thể dùng chung phiên.</p>
    <div className="grid gap-3 sm:grid-cols-2">
      <Bars title="Lỗi phỏng vấn theo loại" data={tally(turns.map(r=>r.answers[3]).filter(v=>v!=='Không có lỗi'))}/>
      <Bars title="Lượt có lỗi theo kỹ năng" data={tally(turns.filter(r=>r.answers[3]!=='Không có lỗi'||r.answers[2]==='Bịa căn cứ').map(t=>t.skill.replace(/ \(Đích L.*$/,'')))}/>
      {!id && <>
        <Bars title="Dòng đã chấm theo đợt" data={Object.fromEntries(data.map(d=>[(done.find(b=>b.id===d.id)?.title || '')+' · '+d.id.slice(0,6), d.rows.length]))}/>
        <Bars title="Đợt hoàn thành theo tháng" data={tally(done.map(b=>new Date(b.completed_at!).toLocaleDateString('vi-VN',{month:'2-digit',year:'numeric',timeZone:'Asia/Ho_Chi_Minh'})))}/>
      </>}
    </div>
    {id && <details><summary className="cursor-pointer font-medium">Xem từng nhận xét ({rows.length})</summary>
      {rows.map(row=><div key={row.section+row.row} className="break-words border-b border-border-subtle py-3">
        <p className="text-xs text-text-secondary">{row.section} · Dòng {row.row} {row.skill}</p>
        <p>{row.answers.join(' · ')}</p><p className="whitespace-pre-wrap">{row.note}</p>
      </div>)}
    </details>}
  </div>;
}

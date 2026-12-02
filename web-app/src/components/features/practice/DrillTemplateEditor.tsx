'use client';

import { Button } from '@/components/ui/button';
import { kindNames, type DrillKind, type DrillTemplate, type TemplateInput } from '@/services/studyDrills';
const input = 'w-full rounded-lg border bg-background p-2 text-sm';
export function DrillTemplateEditor({item,busy,save,cancel}:{
  item?:DrillTemplate;busy:boolean;save:(input:TemplateInput)=>void;cancel:()=>void;
}) {
  return <form className="grid gap-4 rounded-xl border bg-card p-5" onSubmit={e=>{
    e.preventDefault();
    const data=new FormData(e.currentTarget);
    save({skill:String(data.get('skill')).trim(),objective:String(data.get('objective')).trim(),
      kind:data.get('kind') as DrillKind,published:data.get('published')==='on',revision:item?.revision??0});
  }}>
    <h3 className="font-semibold">{item?'Sửa mẫu luyện tập':'Tạo mẫu luyện tập'}</h3>
    <label>Mã kỹ năng trong JD<input name="skill" className={input} required maxLength={128} defaultValue={item?.skill} placeholder="airflow" /></label>
    <label>Mục tiêu luyện tập<input name="objective" className={input} required maxLength={500} defaultValue={item?.objective} placeholder="Xác định bước làm pipeline thất bại" /></label>
    <label>Dạng bài<select name="kind" className={input} defaultValue={item?.kind??'GUIDED'}>
      {Object.entries(kindNames).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
    <label className="flex items-center gap-2"><input type="checkbox" name="published" defaultChecked={item?.published} />Phát hành cho ứng viên có kỹ năng này</label>
    <div className="flex gap-2"><Button disabled={busy}>Lưu mẫu</Button><Button type="button" variant="outline" onClick={cancel}>Hủy</Button></div>
  </form>;
}

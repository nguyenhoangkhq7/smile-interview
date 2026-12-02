import { useEffect, useState } from 'react';
import { drills, drillError, type Scope, type DrillReview, type DrillTemplate, type DrillQuality } from '@/services/studyDrills';

export function useDrillManagement(scope: Scope) {
  const [page,setPage] = useState(0);
  const [revision,setRevision] = useState(0);
  const [templates,setTemplates] = useState<DrillTemplate[]>([]);
  const [reviews,setReviews] = useState<DrillReview[]>([]);
  const [quality,setQuality] = useState<DrillQuality>();
  const [busy,setBusy] = useState(false);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  const [notice,setNotice] = useState('');
  useEffect(()=>{
    const controller=new AbortController();
    setLoading(true);
    Promise.all([drills.templates(scope,controller.signal),drills.reviews(scope,page,controller.signal),drills.quality(scope,controller.signal)])
      .then(([items,rows,summary])=>{ if (!controller.signal.aborted) {setTemplates(items);setReviews(rows);setQuality(summary);setError('');} })
      .catch(e=>{if(!controller.signal.aborted) setError(drillError(e));})
      .finally(()=>{if(!controller.signal.aborted) setLoading(false);});
    return ()=>controller.abort();
  },[scope,page,revision]);
  async function run(action:()=>Promise<void>) {
    setBusy(true);setError('');setNotice('');
    try {await action();setRevision(x=>x+1);setNotice('Đã lưu thay đổi.');return true;}
    catch(e) {setError(drillError(e));return false;}
    finally {setBusy(false);}
  }
  return {page,setPage,templates,reviews,quality,busy:busy||loading,loading,error,notice,run,reload:()=>setRevision(x=>x+1)};
}

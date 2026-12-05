import { useEffect, useState } from 'react';
import { drills, drillError, type Scope, type DrillTemplate } from '@/services/studyDrills';

export function useDrillManagement(scope: Scope) {
  const [revision, setRevision] = useState(0);
  const [templates, setTemplates] = useState<DrillTemplate[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    drills
      .templates(scope, controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) {
          setTemplates(items);
          setError('');
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(drillError(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [scope, revision]);

  async function run(action: () => Promise<void>, successMessage = 'Đã lưu thay đổi.') {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
      setRevision((x) => x + 1);
      setNotice(successMessage);
      return true;
    } catch (e) {
      setError(drillError(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return {
    templates,
    busy: busy || loading,
    loading,
    error,
    notice,
    run,
    reload: () => setRevision((x) => x + 1),
  };
}

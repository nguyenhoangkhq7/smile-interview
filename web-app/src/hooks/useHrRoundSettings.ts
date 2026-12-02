import { useEffect, useState } from 'react';
import axios from 'axios';
import { INTERVIEW_PRESETS } from '@/lib/interviewPresets';
import { evidenceInterview, type InterviewLimits } from '@/services/evidenceInterview';
import { defaultRound, hrInterviewPresets, roundError, type PublishedRound, type RoundConfig } from '@/services/hrInterviewPresets';
import { useAuthStore } from '@/store/authStore';

export function useHrRoundSettings() {
  const user = useAuthStore(state => state.user);
  const [presetId, select] = useState(INTERVIEW_PRESETS[0].id);
  const [saved, setSaved] = useState<PublishedRound[]>([]);
  const [drafts, setDrafts] = useState<Record<string, RoundConfig>>({});
  const [limits, setLimits] = useState<InterviewLimits>();
  const [loadError, setLoadError] = useState(false);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const preset = INTERVIEW_PRESETS.find(item => item.id === presetId)!;
  const existing = saved.find(item => item.preset === presetId);
  const config = drafts[presetId] ?? existing?.config ?? defaultRound(preset, limits);
  const invalid = limits ? roundError(config, limits) : '';
  const editable = user?.role === 'HR' && !!limits && !busy && !loadError;
  useEffect(() => {
    if (!user) return;
    const ac = new AbortController();
    Promise.all([evidenceInterview.limits(ac.signal), hrInterviewPresets.list(ac.signal)]).then(([policy, records]) => {
      if (!ac.signal.aborted) { setSaved(records); setLimits(policy); setLoadError(false); }
    }).catch(() => { if (!ac.signal.aborted) setLoadError(true); });
    return () => ac.abort();
  }, [user, attempt]);
  function update(next: RoundConfig) {
    setNotice('');
    setDrafts(previous => ({ ...previous, [presetId]: next }));
  }
  async function save() {
    if (!editable || invalid) return;
    setBusy(true); setNotice('');
    try {
      const row = await hrInterviewPresets.publish(presetId, existing?.revision ?? 0, config);
      setSaved(previous => [...previous.filter(item => item.preset !== presetId), row]);
      setDrafts(previous => { const next = { ...previous }; delete next[presetId]; return next; });
      setNotice('Đã lưu ' + preset.label + ' · phiên bản ' + row.revision + '.');
    } catch (error) {
      if (axios.isAxiosError(error) && error.response?.status === 409) {
        setNotice('Mẫu đã thay đổi ở phiên khác. Tải lại trang để xem bản mới trước khi chỉnh sửa.');
      } else { setNotice('Chưa lưu được mẫu. Kiểm tra quyền HR và giới hạn hiện hành rồi thử lại.'); }
    } finally { setBusy(false); }
  }
  return { presetId, config, limits, invalid, notice, busy, editable, loadError, revision: existing?.revision,
    dirty: !!drafts[presetId] || !existing, update, save, retry: () => setAttempt(n => n + 1),
    select: (id: string) => { select(id); setNotice(''); } };
}

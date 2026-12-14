'use client';

import { useEffect, useState } from 'react';
import { isAxiosError } from 'axios';
import { toast } from 'sonner';
import { applicationProfiles, type ApplicationProfile, type RoleLevel, type Seniority } from '@/services/applicationProfiles';
import { interviewError } from '@/services/evidenceInterview';
import { Button } from '@/components/ui/button';

const labels: Record<RoleLevel, string> = {
  INTERN: 'Intern', FRESHER: 'Fresher', JUNIOR: 'Junior', MIDDLE: 'Middle', SENIOR: 'Senior', UNKNOWN: 'Chưa xác định',
};

function LevelSelect({ value, onChange, disabled }: {
  value: RoleLevel; onChange: (level: RoleLevel) => void; disabled: boolean;
}) {
  return <label className="block space-y-1.5 text-sm font-medium">
    <span>Cấp độ vị trí ứng tuyển</span>
    <select value={value} disabled={disabled} onChange={event => onChange(event.target.value as RoleLevel)}
      className="w-full rounded-lg border bg-background p-3 text-sm focus:ring-1 focus:ring-brand-orange">
      {Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select>
  </label>;
}

export function DraftLevel({ id, value, onChange, disabled }: {
  id: string; value?: RoleLevel; onChange: (level: RoleLevel) => void; disabled: boolean;
}) {
  const [suggestion, setSuggestion] = useState<Seniority | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    applicationProfiles.seniority(id, controller.signal)
      .then(result => { if (result.enabled && !controller.signal.aborted) setSuggestion(result.seniority); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [id]);
  if (failed) return <p className="text-sm text-muted-foreground">Chưa tải được gợi ý cấp độ. Hãy tải lại trang để kiểm tra.</p>;
  if (!suggestion) return null;
  const source = suggestion.source === 'ROLE_TITLE' ? 'chức danh' : 'JD';
  return <div className="space-y-2">
    <LevelSelect value={value ?? suggestion.targetSeniority} onChange={onChange} disabled={disabled} />
    <p className="text-xs text-muted-foreground">
      {suggestion.targetSeniority === 'UNKNOWN'
        ? (suggestion.source === 'CONFLICT' ? 'Chức danh hoặc JD có nhiều cấp độ. Hãy chọn cấp phù hợp.' : 'Bạn có thể giữ “Chưa xác định” nếu JD chưa nêu rõ cấp độ.')
        : `Gợi ý từ ${source} là ${labels[suggestion.targetSeniority]}. Bạn có thể chọn cấp khác trước khi lưu.`}
    </p>
  </div>;
}

export function ProfileLevel({ profile, reload }: { profile: ApplicationProfile; reload: () => Promise<void> }) {
  const current = profile.seniority?.targetSeniority;
  const [choice, setChoice] = useState<RoleLevel>(current ?? 'UNKNOWN');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  if (!profile.calibrationEnabled || !profile.analysisVersion) {
    return current ? <p className="text-sm">Cấp độ ứng tuyển · {labels[current]}</p> : null;
  }
  async function change() {
    setSaving(true);
    setError('');
    try {
      await applicationProfiles.changeLevel(profile, choice);
      await reload();
    } catch (cause) {
      if (isAxiosError(cause) && cause.response?.status === 409) {
        toast.info('Hồ sơ đã thay đổi. Hãy kiểm tra cấp độ mới nhất trước khi áp dụng lại.');
        await reload();
        return;
      }
      setError(interviewError(cause));
    } finally {
      setSaving(false);
    }
  }
  return <section className="space-y-2 rounded-xl border bg-card p-4">
    <div className="flex flex-wrap items-end gap-3">
      <LevelSelect value={choice} onChange={setChoice} disabled={saving} />
      <Button variant="outline" disabled={saving || choice === current} onClick={() => void change()}>
        {saving ? 'Đang tạo bộ tiêu chí…' : 'Áp dụng cho lượt mới'}
      </Button>
    </div>
    <p className="text-sm text-muted-foreground">Đổi cấp độ sẽ tạo bộ tiêu chí mới. Các lượt đã bắt đầu vẫn giữ tiêu chí ban đầu.</p>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
  </section>;
}

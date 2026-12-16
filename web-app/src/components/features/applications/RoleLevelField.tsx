'use client';

import { useEffect, useState } from 'react';
import { applicationProfiles, roleLevelLabels, type RoleLevel, type Seniority } from '@/services/applicationProfiles';

function LevelSelect({ value, onChange, disabled }: {
  value: RoleLevel; onChange: (level: RoleLevel) => void; disabled: boolean;
}) {
  return <label className="block space-y-1.5 text-sm font-medium">
    <span>Cấp độ vị trí ứng tuyển</span>
    <select name="targetSeniority" value={value} disabled={disabled} onChange={event => onChange(event.target.value as RoleLevel)}
      className="w-full rounded-lg border bg-background p-3 text-sm focus:ring-1 focus:ring-brand-orange">
      {Object.entries(roleLevelLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select>
  </label>;
}

function levelHint(suggestion: Seniority, choice?: RoleLevel) {
  const { targetSeniority, source, evidence } = suggestion;
  if (choice && choice !== targetSeniority) {
    return `Hồ sơ sẽ dùng cấp độ bạn chọn là ${roleLevelLabels[choice]}. Gợi ý ban đầu là ${roleLevelLabels[targetSeniority]}.`;
  }
  if (targetSeniority === 'UNKNOWN') {
    return source === 'CONFLICT'
      ? 'Chức danh hoặc JD có nhiều cấp độ. Hãy chọn cấp phù hợp.'
      : 'Chưa xác định được cấp độ từ JD. Bạn có thể chọn cấp phù hợp hoặc giữ “Chưa xác định”.';
  }
  const excerpt = evidence[0]?.trim();
  const basis = source === 'ROLE_TITLE' ? 'chức danh'
    : excerpt && excerpt.length <= 120 ? `“${excerpt}” trong JD` : 'JD';
  return `Gợi ý ${roleLevelLabels[targetSeniority]} dựa trên ${basis}. Bạn có thể chọn lại trước khi lưu.`;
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
  return <div className="space-y-2">
    <LevelSelect value={value ?? suggestion.targetSeniority} onChange={onChange} disabled={disabled} />
    <p aria-live="polite" className="text-xs text-muted-foreground wrap-anywhere">{levelHint(suggestion, value)}</p>
    <p className="text-xs font-medium">Sau khi lưu, mọi lượt phỏng vấn của hồ sơ này sẽ dùng cùng cấp độ.</p>
  </div>;
}

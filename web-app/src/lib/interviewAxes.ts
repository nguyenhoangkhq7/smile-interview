import type { EvidenceDepthRole } from '@/services/evidenceInterview';

const roles: Record<EvidenceDepthRole, string> = {
  TARGET: 'Kiểm tra mục tiêu',
  DIAGNOSTIC: 'Chẩn đoán',
  EXTENSION: 'Mở rộng',
};

export function pair(depth?: number | null, difficulty?: number | null) {
  if (!depth || !difficulty || !Number.isInteger(depth) || !Number.isInteger(difficulty)
    || depth < 1 || depth > 4 || difficulty < 1 || difficulty > 5) return null;
  return `L${depth} · D${difficulty}`;
}

export function taskLabel(task: {
  questionDepth?: number | null; questionDifficulty?: number | null;
  evidenceRole?: EvidenceDepthRole | null; independent?: boolean | null;
}) {
  const axes = pair(task.questionDepth, task.questionDifficulty);
  if (!axes) return null;
  return [axes, task.evidenceRole && roles[task.evidenceRole], task.independent === false && 'Chưa độc lập']
    .filter(Boolean).join(' · ');
}

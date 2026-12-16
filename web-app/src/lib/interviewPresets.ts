import type { CurrentCompetency } from '@/services/applicationProfiles';
import type { InterviewStartConfig, QuestionMode } from '@/services/evidenceInterview';

export const modeLabels: Record<QuestionMode, string> = {
  CODING: 'Lập trình', DEBUGGING: 'Tìm và sửa lỗi', DESIGN: 'Thiết kế hệ thống',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật', BEHAVIORAL: 'Kinh nghiệm và cách ứng xử',
};

function indexSkillsByMode(competency: CurrentCompetency | null) {
  const byMode = new Map<QuestionMode, Set<string>>();
  for (const skill of competency?.skills ?? []) {
    const criteria = skill.objectives.flatMap(o => o.criteria).filter(c => c.essential);
    for (const criterion of criteria) {
      for (const mode of criterion.questionModes ?? []) {
        const ids = byMode.get(mode) ?? new Set<string>();
        ids.add(skill.skillId);
        byMode.set(mode, ids);
      }
    }
  }
  return byMode;
}

export function modeAvailability(competency: CurrentCompetency | null, focus: string[], rejected?: InterviewStartConfig) {
  const byMode = indexSkillsByMode(competency);
  const groups = Array.from(byMode.values());
  const matchesSkill = (mode: QuestionMode | null, id: string) =>
    mode ? !!byMode.get(mode)?.has(id) : groups.some(ids => ids.has(id));
  const previous = rejected?.focus_skill_ids ?? [];
  const unavailableReason = (mode: QuestionMode | null) => {
    // Mixed sessions choose a mode during planning. STAR can synthesize its own objectives.
    if (!mode || mode === 'BEHAVIORAL') return '';
    if (competency && !byMode.has(mode)) return 'Hồ sơ chưa có câu hỏi dạng này';
    const retained = focus.filter(id => matchesSkill(mode, id));
    if (rejected?.focused_question_mode === mode && previous.length === retained.length && previous.every(id => retained.includes(id))) {
      return retained.length ? 'Chưa có câu hỏi cho kỹ năng đã chọn' : 'Chưa có câu hỏi phù hợp';
    }
    return '';
  };
  return { matchesSkill, unavailableReason };
}

export interface InterviewPreset {
  id: string;
  label: string;
  focused_question_mode: QuestionMode | null;
  minutes: number;
  questions: number;
}

export const INTERVIEW_PRESETS: readonly InterviewPreset[] = [
  {
    id: 'screening',
    label: 'Sàng lọc nhanh',
    focused_question_mode: null,
    minutes: 15,
    questions: 6,
  },
  {
    id: 'coding',
    label: 'Luyện Coding',
    focused_question_mode: 'CODING',
    minutes: 30,
    questions: 4,
  },
  {
    id: 'design',
    label: 'Thiết kế hệ thống',
    focused_question_mode: 'DESIGN',
    minutes: 30,
    questions: 5,
  },
  {
    id: 'behavioral',
    label: 'Hành vi STAR',
    focused_question_mode: 'BEHAVIORAL',
    minutes: 20,
    questions: 6,
  },
  {
    id: 'full-mock',
    label: 'Phỏng vấn đầy đủ',
    focused_question_mode: null,
    minutes: 40,
    questions: 12,
  },
];

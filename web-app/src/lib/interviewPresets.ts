import type { QuestionMode } from '@/services/evidenceInterview';

export const modeLabels: Record<QuestionMode, string> = {
  CODING: 'Lập trình', DEBUGGING: 'Tìm và sửa lỗi', DESIGN: 'Thiết kế hệ thống',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật', BEHAVIORAL: 'Kinh nghiệm và cách ứng xử',
};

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

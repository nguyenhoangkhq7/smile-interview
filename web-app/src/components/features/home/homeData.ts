import type { LucideIcon } from 'lucide-react';
import {
  Activity,
  AudioLines,
  BookOpenCheck,
  ChartNoAxesCombined,
  ChartNoAxesColumnIncreasing,
  Code2,
  FileSearch,
  FileText,
  Layers,
  MessageSquareOff,
  Mic2,
  Route,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  TerminalSquare,
} from 'lucide-react';

export interface SystemMetric {
  value: number;
  suffix: string;
  label: string;
  note: string;
}

export interface ProcessStep {
  number: string;
  title: string;
  description: string;
  note: string;
  Icon: LucideIcon;
  NoteIcon: LucideIcon;
}

export interface ComparisonItem {
  icon: LucideIcon;
  title: string;
  description: string;
}

export const HERO_TRUST_ITEMS = [
  'Văn bản + CodeMirror 6 & Giọng nói Simli',
  'Tách biệt Luyện tập & Đánh giá',
  'Báo cáo trích dẫn & Kiểm chứng lại',
] as const;

export const SYSTEM_CAPABILITIES: readonly SystemMetric[] = [
  {
    value: 2,
    suffix: ' hình thức',
    label: 'Văn bản & Giọng nói AI',
    note: 'Soạn code trực tiếp hoặc trò chuyện cùng Avatar Simli có phụ đề',
  },
  {
    value: 5,
    suffix: ' dạng hỏi',
    label: 'Phỏng vấn đa chiều',
    note: 'Coding, Debugging, Thiết kế hệ thống, Giải thích kỹ thuật & STAR',
  },
  {
    value: 6,
    suffix: ' ngôn ngữ',
    label: 'Sandbox chạy code cô lập',
    note: 'Python, JavaScript, SQL, Java, C++, Go trên trình soạn CodeMirror 6',
  },
  {
    value: 4,
    suffix: ' cấp độ sâu',
    label: 'Thích nghi từ L1 đến L4',
    note: 'Tự động chẩn đoán nền tảng hoặc mở rộng đánh đổi kiến trúc',
  },
];

export const PROCESS_STEPS: readonly ProcessStep[] = [
  {
    number: '01',
    title: 'Tải CV & JD, lưu hồ sơ',
    description:
      'Tải CV PDF (hoặc chọn CV đã lưu/mặc định) cùng JD PDF, văn bản hay đã lưu. Hệ thống đối sánh SBERT + GNN, kiểm tra điều kiện ứng tuyển và khoảng trống kỹ năng.',
    note: 'Phân tích 1 lần · Lưu theo vị trí',
    Icon: FileText,
    NoteIcon: Layers,
  },
  {
    number: '02',
    title: 'Cấu hình vòng phỏng vấn',
    description:
      'Chọn Văn bản hoặc Giọng nói, mục tiêu Đánh giá chuẩn hoặc Luyện tập có gợi ý, chọn mẫu vòng (Sàng lọc, Coding, Design, STAR) và kỹ năng muốn tập trung.',
    note: 'Tách biệt Practice & Assessment',
    Icon: SlidersHorizontal,
    NoteIcon: ShieldCheck,
  },
  {
    number: '03',
    title: 'Phỏng vấn thích nghi & Code',
    description:
      'Đi qua mở đầu, tự giới thiệu và câu hỏi từng tiêu chí (L1–L4). Được hỏi làm rõ đề bài tối đa 2 lượt và chạy thử code 6 ngôn ngữ ngay trong sandbox cô lập.',
    note: 'CodeMirror 6 · Simli Avatar · STT/TTS',
    Icon: Mic2,
    NoteIcon: AudioLines,
  },
  {
    number: '04',
    title: 'Báo cáo & Kiểm chứng lại',
    description:
      'Xem mức sẵn sàng trọng số Core (2×), bằng chứng trích dẫn nguyên văn và đáp án tham khảo. Kéo lỗ hổng vào Kanban / Mind Map để ôn tập và kiểm chứng Trước – Sau.',
    note: 'Biểu đồ tiến bộ đa lượt',
    Icon: ChartNoAxesCombined,
    NoteIcon: ChartNoAxesColumnIncreasing,
  },
];

export const CONVENTIONAL_LIMITATIONS: readonly ComparisonItem[] = [
  {
    icon: MessageSquareOff,
    title: 'Câu hỏi dàn trải, thiếu ngữ cảnh',
    description: 'Ít bám sát từng yêu cầu và nhiệm vụ thực tế có trong JD và CV của bạn.',
  },
  {
    icon: TerminalSquare,
    title: 'Không chạy thử mã nguồn',
    description: 'Chỉ đọc code dưới dạng văn bản thuần, không kiểm chứng bằng test case thực tế.',
  },
  {
    icon: ShieldAlert,
    title: 'Chấm điểm thiếu căn cứ gốc',
    description: 'Nhận xét chung chung hoặc cảm tính, không đối chiếu lại trích đoạn câu trả lời.',
  },
  {
    icon: BookOpenCheck,
    title: 'Ôn tập bị ngắt quãng',
    description: 'Kết thúc phiên hỏi là xong, không có checklist theo tiêu chí hay kiểm chứng lại.',
  },
];

export const PLATFORM_ADVANTAGES: readonly ComparisonItem[] = [
  {
    icon: FileSearch,
    title: 'Đối chiếu CV–JD có dẫn chứng',
    description: 'SBERT + GNN và bộ kiểm tra điều kiện ứng tuyển trích dẫn rõ từng điểm khớp và thiếu.',
  },
  {
    icon: Code2,
    title: 'Đa phương thức & Code Sandbox',
    description: 'Văn bản kèm CodeMirror 6 (6 ngôn ngữ) và Giọng nói Simli, được hỏi làm rõ đề bài.',
  },
  {
    icon: Activity,
    title: 'Đánh giá bằng chứng & Trọng số Core',
    description: 'Chấm từng tiêu chí L1–L4 trên câu trả lời gốc, tách biệt Luyện tập & Đánh giá (2×).',
  },
  {
    icon: Route,
    title: 'Khép kín Kanban, Mind Map & Recheck',
    description: 'Biến lỗ hổng thành đầu việc ôn tập, xuất Mind Map PNG và kiểm chứng Trước – Sau.',
  },
];

export const FEATURE_CV_ALIGNMENTS = [
  {
    skill: 'PostgreSQL & Tối ưu truy vấn',
    core: true,
    status: 'CV có nội dung phù hợp',
    tone: 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-200',
  },
  {
    skill: 'Redis Caching & Rate Limiting',
    core: true,
    status: 'CV có nội dung liên quan',
    tone: 'bg-amber-50 text-amber-900 dark:bg-amber-950/60 dark:text-amber-200',
  },
  {
    skill: 'Kubernetes Deployment',
    core: false,
    status: 'CV chưa thể hiện',
    tone: 'bg-[#f3ede2] text-[#647067] dark:bg-secondary dark:text-muted-foreground',
  },
] as const;

export const FEATURE_REPORT_SKILLS = [
  {
    name: 'API & Cache Design',
    meta: 'Cốt lõi 2× · L3 Phân tích',
    status: 'Đạt yêu cầu (2/2)',
    tone: 'bg-[#dcebdc] text-[#244533] dark:bg-emerald-950/80 dark:text-emerald-300',
  },
  {
    name: 'SQL Query Optimization',
    meta: 'Cốt lõi 2× · L2 Ứng dụng',
    status: 'Vượt yêu cầu (mở rộng)',
    tone: 'bg-emerald-100/90 text-emerald-900 dark:bg-emerald-950/90 dark:text-emerald-200',
  },
  {
    name: 'Distributed Tracing',
    meta: 'Bổ trợ 1× · L3 Phân tích',
    status: 'Cần cải thiện · Đã gợi ý ôn',
    tone: 'bg-orange-100/80 text-orange-900 dark:bg-orange-950/60 dark:text-orange-200',
  },
] as const;

export const FEATURE_PROGRESS_POINTS = [
  { label: 'Lượt 1', percent: 45, recheck: false },
  { label: 'KT #1', percent: 62, recheck: true },
  { label: 'Lượt 2', percent: 80, recheck: false },
] as const;

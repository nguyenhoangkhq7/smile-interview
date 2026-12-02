import { ChevronDown } from 'lucide-react';
import { RubricExample } from './RubricExample';
import styles from './scoring-guide.module.css';

const outcomes = [
  ['Chưa đánh giá', 'Ứng viên chưa trả lời câu nào cho mục tiêu.'],
  ['Chưa đủ bằng chứng', 'Còn tiêu chí thiết yếu chưa rõ hoặc có bằng chứng mâu thuẫn.'],
  ['Dưới mức yêu cầu', 'Có bằng chứng phản chứng đã được kiểm tra lại.'],
  ['Đạt hoặc vượt yêu cầu', 'Đủ bằng chứng cho các tiêu chí thiết yếu. Vượt mức cần thêm bằng chứng ở độ sâu cao hơn.'],
];

export function RubricGuide() {
  return <div className="space-y-4">
    <div className="space-y-1">
      <h2 className="text-xl font-semibold tracking-tight">Chấm phỏng vấn theo bằng chứng</h2>
      <p className={styles.description}>LLM đối chiếu câu trả lời với tiêu chí. Hệ thống kiểm tra đoạn trích trước khi tổng hợp kết luận. Với bài lập trình, kết quả chạy test cũng là bằng chứng.</p>
    </div>
    <RubricExample />
    <details className={styles.disclosure}>
      <summary><span>Cách đọc kết luận theo mục tiêu</span><ChevronDown size={16} aria-hidden="true" /></summary>
      <dl className="grid gap-4 px-4 pb-4 sm:grid-cols-2">
        {outcomes.map(([title, description]) => <div key={title}><dt className="font-medium">{title}</dt><dd className={styles.description}>{description}</dd></div>)}
      </dl>
    </details>
  </div>;
}

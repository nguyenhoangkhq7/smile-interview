import { FileSearch, Link2, Sigma } from 'lucide-react';
import styles from './scoring-guide.module.css';

const steps = [
  { icon: FileSearch, title: 'Đọc yêu cầu và bằng chứng', text: 'Trích yêu cầu từ JD và đoạn CV mô tả kỹ năng hoặc công việc liên quan.' },
  { icon: Link2, title: 'Ghép kỹ năng theo ngữ nghĩa', text: 'SBERT tìm các cặp gần nhau. Kỹ năng đã xác minh tương đương được tính trọn vẹn. Kỹ năng liên quan chỉ được tính một phần.' },
  { icon: Sigma, title: 'Tổng hợp độ khớp', text: 'Hệ thống lấy trung bình độ bao phủ theo trọng số trong JD. Nếu cấu hình dùng GNN, điểm là dự đoán của mô hình đồ thị.' },
];

export function MatchingGuide() {
  return <div className={styles.twoColumns}>
    <section className={styles.panel} aria-labelledby="matching-guide-title">
      <h2 id="matching-guide-title" className="text-xl font-semibold tracking-tight">So khớp CV/JD</h2>
      <ol className="mt-2 divide-y">
        {steps.map(({ title, text, icon: Icon }) => <li key={title} className="flex gap-3 py-3.5 last:pb-0">
          <span className={styles.icon}><Icon size={17} aria-hidden="true" /></span>
          <div className="space-y-1"><h3 className="font-semibold">{title}</h3><p className={styles.description}>{text}</p></div>
        </li>)}
      </ol>
    </section>
    <section className={styles.result} aria-label="Ví dụ tính điểm phù hợp">
      <h2 className="font-semibold">Ví dụ tính điểm</h2>
      <p className={styles.description}>Độ bao phủ được tính từ mức năng lực trong CV so với JD và hệ số chuyển đổi.</p>
      <dl className="divide-y rounded-xl border bg-card px-3">
        <div className="flex flex-wrap justify-between gap-x-2 py-2.5"><dt>SQL</dt><dd className="font-medium tabular-nums">75% × 0,8</dd></div>
        <div className="flex flex-wrap justify-between gap-x-2 py-2.5"><dt>Git</dt><dd className="font-medium tabular-nums">50% × 0,2</dd></div>
      </dl>
      <div className="flex items-end justify-between gap-3 border-t pt-3">
        <span className={styles.description}>Điểm phù hợp CV/JD</span>
        <strong className={styles.metric}>70%</strong>
      </div>
    </section>
  </div>;
}

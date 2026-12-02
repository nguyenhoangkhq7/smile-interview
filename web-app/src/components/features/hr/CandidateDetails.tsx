import { statusLabels, type Candidate } from './data/sampleRecruitment';
import styles from './hr-workspace.module.css';

export function CandidateDetails({ candidate }: { candidate: Candidate }) {
  return (
      <article className={styles.panel + ' grid gap-4'}>
        <h2 className="break-all font-semibold">{candidate.file}</h2>
        <div className="flex flex-wrap justify-between gap-2 border-y py-3">
          <span className={styles.badge} data-tone={candidate.status === 'analyzing' ? 'progress' : 'neutral'}>{statusLabels[candidate.status]}</span>
          <span className="font-semibold">Độ khớp {candidate.status === 'analyzing' && 'tạm thời '}{candidate.score.toLocaleString('vi-VN')}%</span>
        </div>
        {candidate.status === 'analyzing' && <p className="text-sm font-medium">Bước 3/4 · Đối chiếu bằng chứng</p>}
        {candidate.source && <div className="grid gap-3 sm:grid-cols-2">
          <Excerpt title="Yêu cầu trong JD" text={candidate.source.jd} />
          <Excerpt title="Trích dẫn từ CV" text={candidate.source.cv} />
        </div>}
        <section className="space-y-1"><h3 className="font-semibold">Nhận xét đối chiếu</h3><p>{candidate.evidence}</p></section>
        {candidate.followUp && <section className="space-y-1"><h3 className="font-semibold">Câu hỏi xác minh</h3><p>{candidate.followUp}</p></section>}
      </article>
  );
}

function Excerpt({ title, text }: { title: string; text: string }) {
  return <section className={styles.inset + ' space-y-2'}>
    <h3 className="font-semibold">{title}</h3>
    <blockquote className={styles.quote + ' leading-relaxed'}>“{text}”</blockquote>
  </section>;
}

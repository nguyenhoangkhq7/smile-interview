import { ChevronDown, FileText, ScanSearch, Target, TriangleAlert } from 'lucide-react';
import type { AiAnalysis, ExtractedSkill, GeneratedQuestion } from '@/services/hrAiRuns';
import { alignmentLabels, number, percent } from './Present';
import { CaseRows } from './CaseRows';
import review from './case-review.module.css';
import styles from '../hr-workspace.module.css';

const questionModes: Record<string, string> = {
  CODING: 'Lập trình', DEBUGGING: 'Gỡ lỗi', DESIGN: 'Thiết kế',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật', BEHAVIORAL: 'Hành vi',
};

function Excerpts({ excerpts }: { excerpts: unknown }) {
  if (!Array.isArray(excerpts)) return null;
  return excerpts
    .filter((item): item is string => typeof item === 'string' && item.length > 0)
    .map((item, index) => <blockquote key={index} className={styles.quote}>“{item}”</blockquote>);
}

function ExtractedSkills({ title, skills }: { title: string; skills: ExtractedSkill[] | null }) {
  const groups = new Map<string, ExtractedSkill>();
  for (const skill of skills ?? []) {
    const key = (skill.skill_name || skill.skill_id).normalize('NFKC').trim().toLocaleLowerCase('vi');
    const previous = groups.get(key);
    if (!previous) groups.set(key, { ...skill });
    else {
      previous.evidence_spans = [...new Set([...(previous.evidence_spans ?? []), ...(skill.evidence_spans ?? [])])];
      if (skill.type === 'explicit') previous.type = skill.type;
    }
  }
  const items = Array.isArray(skills) ? [...groups.values()] : null;
  return <div className={review.skillSource}>
    <h4 className={review.sourceHeading}><FileText size={15} aria-hidden="true" />{title}
      {items && <span className={review.count}>{items.length}</span>}
    </h4>
    {items === null && <p className={review.empty}>Chưa lưu dữ liệu trích xuất.</p>}
    {items?.length === 0 && <p className={review.empty}>Không tìm thấy kỹ năng.</p>}
    <CaseRows preview={4}>{items?.map((skill, index) => <details key={skill.skill_id + ':' + index} className={review.resultRow}>
      <summary>
        <span>{skill.skill_name || skill.skill_id}</span><ChevronDown size={15} aria-hidden="true" />
      </summary>
      <div className={review.rowBody}>
        <p className={styles.muted}>{skill.type === 'implicit' ? 'Suy ra' : 'Nêu trực tiếp'}
          {skill.confidence != null && ' · Độ tin cậy ' + percent(skill.confidence)}</p>
        <Excerpts excerpts={skill.evidence_spans} />
      </div>
    </details>)}</CaseRows>
  </div>;
}

function SkillGaps({ analysis }: { analysis: AiAnalysis }) {
  const { gaps, scoring } = analysis;
  const items = Array.isArray(gaps) ? gaps : null;
  if (items === null) return <p className={review.empty}>Lượt này chưa có kết quả khoảng trống kỹ năng.</p>;
  if (items.length === 0) return <p className={review.empty}>Không có kết quả theo kỹ năng.</p>;
  return <CaseRows>{items.map((gap, index) => {
    if (gap.jd_skill_id === 'jd-source-duties') {
      return <details key={gap.jd_skill_id} className={review.resultRow}>
        <summary>Nhiệm vụ JD chưa gắn với kỹ năng</summary>
        <Excerpts excerpts={(gap.job_tasks ?? []).flatMap(task => task.evidence_spans ?? [])} />
      </details>;
    }
    const values = scoring?.skills?.[gap.jd_skill_id];
    const metrics = [
      ['Mức JD yêu cầu', number(gap.required_proficiency)], ['Mức CV ước tính', number(values?.estimated ?? null)],
      ['Độ tương đồng', number(values?.similarity ?? null)], ['Hệ số chuyển đổi', number(values?.transfer ?? null)],
      ['Độ bao phủ', percent(values?.coverage ?? null)], ['Khoảng trống', percent(values?.gap ?? null)],
      ['Trọng số', number(gap.importance_weight)], ['Chỉ số ưu tiên', number(gap.priority)],
    ];
    const jdSpans = Array.isArray(gap.jd_evidence_spans) ? gap.jd_evidence_spans : [];
    const cvSpans = Array.isArray(gap.cv_evidence_spans) ? gap.cv_evidence_spans : [];
    return <details key={gap.jd_skill_id + ':' + index} className={review.resultRow}>
      <summary>
        <span>{gap.jd_skill_name || gap.jd_skill_id}</span>
        <span className={review.alignment} data-alignment={gap.semantic_alignment}>{alignmentLabels[gap.semantic_alignment] ?? gap.semantic_alignment}</span>
        <ChevronDown size={15} aria-hidden="true" />
      </summary>
      <div className={review.rowBody}>
        {gap.matched_cv_skill_name && <p>Kỹ năng đối chiếu trong CV · {gap.matched_cv_skill_name}</p>}
        <dl className={review.gapMetrics}>
          {metrics.map(([label, value]) => <div key={label}>
            <dt className={styles.muted}>{label}</dt><dd>{value}</dd>
          </div>)}
        </dl>
        <Excerpts excerpts={[...jdSpans, ...cvSpans]} />
      </div>
    </details>;
  })}</CaseRows>;
}

export function AiAnalysisResults({ analysis }: { analysis: AiAnalysis }) {
  return <div className={review.resultsGrid}>
    <section className={review.stage}>
      <header className={review.stageHeader}><ScanSearch aria-hidden="true" /><h3>Tách kỹ năng</h3></header>
      <div className={review.sourcesGrid}>
        <ExtractedSkills title="Kỹ năng CV" skills={analysis.cvSkills} />
        <ExtractedSkills title="Kỹ năng JD" skills={analysis.jdSkills} />
      </div>
    </section>
    <section className={review.stage}>
      <header className={review.stageHeader}><Target aria-hidden="true" /><h3>Khoảng trống kỹ năng</h3>
        {analysis.matchingScore != null && <span className={review.stageScore} aria-label={'Điểm so khớp ' + percent(analysis.matchingScore)}>{percent(analysis.matchingScore)}</span>}
      </header>
      {analysis.degraded && <p className={review.quality}><TriangleAlert aria-hidden="true" />Cảnh báo chất lượng dữ liệu</p>}
      <SkillGaps analysis={analysis} />
    </section>
  </div>;
}

export function AiQuestionResults({ questions }: { questions: GeneratedQuestion[] }) {
  const items = Array.isArray(questions) ? questions : [];
  if (!items.length) return <p className={review.empty}>Phiên này chưa có câu hỏi đã lưu.</p>;
  return <ol className={review.questionList}>{items.map(question => <li key={question.id} className={review.question}>
    <h4 className="font-medium">Câu {question.number}{question.mode && ' · ' + (questionModes[question.mode] ?? question.mode)}
      {question.depth != null && ' · Độ sâu ' + question.depth}</h4>
    <p className="whitespace-pre-wrap break-words">{question.text}</p>
    {question.objective && <p className={styles.muted}>Mục tiêu · {question.objective}</p>}
  </li>)}</ol>;
}

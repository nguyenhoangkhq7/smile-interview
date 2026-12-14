import type { JobTask, SkillGapResult } from '@/services/cvJdMatching';

const CV_SECTION_HEADINGS = new Set([
  'summary',
  'profile',
  'objective',
  'about me',
  'professional summary',
  'career objective',
  'skills',
  'technical skills',
  'key skills',
  'core skills',
  'core competencies',
  'experience',
  'work experience',
  'professional experience',
  'employment history',
  'relevant experience',
  'education',
  'academic background',
  'certifications',
  'certificates',
  'projects',
  'personal projects',
  'academic projects',
  'side projects',
  'key projects',
  'featured projects',
  'selected projects',
  'project experience',
  'additional information',
  'other information',
  'tóm tắt',
  'mục tiêu nghề nghiệp',
  'giới thiệu',
  'kỹ năng',
  'kỹ năng chuyên môn',
  'kỹ năng kỹ thuật',
  'kinh nghiệm',
  'kinh nghiệm làm việc',
  'học vấn',
  'trình độ học vấn',
  'chứng chỉ',
  'dự án',
  'dự án cá nhân',
  'dự án thực tế',
  'dự án học tập',
  'thông tin thêm',
]);

const CONTACT_LINE = /[\w.+-]+@[\w-]+\.[\w.-]+|\+?\d[\d\s().-]{6,}\d|\b(?:https?:\/\/|www\.|github|linkedin|gitlab|portfolio)\b/i;
const BULLET_LINE = /^[ \t]*(?:[-*•●▪‣◦]|\d+[.)])\s+/;

function normalizeHeading(line: string): string {
  return line
    .trim()
    .replace(/^[#*\s]+|[#*\s:]+$/g, '')
    .replace(/^\d+(?:\.\d+)*[.)]\s+/, '')
    .replace(/\s+/g, ' ')
    .toLowerCase();
}

function isAllCapsHeaderLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed || /[.!?]$/.test(trimmed)) return false;
  if (trimmed.split(/\s+/).length >= 8) return false;
  return /[A-ZÀ-Ỵ]/.test(trimmed) && trimmed === trimmed.toUpperCase();
}

function isLeadingNoiseLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed) return true;
  if (CV_SECTION_HEADINGS.has(normalizeHeading(trimmed))) return true;
  if (CONTACT_LINE.test(trimmed)) return true;
  return isAllCapsHeaderLine(trimmed);
}

/**
 * Cleans raw PDF-extracted CV quotes for candidate display:
 * - Strips leading CV contact/header blocks and section headings when body text follows.
 * - Unwraps hard PDF line breaks inside prose while keeping paragraph breaks and bullets.
 */
export function formatCvQuote(raw: string): string {
  const normalized = raw.replace(/\r\n?/g, '\n').trim();
  if (!normalized) return '';

  let lines = normalized.split('\n');

  // If a recognized CV section heading appears with body content after it,
  // drop any merged header/contact lines up to and including that heading.
  let lastLeadingHeading = -1;
  for (let i = 0; i < lines.length - 1; i++) {
    if (CV_SECTION_HEADINGS.has(normalizeHeading(lines[i]))) {
      lastLeadingHeading = i;
    }
  }
  if (lastLeadingHeading >= 0 && lines.slice(lastLeadingHeading + 1).some(line => line.trim())) {
    lines = lines.slice(lastLeadingHeading + 1);
  }

  // Strip remaining leading contact/header lines only if body lines remain.
  let start = 0;
  while (start < lines.length - 1 && isLeadingNoiseLine(lines[start])) {
    start++;
  }
  if (lines.slice(start).some(line => line.trim())) {
    lines = lines.slice(start);
  }

  // Rejoin wrapped PDF prose lines while keeping blank-line paragraph breaks and bullet lines.
  const paragraphs: string[] = [];
  let current = '';
  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) {
      if (current) {
        paragraphs.push(current);
        current = '';
      }
      continue;
    }
    if (BULLET_LINE.test(line)) {
      if (current) paragraphs.push(current);
      current = line;
      continue;
    }
    current = current ? `${current} ${line}` : line;
  }
  if (current) paragraphs.push(current);

  return paragraphs.join('\n').trim();
}

export function normalizeQuoteKey(quote: string): string {
  return quote.replace(/\s+/g, ' ').trim().toLowerCase();
}

export function hasDemonstratedTaskEvidence(tasks?: readonly JobTask[]): boolean {
  return (tasks ?? []).some(task =>
    (task.cv_review?.status === 'SUPPORTED' || task.cv_review?.status === 'PARTIAL')
    && task.cv_review.evidence.some(item => item.kind === 'DEMONSTRATED' && formatCvQuote(item.cv_quote).length > 0),
  );
}

export function effectiveAlignment(skill: SkillGapResult): SkillGapResult['semantic_alignment'] {
  if (skill.semantic_alignment !== 'MISSING') return skill.semantic_alignment;
  return hasDemonstratedTaskEvidence(skill.job_tasks) ? 'PARTIAL' : 'MISSING';
}

export function unifiedCvQuotes(skill: SkillGapResult): string[] {
  const rawQuotes = [
    ...(skill.cv_evidence_spans ?? []),
    ...(skill.job_tasks ?? []).flatMap(task =>
      task.cv_review && (task.cv_review.status === 'SUPPORTED' || task.cv_review.status === 'PARTIAL')
        ? task.cv_review.evidence
            .filter(item => item.kind === 'DEMONSTRATED')
            .map(item => item.cv_quote)
        : [],
    ),
  ];
  const seen = new Set<string>();
  const result: string[] = [];
  for (const raw of rawQuotes) {
    const cleaned = formatCvQuote(raw);
    if (!cleaned) continue;
    const key = normalizeQuoteKey(cleaned);
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(cleaned);
  }
  return result;
}

export function taskVerificationPoints(tasks?: readonly JobTask[]): string[] {
  const seen = new Set<string>();
  const points: string[] = [];
  for (const task of tasks ?? []) {
    for (const raw of task.cv_review?.needs_verification ?? []) {
      const point = raw.trim();
      if (!point) continue;
      const key = normalizeQuoteKey(point);
      if (seen.has(key)) continue;
      seen.add(key);
      points.push(point);
    }
  }
  return points;
}

export function cvReviewSummary(tasks: readonly JobTask[]) {
  const seen = new Set<string>();
  const demonstrated: string[] = [];
  const limitations: { statement: string; quote: string }[] = [];
  const edits: { points: string[]; suggestion?: string }[] = [];
  const ordered = [...tasks].sort((a, b) =>
    Number(b.requirement_kind === 'REQUIRED') - Number(a.requirement_kind === 'REQUIRED'));
  const unique = (text: string) => {
    const key = normalizeQuoteKey(text);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  };
  for (const task of ordered) {
    const review = task.cv_review;
    if (!review || review.status === 'UNAVAILABLE') continue;
    for (const finding of review.evidence) {
      const quote = formatCvQuote(finding.cv_quote);
      const statement = finding.statement.trim();
      if (!quote || !unique(statement)) continue;
      if (finding.kind === 'LIMITATION') limitations.push({ statement, quote });
      else if (normalizeQuoteKey(statement) !== normalizeQuoteKey(quote)) demonstrated.push(statement);
    }
    if (review.status === 'SUPPORTED') continue;
    const gaps = taskVerificationPoints([task]);
    if (!gaps.length) continue;
    const points = gaps.filter(unique);
    const tip = review.cv_suggestion?.trim();
    const suggestion = tip && unique(tip) ? tip : undefined;
    if (points.length || suggestion) edits.push({ points, suggestion });
  }
  const supported = tasks.length > 0 && tasks.every(task => task.cv_review?.status === 'SUPPORTED');
  const unavailable = tasks.some(task => !task.cv_review || task.cv_review.status === 'UNAVAILABLE');
  return { demonstrated, limitations, edits, supported, unavailable };
}

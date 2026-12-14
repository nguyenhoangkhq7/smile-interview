'use client';

import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { pair, taskLabel } from '@/lib/interviewAxes';
import Link from 'next/link';
import { ArrowUpRight, ChevronDown, ChevronRight, Info, RefreshCw, Search } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter, DialogTrigger } from '@/components/ui/dialog';
import { MarkdownContent } from '@/components/common/MarkdownContent';
import { jdSkillLabel } from '@/lib/skillLabels';
import { cn } from '@/lib/utils';
import {
  applicationProfiles, competencySummary, skillLastChecked,
  type CompetencyCriterion, type CompetencyObjective, type CompetencySkill, type CompetencySource, type CompetencyStatus, type CurrentCompetency,
} from '@/services/applicationProfiles';
import { interviewError } from '@/services/evidenceInterview';
import type { SkillGapResult } from '@/services/cvJdMatching';
import { CompetencyProgressTimeline } from './CompetencyProgressTimeline';
import { searchText, skillLabel } from './applicationUi';

const groupOrder = ['verify', 'review', 'incomplete', 'unassessed', 'met'] as const;
type Group = typeof groupOrder[number];
type Filter = 'all' | Group;
type SelectedCriterion = { skillId: string; objectiveId: string; criterionId: string };

const presentation: Record<CompetencyStatus, { group: Group; label: string; criterionLabel?: string }> = {
  NOT_ASSESSED: { group: 'unassessed', label: 'Chưa đánh giá' },
  INSUFFICIENT_EVIDENCE: { group: 'incomplete', label: 'Chưa đủ bằng chứng' },
  PARTIALLY_ASSESSED: { group: 'incomplete', label: 'Đã kiểm tra một phần' },
  NOT_DEMONSTRATED: { group: 'review', label: 'Chưa thể hiện được', criterionLabel: 'Chưa đạt' },
  DEMONSTRATED_BELOW_TARGET: { group: 'review', label: 'Dưới yêu cầu', criterionLabel: 'Chưa đạt' },
  DEMONSTRATED_AT_TARGET: { group: 'met', label: 'Đáp ứng yêu cầu', criterionLabel: 'Đạt yêu cầu' },
  DEMONSTRATED_ABOVE_TARGET: { group: 'met', label: 'Vượt yêu cầu' },
  NEEDS_VERIFICATION: { group: 'verify', label: 'Cần kiểm chứng lại' },
};

const groupLabel: Record<Group, string> = {
  verify: 'Cần kiểm chứng lại',
  review: 'Dưới yêu cầu',
  incomplete: 'Chưa đủ bằng chứng',
  unassessed: 'Chưa đánh giá',
  met: 'Đáp ứng yêu cầu',
};
const groupColor: Record<Group, string> = {
  verify: 'bg-orange-soft text-orange-soft-text',
  review: 'bg-orange-soft text-orange-soft-text',
  incomplete: 'bg-muted text-muted-foreground',
  unassessed: 'bg-muted text-muted-foreground',
  met: 'bg-emerald-soft text-emerald-soft-text',
};
const skillPageSize = 6;
const genericObjectivePrefix = 'Đánh giá kiến thức thực hành ';
const evidenceAssessment: Partial<Record<string, CompetencyStatus>> = {
  BELOW: 'DEMONSTRATED_BELOW_TARGET',
  AT_TARGET: 'DEMONSTRATED_AT_TARGET',
  ABOVE: 'DEMONSTRATED_ABOVE_TARGET',
};
const linkClass = 'inline-flex items-center gap-1 rounded-sm text-xs font-medium text-brand-green underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-ring';
const levelClass = 'inline-flex items-center rounded-md border bg-muted px-1.5 py-0.5 text-xs font-medium tabular-nums text-muted-foreground';

const scales = [
  {
    title: 'Độ sâu (L) · Bạn cần làm gì?',
    levels: [
      ['L1', 'Giải thích', 'Trình bày cách một cơ chế hoạt động.'],
      ['L2', 'Vận dụng', 'Áp dụng kiến thức để giải một bài toán cụ thể.'],
      ['L3', 'Phân tích', 'Dựa vào dữ kiện để tìm nguyên nhân.'],
      ['L4', 'Thiết kế', 'Đề xuất giải pháp và giải thích lựa chọn.'],
    ],
  },
  {
    title: 'Độ khó (D) · Tình huống phức tạp đến đâu?',
    levels: [
      ['D1', 'Cơ bản', 'Một yêu cầu rõ ràng, có đủ dữ kiện.'],
      ['D2', 'Thực tế', 'Nhiều điều kiện cùng ảnh hưởng đến cách xử lý.'],
      ['D3', 'Nâng cao', 'Bạn cần cân nhắc các yêu cầu có thể xung đột.'],
    ],
  },
];

function LevelGuide({ hasLegacyLevels }: { hasLegacyLevels: boolean }) {
  return (
    <Dialog>
      <DialogTrigger className={cn(linkClass, 'min-h-8 cursor-pointer')}>
        <Info size={14} aria-hidden="true" />
        Cách đọc mức đánh giá
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] grid-rows-[auto_minmax(0,1fr)] sm:max-w-xl sm:p-6">
        <DialogHeader>
          <DialogTitle className="pr-8">Cách đọc mức đánh giá</DialogTitle>
          <DialogDescription>
            L và D cho biết yêu cầu phỏng vấn dựa trên mô tả công việc và cấp bậc ứng tuyển.
            Bạn có thể xem kết quả của mình ở từng tiêu chí.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4 overflow-y-auto overscroll-contain">
          {scales.map(scale => (
            <section key={scale.title} className="space-y-2">
              <h3 className="font-semibold">{scale.title}</h3>
              <dl className="divide-y rounded-lg border px-3">
                {scale.levels.map(([code, label, description]) => (
                  <div key={code} className="grid items-baseline gap-1 py-2 sm:grid-cols-[8rem_1fr] sm:gap-3">
                    <dt className="flex items-center gap-2 font-medium">
                      <span className={levelClass}>{code}</span>
                      {label}
                    </dt>
                    <dd className="text-muted-foreground">{description}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
          {hasLegacyLevels && (
            <p className="text-xs text-muted-foreground">
              Các mục tiêu có D4 hoặc D5 dùng thang độ khó cũ gồm 5 mức. Số càng lớn, tình huống càng phức tạp.
            </p>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function Status({ value, criterion = false }: { value: CompetencyStatus; criterion?: boolean }) {
  const { label, criterionLabel, group } = presentation[value];
  return (
    <span className={cn('inline-flex max-w-full rounded-md px-2 py-1 text-xs font-medium', groupColor[group])}>
      {criterion ? (criterionLabel ?? label) : label}
    </span>
  );
}

function SourceLink({ source, children }: { source: CompetencySource; children: ReactNode }) {
  return (
    <Link prefetch={false} className={cn(linkClass, 'min-h-8')} href={`/interview/session/${source.sessionId}/result`}>
      {children}
      <ArrowUpRight size={13} className="shrink-0" aria-hidden="true" />
    </Link>
  );
}

function CriterionStatus({ criterion }: { criterion: CompetencyCriterion }) {
  if (criterion.assessment !== 'NEEDS_VERIFICATION' || !criterion.trend) {
    return <Status value={criterion.assessment} criterion />;
  }
  return (
    <span className={cn('inline-flex max-w-full rounded-md px-2 py-1 text-xs font-medium', groupColor.verify)}>
      {criterion.trend === 'IMPROVING' ? 'Lượt gần nhất đã đạt' : 'Lượt gần nhất chưa đạt'} · Cần kiểm tra thêm
    </span>
  );
}

function CriterionRow({ criterion, onDetails }: {
  criterion: CompetencyCriterion;
  onDetails: () => void;
}) {
  const targetId = useId();
  const buttonLabelId = useId();
  const target = criterion.atTarget?.trim();
  const hasDetails = Boolean(criterion.lastAssessment || criterion.trend || criterion.evidence.length > 0);

  return (
    <li className="min-w-0 space-y-1.5 py-3 first:pt-0 last:pb-0">
      {target && <div id={targetId}><MarkdownContent className="text-sm! leading-relaxed!" content={target} /></div>}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <CriterionStatus criterion={criterion} />
        {!criterion.essential && <span className="text-xs text-muted-foreground">Bổ sung</span>}
        {hasDetails && (
          <Button
            variant="ghost"
            size="sm"
            className="min-h-8 px-2 text-xs text-brand-green"
            aria-labelledby={target ? `${buttonLabelId} ${targetId}` : buttonLabelId}
            aria-haspopup="dialog"
            onClick={onDetails}
          >
            <span id={buttonLabelId}>{criterion.evidence.length ? 'Xem câu trả lời' : 'Xem đánh giá'}</span>
            <ChevronRight size={14} aria-hidden="true" />
          </Button>
        )}
      </div>
    </li>
  );
}

function ObjectiveHistory({ objective }: { objective: CompetencyObjective }) {
  const { lastChecked, lastAssessment } = objective;
  const resultSource = lastChecked ?? lastAssessment;
  const assessmentFromEarlierAttempt = Boolean(lastChecked && lastAssessment && lastAssessment.sessionId !== lastChecked.sessionId);
  const needsVerification = objective.assessment === 'NEEDS_VERIFICATION';
  if (!needsVerification && !resultSource) return null;

  return (
    <details className="group/history mt-2">
      <summary className="flex min-h-8 w-fit cursor-pointer list-none items-center gap-1.5 rounded-sm text-xs font-medium text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
        <ChevronDown size={14} className="transition group-open/history:rotate-180" aria-hidden="true" />
        Lịch sử đánh giá
      </summary>
      <div className="space-y-1 pb-2">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          Kết quả mục tiêu
          <Status value={objective.assessment} />
        </div>
        {needsVerification ? (
          <p className="text-xs leading-relaxed text-muted-foreground">
            Kết quả từ các câu trả lời chưa nhất quán. Cần hai lượt kiểm tra cho kết quả nhất quán trong hai tình huống khác nhau.
          </p>
        ) : (assessmentFromEarlierAttempt || objective.assessment === 'INSUFFICIENT_EVIDENCE') && objective.explanation && (
          <p className="text-xs leading-relaxed text-muted-foreground">{objective.explanation}</p>
        )}
        {resultSource && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <SourceLink source={resultSource}>Xem kết quả lượt {resultSource.attemptNumber}</SourceLink>
            {assessmentFromEarlierAttempt && lastAssessment && (
              <SourceLink source={lastAssessment}>Xem căn cứ đánh giá ở lượt {lastAssessment.attemptNumber}</SourceLink>
            )}
          </div>
        )}
      </div>
    </details>
  );
}

function ObjectiveDetails({
  objective, skillId, skillName, expanded, onToggle, onCriterion,
}: {
  objective: CompetencyObjective;
  skillId: string;
  skillName: string;
  expanded: boolean;
  onToggle?: () => void;
  onCriterion: (criterionId: string) => void;
}) {
  const titleId = useId();
  const detailsId = useId();
  const claim = objective.claim.trim();
  const generic = [skillId, skillName].some(name => claim === genericObjectivePrefix + name);
  const title = generic ? `Thực hành · ${skillName}` : claim || 'Chưa có mô tả mục tiêu.';

  return (
    <article aria-labelledby={titleId} className="min-w-0">
      <header className="flex min-h-8 items-start gap-2">
        <div id={titleId} role="heading" aria-level={4} className="flex min-h-7 min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">
          <MarkdownContent className="max-w-prose text-base! leading-snug! font-semibold tracking-tight" content={title} />
          {pair(objective.targetDepth, objective.targetDifficulty) && (
            <span className="inline-flex gap-1">
              <span className={levelClass}><span className="sr-only">Độ sâu </span>L{objective.targetDepth}</span>
              <span className={levelClass}><span className="sr-only">Độ khó </span>D{objective.targetDifficulty}</span>
            </span>
          )}
        </div>
        {onToggle && (
          <Button variant="ghost" size="sm" className="shrink-0 px-2 text-xs text-muted-foreground max-sm:size-8" aria-describedby={titleId} aria-expanded={expanded} aria-controls={detailsId} onClick={onToggle}>
            <span className="max-sm:sr-only">{objective.criteria.length} tiêu chí</span>
            <ChevronDown size={15} className={cn('transition', expanded && 'rotate-180')} aria-hidden="true" />
          </Button>
        )}
      </header>
      <div id={detailsId} hidden={!expanded} className="mt-1">
        {expanded && (
          <>
            {objective.criteria.length ? (
              <div className="my-3 max-w-3xl rounded-lg bg-muted/45 px-4 py-3">
                <p className="mb-2 text-xs font-semibold text-muted-foreground">Tiêu chí phỏng vấn</p>
                <ul role="list" className="divide-y divide-border/70" aria-label="Tiêu chí và kết quả phỏng vấn">
                  {objective.criteria.map(criterion => (
                    <CriterionRow key={criterion.id} criterion={criterion} onDetails={() => onCriterion(criterion.id)} />
                  ))}
                </ul>
              </div>
            ) : <p className="text-sm text-muted-foreground">Chưa có tiêu chí cho mục tiêu này.</p>}
            <ObjectiveHistory objective={objective} />
          </>
        )}
      </div>
    </article>
  );
}

function SkillObjectives({
  skill, skillName, onCriterion,
}: {
  skill: CompetencySkill;
  skillName: string;
  onCriterion: (objectiveId: string, criterionId: string) => void;
}) {
  const [selectedId, setSelectedId] = useState<string | null>();
  const { objectives } = skill;
  const activeId = objectives.length === 1 || selectedId !== null
    ? (objectives.find(objective => objective.id === selectedId)?.id ?? objectives[0]?.id)
    : null;

  if (!objectives.length) return <p className="text-sm text-muted-foreground">Chưa có tiêu chí phỏng vấn cho kỹ năng này.</p>;

  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-muted-foreground">Mục tiêu đánh giá</p>
      <div className="divide-y divide-border/70 [&>article+article]:pt-3 [&>article:not(:last-child)]:pb-3">
        {objectives.map(objective => (
          <ObjectiveDetails
            key={objective.id}
            objective={objective}
            skillId={skill.skillId}
            skillName={skillName}
            expanded={objective.id === activeId}
            onToggle={objectives.length > 1 ? () => setSelectedId(objective.id === activeId ? null : objective.id) : undefined}
            onCriterion={criterionId => onCriterion(objective.id, criterionId)}
          />
        ))}
      </div>
    </div>
  );
}

function CriterionContent({ criterion }: { criterion: CompetencyCriterion }) {
  const atTarget = criterion.atTarget?.trim();

  return (
    <div className="max-h-[60dvh] space-y-5 overflow-y-auto overscroll-contain pr-1">
      <div className="space-y-2 rounded-xl bg-muted/40 p-3.5">
        {atTarget && <div className="space-y-1">
          <p className="text-xs font-semibold">Để đạt yêu cầu</p>
          <MarkdownContent className="font-medium" content={atTarget} />
        </div>}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <CriterionStatus criterion={criterion} />
          <span>{criterion.essential ? 'Bắt buộc' : 'Bổ sung'}</span>
          {criterion.lastAssessment && <span>Lượt {criterion.lastAssessment.attemptNumber}</span>}
        </div>
        {criterion.assessment === 'NEEDS_VERIFICATION' && criterion.trend && (
          <p className="text-xs leading-relaxed text-muted-foreground">
            Các lượt phỏng vấn cho kết quả khác nhau. Cần kiểm tra lại tiêu chí này trong một tình huống khác để kết luận.
          </p>
        )}
      </div>
      {criterion.evidence.length > 0 && <h3 className="text-sm font-semibold">Câu trả lời và nhận xét ({criterion.evidence.length})</h3>}
      {[...criterion.evidence].reverse().map(evidence => {
        const label = taskLabel(evidence);
        const assessment = !label || (evidence.evidenceRole === 'TARGET' && evidence.independent)
          ? evidenceAssessment[evidence.performance] : null;
        return (
          <article key={`${evidence.source.sessionId}:${evidence.turnId}`} className="space-y-3 border-b pb-5 last:border-0 last:pb-0">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <SourceLink source={evidence.source}>Xem kết quả lượt {evidence.source.attemptNumber}</SourceLink>
              {label && <span className="text-xs font-medium">{label}</span>}
              {assessment && <Status value={assessment} criterion />}
            </div>
            {label && <p className="text-sm font-medium wrap-anywhere">{evidence.question}</p>}
            <blockquote className="rounded-xl border-l-2 border-brand-orange/40 bg-muted/30 p-4 text-sm leading-6">
              <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">“{evidence.responseExcerpt}”</p>
            </blockquote>
            {evidence.rationale && (
              <div className="space-y-1">
                <p className="text-xs font-semibold">Nhận xét về câu trả lời</p>
                <MarkdownContent className="text-muted-foreground [overflow-wrap:anywhere]" content={evidence.rationale} />
              </div>
            )}
            <details className="rounded-lg border p-3">
              <summary className="cursor-pointer text-xs font-medium">Xem câu hỏi</summary>
              <MarkdownContent className="mt-3 [overflow-wrap:anywhere]" content={evidence.question} />
            </details>
          </article>
        );
      })}
    </div>
  );
}

export function CurrentCompetencyPanel({
  profileId, refreshKey, baselineSkills, nextAction, nextHint, initialFilter,
}: {
  profileId: string;
  refreshKey: string;
  baselineSkills: SkillGapResult[];
  nextAction: ReactNode;
  nextHint?: string;
  initialFilter?: Filter;
}) {
  const [revision, setRevision] = useState(0);
  const [request, setRequest] = useState<{ key: string; data: CurrentCompetency | null; error: string } | null>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter | null>(initialFilter ?? null);
  const [limit, setLimit] = useState(skillPageSize);
  const [selected, setSelected] = useState<SelectedCriterion | null>(null);
  const skillsSection = useRef<HTMLElement>(null);
  const revealSkills = useRef(Boolean(initialFilter));
  const requestKey = `${profileId}:${refreshKey}:${revision}`;

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;

    void applicationProfiles.competency(profileId, signal).then(
      data => {
        if (!signal.aborted) setRequest({ key: requestKey, data, error: '' });
      },
      cause => {
        if (!signal.aborted) setRequest({ key: requestKey, data: null, error: interviewError(cause) });
      },
    );

    return () => controller.abort();
  }, [profileId, requestKey]);

  const loading = request?.key !== requestKey;
  const data = request?.data;
  useEffect(() => {
    if (!data || !revealSkills.current || !skillsSection.current) return;
    revealSkills.current = false;
    skillsSection.current.focus({ preventScroll: true });
    skillsSection.current.scrollIntoView();
  }, [data]);

  const error = loading ? '' : (request?.error ?? '');
  const baselineById = new Map(baselineSkills.map(skill => [skill.jd_skill_id, skill]));
  const summary = competencySummary(data?.skills ?? []);
  const groupCounts: Record<Group, number> = {
    verify: summary.needsVerification,
    review: summary.belowTarget,
    incomplete: summary.incomplete,
    unassessed: summary.notAssessed,
    met: summary.meetingTarget,
  };
  const suggestedFilter = groupOrder.find(group => group !== 'unassessed' && group !== 'met' && groupCounts[group] > 0);
  const activeFilter = filter ?? suggestedFilter ?? 'all';
  const filterOptions = groupOrder.filter(group => groupCounts[group] > 0 || group === activeFilter);
  const rows = (data?.skills ?? []).map(skill => {
    const baseline = baselineById.get(skill.skillId);
    return {
      skill,
      name: baseline ? jdSkillLabel(baseline) : skillLabel(skill.skillId),
      checked: skillLastChecked(skill),
      importance: baseline?.importance_weight ?? 0,
      status: presentation[skill.assessment],
    };
  });
  const checkedCount = rows.filter(row => row.checked).length;
  const targets = rows.flatMap(({ skill }) => skill.objectives)
    .filter(objective => pair(objective.targetDepth, objective.targetDifficulty));
  const normalizedQuery = searchText(query.trim());
  const filtered = rows.filter(({ skill, name, status }) => (
    (activeFilter === 'all' || status.group === activeFilter)
      && searchText(`${skill.skillId} ${name}`).includes(normalizedQuery)
  )).sort((a, b) => (
    groupOrder.indexOf(a.status.group) - groupOrder.indexOf(b.status.group)
      || b.importance - a.importance
      || (b.checked?.attemptNumber ?? 0) - (a.checked?.attemptNumber ?? 0)
  ));

  const selectedRow = rows.find(row => row.skill.skillId === selected?.skillId);
  const selectedObjective = selectedRow?.skill.objectives.find(objective => objective.id === selected?.objectiveId);
  const selectedCriterion = selectedObjective?.criteria.find(criterion => criterion.id === selected?.criterionId);

  function refresh() {
    setRevision(current => current + 1);
  }

  function selectFilter(value: Filter) {
    setFilter(value);
    setLimit(skillPageSize);
  }

  return (
    <section id="competency" aria-labelledby="competency-title" aria-busy={loading} className="scroll-mt-24 space-y-5 rounded-2xl border bg-card p-4 sm:space-y-6 sm:p-6">
      <header className="flex items-center justify-between gap-3">
        <h2 id="competency-title" className="text-lg font-semibold tracking-tight sm:text-xl">Năng lực hiện tại theo JD</h2>
        <Button aria-label="Cập nhật" className="shrink-0" variant="outline" size="sm" disabled={loading} onClick={refresh}>
          <RefreshCw size={14} className={loading ? 'animate-spin motion-reduce:animate-none' : ''} aria-hidden="true" />
          <span className="hidden sm:inline">Cập nhật</span>
        </Button>
      </header>

      <div className="grid overflow-hidden rounded-xl border bg-background sm:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]">
        <div className="min-w-0 space-y-2 p-4 sm:p-5">
          {error && (
            <div role="alert" className="space-y-2">
              <p className="text-sm text-destructive">{error}</p>
              <Button variant="outline" size="sm" onClick={refresh}>Thử lại</Button>
            </div>
          )}
          {loading && !data && <p role="status" className="text-sm text-muted-foreground">Đang tải đánh giá…</p>}
          {data && (summary.totalSkills > 0 ? (
            <>
              <p className="text-sm font-medium text-muted-foreground">Kỹ năng có câu trả lời được ghi nhận</p>
              <p aria-hidden="true" className="flex items-baseline gap-1.5 font-medium tabular-nums text-muted-foreground">
                <span className="text-3xl font-semibold tracking-tight text-foreground sm:text-4xl">{checkedCount}</span>
                <span className="text-xl">/ {summary.totalSkills}</span>
              </p>
              <div
                role="meter"
                aria-label="Kỹ năng có câu trả lời được ghi nhận"
                aria-valuemin={0}
                aria-valuemax={summary.totalSkills}
                aria-valuenow={checkedCount}
                aria-valuetext={`${checkedCount} trên ${summary.totalSkills} kỹ năng`}
                className="h-1.5 max-w-64 overflow-hidden rounded-full bg-muted"
              >
                <div aria-hidden="true" className="h-full rounded-full bg-brand-green" style={{ width: `${checkedCount / summary.totalSkills * 100}%` }} />
              </div>
              {data.completedAttempts > 0 ? (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <a href="#history" className={linkClass}>
                    Từ {data.completedAttempts} lượt đánh giá chính thức
                    <ArrowUpRight size={13} className="shrink-0" aria-hidden="true" />
                  </a>
                  {Boolean(data.practiceAttempts) && (
                    <span className="text-xs text-muted-foreground">· {data.practiceAttempts} lượt luyện tập</span>
                  )}
                </div>
              ) : <p className="text-xs text-muted-foreground">Chưa có lượt phỏng vấn có câu trả lời.</p>}
            </>
          ) : <p className="text-sm text-muted-foreground">Hồ sơ chưa có kỹ năng theo JD.</p>)}
        </div>
        <div className="min-w-0 space-y-2 border-t bg-brand-green/5 p-4 sm:border-t-0 sm:border-l sm:p-5 dark:bg-brand-green/10">
          <h3 className="font-semibold">Lượt luyện tiếp theo</h3>
          <p className="max-w-sm text-sm leading-relaxed text-muted-foreground">
            {nextHint ?? (summary.totalSkills > 0 && summary.meetingTarget === summary.totalSkills
              ? 'Các kỹ năng theo JD đã được xác nhận đáp ứng yêu cầu.'
              : 'Ưu tiên đánh giá thêm những kỹ năng quan trọng trong JD.')}
          </p>
          {nextAction}
        </div>
      </div>

      {data && (
        <>
          {Boolean(data.timeline?.length) && <CompetencyProgressTimeline timeline={data.timeline!} />}

          {summary.totalSkills > 0 && (
            <section ref={skillsSection} tabIndex={-1} aria-labelledby="competency-skills-title" className="scroll-mt-24 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-x-3">
                    <h3 id="competency-skills-title" className="font-semibold">Kỹ năng</h3>
                    {targets.length > 0 && <LevelGuide hasLegacyLevels={targets.some(target => (target.targetDifficulty ?? 0) > 3)} />}
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    Hiển thị {Math.min(filtered.length, limit)} trên {filtered.length} kỹ năng
                  </p>
                </div>
                <label className="flex min-w-0 w-full items-center gap-2 rounded-lg border bg-background px-3 focus-within:ring-2 focus-within:ring-ring sm:w-44">
                  <Search size={15} className="shrink-0 text-muted-foreground" aria-hidden="true" />
                  <input
                    aria-label="Tìm kỹ năng"
                    className="h-10 min-w-0 flex-1 bg-transparent text-base outline-none sm:h-9 sm:text-sm"
                    type="search"
                    placeholder="Tìm kỹ năng…"
                    value={query}
                    onChange={event => {
                      setQuery(event.target.value);
                      if (event.target.value.trim()) setFilter('all');
                      setLimit(skillPageSize);
                    }}
                  />
                </label>
              </div>

              <div className="flex flex-wrap gap-1" role="group" aria-label="Lọc đánh giá kỹ năng">
                <button
                  type="button"
                  aria-pressed={activeFilter === 'all'}
                  onClick={() => selectFilter('all')}
                  className="rounded-md px-2.5 py-2 text-xs text-muted-foreground hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring aria-pressed:bg-brand-green/10 aria-pressed:font-semibold aria-pressed:text-brand-green"
                >
                  Tất cả
                </button>
                {filterOptions.map(group => (
                  <button
                    key={group}
                    type="button"
                    aria-pressed={activeFilter === group}
                    onClick={() => selectFilter(group)}
                    className="rounded-md px-2.5 py-2 text-xs text-muted-foreground hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring aria-pressed:bg-brand-green/10 aria-pressed:font-semibold aria-pressed:text-brand-green"
                  >
                    {groupLabel[group]} <span className="ml-0.5 tabular-nums">{groupCounts[group]}</span>
                  </button>
                ))}
              </div>

              {filtered.length ? (
                <div className="space-y-2">
                  {filtered.slice(0, limit).map(({ skill, name, status }) => (
                    <details key={skill.skillId} name="competency-skills" data-skill={skill.skillId} className="group/skill rounded-xl border bg-card">
                      <summary className="flex cursor-pointer list-none items-center gap-3 rounded-xl px-4 py-3 transition hover:bg-muted/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring group-open/skill:rounded-b-none group-open/skill:bg-brand-green/5 sm:px-5 [&::-webkit-details-marker]:hidden">
                        <span className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-x-3 gap-y-1">
                          <span className="text-base font-semibold [overflow-wrap:anywhere]">{name}</span>
                          <Status value={skill.assessment} />
                        </span>
                        <ChevronDown size={16} className="shrink-0 text-muted-foreground transition group-open/skill:rotate-180" aria-hidden="true" />
                      </summary>
                      <div className="space-y-3 border-t px-4 py-4 sm:px-5">
                        <SkillObjectives
                          skill={skill}
                          skillName={name}
                          onCriterion={(objectiveId, criterionId) => setSelected({ skillId: skill.skillId, objectiveId, criterionId })}
                        />
                        {status.group === 'review' && (
                          <Link prefetch={false} className={linkClass} href={`/practice/${profileId}`}>
                            Mở kế hoạch ôn tập
                            <ArrowUpRight size={13} className="shrink-0" aria-hidden="true" />
                          </Link>
                        )}
                      </div>
                    </details>
                  ))}
                  {filtered.length > limit && (
                    <div className="p-2 text-center">
                      <Button variant="ghost" size="sm" onClick={() => setLimit(current => current + skillPageSize)}>
                        Xem thêm kỹ năng ({filtered.length - limit})
                      </Button>
                    </div>
                  )}
                </div>
              ) : (
                <div className="rounded-xl border p-4 text-sm text-muted-foreground">
                  <p>Không có kỹ năng phù hợp.</p>
                  <Button className="-ml-2 mt-1" variant="ghost" size="sm" onClick={() => { setQuery(''); selectFilter('all'); }}>
                    Xóa bộ lọc
                  </Button>
                </div>
              )}
            </section>
          )}

          <details className="border-t pt-3 text-xs text-muted-foreground">
            <summary className="flex w-fit cursor-pointer list-none items-center gap-2 rounded-sm py-1 font-medium focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
              <Info size={14} aria-hidden="true" />
              Cách hệ thống cập nhật đánh giá
              <ChevronDown size={13} aria-hidden="true" />
            </summary>
            <ul className="mt-2 max-w-3xl list-disc space-y-1 pl-5 leading-relaxed">
              <li>Chỉ tổng hợp các lượt đã kết thúc và có câu trả lời.</li>
              <li>Kỹ năng chưa có dữ liệu được giữ ở trạng thái chưa đánh giá.</li>
              <li>Bằng chứng trái ngược cần hai lượt xác nhận nhất quán về sau trong các bối cảnh độc lập.</li>
              <li>Để kết luận một mục tiêu đáp ứng yêu cầu, cần bằng chứng đạt ở mọi tiêu chí cần đạt của mục tiêu trong cùng lượt.</li>
            </ul>
          </details>
        </>
      )}

      <Dialog open={Boolean(selectedCriterion)} onOpenChange={open => !open && setSelected(null)}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle className="pr-8">Chi tiết tiêu chí</DialogTitle>
            <DialogDescription>{selectedRow?.name}</DialogDescription>
          </DialogHeader>
          {selectedCriterion && <CriterionContent criterion={selectedCriterion} />}
          <DialogFooter><Button variant="outline" onClick={() => setSelected(null)}>Đóng</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}

'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { isAxiosError } from 'axios';
import {
  BookOpen,
  ClipboardList,
  MessageSquareText,
  ScanSearch,
  Star,
  Target,
  TriangleAlert,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import {
  hrApiError,
  hrCases,
  type HrDetail,
  type HrStageEvaluation,
  type HrStageKey,
} from '@/services/hrCases';
import { InterviewMonitor } from '../interview-monitor/InterviewMonitor';
import { CaseAiStagePanel } from './CaseAiRuns';
import { InterviewMarks } from './CaseScoring';
import { FloatingDocWindow } from './FloatingDocWindow';
import { AnalysisBadge, initials, LoadingPanel, percent, RequestError } from './Present';
import { StageRatingCard } from './StageRatingCard';
import review from './case-review.module.css';
import styles from '../hr-workspace.module.css';

interface DocWindowState {
  open: boolean;
  highlight: string;
  key: number;
  z: number;
}

function CaseOverview({ detail }: { detail: HrDetail }) {
  const { id, candidate, position, company, analysis, matchingScore } = detail.item;
  const { score } = detail;
  return (
    <header className={review.overview}>
      <div className={review.profileMain}>
        <div className={review.identityRow}>
          <span className={review.avatar} aria-hidden="true">
            {initials(candidate)}
          </span>
          <div className={review.identityText}>
            <div className="flex flex-wrap items-center gap-2">
              <h2>{candidate}</h2>
              <AnalysisBadge analysis={analysis} />
            </div>
            <p>{[position, company].filter(Boolean).join(' · ')}</p>
          </div>
          <Button
            size="sm"
            variant="ghost"
            className="ml-auto h-8 text-xs"
            render={<Link href={{ pathname: '/hr/scoring-guide', query: { candidate: id } }} />}
            nativeButton={false}
          >
            <BookOpen size={14} aria-hidden="true" />
            Cách tính điểm
          </Button>
        </div>
      </div>
      <div className={review.match} aria-label="Điểm phù hợp CV/JD">
        <span className={review.matchLabel}>Điểm phù hợp CV/JD</span>
        <strong className={review.matchScore}>{percent(matchingScore)}</strong>
        {score.degraded && (
          <span className={review.quality}>
            <TriangleAlert aria-hidden="true" />
            Cảnh báo chất lượng dữ liệu
          </span>
        )}
      </div>
    </header>
  );
}

function StageScorePill({ evaluation }: { evaluation?: HrStageEvaluation }) {
  if (!evaluation) return null;
  return (
    <span className="ml-1 inline-flex items-center gap-0.5 rounded-full bg-primary/15 px-1.5 py-0.5 text-[10px] font-semibold text-primary">
      <Star size={10} className="fill-primary" aria-hidden="true" />
      {evaluation.score}/5
    </span>
  );
}

function ReviewBody({
  initialDetail,
  initialEvaluations,
}: {
  initialDetail: HrDetail;
  initialEvaluations: HrStageEvaluation[];
}) {
  const [detail, setDetail] = useState(initialDetail);
  const [evaluations, setEvaluations] = useState<HrStageEvaluation[]>(initialEvaluations);
  const [busyStage, setBusyStage] = useState<HrStageKey | null>(null);
  const [errorBanner, setErrorBanner] = useState<string>();
  const [unavailable, setUnavailable] = useState(false);

  const zRef = useRef(61);
  const [cvWin, setCvWin] = useState<DocWindowState>({ open: false, highlight: '', key: 0, z: 60 });
  const [jdWin, setJdWin] = useState<DocWindowState>({ open: false, highlight: '', key: 0, z: 61 });

  const id = detail.item.id;
  const analysis = detail.item.analysis.status;

  useEffect(() => {
    if (analysis === 'READY' || analysis === 'FAILED' || unavailable) return;
    const request = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const next = await hrCases.detail(id, request.signal);
        if (!request.signal.aborted) setDetail(next);
      } catch (error) {
        if (!request.signal.aborted && isAxiosError(error) && error.response?.status === 404) {
          setUnavailable(true);
          return;
        }
      }
      if (!request.signal.aborted) timer = setTimeout(refresh, 4_000);
    }
    timer = setTimeout(refresh, 4_000);
    return () => {
      request.abort();
      clearTimeout(timer);
    };
  }, [id, analysis, unavailable]);

  const byStage = new Map(evaluations.map((e) => [e.stage, e]));

  const openDoc = useCallback((kind: 'cv' | 'jd', highlight = '') => {
    const nextZ = ++zRef.current;
    if (kind === 'cv') {
      setCvWin((prev) => ({
        open: true,
        highlight,
        key: highlight ? prev.key + 1 : prev.key,
        z: nextZ,
      }));
    } else {
      setJdWin((prev) => ({
        open: true,
        highlight,
        key: highlight ? prev.key + 1 : prev.key,
        z: nextZ,
      }));
    }
  }, []);

  const focusDoc = useCallback((kind: 'cv' | 'jd') => {
    const nextZ = ++zRef.current;
    if (kind === 'cv') setCvWin((prev) => ({ ...prev, z: nextZ }));
    else setJdWin((prev) => ({ ...prev, z: nextZ }));
  }, []);

  async function saveStage(stage: HrStageKey, score: number, comment: string): Promise<boolean> {
    setBusyStage(stage);
    setErrorBanner(undefined);
    try {
      const updated = await hrCases.saveStageEvaluation(id, { stage, score, comment });
      setEvaluations(updated);
      return true;
    } catch (error) {
      setErrorBanner(hrApiError(error, 'Không thể lưu đánh giá. Vui lòng thử lại.'));
      return false;
    } finally {
      setBusyStage(null);
    }
  }

  if (unavailable) return <p role="alert" className={styles.message}>Hồ sơ không còn trong hàng đợi HR.</p>;

  return (
    <div className={review.layout}>
      <CaseOverview detail={detail} />

      {errorBanner && (
        <p
          role="alert"
          className="rounded-xl border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive"
        >
          {errorBanner}
        </p>
      )}

      <Tabs defaultValue="extraction" className={review.workspace}>
        <TabsList variant="line" aria-label="4 giai đoạn đánh giá AI" className={review.workspaceTabs + ' h-auto! w-full'}>
          <TabsTrigger value="extraction" className={review.workspaceTab}>
            <ScanSearch aria-hidden="true" />
            <span>1. Trích xuất skill</span>
            <StageScorePill evaluation={byStage.get('SKILL_EXTRACTION')} />
          </TabsTrigger>
          <TabsTrigger value="gap" className={review.workspaceTab}>
            <Target aria-hidden="true" />
            <span>2. Skill Gap</span>
            <StageScorePill evaluation={byStage.get('SKILL_GAP')} />
          </TabsTrigger>
          <TabsTrigger value="questions" className={review.workspaceTab}>
            <MessageSquareText aria-hidden="true" />
            <span>3. Tạo câu hỏi</span>
            <StageScorePill evaluation={byStage.get('QUESTION_GENERATION')} />
          </TabsTrigger>
          <TabsTrigger value="interview" className={review.workspaceTab}>
            <ClipboardList aria-hidden="true" />
            <span>4. Phỏng vấn</span>
            <StageScorePill evaluation={byStage.get('INTERVIEW_PERFORMANCE')} />
          </TabsTrigger>
        </TabsList>

        <TabsContent value="extraction" className="space-y-3 pt-1">
          <CaseAiStagePanel profileId={id} mode="extraction" onOpenDoc={openDoc} />
          <StageRatingCard
            key={`extraction-${byStage.get('SKILL_EXTRACTION')?.reviewedAt ?? 'new'}`}
            stage="SKILL_EXTRACTION"
            existing={byStage.get('SKILL_EXTRACTION')}
            busy={busyStage === 'SKILL_EXTRACTION'}
            onSave={(score, comment) => saveStage('SKILL_EXTRACTION', score, comment)}
          />
        </TabsContent>

        <TabsContent value="gap" className="space-y-3 pt-1">
          <CaseAiStagePanel profileId={id} mode="gap" onOpenDoc={openDoc} />
          <StageRatingCard
            key={`gap-${byStage.get('SKILL_GAP')?.reviewedAt ?? 'new'}`}
            stage="SKILL_GAP"
            existing={byStage.get('SKILL_GAP')}
            busy={busyStage === 'SKILL_GAP'}
            onSave={(score, comment) => saveStage('SKILL_GAP', score, comment)}
          />
        </TabsContent>

        <TabsContent value="questions" className="space-y-3 pt-1">
          <CaseAiStagePanel profileId={id} mode="questions" />
          <StageRatingCard
            key={`questions-${byStage.get('QUESTION_GENERATION')?.reviewedAt ?? 'new'}`}
            stage="QUESTION_GENERATION"
            existing={byStage.get('QUESTION_GENERATION')}
            busy={busyStage === 'QUESTION_GENERATION'}
            onSave={(score, comment) => saveStage('QUESTION_GENERATION', score, comment)}
          />
        </TabsContent>

        <TabsContent value="interview" className="space-y-3 pt-1">
          <InterviewMonitor profileId={id} embedded />
          <InterviewMarks interview={detail.interview} />
          <StageRatingCard
            key={`interview-${byStage.get('INTERVIEW_PERFORMANCE')?.reviewedAt ?? 'new'}`}
            stage="INTERVIEW_PERFORMANCE"
            existing={byStage.get('INTERVIEW_PERFORMANCE')}
            busy={busyStage === 'INTERVIEW_PERFORMANCE'}
            onSave={(score, comment) => saveStage('INTERVIEW_PERFORMANCE', score, comment)}
          />
        </TabsContent>
      </Tabs>

      {/* Free-draggable Floating CV & JD Windows */}
      {cvWin.open && (
        <FloatingDocWindow
          key={`cv-${cvWin.key}`}
          kind="cv"
          title={detail.documents.cvName || 'CV ứng viên'}
          content={detail.documents.cvText}
          highlight={cvWin.highlight}
          initialPos={{ x: 40, y: 92 }}
          zIndex={cvWin.z}
          onFocus={() => focusDoc('cv')}
          onClose={() => setCvWin((prev) => ({ ...prev, open: false }))}
        />
      )}
      {jdWin.open && (
        <FloatingDocWindow
          key={`jd-${jdWin.key}`}
          kind="jd"
          title={detail.documents.jdName || 'Mô tả công việc (JD)'}
          content={detail.documents.jdText}
          highlight={jdWin.highlight}
          initialPos={{ x: typeof window !== 'undefined' ? Math.max(80, window.innerWidth - 520) : 560, y: 92 }}
          zIndex={jdWin.z}
          onFocus={() => focusDoc('jd')}
          onClose={() => setJdWin((prev) => ({ ...prev, open: false }))}
        />
      )}
    </div>
  );
}

export function CaseReview({ id }: { id: string }) {
  const load = useCallback(
    async (signal: AbortSignal) => {
      const [detail, evaluations] = await Promise.all([
        hrCases.detail(id, signal),
        hrCases.stageEvaluations(id, signal),
      ]);
      return { detail, evaluations };
    },
    [id],
  );

  const request = usePracticeRequest(load);
  if (request.state.status === 'loading') return <LoadingPanel>Đang tải hồ sơ…</LoadingPanel>;
  if (request.state.status === 'error') return <RequestError title={request.state.message} retry={request.retry} />;
  return (
    <ReviewBody
      key={id}
      initialDetail={request.state.data.detail}
      initialEvaluations={request.state.data.evaluations}
    />
  );
}

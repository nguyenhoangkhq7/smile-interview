'use client';

import { useState, useEffect, useRef, useCallback, type ChangeEvent, type DragEvent } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import axiosClient from '@/lib/axiosClient';
import { cvJdMatchingService, documentUploadError, type AnalysisProgress, type AnalyzeWithReportResponse, type DocumentField } from '@/services/cvJdMatching';
import { historyService } from '@/services/historyService';
import { applicationProfiles } from '@/services/applicationProfiles';
import { interviewError } from '@/services/evidenceInterview';
import { classifyActiveSessions, type ActiveSession } from '@/components/features/interview/NewInterview/activeSessions';
import { useAuthStore } from '@/store/authStore';

export type CvSource = 'upload' | 'saved' | 'default';
export type JdSource = 'upload' | 'text' | 'saved';

interface DatabaseResume {
  id: string;
  file_name: string;
  created_at: string;
  file_url?: string;
}

interface DatabaseJd {
  id: string;
  title: string;
  created_at: string;
}

export function useNewInterview() {
  const router = useRouter();
  const { user, token } = useAuthStore();

  const [cvFile, setCvFile] = useState<File | null>(null);
  const [jdFile, setJdFile] = useState<File | null>(null);
  const [jdText, setJdText] = useState('');
  const [jdTitle, setJdTitle] = useState('');
  const [cvSource, setCvSource] = useState<CvSource>('upload');
  const [jdSource, setJdSource] = useState<JdSource>('upload');
  const [savedResumes, setSavedResumes] = useState<DatabaseResume[]>([]);
  const [savedJds, setSavedJds] = useState<DatabaseJd[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null);
  const [selectedJdId, setSelectedJdId] = useState<string | null>(null);

  const [dragOverCv, setDragOverCv] = useState(false);
  const [dragOverJd, setDragOverJd] = useState(false);

  const [cvError, setCvError] = useState<string | null>(null);
  const [jdError, setJdError] = useState<string | null>(null);
  const [cvChecking, setCvChecking] = useState(false);
  const [jdChecking, setJdChecking] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [apiError, setApiError] = useState<string | null>(null);
  const [isCloning, setIsCloning] = useState<string | null>(null);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [roleTitle, setRoleTitle] = useState('Software Engineer');
  const [profileTitle, setProfileTitle] = useState('');
  const [company, setCompany] = useState('');
  const [ingested, setIngested] = useState(false);
  const [analysis, setAnalysis] = useState<AnalyzeWithReportResponse | null>(null);
  const [activeSessions, setActiveSessions] = useState<ActiveSession[]>([]);
  const [deletingSessionId, setDeletingSessionId] = useState<string | null>(null);
  const [deletingAllDrafts, setDeletingAllDrafts] = useState(false);

  const [viewerOpen, setViewerOpen] = useState(false);
  const [viewerUrl, setViewerUrl] = useState('');
  const [viewerTitle, setViewerTitle] = useState('');

  const fileInputCvRef = useRef<HTMLInputElement>(null);
  const fileInputJdRef = useRef<HTMLInputElement>(null);
  const analysisRequest = useRef<AbortController | null>(null);
  const documentRequests = useRef<Partial<Record<DocumentField, AbortController>>>({});
  const initialSession = useRef<string | null>(null);
  const [acceptedJob, setAcceptedJob] = useState(false);
  const [analysisProgress, setAnalysisProgress] = useState<AnalysisProgress>({ phase: 'submitting' });
  const pendingJobKey = user?.id ? 'pending-analysis:' + user.id : null;
  useEffect(() => () => analysisRequest.current?.abort(), [token]);
  useEffect(() => {
    const requests = documentRequests.current;
    return () => Object.values(requests).forEach(request => request.abort());
  }, []);

  const refreshActiveSessions = useCallback(async (isMounted?: () => boolean) => {
    try {
      const sessions = await historyService.getHistory();
      if (isMounted && !isMounted()) return;
      setActiveSessions(classifyActiveSessions(sessions));
    } catch (e) {
      console.error('[useNewInterview] sessions', e);
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    void refreshActiveSessions(() => mounted);
    (async () => {
      try {
        const [rRes, jRes] = await Promise.all([
          axiosClient.get<Array<{ id: string; fileName: string; createdAt: string; fileUrl?: string }>>('/api/v1/resumes'),
          axiosClient.get<Array<{ id: string; title: string; createdAt: string }>>('/api/v1/job-descriptions'),
        ]);
        if (mounted) {
          setSavedResumes(
            (rRes.data || []).map((r) => ({
              id: r.id,
              file_name: r.fileName,
              created_at: r.createdAt,
              file_url: r.fileUrl,
            }))
          );
          setSavedJds(
            (jRes.data || []).map((j) => ({
              id: j.id,
              title: j.title,
              created_at: j.createdAt,
            }))
          );
        }
      } catch (e) {
        console.error('[useNewInterview] entities', e);
      }
    })();
    return () => {
      mounted = false;
    };
  }, [token, refreshActiveSessions]);

  const handleRunAssessment = useCallback(
    async (forceRefresh = false, overrideSessionId?: string | null, previousJob?: string) => {
      const targetSessionId = overrideSessionId || sessionId;
      if (!targetSessionId) return;
      analysisRequest.current?.abort();
      const request = new AbortController();
      analysisRequest.current = request;
      setAcceptedJob(Boolean(previousJob));
      setAnalysisProgress({ phase: previousJob ? 'restoring' : 'submitting' });
      setAnalyzing(true);
      setApiError(null);
      try {
        const onAccepted = (id: string) => {
          if (request.signal.aborted) return;
          const url = new URL(window.location.href);
          url.searchParams.set('sessionId', targetSessionId);
          url.searchParams.set('jobId', id);
          if (pendingJobKey) {
            try { sessionStorage.setItem(pendingJobKey, new URLSearchParams({ sessionId: targetSessionId, jobId: id }).toString()); }
            catch { /* The URL still identifies the job when storage is unavailable. */ }
          }
          window.history.replaceState(null, '', url);
          setAcceptedJob(true);
        };
        const result = await cvJdMatchingService.analyzeSkillGap(targetSessionId, {
          forceRefresh, signal: request.signal, previousJob, onAccepted,
          onProgress: progress => {
            if (!request.signal.aborted) {
              setAnalysisProgress(previous => previous.phase === progress.phase && previous.step === progress.step
                ? previous : progress);
            }
          },
        });
        if (request.signal.aborted) return;
        setAnalysis(result);
        setSessionId(targetSessionId);
        if (pendingJobKey) {
          try { sessionStorage.removeItem(pendingJobKey); } catch { /* Storage is optional. */ }
        }
      } catch (err) {
        if (request.signal.aborted) return;
        const error = err as Error;
        console.error('[useNewInterview] analyzeSkillGap error:', error);
        setApiError('Không thể phân tích kỹ năng. Vui lòng thử lại.');
      } finally {
        if (!request.signal.aborted) setAnalyzing(false);
      }
    },
    [sessionId, pendingJobKey]
  );

  const handleViewAssessment = useCallback(
    async (id: string, previousJob?: string) => {
      try {
        const session = await historyService.getSessionById(id);
        if (!session && !previousJob) {
          setApiError('Không tải được thông tin phiên. Vui lòng mở lại phiên từ lịch sử.');
          return;
        }
        setSessionId(id);
        if (session) {
          setRoleTitle(session.roleTitle);
          setProfileTitle(session.roleTitle);
        }
        setIngested(true);
        await handleRunAssessment(false, id, previousJob);
      } catch (e) {
        console.error('[useNewInterview] viewAssessment', e);
      }
    },
    [handleRunAssessment]
  );

  useEffect(() => {
    if (typeof window === 'undefined') return;
    if (!token || !pendingJobKey || analysisRequest.current || initialSession.current) return;
    const url = new URL(window.location.href);
    const params = url.searchParams;
    if (!params.has('sessionId')) {
      try {
        const pending = new URLSearchParams(sessionStorage.getItem(pendingJobKey) ?? '');
        const session = pending.get('sessionId');
        const job = pending.get('jobId');
        if (session && job) {
          params.set('sessionId', session);
          params.set('jobId', job);
          window.history.replaceState(null, '', url);
        }
      } catch { /* A new session can still start without browser storage. */ }
    }
    const id = params.get('sessionId');
    if (token && id && !analysisRequest.current && initialSession.current !== id) {
      initialSession.current = id;
      void handleViewAssessment(id, params.get('jobId') ?? undefined);
    }
  }, [handleViewAssessment, token, pendingJobKey]);

  const checkFile = useCallback(async (file: File, field: DocumentField) => {
    const setFile = field === 'cv' ? setCvFile : setJdFile;
    const setError = field === 'cv' ? setCvError : setJdError;
    const setChecking = field === 'cv' ? setCvChecking : setJdChecking;
    const label = field.toUpperCase();
    documentRequests.current[field]?.abort();
    setFile(null);
    const formatError = file.type !== 'application/pdf' && !/\.pdf$/i.test(file.name)
      ? `${label} phải ở định dạng PDF (.pdf).`
      : file.size > 10 * 1024 * 1024 ? `Kích thước ${label} không được vượt quá 10 MB.` : null;
    setError(formatError);
    setChecking(!formatError);
    if (formatError) return;

    const request = new AbortController();
    documentRequests.current[field] = request;
    try {
      await cvJdMatchingService.validateDocument(file, field, request.signal);
      if (!request.signal.aborted) setFile(file);
    } catch (cause) {
      if (!request.signal.aborted) {
        setError(documentUploadError(cause)?.message || `Không thể kiểm tra tệp ${label}. Vui lòng chọn lại tệp để thử lại.`);
      }
    } finally {
      if (!request.signal.aborted) setChecking(false);
    }
  }, []);

  const handleDragOver = useCallback((e: DragEvent<HTMLDivElement>, zone: 'cv' | 'jd') => {
    e.preventDefault();
    if (zone === 'cv') setDragOverCv(true);
    else setDragOverJd(true);
  }, []);

  const handleDragLeave = useCallback((zone: 'cv' | 'jd') => {
    if (zone === 'cv') setDragOverCv(false);
    else setDragOverJd(false);
  }, []);

  const handleDrop = useCallback(
    (e: DragEvent<HTMLDivElement>, zone: 'cv' | 'jd') => {
      e.preventDefault();
      handleDragLeave(zone);
      const file = e.dataTransfer.files[0];
      if (file) void checkFile(file, zone);
    },
    [handleDragLeave, checkFile]
  );

  const handleFileChange = useCallback(
    (e: ChangeEvent<HTMLInputElement>, zone: 'cv' | 'jd') => {
      const file = e.target.files?.[0];
      e.target.value = '';
      if (file) void checkFile(file, zone);
    },
    [checkFile]
  );

  const triggerFileSelect = useCallback((zone: 'cv' | 'jd') => {
    if (zone === 'cv') fileInputCvRef.current?.click();
    else fileInputJdRef.current?.click();
  }, []);

  const cancelDocumentCheck = useCallback((field: DocumentField) => {
    documentRequests.current[field]?.abort();
    if (field === 'cv') {
      setCvChecking(false);
      setCvError(null);
    } else {
      setJdChecking(false);
      setJdError(null);
    }
  }, []);

  const handleResumeSession = useCallback(
    async (id: string) => {
      try {
        const session = await historyService.getSessionById(id);
        if (session) {
          const interviewStarted = Boolean(
            session.hasInterviewRun ||
              session.aiInterviewSessionId ||
              (session.questions && session.questions.length > 0) ||
              (session.status === 'In progress' && session.applicationProfileId)
          );
          if (interviewStarted) {
            router.push(`/interview/session/${id}`);
            return;
          }
          if (session.applicationProfileId) {
            router.push(`/applications/${session.applicationProfileId}`);
            return;
          }
          await handleViewAssessment(id);
          return;
        }
      } catch (e) {
        console.error('[useNewInterview] resume', e);
      }
      router.push(`/interview/session/${id}`);
    },
    [handleViewAssessment, router]
  );

  const handleRestart = useCallback(
    async (id: string) => {
      setIsCloning(id);
      try {
        const session = await historyService.getSessionById(id);
        if (session?.applicationProfileId) {
          router.push(`/applications/${session.applicationProfileId}`);
          return;
        }
        const newId = await historyService.cloneSession(id);
        router.push(`/interview/session/${newId}`);
      } catch (e) {
        console.error('[useNewInterview] restart', e);
      } finally {
        setIsCloning(null);
      }
    },
    [router]
  );

  const handleReset = useCallback(() => {
    analysisRequest.current?.abort();
    analysisRequest.current = null;
    initialSession.current = null;
    setAcceptedJob(false);
    setAnalysisProgress({ phase: 'submitting' });
    setAnalysis(null);
    setCvFile(null);
    setJdFile(null);
    Object.values(documentRequests.current).forEach(request => request.abort());
    setCvChecking(false);
    setJdChecking(false);
    setCvError(null);
    setJdError(null);
    setJdText('');
    setJdTitle('');
    setSelectedResumeId(null);
    setSelectedJdId(null);
    setUploadProgress(0);
    setApiError(null);
    setIngested(false);
    setSessionId(null);
    setProfileTitle('');
    setCompany('');
    if (typeof window !== 'undefined') {
      if (pendingJobKey) {
        try { sessionStorage.removeItem(pendingJobKey); } catch { /* Storage is optional. */ }
      }
      const url = new URL(window.location.href);
      url.searchParams.delete('sessionId');
      url.searchParams.delete('jobId');
      window.history.pushState({}, '', url.toString());
    }
    void refreshActiveSessions();
  }, [pendingJobKey, refreshActiveSessions]);

  const handleDeleteDraft = useCallback(
    async (id: string) => {
      if (deletingSessionId || deletingAllDrafts) return;
      setDeletingSessionId(id);
      try {
        await historyService.deleteSession(id);
        setActiveSessions((prev) => prev.filter((item) => item.sessionId !== id));
        if (sessionId === id) {
          handleReset();
        }
        toast.success('Đã xóa bản nháp.');
      } catch (cause) {
        toast.error(interviewError(cause) || 'Không thể xóa bản nháp. Vui lòng thử lại.');
      } finally {
        setDeletingSessionId(null);
      }
    },
    [deletingSessionId, deletingAllDrafts, sessionId, handleReset]
  );

  const handleDeleteAllDrafts = useCallback(async () => {
    const draftIds = activeSessions.filter((s) => s.canDelete).map((s) => s.sessionId);
    if (!draftIds.length || deletingAllDrafts || deletingSessionId) return;
    setDeletingAllDrafts(true);
    try {
      const results = await Promise.allSettled(draftIds.map((id) => historyService.deleteSession(id)));
      const deletedIds = new Set(
        draftIds.filter((_, index) => results[index]?.status === 'fulfilled')
      );
      if (deletedIds.size > 0) {
        setActiveSessions((prev) => prev.filter((item) => !deletedIds.has(item.sessionId)));
        if (sessionId && deletedIds.has(sessionId)) {
          handleReset();
        }
      }
      const failedCount = draftIds.length - deletedIds.size;
      if (failedCount === 0) {
        toast.success(`Đã xóa ${deletedIds.size} bản nháp.`);
      } else {
        toast.error(`Đã xóa ${deletedIds.size} bản nháp; ${failedCount} bản chưa xóa được.`);
      }
    } finally {
      setDeletingAllDrafts(false);
    }
  }, [activeSessions, deletingAllDrafts, deletingSessionId, sessionId, handleReset]);

  const handleStartInterview = useCallback(async () => {
    const targetSessionId = sessionId || analysis?.analysis_id;
    if (!targetSessionId) return;
    setGenerating(true);
    setApiError(null);
    try {
      const profile = await applicationProfiles.create(targetSessionId, profileTitle.trim() || roleTitle, company.trim());
      router.push(`/applications/${profile.id}`);
    } catch (cause) { setApiError(interviewError(cause)); }
    finally { setGenerating(false); }
  }, [analysis?.analysis_id, router, sessionId, profileTitle, company, roleTitle]);

  const handleUploadAndIngest = useCallback(async () => {
    if (uploading || cvError || jdError) return;
    if (cvSource === 'upload' && !cvFile) return;
    if ((cvSource === 'saved' || cvSource === 'default') && !selectedResumeId) return;
    if (jdSource === 'upload' && !jdFile) return;
    if (jdSource === 'text' && !jdText.trim()) return;
    if (jdSource === 'saved' && !selectedJdId) return;

    setUploading(true);
    setApiError(null);

    const trimmedJdTitle = jdTitle.trim();
    const initialRole =
      trimmedJdTitle ||
      (jdSource === 'saved' && selectedJdId
        ? savedJds.find((j) => j.id === selectedJdId)?.title || 'Software Engineer'
        : jdSource === 'upload' && jdFile
        ? jdFile.name.replace(/\.[^/.]+$/, '').replace(/[-_]/g, ' ')
        : 'Software Engineer');

    const newSessionId = `session-${crypto.randomUUID()}`;
    setRoleTitle(initialRole);
    setProfileTitle(initialRole);

    try {
      await cvJdMatchingService.ingestCvJd(
        newSessionId,
        cvSource === 'upload' ? cvFile : null,
        jdSource === 'upload' ? jdFile : null,
        jdSource === 'text' ? jdText : null,
        cvSource !== 'upload' ? selectedResumeId : null,
        jdSource === 'saved' ? selectedJdId : null,
        initialRole
      );

      setUploadProgress(100);
      setUploading(false);
      setAnalyzing(true);
      setSessionId(newSessionId);
      setIngested(true);

      await handleRunAssessment(false, newSessionId);
    } catch (cause) {
      const error = documentUploadError(cause);
      if (error?.field === 'cv') setCvError(error.message);
      else if (error?.field === 'jd') setJdError(error.message);
      else setApiError(interviewError(cause));
    } finally {
      setUploading(false);
      setAnalyzing(false);
    }
  }, [
    cvFile,
    cvSource,
    jdFile,
    jdSource,
    jdText,
    jdTitle,
    savedJds,
    selectedJdId,
    selectedResumeId,
    handleRunAssessment,
    uploading,
    cvError,
    jdError,
  ]);

  return {
    user,
    cvFile,
    setCvFile,
    jdFile,
    setJdFile,
    jdText,
    setJdText,
    jdTitle,
    setJdTitle,
    cvSource,
    setCvSource,
    jdSource,
    setJdSource,
    savedResumes,
    savedJds,
    selectedResumeId,
    setSelectedResumeId,
    selectedJdId,
    setSelectedJdId,
    dragOverCv,
    dragOverJd,
    handleDragOver,
    handleDragLeave,
    handleDrop,
    handleFileChange,
    triggerFileSelect,
    fileInputCvRef,
    fileInputJdRef,
    cvError,
    jdError,
    cvChecking,
    jdChecking,
    setCvError,
    setJdError,
    cancelDocumentCheck,
    uploading,
    analyzing,
    acceptedJob,
    analysisProgress,
    generating,
    uploadProgress,
    apiError,
    sessionId,
    roleTitle,
    profileTitle,
    setProfileTitle,
    company,
    setCompany,
    ingested,
    analysis,
    activeSessions,
    deletingSessionId,
    deletingAllDrafts,
    isCloning,
    viewerOpen,
    setViewerOpen,
    viewerUrl,
    setViewerUrl,
    viewerTitle,
    setViewerTitle,
    handleUploadAndIngest,
    handleRunAssessment,
    handleResumeSession,
    handleRestart,
    handleViewAssessment,
    handleDeleteDraft,
    handleDeleteAllDrafts,
    handleReset,
    handleStartInterview,
  };
}

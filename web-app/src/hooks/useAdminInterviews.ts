'use client';

import { useEffect, useState } from 'react';
import type { InterviewDetail, InterviewFilter, InterviewPage } from '@/components/features/admin/sessions/types';
import { adminInterviews } from '@/services/adminInterviews';

type Result<T> = { key: string; data?: T; failed?: boolean };

const CATALOG_POLL_MS = 5000;
const LIVE_DETAIL_POLL_MS = 2500;

export function useAdminInterviews(search: string, status: InterviewFilter, page: number, selected: string | null) {
  const [revision, setRevision] = useState(0);
  const [catalog, setCatalog] = useState<Result<InterviewPage>>();
  const [detail, setDetail] = useState<Result<InterviewDetail>>();
  const catalogKey = JSON.stringify([search, status, page, revision]);
  const detailKey = JSON.stringify([selected, revision]);

  useEffect(() => {
    if (selected) return;
    const request = new AbortController();
    let pollTimer: ReturnType<typeof setTimeout> | undefined;

    const scheduleNext = () => {
      if (request.signal.aborted) return;
      if (typeof document !== 'undefined' && document.hidden) return;
      pollTimer = setTimeout(loadCatalog, CATALOG_POLL_MS);
    };

    const loadCatalog = () => {
      void adminInterviews.list(search, status, page, request.signal)
        .then((data) => {
          if (!request.signal.aborted) {
            setCatalog({ key: catalogKey, data });
            scheduleNext();
          }
        })
        .catch(() => {
          if (!request.signal.aborted) setCatalog({ key: catalogKey, failed: true });
        });
    };

    const onVisibilityChange = () => {
      if (!document.hidden && !request.signal.aborted) {
        clearTimeout(pollTimer);
        loadCatalog();
      }
    };
    document.addEventListener('visibilitychange', onVisibilityChange);

    const debounceTimer = setTimeout(loadCatalog, search ? 200 : 0);
    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange);
      clearTimeout(debounceTimer);
      clearTimeout(pollTimer);
      request.abort();
    };
  }, [catalogKey, page, search, status, selected]);

  useEffect(() => {
    if (!selected) return;
    const request = new AbortController();
    let pollTimer: ReturnType<typeof setTimeout> | undefined;
    let shouldPoll = false;

    const scheduleNext = () => {
      if (request.signal.aborted || !shouldPoll) return;
      if (typeof document !== 'undefined' && document.hidden) return;
      pollTimer = setTimeout(loadDetail, LIVE_DETAIL_POLL_MS);
    };

    const loadDetail = () => {
      void adminInterviews.detail(selected, request.signal)
        .then((data) => {
          if (!request.signal.aborted) {
            setDetail({ key: detailKey, data });
            shouldPoll = !data.finalized && data.session.status === 'IN_PROGRESS';
            scheduleNext();
          }
        })
        .catch(() => {
          shouldPoll = false;
          if (!request.signal.aborted) setDetail({ key: detailKey, failed: true });
        });
    };

    const onVisibilityChange = () => {
      if (!document.hidden && shouldPoll && !request.signal.aborted) {
        clearTimeout(pollTimer);
        loadDetail();
      }
    };
    document.addEventListener('visibilitychange', onVisibilityChange);

    loadDetail();
    return () => {
      document.removeEventListener('visibilitychange', onVisibilityChange);
      clearTimeout(pollTimer);
      request.abort();
    };
  }, [detailKey, selected]);

  return {
    catalog: catalog?.key === catalogKey ? catalog : undefined,
    detail: detail?.key === detailKey ? detail : undefined,
    reload: () => setRevision((value) => value + 1),
  };
}

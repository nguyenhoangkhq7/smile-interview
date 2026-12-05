'use client';

import axios from 'axios';
import { useEffect, useState } from 'react';
import { adminAudit } from '@/services/adminAudit';
import type { AuditActor, AuditDetail, AuditFilter, AuditPage } from '@/components/features/admin/audit-logs/types';

type Result<T> = { key: string; data?: T; failed?: boolean; error?: string };

function readError(err: unknown, fallback: string): string {
  if (axios.isAxiosError<{ message?: string }>(err) && err.response?.data?.message) {
    return err.response.data.message;
  }
  return fallback;
}

export function useAdminAudit(filter: AuditFilter, page: number, selected: string | null) {
  const { search, actorId, action, datePreset, date, fromDate, toDate } = filter;
  const [refresh, setRefresh] = useState(0);
  const listKey = JSON.stringify([search, actorId, action, datePreset, date, fromDate, toDate, page, refresh]);
  const detailKey = JSON.stringify([selected, refresh]);
  const [list, setList] = useState<Result<AuditPage>>();
  const [actors, setActors] = useState<AuditActor[]>([]);
  const [detail, setDetail] = useState<Result<AuditDetail>>();

  useEffect(() => {
    const request = new AbortController();
    const timer = setTimeout(() => {
      void adminAudit.list({ search, actorId, action, datePreset, date, fromDate, toDate }, page, request.signal).then((data) => {
        if (!request.signal.aborted) {
          setList({ key: listKey, data });
          setActors(data.actors);
        }
      }).catch((err) => {
        if (!request.signal.aborted) {
          setList({ key: listKey, failed: true, error: readError(err, 'Không thể tải nhật ký quản trị.') });
        }
      });
    }, search ? 200 : 0);
    return () => {
      clearTimeout(timer);
      request.abort();
    };
  }, [search, actorId, action, datePreset, date, fromDate, toDate, page, listKey]);

  useEffect(() => {
    if (!selected) return;
    const request = new AbortController();
    void adminAudit.detail(selected, request.signal).then((data) => {
      if (!request.signal.aborted) setDetail({ key: detailKey, data });
    }).catch((err) => {
      if (!request.signal.aborted) {
        setDetail({ key: detailKey, failed: true, error: readError(err, 'Không thể tải chi tiết nhật ký.') });
      }
    });
    return () => request.abort();
  }, [selected, detailKey]);

  return {
    list: list?.key === listKey ? list : undefined,
    detail: detail?.key === detailKey ? detail : undefined,
    actors,
    reload: () => setRefresh((value) => value + 1),
  };
}

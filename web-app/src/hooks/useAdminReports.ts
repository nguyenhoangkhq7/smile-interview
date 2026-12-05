'use client';

import axios from 'axios';
import { useEffect, useState } from 'react';
import { adminReports, type AdminReportData } from '@/services/adminReports';
import type { TimeRangeKey } from '@/components/features/admin/types';

interface Result {
  key: string;
  data?: AdminReportData;
  error?: string;
}

function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 403) return 'Bạn không có quyền xem báo cáo quản trị.';
    const message = (error.response?.data as { message?: string } | undefined)?.message;
    if (message) return message;
  }
  return 'Không thể tải dữ liệu báo cáo & thống kê. Vui lòng thử lại.';
}

export function useAdminReports(range: TimeRangeKey) {
  const [refresh, setRefresh] = useState(0);
  const key = `${range}:${refresh}`;
  const [result, setResult] = useState<Result>();

  useEffect(() => {
    const controller = new AbortController();
    adminReports
      .load(range, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setResult({ key, data });
      })
      .catch((error) => {
        if (!controller.signal.aborted) setResult({ key, error: errorMessage(error) });
      });
    return () => controller.abort();
  }, [range, key]);

  return {
    result: result?.key === key ? result : undefined,
    reload: () => setRefresh((n) => n + 1),
  };
}

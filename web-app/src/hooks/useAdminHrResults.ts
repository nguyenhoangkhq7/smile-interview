'use client';

import axios from 'axios';
import { useEffect, useState } from 'react';
import { adminHrResults, type AdminHrResultsData } from '@/services/adminHrResults';

interface Result {
  key: number;
  data?: AdminHrResultsData;
  error?: string;
}

function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 403) return 'Bạn không có quyền xem kết quả hiệu chỉnh từ HR.';
    const message = (error.response?.data as { message?: string } | undefined)?.message;
    if (message) return message;
  }
  return 'Không thể tải dữ liệu kết quả từ HR. Vui lòng thử lại.';
}

export function useAdminHrResults() {
  const [refresh, setRefresh] = useState(0);
  const [result, setResult] = useState<Result>();

  useEffect(() => {
    const controller = new AbortController();
    adminHrResults
      .load(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setResult({ key: refresh, data });
      })
      .catch((error) => {
        if (!controller.signal.aborted) setResult({ key: refresh, error: errorMessage(error) });
      });
    return () => controller.abort();
  }, [refresh]);

  return {
    result: result?.key === refresh ? result : undefined,
    reload: () => setRefresh((n) => n + 1),
  };
}

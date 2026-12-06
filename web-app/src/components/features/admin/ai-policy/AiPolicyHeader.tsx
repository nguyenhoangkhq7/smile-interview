'use client';

import { Button } from '@/components/ui/button';
import { Gauge, RefreshCw } from 'lucide-react';

interface AiPolicyHeaderProps {
  isMeasuring: boolean;
  isRefreshing: boolean;
  disabled: boolean;
  onMeasure: () => void;
  onRefresh: () => void;
}

export default function AiPolicyHeader({
  isMeasuring,
  isRefreshing,
  disabled,
  onMeasure,
  onRefresh,
}: AiPolicyHeaderProps) {
  return (
    <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold leading-8 tracking-tight text-text-primary">
          AI & Chính sách hệ thống
        </h1>
        <p className="max-w-2xl text-sm leading-5 text-text-secondary">
          Giám sát trạng thái các dịch vụ AI và cấu hình tham số phỏng vấn thích ứng.
        </p>
      </div>

      <div className="flex flex-wrap gap-2 sm:shrink-0">
        <Button type="button" variant="outline" onClick={onRefresh} disabled={disabled}>
          <RefreshCw aria-hidden="true" className={`size-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
          {isRefreshing ? 'Đang kiểm tra…' : 'Kiểm tra dịch vụ'}
        </Button>
        <Button type="button" variant="outline" onClick={onMeasure} disabled={disabled}>
          <Gauge aria-hidden="true" className="size-3.5" />
          {isMeasuring ? 'Đang đo phản hồi…' : 'Đo phản hồi'}
        </Button>
      </div>
    </div>
  );
}

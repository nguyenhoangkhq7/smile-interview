'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { Archive, ArrowLeft, FolderOpen, Plus } from 'lucide-react';
import { Button, buttonVariants } from '@/components/ui/button';
import { formatProfileDate } from '@/components/features/applications/applicationUi';
import { InterviewOutcome } from '@/components/features/interview/InterviewOutcome';
import { InterviewResultDashboard } from '@/components/features/interview/result/InterviewResultDashboard';
import { useEvidenceInterview } from '@/hooks/useEvidenceInterview';
import { BrandLoading } from '@/components/common/BrandLoading';

export default function InterviewResultPage() {
  const { id } = useParams<{ id: string }>();
  return <InterviewResult sessionId={id} key={id} />;
}

function InterviewResult({ sessionId }: { sessionId: string }) {
  const { session, metadata, loading, error, reload } = useEvidenceInterview(sessionId, true);

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8">
        <BrandLoading label="Đang tải kết quả phỏng vấn…" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6">
        <section className="space-y-4 rounded-2xl border bg-card p-6 sm:p-8">
          <h1 className="text-xl font-bold tracking-tight sm:text-2xl">Không tải được kết quả</h1>
          <p role="alert" className="text-sm text-muted-foreground">{error}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => void reload()}>Thử lại</Button>
            <Link href="/history" className={buttonVariants({ variant: 'ghost' })}>Về lịch sử phỏng vấn</Link>
          </div>
        </section>
      </div>
    );
  }

  if (!session) {
    const isArchived = Boolean(metadata);
    return (
      <div className="mx-auto max-w-2xl px-4 py-12 sm:px-6">
        <section className="space-y-5 rounded-2xl border bg-card p-6 shadow-xs sm:p-8">
          <div className="flex size-11 items-center justify-center rounded-xl bg-muted text-muted-foreground">
            {isArchived ? <Archive size={20} aria-hidden="true" /> : <FolderOpen size={20} aria-hidden="true" />}
          </div>
          <div className="space-y-2">
            <h1 className="text-xl font-bold tracking-tight text-foreground sm:text-2xl">
              {isArchived ? 'Báo cáo phiên phỏng vấn cũ đã ngừng hỗ trợ' : 'Không tìm thấy kết quả phỏng vấn'}
            </h1>
            {metadata && (
              <p className="text-xs font-medium text-muted-foreground">
                {metadata.roleTitle || 'Phỏng vấn'}
                {metadata.date ? ` · ${formatProfileDate(metadata.date, true)}` : ''}
              </p>
            )}
            <p className="text-sm leading-relaxed text-muted-foreground">
              {isArchived
                ? 'Giao diện báo cáo của phiên bản cũ đã được loại bỏ. Hãy tạo hồ sơ ứng tuyển mới để phỏng vấn và xem bảng phân tích năng lực hiện tại.'
                : 'Phiên phỏng vấn này không tồn tại hoặc đã bị xóa.'}
            </p>
          </div>
          <div className="flex flex-wrap gap-3 pt-1">
            <Link href="/interview/new" className={buttonVariants()}>
              <Plus size={15} aria-hidden="true" />
              Tạo hồ sơ ứng tuyển mới
            </Link>
            {metadata?.applicationProfileId && (
              <Link href={`/applications/${metadata.applicationProfileId}`} className={buttonVariants({ variant: 'outline' })}>
                Về hồ sơ ứng tuyển
              </Link>
            )}
            <Link href="/history" className={buttonVariants({ variant: 'outline' })}>
              <ArrowLeft size={15} aria-hidden="true" />
              Quay lại lịch sử
            </Link>
          </div>
        </section>
      </div>
    );
  }

  if (!session.is_finished || !session.turns.length) {
    return (
      <div className="mx-auto max-w-6xl p-6">
        <InterviewOutcome session={session} metadata={metadata} />
      </div>
    );
  }

  return <InterviewResultDashboard session={session} metadata={metadata} hasNavbar />;
}

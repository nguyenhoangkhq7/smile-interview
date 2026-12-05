import Image from 'next/image';
import { CheckCircle2, HelpCircle, ShieldCheck } from 'lucide-react';
import { HeroCtaButtons } from './HomeActionLinks';
import { HERO_TRUST_ITEMS } from './homeData';
import { Parallax, Reveal } from './HomeMotion';

export function HeroSection() {
  return (
    <section className="relative overflow-hidden bg-background py-14 sm:py-20 lg:py-24">
      <div
        aria-hidden
        className="pointer-events-none absolute -right-40 top-0 h-[30rem] w-[30rem] rounded-full bg-accent/60 blur-3xl"
      />
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 sm:px-8 lg:grid-cols-12 lg:gap-12">
        <Reveal className="lg:col-span-7" immediate>
          <h1 className="max-w-[700px] font-sans text-[clamp(2.35rem,4.4vw,3.7rem)] leading-[1.12] tracking-[-0.01em] text-foreground">
            Phỏng vấn <em className="text-tertiary">theo bằng chứng</em>. Chuẩn bị đúng trọng tâm cho{' '}
            <em className="text-primary">vị trí ứng tuyển</em>.
          </h1>
          <p className="mt-6 max-w-[600px] text-[15px] leading-7 text-muted-foreground">
            Tải CV PDF và mô tả công việc để đối sánh bằng SBERT &amp; GNN, luyện phỏng vấn Văn bản kèm Code Sandbox 6
            ngôn ngữ hoặc Giọng nói cùng Avatar Simli, rồi kiểm chứng lại từng tiêu chí qua Kanban &amp; Mind Map.
          </p>
          <HeroCtaButtons />
          <div className="mt-8 flex flex-wrap gap-x-5 gap-y-2.5 text-[11px] text-muted-foreground">
            {HERO_TRUST_ITEMS.map((item) => (
              <span key={item} className="inline-flex items-center gap-1.5">
                <CheckCircle2 size={13} className="text-brand-green" />
                {item}
              </span>
            ))}
          </div>
        </Reveal>

        <Reveal className="relative mx-auto w-full max-w-md lg:col-span-5 lg:max-w-none" immediate>
          <Parallax>
            <div className="relative aspect-[4/4.35] overflow-hidden rounded-lg bg-muted shadow-[0_24px_60px_rgba(28,43,33,.14)]">
              <Image
                src="https://images.unsplash.com/photo-1551836022-d5d88e9218df?auto=format&fit=crop&w=1100&q=85"
                alt="Ứng viên tự tin luyện phỏng vấn trong không gian làm việc sáng"
                fill
                priority
                sizes="(max-width: 1024px) 90vw, 42vw"
                className="object-cover"
              />
              <div className="absolute inset-0 bg-gradient-to-t from-[#113426]/30 via-transparent to-transparent" />
            </div>
          </Parallax>
          <div className="relative -mt-14 ml-3 mr-3 rounded-lg border border-border bg-card p-4 shadow-xl sm:absolute sm:-bottom-7 sm:-left-10 sm:mt-0 sm:ml-0 sm:mr-0 sm:w-[calc(100%+2.5rem)] sm:p-5">
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
              <span className="inline-flex items-center gap-2">
                <span className="size-2 rounded-full bg-brand-green" />
                Chế độ Đánh giá · Giọng nói &amp; Văn bản
              </span>
              <span className="rounded-full bg-tertiary-container px-2.5 py-1 text-tertiary-container-foreground">
                Cốt lõi · L3 Phân tích · 3/6 câu
              </span>
            </div>
            <p className="font-sans text-[17px] leading-snug text-foreground">
              “Dựa trên kinh nghiệm tối ưu truy vấn trong CV, bạn sẽ xử lý thế nào khi bảng đơn hàng tăng nhanh làm
              chậm API báo cáo?”
            </p>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <HelpCircle size={15} className="text-brand-green" />
                Hỏi làm rõ đề bài: <strong className="text-foreground">còn 2/2 lượt</strong>
              </span>
              <span className="inline-flex items-center gap-1 text-brand-green">
                <ShieldCheck size={14} /> Chấm theo trích dẫn gốc
              </span>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

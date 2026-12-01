import Image from 'next/image';
import { CheckCircle2, HelpCircle, ShieldCheck } from 'lucide-react';
import { HeroCtaButtons } from './HomeActionLinks';
import { HERO_TRUST_ITEMS } from './homeData';
import { Parallax, Reveal } from './HomeMotion';

export function HeroSection() {
  return (
    <section className="relative overflow-hidden bg-[#fef9ee] dark:bg-background py-14 sm:py-20 lg:py-24">
      <div
        aria-hidden
        className="pointer-events-none absolute -right-40 top-0 h-[30rem] w-[30rem] rounded-full bg-[#dce8dc]/55 dark:bg-emerald-950/35 blur-3xl"
      />
      <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-5 sm:px-8 lg:grid-cols-12 lg:gap-12">
        <Reveal className="lg:col-span-7" immediate>
          <p className="mb-4 inline-flex items-center gap-2 rounded-full border border-[#dce4d9] dark:border-border bg-white/80 dark:bg-card px-3 py-1 text-[11px] font-semibold tracking-wide text-[#335d47] dark:text-emerald-300">
            <span className="size-1.5 rounded-full bg-[#4c6450] dark:bg-emerald-400" />
            Phỏng vấn thích nghi theo bằng chứng · CV &amp; JD
          </p>
          <h1 className="max-w-[700px] font-sans text-[clamp(2.35rem,4.4vw,3.7rem)] leading-[1.12] tracking-[-0.01em] text-[#113426] dark:text-foreground">
            Phỏng vấn <em className="text-[#70321b] dark:text-orange-300">theo bằng chứng</em>. Chuẩn bị đúng trọng tâm cho{' '}
            <em className="text-[#70321b] dark:text-orange-300">vị trí ứng tuyển</em>.
          </h1>
          <p className="mt-6 max-w-[600px] text-[15px] leading-7 text-[#59645d] dark:text-muted-foreground">
            Tải CV PDF và mô tả công việc để đối sánh bằng SBERT &amp; GNN, luyện phỏng vấn Văn bản kèm Code Sandbox 6
            ngôn ngữ hoặc Giọng nói cùng Avatar Simli, rồi kiểm chứng lại từng tiêu chí qua Kanban &amp; Mind Map.
          </p>
          <HeroCtaButtons />
          <div className="mt-8 flex flex-wrap gap-x-5 gap-y-2.5 text-[11px] text-[#68726b] dark:text-muted-foreground">
            {HERO_TRUST_ITEMS.map((item) => (
              <span key={item} className="inline-flex items-center gap-1.5">
                <CheckCircle2 size={13} className="text-[#4c6450] dark:text-emerald-300" />
                {item}
              </span>
            ))}
          </div>
        </Reveal>

        <Reveal className="relative mx-auto w-full max-w-md lg:col-span-5 lg:max-w-none" immediate>
          <Parallax>
            <div className="relative aspect-[4/4.35] overflow-hidden rounded-lg bg-[#e7e2d7] dark:bg-card shadow-[0_24px_60px_rgba(28,43,33,.14)]">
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
          <div className="relative -mt-14 ml-3 mr-3 rounded-lg border border-white/80 bg-white dark:border-border dark:bg-card p-4 shadow-xl sm:absolute sm:-bottom-7 sm:-left-10 sm:mt-0 sm:ml-0 sm:mr-0 sm:w-[calc(100%+2.5rem)] sm:p-5">
            <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 text-[10px] font-semibold uppercase tracking-wide text-[#607066] dark:text-muted-foreground">
              <span className="inline-flex items-center gap-2">
                <span className="size-2 rounded-full bg-[#4c6450] dark:bg-emerald-400" />
                Chế độ Đánh giá · Giọng nói &amp; Văn bản
              </span>
              <span className="rounded-full bg-[#e6f0e4] dark:bg-emerald-950/70 px-2.5 py-1 text-[#436555] dark:text-emerald-300">
                Cốt lõi · L3 Phân tích · 3/6 câu
              </span>
            </div>
            <p className="font-sans text-[17px] leading-snug text-[#113426] dark:text-foreground">
              “Dựa trên kinh nghiệm tối ưu truy vấn trong CV, bạn sẽ xử lý thế nào khi bảng đơn hàng tăng nhanh làm
              chậm API báo cáo?”
            </p>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#eee9df] dark:border-border pt-3 text-xs text-[#68726b] dark:text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <HelpCircle size={15} className="text-[#4c6450] dark:text-emerald-300" />
                Hỏi làm rõ đề bài: <strong className="text-[#113426] dark:text-foreground">còn 2/2 lượt</strong>
              </span>
              <span className="inline-flex items-center gap-1 text-[#436555] dark:text-emerald-300">
                <ShieldCheck size={14} /> Chấm theo trích dẫn gốc
              </span>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

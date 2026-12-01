import { BottomCtaButtons } from './HomeActionLinks';
import { Reveal } from './HomeMotion';

export function CtaSection() {
  return (
    <section className="bg-[#113426] py-16 dark:bg-brand-green-light dark:text-foreground text-white sm:py-20">
      <Reveal className="mx-auto max-w-3xl px-5 text-center sm:px-8">
        <p className="text-[10px] font-semibold uppercase tracking-[.18em] text-[#c5ebd7] dark:text-emerald-300">
          Sẵn sàng kiểm chứng năng lực
        </p>
        <h2 className="mt-3 font-sans text-3xl leading-tight tracking-[-0.01em] sm:text-4xl">
          Bắt đầu từ hồ sơ ứng tuyển cho vị trí bạn nhắm tới
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-sm leading-6 text-[#c3d2c8] dark:text-muted-foreground">
          Tải CV PDF và JD để phát hiện khoảng trống kỹ năng, luyện phỏng vấn Văn bản hoặc Giọng nói kèm Code Sandbox
          và theo dõi tiến bộ qua từng lượt.
        </p>
        <BottomCtaButtons />
      </Reveal>
    </section>
  );
}

import { PROCESS_STEPS } from './homeData';
import { Reveal } from './HomeMotion';

export function StepsSection() {
  return (
    <section id="quy-trinh" className="scroll-mt-20 bg-background py-20 sm:py-24">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <Reveal className="mb-10 max-w-2xl sm:mb-12">
          <p className="text-[10px] font-semibold uppercase tracking-[.18em] text-muted-foreground">
            Quy trình khép kín
          </p>
          <h2 className="mt-2 font-sans text-3xl leading-tight tracking-[-0.01em] text-foreground sm:text-4xl">
            4 bước chuẩn bị từ CV–JD đến kiểm chứng năng lực
          </h2>
          <p className="mt-3 max-w-xl text-sm leading-6 text-muted-foreground">
            Phân tích tài liệu một lần cho từng hồ sơ ứng tuyển, luyện phỏng vấn nhiều lượt và theo dõi tiến bộ qua
            từng tiêu chí.
          </p>
        </Reveal>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {PROCESS_STEPS.map(({ number, title, description, note, Icon, NoteIcon }, index) => (
            <Reveal key={number} delay={index * 90} className="h-full">
              <article className="group flex h-full min-h-[240px] flex-col rounded-md border border-border bg-card p-5 transition duration-300 hover:-translate-y-1 hover:border-border-subtle hover:shadow-card-nested sm:p-6">
                <div className="mb-4 flex items-center justify-between">
                  <span className="font-sans text-2xl text-emerald-soft-text">{number}</span>
                  <span className="flex size-9 items-center justify-center rounded-lg bg-secondary text-emerald-soft-text transition-colors group-hover:bg-emerald-soft">
                    <Icon size={17} />
                  </span>
                </div>
                <h3 className="text-sm font-semibold text-foreground">{title}</h3>
                <p className="mt-2 text-xs leading-5 text-muted-foreground">{description}</p>
                <span className="mt-auto inline-flex items-center gap-1.5 pt-5 text-[10px] font-medium text-emerald-soft-text">
                  <NoteIcon size={12} />
                  {note}
                </span>
              </article>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

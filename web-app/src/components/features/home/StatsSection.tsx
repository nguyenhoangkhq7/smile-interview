import { SYSTEM_CAPABILITIES } from './homeData';
import { CountUp, Reveal } from './HomeMotion';

export function StatsSection() {
  return (
    <section
      aria-label="Năng lực cốt lõi của hệ thống"
      className="bg-[#f7f2e8] dark:bg-muted/40 py-10 sm:py-12"
    >
      <div className="mx-auto grid max-w-6xl grid-cols-2 gap-x-7 gap-y-9 px-5 sm:px-8 lg:grid-cols-4">
        {SYSTEM_CAPABILITIES.map((stat, index) => (
          <Reveal key={stat.label} delay={index * 80}>
            <div className="font-sans text-[1.9rem] leading-none tracking-normal text-[#113426] dark:text-foreground sm:text-[2.3rem]">
              <CountUp value={stat.value} suffix={stat.suffix} />
            </div>
            <h2 className="mt-2 text-sm font-semibold text-[#3e5949] dark:text-foreground">
              {stat.label}
            </h2>
            <p className="mt-1 max-w-[250px] text-xs leading-5 text-[#73786f] dark:text-muted-foreground">
              {stat.note}
            </p>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

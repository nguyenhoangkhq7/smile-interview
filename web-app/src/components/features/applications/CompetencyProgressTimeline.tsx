'use client';

import Link from 'next/link';
import { TrendingUp } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { ProgressPoint } from '@/services/applicationProfiles';

const MIN_CHART_WIDTH = 288;

export function CompetencyProgressTimeline({ timeline }: { timeline: readonly ProgressPoint[] }) {
  const chartRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(440);
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const showChart = timeline.length >= 2;
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      setWidth(Math.max(MIN_CHART_WIDTH, Math.floor(entry.contentRect.width)));
    });
    observer.observe(chart);
    return () => observer.disconnect();
  }, [showChart]);

  if (!timeline.length) return null;
  const latest = timeline[timeline.length - 1];
  const first = timeline[0];
  const delta = timeline.length >= 2 ? latest.weightedReadinessPercent - first.weightedReadinessPercent : null;

  const labels = timeline.map(point => (
    point.kind === 'RECHECK' ? `KT #${point.attemptNumber}` : `Lượt ${point.attemptNumber}`
  ));
  const labelWidth = labels.reduce((widest, label) => Math.max(widest, label.length * 8), 0);
  const height = 128;
  const padX = Math.max(38, Math.ceil(labelWidth / 2) + 4);
  const padY = 22;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;
  const lastIndex = timeline.length - 1;
  const labelStride = Math.max(1, Math.ceil((labelWidth + 16) * lastIndex / innerW));
  const coords = timeline.map((point, index) => {
    const x = lastIndex === 0 ? width / 2 : padX + (index / lastIndex) * innerW;
    const y = padY + innerH - (Math.min(100, Math.max(0, point.weightedReadinessPercent)) / 100) * innerH;
    return { x, y, point };
  });
  const polyline = coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const active = activeIndex === null ? undefined : coords[activeIndex];

  return (
    <section aria-label="Tiến bộ qua các lượt phỏng vấn" className="space-y-3 rounded-xl border bg-background p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <TrendingUp size={16} className="text-brand-green" aria-hidden="true" />
          <h3 className="text-sm font-semibold">Tỷ lệ tiêu chí thiết yếu đã đạt (có trọng số)</h3>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-semibold tabular-nums text-foreground">
            Hiện tại: {latest.weightedReadinessPercent}% ({latest.essentialCriteriaMet}/{latest.essentialCriteriaTotal} tiêu chí)
          </span>
          {delta !== null && (
            <span className={`rounded-full px-2 py-0.5 font-semibold tabular-nums ${
              delta > 0
                ? 'bg-emerald-soft text-emerald-soft-text'
                : delta < 0
                  ? 'bg-orange-soft text-orange-soft-text'
                  : 'bg-muted text-muted-foreground'
            }`}>
              {delta > 0 ? `+${delta}%` : `${delta}%`} so với lượt đầu
            </span>
          )}
        </div>
      </div>

      {showChart && (
        <div ref={chartRef} className="w-full overflow-x-auto py-1">
          <div className="relative pt-6" style={{ minWidth: MIN_CHART_WIDTH }}>
            {active && activeIndex !== null && (
              <div
                role="tooltip"
                className="chart-tooltip pointer-events-none absolute top-0 z-10 -translate-x-1/2 whitespace-nowrap rounded-md px-2 py-1 text-xs tabular-nums"
                style={{ left: `${Math.min(80, Math.max(20, active.x * 100 / width))}%` }}
              >
                {labels[activeIndex]} · {active.point.weightedReadinessPercent}%
              </div>
            )}
            <svg
              viewBox={`0 0 ${width} ${height}`}
              className="block h-32 w-full"
              role="group"
              aria-label="Tỷ lệ tiêu chí đã đạt qua từng lượt"
            >
              {[0, 50, 100].map(level => {
                const y = padY + innerH - (level / 100) * innerH;
                return (
                  <g key={level}>
                    <line x1={padX} y1={y} x2={width - padX} y2={y} stroke="var(--chart-grid)" strokeDasharray="3 3" />
                    <text x={4} y={y + 4} fontSize="11" fill="var(--chart-axis)">{level}%</text>
                  </g>
                );
              })}
              <polyline fill="none" stroke="var(--chart-series-primary)" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" points={polyline} />
              {coords.map(({ x, y, point }, index) => (
                <g key={point.sessionId}>
                  <circle
                    cx={x}
                    cy={y}
                    r={point.kind === 'RECHECK' ? 4.5 : 5.5}
                    fill={point.kind === 'RECHECK' ? 'var(--chart-series-secondary)' : 'var(--chart-series-primary)'}
                    stroke="var(--chart-surface)"
                    strokeWidth="1.5"
                    tabIndex={0}
                    role="img"
                    aria-label={`${labels[index]} · ${point.weightedReadinessPercent}%`}
                    onPointerEnter={() => setActiveIndex(index)}
                    onPointerLeave={() => setActiveIndex(null)}
                    onFocus={() => setActiveIndex(index)}
                    onBlur={() => setActiveIndex(null)}
                    onKeyDown={event => { if (event.key === 'Escape') setActiveIndex(null); }}
                  />
                  {(index === 0 || index === lastIndex || (index % labelStride === 0 && lastIndex - index >= labelStride)) && (
                    <text x={x} y={height - 3} textAnchor="middle" fontSize="12" fill="var(--chart-axis)">
                      {labels[index]}
                    </text>
                  )}
                </g>
              ))}
            </svg>
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {timeline.map(point => (
          <Link
            key={point.sessionId}
            prefetch={false}
            href={`/interview/session/${point.sessionId}/result`}
            className="inline-flex items-center gap-1.5 rounded-lg border bg-muted/30 px-2.5 py-1 text-xs transition hover:border-brand-green/50"
          >
            <span className={`size-2 rounded-full ${point.kind === 'RECHECK' ? 'bg-brand-orange' : 'bg-brand-green'}`} aria-hidden="true" />
            <span className="font-medium">
              {point.kind === 'RECHECK' ? `Kiểm chứng #${point.attemptNumber}` : `Lượt ${point.attemptNumber}`}
            </span>
            <span className="tabular-nums text-muted-foreground">{point.weightedReadinessPercent}%</span>
          </Link>
        ))}
      </div>
    </section>
  );
}

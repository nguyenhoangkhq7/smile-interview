import Link from 'next/link';
import { ChevronRight, Layers, LayoutTemplate, Server, Waypoints } from 'lucide-react';
import { candidates, positions } from './data/sampleRecruitment';

const icons = { java: Layers, frontend: LayoutTemplate, devops: Server, data: Waypoints };

export function PositionPicker() {
  return (
    <section aria-labelledby="positions-title" className="space-y-3">
      <div className="flex min-h-8 items-center justify-between gap-3">
        <h2 id="positions-title" className="text-xl font-semibold">Vị trí tuyển dụng</h2>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {positions.map(position => {
          const Icon = icons[position.id];
          return (
            <Link key={position.id} href={'/hr/' + position.id}
              className="rounded-xl border bg-card p-4 text-left transition-colors hover:border-primary/55 focus-visible:outline-primary">
              <span className="flex items-center gap-2 text-xs text-muted-foreground">
                <Icon size={16} aria-hidden="true" />{position.code}
                <ChevronRight size={16} className="ml-auto" aria-hidden="true" />
              </span>
              <span className="mt-3 block font-semibold">{position.title}</span>
              <span className="mt-1 block text-sm text-muted-foreground">{candidates.filter(item => item.position === position.id).length} hồ sơ</span>
            </Link>
          );
        })}
      </div>
    </section>
  );
}

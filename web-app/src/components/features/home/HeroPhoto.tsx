'use client';

import { useState } from 'react';
import Image from 'next/image';
import { cn } from '@/lib/utils';

export function HeroPhoto() {
  const [loaded, setLoaded] = useState(false);

  return (
    <div className="relative aspect-[4/4.35] overflow-hidden rounded-lg border border-border-subtle bg-recessed shadow-popover">
      {!loaded && (
        <div className="absolute inset-0 grid place-items-center pb-16" aria-hidden="true">
          <Image src="/logo.png" alt="" width={144} height={144} className="max-w-[32%] object-contain" />
        </div>
      )}
      <Image
        src="https://images.unsplash.com/photo-1551836022-d5d88e9218df?auto=format&fit=crop&w=1100&q=85"
        alt="Ứng viên tự tin luyện phỏng vấn trong không gian làm việc sáng"
        fill
        priority
        sizes="(max-width: 1024px) 90vw, 42vw"
        className={cn('object-cover', !loaded && 'invisible')}
        onLoad={event => { if (event.currentTarget.naturalWidth > 0) setLoaded(true); }}
      />
      {loaded && <div className="pointer-events-none absolute inset-0 bg-linear-to-t from-overlay-scrim/40 to-transparent" />}
    </div>
  );
}

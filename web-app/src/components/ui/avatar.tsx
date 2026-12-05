'use client';

import { useState, type ReactNode } from 'react';

interface AvatarImageProps {
  src: string | null;
  alt?: string;
  className: string;
  fallback: ReactNode;
}

export function AvatarImage({ src, alt = '', className, fallback }: AvatarImageProps) {
  const [broken, setBroken] = useState(false);

  return (
    <span className={className}>
      {src && !broken ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={alt} className="size-full object-cover"
          referrerPolicy="no-referrer" onError={() => setBroken(true)} />
      ) : fallback}
    </span>
  );
}

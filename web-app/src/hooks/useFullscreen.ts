'use client';

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';

const subscribeNoop = () => () => undefined;

function getFullscreenSupport(): boolean {
  return typeof document !== 'undefined' && Boolean(document.fullscreenEnabled);
}

export function useFullscreen() {
  const supported = useSyncExternalStore(subscribeNoop, getFullscreenSupport, () => false);
  const [active, setActive] = useState(false);

  useEffect(() => {
    if (!supported) return;
    const sync = () => setActive(Boolean(document.fullscreenElement));
    sync();
    document.addEventListener('fullscreenchange', sync);
    return () => document.removeEventListener('fullscreenchange', sync);
  }, [supported]);

  const toggle = useCallback(async () => {
    if (!supported) return;
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch {
      // Browser may reject fullscreen outside a user gesture or embedded frame.
    }
  }, [supported]);

  return { supported, active, toggle };
}

export type FullscreenController = ReturnType<typeof useFullscreen>;

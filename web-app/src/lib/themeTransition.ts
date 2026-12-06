import { flushSync } from 'react-dom';

type ViewTransitionLike = {
  ready: Promise<void>;
  finished: Promise<void>;
};

type DocumentWithViewTransition = Document & {
  startViewTransition?: (updateCallback: () => void) => ViewTransitionLike;
};

interface CircularThemeTransitionOptions {
  nextTheme: 'light' | 'dark' | 'system';
  currentResolvedTheme?: string;
  originElement?: HTMLElement | null;
  applyTheme: (theme: 'light' | 'dark' | 'system') => void;
}

function resolveTargetMode(nextTheme: 'light' | 'dark' | 'system'): 'light' | 'dark' {
  if (nextTheme === 'dark' || nextTheme === 'light') {
    return nextTheme;
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

/**
 * Transitions between light and dark themes using the View Transitions API
 * circular reveal expanding smoothly from the clicked toggle button.
 * Falls back cleanly when unsupported or when reduced motion is preferred.
 */
export function runCircularThemeTransition({
  nextTheme,
  currentResolvedTheme,
  originElement,
  applyTheme,
}: CircularThemeTransitionOptions): void {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    applyTheme(nextTheme);
    return;
  }

  const targetMode = resolveTargetMode(nextTheme);
  const doc = document as DocumentWithViewTransition;
  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  if (
    !doc.startViewTransition ||
    prefersReducedMotion ||
    currentResolvedTheme === targetMode
  ) {
    applyTheme(nextTheme);
    return;
  }

  const rect = originElement?.getBoundingClientRect();
  const x = rect ? rect.left + rect.width / 2 : window.innerWidth / 2;
  const y = rect ? rect.top + rect.height / 2 : 0;
  const endRadius = Math.hypot(
    Math.max(x, window.innerWidth - x),
    Math.max(y, window.innerHeight - y)
  );

  const root = document.documentElement;
  root.setAttribute('data-theme-transition', 'circle');

  let transition: ViewTransitionLike;
  try {
    transition = doc.startViewTransition(() => {
      flushSync(() => {
        applyTheme(nextTheme);
      });
      // Ensure the root class and color-scheme are updated synchronously
      // before the browser captures the new View Transition snapshot.
      root.classList.toggle('dark', targetMode === 'dark');
      root.style.colorScheme = targetMode;
    });
  } catch {
    root.removeAttribute('data-theme-transition');
    applyTheme(nextTheme);
    return;
  }

  transition.ready
    .then(() => {
      root.animate(
        {
          clipPath: [
            `circle(0px at ${x}px ${y}px)`,
            `circle(${endRadius}px at ${x}px ${y}px)`,
          ],
        },
        {
          duration: 460,
          easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
          pseudoElement: '::view-transition-new(root)',
        }
      );
    })
    .catch(() => {
      // Transition was skipped or interrupted; theme is already applied.
    });

  transition.finished
    .finally(() => {
      root.removeAttribute('data-theme-transition');
    })
    .catch(() => {
      // Ignore cancellation errors if user toggles rapidly.
    });
}

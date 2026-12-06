'use client';

import { Monitor, Moon, Sun } from 'lucide-react';
import { useTheme } from 'next-themes';
import { useSyncExternalStore } from 'react';
import styles from './theme-picker.module.css';

const subscribe = () => () => undefined;
const clientSnapshot = () => true;
const serverSnapshot = () => false;

export default function ThemePicker() {
  const hydrated = useSyncExternalStore(subscribe, clientSnapshot, serverSnapshot);
  const { resolvedTheme, setTheme } = useTheme();
  const isDark = hydrated && resolvedTheme === 'dark';

  return (
    <button
      type="button"
      aria-label={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
      aria-pressed={isDark}
      title={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
      className={styles.toggle}
      onClick={() => setTheme(isDark ? 'light' : 'dark')}
    >
      <Sun size={17} strokeWidth={1.85} aria-hidden="true" className={styles.dayIcon} />
      <Moon size={17} strokeWidth={1.85} aria-hidden="true" className={styles.nightIcon} />
    </button>
  );
}

export function SystemThemeButton({ className }: { className?: string }) {
  const hydrated = useSyncExternalStore(subscribe, clientSnapshot, serverSnapshot);
  const { theme, setTheme } = useTheme();

  return (
    <button type="button" className={className} aria-label="Giao diện theo hệ thống"
      aria-pressed={hydrated && theme === 'system'} onClick={() => setTheme('system')}>
      <Monitor size={14} aria-hidden="true" /> Theo hệ thống
    </button>
  );
}

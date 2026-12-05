'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { FileText, GripHorizontal, Search, X } from 'lucide-react';

export interface FloatingDocProps {
  kind: 'cv' | 'jd';
  title: string;
  content: string;
  highlight?: string;
  initialPos: { x: number; y: number };
  zIndex: number;
  onFocus: () => void;
  onClose: () => void;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function renderHighlightedText(text: string, term: string) {
  const clean = term.trim();
  if (!clean || clean.length < 2) return text;
  const regex = new RegExp(`(${escapeRegExp(clean)})`, 'gi');
  const parts = text.split(regex);
  if (parts.length === 1) return text;
  return parts.map((part, idx) =>
    idx % 2 === 1 ? (
      <mark
        key={idx}
        data-doc-hit={idx === 1 ? 'first' : undefined}
        className="rounded bg-amber-200 px-0.5 text-slate-950 dark:bg-amber-400/80 dark:text-slate-950"
      >
        {part}
      </mark>
    ) : (
      <span key={idx}>{part}</span>
    ),
  );
}

export function FloatingDocWindow({
  kind,
  title,
  content,
  highlight = '',
  initialPos,
  zIndex,
  onFocus,
  onClose,
}: FloatingDocProps) {
  const [pos, setPos] = useState(initialPos);
  const [query, setQuery] = useState(highlight);
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null);
  const windowRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const body = bodyRef.current;
    if (!body || !query.trim()) return;
    const hit = body.querySelector<HTMLElement>('[data-doc-hit="first"]');
    if (hit) hit.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [query]);

  const highlighted = useMemo(
    () => renderHighlightedText(content || 'Không có nội dung văn bản.', query),
    [content, query],
  );

  function onPointerDown(event: React.PointerEvent<HTMLDivElement>) {
    if ((event.target as HTMLElement).closest('button')) return;
    onFocus();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      startX: event.clientX,
      startY: event.clientY,
      origX: pos.x,
      origY: pos.y,
    };
  }

  function onPointerMove(event: React.PointerEvent<HTMLDivElement>) {
    const drag = dragRef.current;
    if (!drag) return;
    const el = windowRef.current;
    const width = el?.offsetWidth ?? 460;
    const maxX = Math.max(16, window.innerWidth - Math.min(width, 180));
    const maxY = Math.max(16, window.innerHeight - 64);
    const nextX = Math.min(maxX, Math.max(-width + 180, drag.origX + (event.clientX - drag.startX)));
    const nextY = Math.min(maxY, Math.max(8, drag.origY + (event.clientY - drag.startY)));
    setPos({ x: nextX, y: nextY });
  }

  function onPointerUp(event: React.PointerEvent<HTMLDivElement>) {
    if (dragRef.current) {
      dragRef.current = null;
      if (event.currentTarget.hasPointerCapture(event.pointerId)) {
        event.currentTarget.releasePointerCapture(event.pointerId);
      }
    }
  }

  if (typeof document === 'undefined') return null;

  return createPortal(
    <div
      ref={windowRef}
      role="dialog"
      aria-label={kind === 'cv' ? `Xem CV: ${title}` : `Xem JD: ${title}`}
      onMouseDown={onFocus}
      style={{
        left: `${pos.x}px`,
        top: `${pos.y}px`,
        zIndex,
        width: 'min(480px, calc(100vw - 24px))',
        height: 'min(540px, calc(100vh - 80px))',
      }}
      className="fixed flex min-h-[260px] min-w-[300px] max-h-[88vh] max-w-[92vw] resize flex-col overflow-hidden rounded-xl border border-border bg-card text-foreground shadow-2xl ring-1 ring-black/10 dark:ring-white/10"
    >
      {/* Draggable Title Bar */}
      <div
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        className="flex shrink-0 cursor-grab select-none items-center justify-between gap-2 border-b border-border bg-muted/80 px-3 py-2 active:cursor-grabbing"
      >
        <div className="flex min-w-0 items-center gap-2">
          <GripHorizontal size={15} className="shrink-0 text-muted-foreground" aria-hidden="true" />
          <span
            className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
              kind === 'cv'
                ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300'
                : 'bg-blue-100 text-blue-800 dark:bg-blue-950/70 dark:text-blue-300'
            }`}
          >
            {kind === 'cv' ? 'CV' : 'JD'}
          </span>
          <FileText size={13} className="shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="truncate text-xs font-semibold">{title}</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={`Đóng cửa sổ ${kind.toUpperCase()}`}
          className="inline-flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-background hover:text-foreground cursor-pointer"
        >
          <X size={14} aria-hidden="true" />
        </button>
      </div>

      {/* Quick Search Bar */}
      <div className="flex shrink-0 items-center gap-2 border-b border-border/70 bg-background/80 px-3 py-1.5">
        <Search size={13} className="shrink-0 text-muted-foreground" aria-hidden="true" />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Tìm từ khóa hoặc đoạn trích trong tài liệu..."
          className="h-7 w-full bg-transparent text-xs text-foreground placeholder:text-muted-foreground focus:outline-none"
        />
        <span className="shrink-0 text-[10px] text-muted-foreground">Kéo tiêu đề để di chuyển</span>
      </div>

      {/* Document Body */}
      <div
        ref={bodyRef}
        className="flex-1 overflow-auto bg-background p-3.5 text-xs leading-relaxed whitespace-pre-wrap break-words text-foreground/90 select-text"
      >
        {highlighted}
      </div>
    </div>,
    document.body,
  );
}

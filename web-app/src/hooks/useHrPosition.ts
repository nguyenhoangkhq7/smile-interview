import { useEffect, useState } from 'react';
import { create } from 'zustand';
import type { Candidate, Position } from '@/components/features/hr/data/sampleRecruitment';
import { samplePosition, type Config } from '@/components/features/hr/position/sample';

interface Entry { draft: Config; published?: Config; version: number }
interface Drafts {
  entries: Partial<Record<Position['id'], Entry>>;
  put: (id: Position['id'], entry: Entry) => void;
}
const useDrafts = create<Drafts>(set => ({
  entries: {},
  put: (id, entry) => set(state => ({ entries: { ...state.entries, [id]: entry } })),
}));

export function useHrCriteriaDraft(position: Position) {
  const [initial] = useState<Entry>(() => ({
    draft: { rows: samplePosition(position).rows }, version: 0,
  }));
  const entry = useDrafts(state => state.entries[position.id]) ?? initial;
  const put = useDrafts(state => state.put);
  return {
    entry,
    update: (draft: Config) => put(position.id, { ...entry, draft }),
    publish: () => put(position.id, { ...entry, version: entry.version + 1, published: entry.draft }),
  };
}

export function useHrPosition(position: Position, candidate: Candidate | undefined, initialTab: string) {
  const [sample] = useState(() => samplePosition(position, candidate));
  const { entry, update, publish } = useHrCriteriaDraft(position);
  const [tab, setTab] = useState(initialTab);
  const [run, setRun] = useState<{ config: Config; tick: number } | null>(null);
  const finish = run ? run.config.rows.length + 3 : 0;
  const running = !!run && run.tick < finish;
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setRun(current => current && ({
      ...current, tick: Math.min(current.tick + 1, finish),
    })), 1000);
    return () => window.clearInterval(timer);
  }, [running, finish]);

  function analyze() {
    if (!entry.draft.rows.length) { setTab('analysis'); return; }
    setRun({ config: entry.draft, tick: 0 });
    setTab('analysis');
  }
  function selectTab(value: string) {
    if (value === 'analysis' && !run && !candidate) analyze();
    else setTab(value);
  }
  return { sample, entry, update, publish, tab, selectTab, run, analyze };
}

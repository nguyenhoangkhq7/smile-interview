'use client';

import { useEffect, useMemo, useState } from 'react';
import { historyService, type SessionHistoryItem } from '@/services/historyService';
import { attemptLabels, type AttemptStatus } from '@/services/applicationProfiles';
import { useAuthStore } from '@/store/authStore';

export interface HistoryCriteria {
  search: string;
  status: 'all' | AttemptStatus;
  time: 'all' | 'week' | 'month';
  score: 'all' | 'high' | 'medium' | 'low' | 'unscored';
}

const initialCriteria: HistoryCriteria = { search: '', status: 'all', time: 'all', score: 'all' };
const pageSize = 10;

function normalize(value: string) {
  return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').trim();
}

function matchesScore(item: SessionHistoryItem, filter: HistoryCriteria['score']) {
  if (filter === 'all') return true;
  if (item.status !== 'Completed' || item.overallScore == null) return filter === 'unscored';
  const score = item.overallScore <= 10 ? item.overallScore * 10 : item.overallScore;
  if (filter === 'high') return score > 80;
  if (filter === 'medium') return score >= 60 && score <= 80;
  return filter === 'low' && score < 60;
}

function periodStart(filter: HistoryCriteria['time'], today: Date) {
  const start = new Date(today);
  start.setHours(0, 0, 0, 0);
  if (filter === 'week') start.setDate(start.getDate() - (start.getDay() + 6) % 7);
  if (filter === 'month') start.setDate(1);
  return start.getTime();
}

export function filterSessions(items: SessionHistoryItem[], criteria: HistoryCriteria, today = new Date()) {
  const words = normalize(criteria.search).split(/\s+/).filter(Boolean);
  const start = periodStart(criteria.time, today);
  return items.filter(item => {
    if (criteria.status !== 'all' && item.status !== criteria.status) return false;
    if (!matchesScore(item, criteria.score)) return false;
    const date = new Date(item.date);
    if (criteria.time !== 'all' && !(date.getTime() >= start && date <= today)) return false;
    if (!words.length) return true;
    const text = normalize([item.roleTitle, item.cvFilename, item.jdFilename, item.applicationProfileTitle,
      attemptLabels[item.status], item.interviewType, date.toLocaleDateString('vi-VN'),
      item.attemptNumber != null ? `Lượt ${item.attemptNumber}` : '',
    ].join(' '));
    return words.every(word => text.includes(word));
  });
}

export function useHistoryFilter() {
  const token = useAuthStore((state) => state.token);
  const [criteria, setCriteria] = useState(initialCriteria);
  const [page, setPage] = useState(1);
  const [historyData, setHistoryData] = useState<SessionHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!token) return;
    let active = true;
    historyService.getHistory()
      .then((items) => { if (active) setHistoryData(items); })
      .catch(() => {
        if (active) setError('Không thể tải lịch sử phỏng vấn. Vui lòng thử lại.');
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, reloadKey]);

  function retry() {
    setError(null);
    setLoading(true);
    setReloadKey(key => key + 1);
  }

  function updateCriteria(changes: Partial<HistoryCriteria>) {
    setCriteria(previous => ({ ...previous, ...changes }));
    setPage(1);
  }

  const results = useMemo(() => filterSessions(historyData, criteria), [historyData, criteria]);
  const pages = Math.max(1, Math.ceil(results.length / pageSize));
  const currentPage = Math.min(page, pages);
  const offset = (currentPage - 1) * pageSize;
  const hasCriteria = Boolean(criteria.search || criteria.status !== 'all' || criteria.time !== 'all' || criteria.score !== 'all');
  return {
    items: results.slice(offset, offset + pageSize), total: results.length, page: currentPage, pages,
    criteria, updateCriteria, hasCriteria, reset: () => updateCriteria(initialCriteria),
    setPage, loading, error, retry,
  };
}

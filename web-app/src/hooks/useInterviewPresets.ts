import { useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { INTERVIEW_PRESETS } from '@/lib/interviewPresets';
import { evidenceInterview, type InterviewLimits } from '@/services/evidenceInterview';
import {
  defaultRound,
  interviewPresetsApi,
  roundError,
  type PublishedRound,
  type RoundConfig,
} from '@/services/interviewPresetsApi';
import { useAuthStore } from '@/store/authStore';

export interface PresetEntry {
  id: string;
  label: string;
  custom: boolean;
  saved?: PublishedRound;
}

const CREATE_ID = '__new__';

function extractError(error: unknown, fallback: string): { text: string; conflict?: boolean } {
  if (axios.isAxiosError<{ message?: string }>(error)) {
    if (error.response?.status === 409) {
      return {
        conflict: true,
        text: error.response?.data?.message || 'Mẫu đã thay đổi ở phiên khác. Bấm tải lại để xem bản mới trước khi chỉnh sửa.',
      };
    }
    if (error.response?.data?.message) {
      return { text: error.response.data.message };
    }
  }
  return { text: fallback };
}

export function useInterviewPresets(refreshKey = 0) {
  const user = useAuthStore(state => state.user);
  const [presetId, setPresetId] = useState<string>(INTERVIEW_PRESETS[0].id);
  const [saved, setSaved] = useState<PublishedRound[]>([]);
  const [drafts, setDrafts] = useState<Record<string, RoundConfig>>({});
  const [labelDrafts, setLabelDrafts] = useState<Record<string, string>>({});
  const [limits, setLimits] = useState<InterviewLimits>();
  const [loadError, setLoadError] = useState(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string; conflict?: boolean }>();
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!user) return;
    const ac = new AbortController();
    Promise.all([evidenceInterview.limits(ac.signal), interviewPresetsApi.list(ac.signal)]).then(([policy, records]) => {
      if (!ac.signal.aborted) {
        setSaved(Array.isArray(records) ? records : []);
        setLimits(policy);
        setLoadError(false);
      }
    }).catch(() => {
      if (!ac.signal.aborted) setLoadError(true);
    });
    return () => ac.abort();
  }, [user, attempt, refreshKey]);

  const entries = useMemo<PresetEntry[]>(() => {
    const published = new Map(saved.map(item => [item.preset, item]));
    const builtins: PresetEntry[] = INTERVIEW_PRESETS.map(p => {
      const stored = published.get(p.id);
      published.delete(p.id);
      return { id: p.id, label: stored?.label?.trim() || p.label, custom: false, saved: stored };
    });
    const additional: PresetEntry[] = Array.from(published.values())
      .map(item => ({
        id: item.preset,
        label: item.label?.trim() || item.preset,
        custom: item.custom ?? true,
        saved: item,
      }));
    return [...builtins, ...additional];
  }, [saved]);

  const creating = presetId === CREATE_ID;
  const activeEntry = creating ? undefined : (entries.find(e => e.id === presetId) ?? entries[0]);
  const effectiveId = creating ? CREATE_ID : (activeEntry?.id ?? INTERVIEW_PRESETS[0].id);
  const existing = activeEntry?.saved;
  const builtinPreset = INTERVIEW_PRESETS.find(item => item.id === effectiveId) ?? INTERVIEW_PRESETS[0];

  const config = drafts[effectiveId] ?? existing?.config ?? defaultRound(builtinPreset, limits);
  const labelValue = creating
    ? (labelDrafts[CREATE_ID] ?? '')
    : (labelDrafts[effectiveId] ?? activeEntry?.label ?? builtinPreset.label);

  const labelError = (creating || activeEntry?.custom) && labelValue.trim().length < 2
    ? 'Tên mẫu phỏng vấn cần tối thiểu 2 ký tự.'
    : '';
  const invalid = limits ? (labelError || roundError(config, limits)) : '';
  const editable = user?.role === 'ADMIN' && !!limits && !busy && !loadError;

  const labelDirty = !creating && !!activeEntry?.custom && labelValue.trim() !== (activeEntry.label ?? '').trim();
  const dirty = creating ? true : (!!drafts[effectiveId] || labelDirty || !existing);

  function update(next: RoundConfig) {
    setNotice(undefined);
    setDrafts(previous => ({ ...previous, [effectiveId]: next }));
  }

  function updateLabel(next: string) {
    setNotice(undefined);
    setLabelDrafts(previous => ({ ...previous, [effectiveId]: next }));
  }

  function startCreate() {
    setNotice(undefined);
    setPresetId(CREATE_ID);
    if (!drafts[CREATE_ID]) {
      setDrafts(previous => ({ ...previous, [CREATE_ID]: defaultRound(INTERVIEW_PRESETS[0], limits) }));
    }
  }

  function cancelCreate() {
    setNotice(undefined);
    setPresetId(INTERVIEW_PRESETS[0].id);
  }

  async function save() {
    if (!editable || invalid) return;
    setBusy(true);
    setNotice(undefined);
    try {
      if (creating) {
        const created = await interviewPresetsApi.createCustom(labelValue.trim(), { ...config, include_behavioral_in_mixed: false });
        setSaved(previous => [...previous, created]);
        setDrafts(previous => {
          const next = { ...previous };
          delete next[CREATE_ID];
          return next;
        });
        setLabelDrafts(previous => {
          const next = { ...previous };
          delete next[CREATE_ID];
          return next;
        });
        setPresetId(created.preset);
        setNotice({ ok: true, text: `Đã tạo mẫu tùy chỉnh "${created.label ?? created.preset}" · phiên bản ${created.revision}.` });
      } else {
        const nextLabel = activeEntry?.custom ? labelValue.trim() : undefined;
        const row = await interviewPresetsApi.publish(effectiveId, existing?.revision ?? 0, { ...config, include_behavioral_in_mixed: false }, nextLabel);
        setSaved(previous => [...previous.filter(item => item.preset !== effectiveId), row]);
        setDrafts(previous => {
          const next = { ...previous };
          delete next[effectiveId];
          return next;
        });
        setLabelDrafts(previous => {
          const next = { ...previous };
          delete next[effectiveId];
          return next;
        });
        setNotice({ ok: true, text: `Đã lưu "${row.label ?? activeEntry?.label ?? effectiveId}" · phiên bản ${row.revision}.` });
      }
    } catch (error) {
      const err = extractError(error, 'Chưa lưu được mẫu. Kiểm tra quyền quản trị và giới hạn hiện hành rồi thử lại.');
      setNotice({ ok: false, text: err.text, conflict: err.conflict });
    } finally {
      setBusy(false);
    }
  }

  async function removeCurrent() {
    if (!editable || creating || !activeEntry?.custom) return;
    setBusy(true);
    setNotice(undefined);
    const removedLabel = activeEntry.label;
    const removedId = activeEntry.id;
    try {
      await interviewPresetsApi.removeCustom(removedId);
      setSaved(previous => previous.filter(item => item.preset !== removedId));
      setDrafts(previous => {
        const next = { ...previous };
        delete next[removedId];
        return next;
      });
      setLabelDrafts(previous => {
        const next = { ...previous };
        delete next[removedId];
        return next;
      });
      setPresetId(INTERVIEW_PRESETS[0].id);
      setNotice({ ok: true, text: `Đã xóa mẫu tùy chỉnh "${removedLabel}".` });
    } catch (error) {
      const err = extractError(error, 'Không thể xóa mẫu phỏng vấn. Vui lòng thử lại.');
      setNotice({ ok: false, text: err.text });
    } finally {
      setBusy(false);
    }
  }

  return {
    entries,
    presetId: effectiveId,
    activeEntry,
    creating,
    labelValue,
    config,
    limits,
    invalid,
    notice,
    busy,
    editable,
    loadError,
    revision: existing?.revision,
    dirty,
    update,
    updateLabel,
    startCreate,
    cancelCreate,
    save,
    removeCurrent,
    retry: () => {
      setLoadError(false);
      setNotice(undefined);
      setDrafts({});
      setLabelDrafts({});
      setAttempt(n => n + 1);
    },
    select: (id: string) => {
      setPresetId(id);
      setNotice(undefined);
    },
  };
}

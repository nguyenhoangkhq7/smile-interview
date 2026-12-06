'use client';

import { useCallback, useEffect, useState } from 'react';
import {
  adminAiPolicy,
  aiPolicyError,
  changedCredentialLabel,
  hasCredentialChanges,
  isPasskeyError,
  unchangedCredentials,
  type AiConfiguration,
  type AiSettings,
} from '@/services/adminAiPolicy';
import { useAiServiceHealth } from '@/hooks/useAiServiceHealth';
import AdaptivePolicyForm from './AdaptivePolicyForm';
import AiModelsForm from './AiModelsForm';
import AiPolicyHeader from './AiPolicyHeader';
import ApiKeyPasskeyModal from './ApiKeyPasskeyModal';
import InterviewPresetsSection from './InterviewPresetsSection';
import ServiceHealthGrid from './ServiceHealthGrid';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';

type PolicySubTab = 'policy' | 'presets';

export default function AiPolicyView() {
  const [subTab, setSubTab] = useState<PolicySubTab>('policy');
  const [configuration, setConfiguration] = useState<AiConfiguration>();
  const [draft, setDraft] = useState<AiSettings>();
  const [credentials, setCredentials] = useState(unchangedCredentials);
  const health = useAiServiceHealth();
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<{ text: string; error?: boolean }>();
  const [passkeyModalOpen, setPasskeyModalOpen] = useState(false);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    try {
      const current = await adminAiPolicy.configuration(signal);
      setConfiguration(current);
      setDraft(current.settings);
      setCredentials(unchangedCredentials);
      return true;
    } catch (error) {
      if (!signal?.aborted) setNotice({ text: aiPolicyError(error), error: true });
      return false;
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const request = new AbortController();
    void load(request.signal);
    return () => request.abort();
  }, [load]);

  async function performSave(reset: boolean, passkey?: string) {
    if (!configuration || !draft) return;
    setBusy(true);
    setNotice(undefined);
    try {
      const updatingKeys = !reset && hasCredentialChanges(credentials);
      if (reset) await adminAiPolicy.reset(configuration.revision);
      else await adminAiPolicy.save(configuration.revision, draft, credentials, passkey);
      setPasskeyModalOpen(false);
      setCredentials(unchangedCredentials);
      const refreshed = await load();
      if (refreshed) {
        setNotice({
          text: reset
            ? 'Đã khôi phục model và chính sách mặc định.'
            : updatingKeys
              ? 'Đã lưu cấu hình AI và cập nhật API key.'
              : 'Đã lưu cấu hình AI.',
        });
      } else {
        setConfiguration(undefined);
        setNotice({ text: 'Đã lưu cấu hình. Tải lại để xem phiên bản mới.', error: true });
      }
      void health.run('status');
    } catch (error) {
      if (passkey !== undefined && isPasskeyError(error)) {
        throw error;
      }
      setPasskeyModalOpen(false);
      setNotice({ text: aiPolicyError(error), error: true });
    } finally {
      setBusy(false);
    }
  }

  async function update(reset: boolean) {
    if (!configuration || !draft) return;
    if (reset) {
      if (!window.confirm('Khôi phục model và chính sách mặc định của môi trường?')) return;
      await performSave(true);
      return;
    }
    if (hasCredentialChanges(credentials)) {
      setNotice(undefined);
      setPasskeyModalOpen(true);
      return;
    }
    await performSave(false);
  }

  return (
    <div className="flex w-full flex-col gap-6 pb-8">
      <AiPolicyHeader isMeasuring={health.pending === 'measure'} isRefreshing={health.pending === 'status'}
        disabled={health.pending !== null || busy} onMeasure={() => void health.run('measure')}
        onRefresh={() => void health.run('status')} />

      <Tabs value={subTab} onValueChange={value => {
        if (value === 'policy' || value === 'presets') setSubTab(value);
      }} className="gap-6">
        <TabsList aria-label="Phân mục cấu hình AI" className="max-w-full flex-wrap justify-start">
          <TabsTrigger value="policy" className="whitespace-normal">Hạ tầng, Model & Chính sách AI</TabsTrigger>
          <TabsTrigger value="presets" className="whitespace-normal">Mẫu vòng phỏng vấn</TabsTrigger>
        </TabsList>
        <TabsContent value="presets">
          <InterviewPresetsSection refreshKey={configuration?.revision ?? 0} />
        </TabsContent>
        <TabsContent value="policy" className="flex flex-col gap-8">
          <ServiceHealthGrid services={health.checks} isCheckingHealth={health.pending !== null} measuredAt={health.measuredAt} />
          {health.error && <p role="alert" className="text-sm text-destructive">{health.error}</p>}
          {notice && <div role={notice.error ? 'alert' : 'status'}
            className={notice.error ? 'text-sm text-destructive' : 'text-sm text-emerald-soft-text'}>
            {notice.text}
            {notice.error && <button type="button" className="ml-3 underline" disabled={loading || busy}
              onClick={() => { setNotice(undefined); void load(); }}>Tải lại cấu hình</button>}
          </div>}
          {loading && <p role="status" className="text-sm">Đang tải cấu hình…</p>}
          {draft && configuration && <AdaptivePolicyForm config={draft.policy}
            parameters={configuration.skillGapParameters}
            isSaving={busy || loading}
            models={<AiModelsForm settings={configuration} models={draft.models} credentials={credentials}
                isSaving={busy || loading}
                onModels={(models) => setDraft({ ...draft, models })} onCredentials={setCredentials}
                onRequestSaveCredentials={() => void update(false)} />}
            onUpdateField={(key, value) => setDraft({ ...draft, policy: { ...draft.policy, [key]: value } })}
            onResetDefault={() => void update(true)}
            onCancelChanges={() => { setDraft(configuration.settings); setCredentials(unchangedCredentials); setNotice(undefined); }}
            onSavePolicy={() => void update(false)}
          />}
        </TabsContent>
      </Tabs>

      {passkeyModalOpen && (
        <ApiKeyPasskeyModal
          targetLabel={changedCredentialLabel(credentials)}
          onClose={() => setPasskeyModalOpen(false)}
          onConfirm={(passkey) => performSave(false, passkey)}
        />
      )}
    </div>
  );
}

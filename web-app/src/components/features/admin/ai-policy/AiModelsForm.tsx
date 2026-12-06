'use client';

import { useEffect, useState } from 'react';
import { Check, Copy, Eye, EyeOff, KeyRound, Loader2 } from 'lucide-react';
import {
  adminAiPolicy,
  type AiConfiguration,
  type AiCredentials,
  type AiModels,
  type ApiKeyField,
  type RevealKeyResponse,
} from '@/services/adminAiPolicy';
import themeStyles from '../layout/admin-theme.module.css';

const HEYGEN_VOICES = new Set([
  'nadine', 'tabitha', 'bram', 'gareth', 'noelle',
  'meredith', 'sabrina', 'lucian', 'weston', 'vincent',
]);

const GEMINI_VOICE_SUGGESTIONS = ['Kore', 'Aoede', 'Zephyr', 'Leda', 'Puck', 'Charon'];
const ALLOWED_EMBEDDING_MODELS = [
  'sentence-transformers/paraphrase-multilingual-mpnet-base-v2',
  'sentence-transformers/all-mpnet-base-v2',
  'sentence-transformers/multi-qa-mpnet-base-dot-v1',
  'intfloat/multilingual-e5-base',
  'BAAI/bge-base-en-v1.5',
  'bkai-foundation-models/vietnamese-bi-encoder',
];
const GEMINI_VOICES = new Set([
  'zephyr', 'puck', 'charon', 'kore', 'fenrir', 'leda', 'orus', 'aoede',
  'callirrhoe', 'autonoe', 'enceladus', 'iapetus', 'umbriel', 'algieba',
  'despina', 'erinome', 'algenib', 'rasalgethi', 'laomedeia', 'achernar',
  'alnilam', 'schedar', 'gacrux', 'pulcherrima', 'achird', 'zubenelgenubi',
  'vindemiatrix', 'sadachbia', 'sadaltager', 'sulafat',
]);

function isQwenVoice(voice: string): boolean {
  const lower = voice.trim().toLowerCase();
  return lower.startsWith('qwen-') || lower.startsWith('long') || lower.startsWith('loong') || lower.includes('_v3');
}

const textFields = [
  ['interviewModel', 'Phỏng vấn · OpenRouter', true],
  ['fastModel', 'Phỏng vấn nhanh · OpenRouter', false],
  ['matchingModel', 'Đối sánh CV–JD · OpenRouter', true],
  ['verifierModel', 'Xác minh kỹ năng · OpenRouter', false],
  ['skillGapModel', 'Skill Gap · OpenRouter', true],
  ['embeddingModel', 'Embedding · Hugging Face', true],
  ['embeddingRevision', 'Revision embedding', false],
  ['sttModel', 'Nhận dạng giọng nói · OpenRouter', true],
  ['ttsModel', 'Tổng hợp giọng nói · OpenRouter', true],
  ['ttsVoice', 'Giọng đọc', true],
  ['simliFaceId', 'Simli Face ID', false],
] as const;

const input = 'w-full rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-text-primary';

function normalizeModelId(value: string): string {
  return value.trim().replace(/^openrouter\//, '');
}

function getTtsMismatchWarning(models: AiModels): string | null {
  const model = normalizeModelId(models.ttsModel);
  const voice = models.ttsVoice.trim();
  const voiceLower = voice.toLowerCase();
  if (model.startsWith('google/')) {
    if (HEYGEN_VOICES.has(voiceLower)) {
      return `Giọng "${voice}" thuộc HeyGen, không dùng được cho Google Gemini TTS. Hãy đổi sang Kore, Aoede hoặc Zephyr.`;
    }
    if (isQwenVoice(voice)) {
      return `Giọng "${voice}" thuộc Qwen TTS, không dùng được cho Google Gemini TTS. Hãy đổi sang Kore, Aoede hoặc Zephyr.`;
    }
    if (models.ttsFormat === 'pcm' && models.ttsSampleRate !== 24000) {
      return 'Google Gemini TTS (PCM) xuất chuẩn 24000 Hz. Để tần số khác sẽ bị méo hoặc lỗi.';
    }
  }
  if (model.startsWith('heygen/')) {
    if (models.ttsFormat !== 'pcm' || models.ttsSampleRate !== 44100) {
      return 'HeyGen TTS yêu cầu định dạng PCM ở tần số 44100 Hz.';
    }
    if (voice && !HEYGEN_VOICES.has(voiceLower)) {
      return `Giọng "${voice}" không nằm trong danh sách giọng mặc định của HeyGen (vd: nadine, tabitha, bram).`;
    }
  }
  if (model.startsWith('qwen/')) {
    if (GEMINI_VOICES.has(voiceLower) || HEYGEN_VOICES.has(voiceLower)) {
      return `Giọng "${voice}" không thuộc Qwen TTS. Hãy đổi sang qwen-audio-3.1-tts-flash-may_vi hoặc longanhuan_v3.1.`;
    }
  }
  return null;
}

interface Props {
  settings: AiConfiguration;
  models: AiModels;
  credentials: AiCredentials;
  isSaving?: boolean;
  onModels: (value: AiModels) => void;
  onCredentials: (value: AiCredentials) => void;
  onRequestSaveCredentials?: () => void;
}

export default function AiModelsForm({
  settings,
  models,
  credentials,
  isSaving = false,
  onModels,
  onCredentials,
  onRequestSaveCredentials,
}: Props) {
  const providerKeys = [
    ['OpenRouter', 'openRouterKey', 'resetOpenRouterKey', settings.openRouterConfigured, settings.openRouterOverridden],
    ['Simli', 'simliKey', 'resetSimliKey', settings.simliConfigured, settings.simliOverridden],
  ] as const;

  const [visibleFields, setVisibleFields] = useState<Record<ApiKeyField, boolean>>({
    openRouterKey: false,
    simliKey: false,
  });
  const [loadedSecrets, setLoadedSecrets] = useState<Partial<Record<ApiKeyField, RevealKeyResponse>>>({});
  const [loadingField, setLoadingField] = useState<ApiKeyField | null>(null);
  const [revealError, setRevealError] = useState<Partial<Record<ApiKeyField, string>>>({});
  const [copiedField, setCopiedField] = useState<ApiKeyField | null>(null);

  useEffect(() => {
    setVisibleFields({ openRouterKey: false, simliKey: false });
    setLoadedSecrets({});
    setRevealError({});
    setCopiedField(null);
  }, [settings.revision]);

  async function toggleKeyVisibility(field: ApiKeyField) {
    if (visibleFields[field]) {
      setVisibleFields((prev) => ({ ...prev, [field]: false }));
      if (copiedField === field) setCopiedField(null);
      return;
    }

    setVisibleFields((prev) => ({ ...prev, [field]: true }));
    setRevealError((prev) => ({ ...prev, [field]: undefined }));

    if (loadedSecrets[field] || loadingField === field) {
      return;
    }

    setLoadingField(field);
    try {
      const result = await adminAiPolicy.revealKey(field);
      setLoadedSecrets((prev) => ({ ...prev, [field]: result }));
    } catch {
      setRevealError((prev) => ({
        ...prev,
        [field]: 'Không thể tải thông tin API key hiện tại. Vui lòng thử lại.',
      }));
    } finally {
      setLoadingField((current) => (current === field ? null : current));
    }
  }

  async function copyValue(field: ApiKeyField, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedField(field);
      window.setTimeout(() => {
        setCopiedField((cur) => (cur === field ? null : cur));
      }, 2000);
    } catch {
      // Clipboard blocked in non-secure context; user can still select text manually.
    }
  }

  const normalizedTts = normalizeModelId(models.ttsModel);
  const isGoogleTts = normalizedTts.startsWith('google/');
  const isHeygenTts = normalizedTts.startsWith('heygen/');
  const isQwenTts = normalizedTts.startsWith('qwen/');
  const ttsWarning = getTtsMismatchWarning(models);

  const handleFieldChange = (key: typeof textFields[number][0], value: string) => {
    const next: AiModels = { ...models, [key]: value };
    if (key === 'ttsModel') {
      const target = normalizeModelId(value);
      const currentVoiceLower = next.ttsVoice.trim().toLowerCase();
      if (target.startsWith('google/')) {
        if (HEYGEN_VOICES.has(currentVoiceLower) || isQwenVoice(next.ttsVoice) || !currentVoiceLower) {
          next.ttsVoice = 'Kore';
        }
        if (next.ttsFormat === 'pcm' && next.ttsSampleRate === 44100) {
          next.ttsSampleRate = 24000;
        }
      } else if (target.startsWith('heygen/')) {
        if (!HEYGEN_VOICES.has(currentVoiceLower)) {
          next.ttsVoice = 'nadine';
        }
        next.ttsFormat = 'pcm';
        next.ttsSampleRate = 44100;
      } else if (target.startsWith('qwen/')) {
        if (GEMINI_VOICES.has(currentVoiceLower) || HEYGEN_VOICES.has(currentVoiceLower) || !currentVoiceLower) {
          next.ttsVoice = target.includes('3.1-tts-flash') ? 'qwen-audio-3.1-tts-flash-may_vi' : 'longanhuan_v3.1';
        }
        if (next.ttsFormat === 'pcm' && next.ttsSampleRate === 44100) {
          next.ttsSampleRate = 24000;
        }
      }
    }
    onModels(next);
  };

  return (
    <section className="space-y-4 rounded-2xl bg-surface p-5 shadow-card-nested">
      <div>
        <h2 className="text-lg font-semibold">Mô hình và thông tin kết nối</h2>
        <p className="text-sm text-text-secondary">
          {settings.overridden ? 'Đang dùng cấu hình đã lưu' : 'Đang dùng mặc định triển khai'} · Phiên bản {settings.revision}.
          {settings.embeddingDimension && <> Model embedding phải xuất vector {settings.embeddingDimension} chiều.</>}
        </p>
        <p className="text-sm text-text-secondary">Dịch vụ AI đọc model và API key đã lưu khi nhận yêu cầu mới.</p>
      </div>
      {ttsWarning && (
        <div role="alert" className="rounded-xl border border-orange-soft-border bg-orange-soft px-3.5 py-2.5 text-sm text-orange-soft-text">
          {ttsWarning}
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {textFields.map(([key, label, required]) => (
          <label className="space-y-1 text-sm font-medium" key={key}>
            <span>{label}</span>
            <input
              autoComplete="off" className={input} maxLength={key === 'ttsVoice' || key === 'embeddingRevision' ? 120 : 200}
              list={key === 'embeddingModel' ? 'verified-embedding-models' : undefined}
              placeholder={required ? undefined : 'Tùy chọn'} required={required} value={models[key]}
              onChange={(event) => handleFieldChange(key, event.target.value)}
            />
            {key === 'embeddingModel' && (
              <span className="block text-xs font-normal text-text-secondary">
                Chỉ hỗ trợ các model 768 chiều tương thích GNN v4.
              </span>
            )}
            {key === 'ttsVoice' && isGoogleTts && (
              <span className="block text-xs font-normal text-text-secondary">
                Google Gemini TTS: {GEMINI_VOICE_SUGGESTIONS.join(', ')} (PCM 24000 Hz)
              </span>
            )}
            {key === 'ttsVoice' && isHeygenTts && (
              <span className="block text-xs font-normal text-text-secondary">
                HeyGen TTS: nadine, tabitha, bram, gareth… (PCM 44100 Hz)
              </span>
            )}
            {key === 'ttsVoice' && isQwenTts && (
              <span className="block text-xs font-normal text-text-secondary">
                Qwen TTS: qwen-audio-3.1-tts-flash-may_vi (tiếng Việt), longanhuan_v3.1… (PCM 24000 Hz)
              </span>
            )}
          </label>
        ))}
        <label className="space-y-1 text-sm font-medium">
          <span>Định dạng giọng đọc</span>
          <select className={input} value={models.ttsFormat}
            onChange={(event) => onModels({ ...models, ttsFormat: event.target.value })}>
            <option value="pcm">PCM</option><option value="mp3">MP3</option>
          </select>
        </label>
        <label className="space-y-1 text-sm font-medium">
          <span>Tần số lấy mẫu TTS (Hz)</span>
          <select className={input} value={models.ttsSampleRate}
            onChange={(event) => onModels({ ...models, ttsSampleRate: +event.target.value })}>
            {[16000, 22050, 24000, 44100, 48000].map((rate) => <option key={rate} value={rate}>{rate}</option>)}
          </select>
        </label>
        <datalist id="verified-embedding-models">
          {ALLOWED_EMBEDDING_MODELS.map((modelId) => <option key={modelId} value={modelId} />)}
        </datalist>
      </div>
      <div className="grid gap-3 border-t border-border-subtle pt-4 md:grid-cols-2">
        {providerKeys.map(([provider, field, reset, configured, overridden]) => {
          const isVisible = visibleFields[field];
          const entry = loadedSecrets[field];
          const isLoadingKey = loadingField === field;
          const fieldRevealError = revealError[field];
          const draftValue = credentials[field];
          const pendingKeyChange = draftValue.length > 0 || credentials[reset];
          return (
            <div key={field} className="space-y-2.5 rounded-xl border border-border-subtle p-3.5">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label htmlFor={`api-key-${field}`} className="text-sm font-medium">
                    API key {provider} · {overridden ? 'Đã lưu từ admin' : configured ? 'Đã cấu hình khi triển khai' : 'Chưa cấu hình'}
                  </label>
                </div>

                <div className="relative">
                  <input
                    id={`api-key-${field}`}
                    type={isVisible ? 'text' : 'password'}
                    autoComplete="new-password"
                    spellCheck={false}
                    className={`${input} ${themeStyles.noNativeReveal} pr-10`}
                    maxLength={512}
                    placeholder="Để trống để giữ key hiện tại"
                    value={draftValue}
                    disabled={credentials[reset]}
                    onChange={(event) => onCredentials({ ...credentials, [field]: event.target.value })}
                  />
                  <button
                    type="button"
                    disabled={credentials[reset]}
                    aria-label={isVisible ? `Ẩn API key ${provider}` : `Hiện API key ${provider}`}
                    title={isVisible ? 'Ẩn key' : 'Hiện key'}
                    onClick={() => void toggleKeyVisibility(field)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-text-secondary transition-colors hover:bg-control-hover hover:text-text-primary disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
                  >
                    {isLoadingKey ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    ) : isVisible ? (
                      <EyeOff className="size-4" aria-hidden="true" />
                    ) : (
                      <Eye className="size-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              {isVisible && !draftValue && (
                <div className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-xs">
                  {isLoadingKey ? (
                    <p className="text-text-secondary">Đang tải thông tin key…</p>
                  ) : fieldRevealError ? (
                    <p className="text-destructive">{fieldRevealError}</p>
                  ) : entry?.source === 'ADMIN' && entry.value ? (
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-text-secondary">Key đang lưu (Admin):</span>
                        <button
                          type="button"
                          onClick={() => void copyValue(field, entry.value!)}
                          className="inline-flex items-center gap-1 rounded-md border border-border-subtle bg-surface px-2 py-0.5 text-[11px] font-semibold text-text-primary hover:bg-control-hover cursor-pointer"
                        >
                          {copiedField === field ? (
                            <>
                              <Check className="size-3 text-emerald-soft-text" aria-hidden="true" />
                              Đã sao chép
                            </>
                          ) : (
                            <>
                              <Copy className="size-3" aria-hidden="true" />
                              Sao chép
                            </>
                          )}
                        </button>
                      </div>
                      <code className="block break-all rounded bg-surface px-2 py-1.5 font-mono text-xs text-text-primary">
                        {entry.value}
                      </code>
                    </div>
                  ) : entry?.source === 'ENVIRONMENT' ? (
                    <p className="leading-5 text-text-secondary">
                      Đang dùng key từ biến môi trường triển khai (không xuất ra trình duyệt). Nhập key mới ở trên để ghi đè.
                    </p>
                  ) : (
                    <p className="text-text-secondary">Chưa có API key nào được lưu cho {provider}.</p>
                  )}
                </div>
              )}

              {pendingKeyChange && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/25 bg-primary/5 px-3 py-2 text-xs">
                  <span className="inline-flex items-center gap-1.5 font-medium text-text-primary">
                    <KeyRound className="size-3.5 text-primary" aria-hidden="true" />
                    {credentials[reset]
                      ? 'Xác thực passkey để dùng lại key môi trường'
                      : 'Xác thực passkey để lưu key mới'}
                  </span>
                  {onRequestSaveCredentials && (
                    <button
                      type="button"
                      disabled={isSaving}
                      onClick={onRequestSaveCredentials}
                      className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-semibold text-primary-foreground transition-colors hover:bg-primary-hover disabled:opacity-50 cursor-pointer"
                    >
                      Xác thực & Lưu
                    </button>
                  )}
                </div>
              )}

              {overridden && (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={credentials[reset]}
                    onChange={(event) => {
                      if (event.target.checked) {
                        setVisibleFields((prev) => ({ ...prev, [field]: false }));
                      }
                      onCredentials({ ...credentials, [reset]: event.target.checked, [field]: '' });
                    }}
                  />
                  Dùng lại API key từ môi trường
                </label>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

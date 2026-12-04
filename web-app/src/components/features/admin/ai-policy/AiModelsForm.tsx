import type { AiConfiguration, AiCredentials, AiModels } from '@/services/adminAiPolicy';

const HEYGEN_VOICES = new Set([
  'nadine', 'tabitha', 'bram', 'gareth', 'noelle',
  'meredith', 'sabrina', 'lucian', 'weston', 'vincent',
]);

const GEMINI_VOICE_SUGGESTIONS = ['Kore', 'Aoede', 'Zephyr', 'Leda', 'Puck', 'Charon'];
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

const input = 'w-full rounded-lg border border-[#dbe2f9] bg-[#f8f9ff] px-3 py-2 text-sm text-[#141b2c]';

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
  onModels: (value: AiModels) => void;
  onCredentials: (value: AiCredentials) => void;
}

export default function AiModelsForm({ settings, models, credentials, onModels, onCredentials }: Props) {
  const providerKeys = [
    ['OpenRouter', 'openRouterKey', 'resetOpenRouterKey', settings.openRouterConfigured, settings.openRouterOverridden],
    ['Simli', 'simliKey', 'resetSimliKey', settings.simliConfigured, settings.simliOverridden],
  ] as const;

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
    <section className="space-y-4 rounded-2xl bg-white p-5 shadow-xs">
      <div>
        <h2 className="text-lg font-semibold">Mô hình và thông tin kết nối</h2>
        <p className="text-sm text-[#5c4039]">
          {settings.overridden ? 'Đang dùng cấu hình đã lưu' : 'Đang dùng mặc định triển khai'} · Phiên bản {settings.revision}.
          {settings.embeddingDimension && <> Model embedding phải xuất vector {settings.embeddingDimension} chiều.</>}
        </p>
        <p className="text-sm text-[#5c4039]">Dịch vụ AI đọc model và API key đã lưu khi nhận yêu cầu mới.</p>
      </div>
      {ttsWarning && (
        <div role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900">
          {ttsWarning}
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {textFields.map(([key, label, required]) => (
          <label className="space-y-1 text-sm font-medium" key={key}>
            <span>{label}</span>
            <input
              autoComplete="off" className={input} maxLength={key === 'ttsVoice' || key === 'embeddingRevision' ? 120 : 200}
              placeholder={required ? undefined : 'Tùy chọn'} required={required} value={models[key]}
              onChange={(event) => handleFieldChange(key, event.target.value)}
            />
            {key === 'ttsVoice' && isGoogleTts && (
              <span className="block text-xs font-normal text-[#5c4039]">
                Google Gemini TTS: {GEMINI_VOICE_SUGGESTIONS.join(', ')} (PCM 24000 Hz)
              </span>
            )}
            {key === 'ttsVoice' && isHeygenTts && (
              <span className="block text-xs font-normal text-[#5c4039]">
                HeyGen TTS: nadine, tabitha, bram, gareth… (PCM 44100 Hz)
              </span>
            )}
            {key === 'ttsVoice' && isQwenTts && (
              <span className="block text-xs font-normal text-[#5c4039]">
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
      </div>
      <div className="grid gap-3 border-t border-[#eef0ff] pt-4 md:grid-cols-2">
        {providerKeys.map(([provider, field, reset, configured, overridden]) => (
          <div key={field} className="space-y-2 border border-[#eef0ff] p-3">
            <label className="block space-y-1 text-sm font-medium">
              <span>API key {provider} · {overridden ? 'Đã lưu từ admin' : configured ? 'Đã cấu hình khi triển khai' : 'Chưa cấu hình'}</span>
              <input type="password" autoComplete="new-password" className={input} maxLength={512}
                placeholder="Để trống để giữ key hiện tại" value={credentials[field]} disabled={credentials[reset]}
                onChange={(event) => onCredentials({ ...credentials, [field]: event.target.value })} />
            </label>
            {overridden && <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={credentials[reset]}
                onChange={(event) => onCredentials({ ...credentials, [reset]: event.target.checked, [field]: '' })} />
              Dùng lại API key từ môi trường
            </label>}
          </div>
        ))}
      </div>
    </section>
  );
}

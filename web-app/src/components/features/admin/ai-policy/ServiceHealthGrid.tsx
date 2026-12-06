import { BellRing, BrainCircuit, CloudSync, Database, GitFork, Mic, ShieldCheck, SmilePlus, TerminalSquare, Zap, type LucideIcon } from 'lucide-react';
import type { AiServiceCheck } from '@/services/adminAiPolicy';

const servicesInfo = new Map<string, [string, LucideIcon]>([
  ['postgres', ['PostgreSQL Database', Database]],
  ['fastapi', ['FastAPI AI Service', Zap]],
  ['s3', ['AWS S3 Artifacts', CloudSync]],
  ['push', ['Web Push / VAPID', BellRing]],
  ['embedding', ['Embedding Model', BrainCircuit]],
  ['dspy', ['DSPy / OpenRouter', GitFork]],
  ['voice', ['OpenRouter STT/TTS', Mic]],
  ['stt', ['STT', Mic]],
  ['tts', ['TTS', Mic]],
  ['simli', ['Simli 3D Avatar', SmilePlus]],
  ['code_runner', ['Code Runner Sandbox', TerminalSquare]],
]);

const statuses = {
  UP: ['Hoạt động', 'bg-emerald-soft text-emerald-soft-text'],
  CONFIGURED: ['Đã cấu hình', 'bg-status-info/10 text-status-info'],
  DOWN: ['Lỗi kết nối', 'bg-destructive-soft text-destructive'],
  DEGRADED: ['Hạn chế', 'bg-orange-soft text-orange-soft-text'],
  DISABLED: ['Chưa bật / thiếu cấu hình', 'bg-recessed text-text-secondary'],
  UNKNOWN: ['Chưa xác định', 'bg-recessed text-text-secondary'],
} as const;

function Latency({ value }: { value: number | null | undefined }) {
  return value == null ? null : <span className="shrink-0 whitespace-nowrap font-mono">
    {value === 0 ? '<1 ms' : `${value.toLocaleString('vi-VN')} ms`}
  </span>;
}

function VoiceLatency({ label, result }: { label: string; result: AiServiceCheck }) {
  return <li className="flex justify-between gap-2">
    <span className={result.status === 'UP' ? undefined : 'text-destructive'}>
      <strong>{label}</strong> · {result.detail}
    </span>
    <Latency value={result.latencyMs} />
  </li>;
}

export default function ServiceHealthGrid({ services, isCheckingHealth, measuredAt }: {
  services: AiServiceCheck[];
  isCheckingHealth: boolean;
  measuredAt?: Date;
}) {
  const hasVoice = services.some(({ id }) => id === 'voice');
  const voiceChecks = services.filter(({ id }) => id === 'stt' || id === 'tts');
  const cards = hasVoice ? services.filter((item) => !voiceChecks.includes(item)) : services;
  const confirmed = cards.filter(({ status }) => status === 'UP').length;
  return (
    <section aria-busy={isCheckingHealth} className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <ShieldCheck className="size-5 text-orange-soft-text" /> Trạng thái dịch vụ hạ tầng
        </h2>
        <div className="flex flex-wrap items-center gap-2" aria-live="polite">
          {measuredAt && <span className="text-xs text-muted-foreground">
            Lần đo gần nhất <time dateTime={measuredAt.toISOString()}>{measuredAt.toLocaleTimeString('vi-VN')}</time>
          </span>}
          {(isCheckingHealth || cards.length > 0) && <span className="rounded-full bg-recessed px-3 py-1 text-xs">
            {isCheckingHealth ? 'Đang kiểm tra…' : `${confirmed}/${cards.length} xác nhận hoạt động`}
          </span>}
        </div>
      </div>
      <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((result) => {
          const { id } = result;
          const [label, Icon] = servicesInfo.get(id) ?? [id, Zap];
          const [status, style] = statuses[result.status] ?? statuses.UNKNOWN;
          return <div key={id} className="space-y-3 rounded-xl bg-surface p-4 shadow-card-nested">
            <div className="flex items-center justify-between gap-2">
              <Icon className="box-content size-4.5 rounded-lg bg-recessed p-2 text-status-info" />
              <span className={`rounded-full px-2 py-0.5 text-xs ${style}`}>{status}</span>
            </div>
            <h3 className="text-sm font-semibold">{label}</h3>
            <div className="border-t border-border-subtle pt-2 text-xs">
              {id === 'voice' && voiceChecks.length > 0 ? <ul className="space-y-1.5 text-text-secondary">
                {voiceChecks.map(check => <VoiceLatency key={check.id} label={check.id.toUpperCase()} result={check} />)}
              </ul> : <div className="flex justify-between gap-2">
                <span className="[overflow-wrap:anywhere] text-text-secondary">{result.detail || 'Chưa kiểm tra'}</span>
                <Latency value={result.latencyMs} />
              </div>}
            </div>
          </div>;
        })}
      </div>
    </section>
  );
}

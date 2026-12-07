'use client';

import React from 'react';
import {
  Bot,
  Lock,
  MicVocal,
  RefreshCw,
  RotateCcw,
  Save,
  SlidersHorizontal,
  Timer,
  ToggleRight,
  Zap,
} from 'lucide-react';
import type { AiConfiguration } from '@/services/adminAiPolicy';
import { AdaptivePolicyConfig } from './types';

interface AdaptivePolicyFormProps {
  config: AdaptivePolicyConfig;
  models: React.ReactNode;
  parameters: AiConfiguration['skillGapParameters'];
  isSaving: boolean;
  onUpdateField: <K extends keyof AdaptivePolicyConfig>(
    key: K,
    value: AdaptivePolicyConfig[K]
  ) => void;
  onResetDefault: () => void;
  onCancelChanges: () => void;
  onSavePolicy: () => void;
}

export default function AdaptivePolicyForm({
  config,
  models,
  parameters,
  isSaving,
  onUpdateField,
  onResetDefault,
  onCancelChanges,
  onSavePolicy,
}: AdaptivePolicyFormProps) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSavePolicy();
      }}
      className="flex flex-col gap-5"
    >
      {models}
      <div>
        <h2 className="text-lg font-semibold text-text-primary">
          Cấu hình chính sách phỏng vấn thích ứng
        </h2>
        <p className="text-xs text-text-secondary">
          Áp dụng cho các phiên phỏng vấn mới được khởi tạo sau khi lưu.
        </p>
      </div>

      {/* Main 12-Col Form Grid */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* LEFT COLUMN (Span 7) */}
        <div className="flex flex-col gap-5 lg:col-span-7">
          {/* GROUP 1: Interview Policy */}
          <div className="flex flex-col gap-3.5 rounded-xl bg-surface p-5 shadow-card-nested">
            <div className="flex items-center gap-2 border-b border-border-subtle pb-2.5">
              <SlidersHorizontal className="size-4.5 text-orange-soft-text" />
              <h3 className="text-sm font-semibold text-text-primary">
                Thuật toán khảo sát & Thích ứng
              </h3>
            </div>

            {/* Item 1.1: core_importance */}
            <div className="flex flex-col gap-1.5 rounded-lg bg-recessed/55 p-3">
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor="core_importance"
                  className="text-xs font-medium text-text-primary"
                >
                  Trọng số ưu tiên kỹ năng cốt lõi
                </label>
                <span className="rounded bg-surface px-2 py-0.5 font-mono text-xs font-bold text-orange-soft-text shadow-card-nested">
                  {config.coreImportance.toFixed(2)} / 1.0
                </span>
              </div>
              <div className="mt-1 flex items-center gap-3">
                <span className="font-mono text-[11px] text-text-secondary">0</span>
                <input
                  id="core_importance"
                  type="range"
                  min={0}
                  max={1.0}
                  step={0.05}
                  value={config.coreImportance}
                  onChange={(e) => onUpdateField('coreImportance', parseFloat(e.target.value))}
                  className="h-1.5 w-full cursor-pointer rounded-lg bg-recessed accent-orange-accent"
                />
                <span className="font-mono text-[11px] text-text-secondary">1.0</span>
              </div>
            </div>

            {/* Item 1.2: reserve_followup_fraction */}
            <div className="flex flex-col gap-1.5 rounded-lg bg-recessed/55 p-3">
              <div className="flex items-center justify-between gap-2">
                <label
                  htmlFor="reserve_followup"
                  className="text-xs font-medium text-text-primary"
                >
                  Tỷ lệ câu hỏi đào sâu dự phòng
                </label>
                <span className="rounded bg-surface px-2 py-0.5 font-mono text-xs font-bold text-status-info shadow-card-nested">
                  {config.reserveFollowupFraction.toFixed(2)}
                </span>
              </div>
              <div className="mt-1 flex items-center gap-3">
                <span className="font-mono text-[11px] text-text-secondary">0</span>
                <input
                  id="reserve_followup"
                  type="range"
                  min={0}
                  max={0.8}
                  step={0.05}
                  value={config.reserveFollowupFraction}
                  onChange={(e) =>
                    onUpdateField('reserveFollowupFraction', parseFloat(e.target.value))
                  }
                  className="h-1.5 w-full cursor-pointer rounded-lg bg-recessed accent-status-info"
                />
                <span className="font-mono text-[11px] text-text-secondary">0.80</span>
              </div>
            </div>

            {/* Item 1.3 & 1.4 side by side */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="flex items-center justify-between rounded-lg bg-recessed/55 p-3">
                <label
                  htmlFor="fallback_depth"
                  className="text-xs font-medium text-text-primary"
                >
                  Số lần hạ độ sâu câu hỏi
                </label>
                <div className="flex shrink-0 items-center rounded-lg bg-surface px-2 py-1 shadow-card-nested">
                  <input
                    id="fallback_depth"
                    type="number"
                    min={1}
                    max={4}
                    value={config.fallbackDepth}
                    onChange={(e) =>
                      onUpdateField(
                        'fallbackDepth',
                        Math.min(4, Math.max(1, Number(e.target.value)))
                      )
                    }
                    className="w-10 bg-transparent text-center font-mono text-xs font-semibold text-text-primary focus:outline-none"
                  />
                  <span className="text-[11px] text-text-secondary">lần</span>
                </div>
              </div>

              <div className="flex items-center justify-between rounded-lg bg-recessed/55 p-3">
                <label
                  htmlFor="min_failure_contexts"
                  className="text-xs font-medium text-text-primary"
                >
                  Số lần sai chuyển chủ đề
                </label>
                <div className="flex shrink-0 items-center rounded-lg bg-surface px-2 py-1 shadow-card-nested">
                  <input
                    id="min_failure_contexts"
                    type="number"
                    min={2}
                    max={5}
                    value={config.minFailureContexts}
                    onChange={(e) =>
                      onUpdateField(
                        'minFailureContexts',
                        Math.min(5, Math.max(2, Number(e.target.value) || 2))
                      )
                    }
                    className="w-10 bg-transparent text-center font-mono text-xs font-semibold text-text-primary focus:outline-none"
                  />
                  <span className="text-[11px] text-text-secondary">lần</span>
                </div>
              </div>
            </div>

            {/* Item 1.5: allow_extension_probes */}
            <div className="flex items-center justify-between rounded-lg bg-recessed/55 p-3">
              <span className="text-xs font-medium text-text-primary">
                Cho phép mở rộng câu hỏi tình huống thực tế (Case Study)
              </span>

              <button
                type="button"
                role="switch"
                aria-checked={config.allowExtensionProbes}
                onClick={() =>
                  onUpdateField('allowExtensionProbes', !config.allowExtensionProbes)
                }
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors duration-300 ${
                  config.allowExtensionProbes ? 'bg-emerald-soft' : 'bg-recessed'
                }`}
              >
                <span
                  className={`inline-block size-5 transform rounded-full shadow-card-nested transition-transform duration-300 ${
                    config.allowExtensionProbes ? 'translate-x-5.5 bg-primary-foreground' : 'translate-x-0.5 bg-text-muted'
                  }`}
                />
              </button>
            </div>
          </div>

          {/* GROUP 2: Session Limits */}
          <div className="flex flex-col gap-3.5 rounded-xl bg-surface p-5 shadow-card-nested">
            <div className="flex items-center gap-2 border-b border-border-subtle pb-2.5">
              <Timer className="size-4.5 text-status-info" />
              <h3 className="text-sm font-semibold text-text-primary">
                Giới hạn phiên phỏng vấn
              </h3>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="flex flex-col justify-between gap-2 rounded-lg bg-recessed/55 p-3">
                <label
                  htmlFor="max_questions"
                  className="text-xs font-medium text-text-primary"
                >
                  Tổng câu hỏi tối đa
                </label>
                <div className="flex items-center rounded-lg bg-surface px-2.5 py-1.5 shadow-card-nested">
                  <input
                    id="max_questions"
                    type="number"
                    min={3}
                    max={40}
                    value={config.maxQuestions}
                    onChange={(e) => onUpdateField('maxQuestions', Number(e.target.value))}
                    className="w-full bg-transparent font-mono text-xs font-semibold text-text-primary focus:outline-none"
                  />
                  <span className="shrink-0 text-[11px] text-text-secondary">câu</span>
                </div>
              </div>

              <div className="flex flex-col justify-between gap-2 rounded-lg bg-recessed/55 p-3">
                <label
                  htmlFor="duration_seconds"
                  className="text-xs font-medium text-text-primary"
                >
                  Thời lượng tối đa
                </label>
                <div className="flex items-center rounded-lg bg-surface px-2.5 py-1.5 shadow-card-nested">
                  <input
                    id="duration_seconds"
                    type="number"
                    min={600}
                    max={7200}
                    value={config.durationSeconds}
                    onChange={(e) => onUpdateField('durationSeconds', Number(e.target.value))}
                    className="w-full bg-transparent font-mono text-xs font-semibold text-text-primary focus:outline-none"
                  />
                  <span className="shrink-0 text-[11px] text-text-secondary">
                    {Math.round(config.durationSeconds / 60)}p
                  </span>
                </div>
              </div>

              <div className="flex flex-col justify-between gap-2 rounded-lg bg-recessed/55 p-3">
                <label
                  htmlFor="max_obj_questions"
                  className="text-xs font-medium text-text-primary"
                >
                  Tối đa mỗi kỹ năng
                </label>
                <div className="flex items-center rounded-lg bg-surface px-2.5 py-1.5 shadow-card-nested">
                  <input
                    id="max_obj_questions"
                    type="number"
                    min={1}
                    max={config.maxQuestions}
                    value={config.maxQuestionsPerObjective}
                    onChange={(e) =>
                      onUpdateField('maxQuestionsPerObjective', Number(e.target.value))
                    }
                    className="w-full bg-transparent font-mono text-xs font-semibold text-text-primary focus:outline-none"
                  />
                  <span className="shrink-0 text-[11px] text-text-secondary">câu</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* RIGHT COLUMN (Span 5) */}
        <div className="flex flex-col gap-5 lg:col-span-5">
          {/* GROUP 3: Feature Flags */}
          <div className="flex flex-col gap-3 rounded-xl bg-surface p-5 shadow-card-nested">
            <div className="flex items-center gap-2 border-b border-border-subtle pb-2.5">
              <ToggleRight className="size-4.5 text-orange-soft-text" />
              <h3 className="text-sm font-semibold text-text-primary">Tính năng hệ thống</h3>
            </div>

            <div className="flex items-center justify-between rounded-lg bg-recessed/55 p-3">
              <div className="flex items-center gap-2.5 pr-2">
                <MicVocal className="size-4 shrink-0 text-emerald-soft-text" />
                <span className="text-xs font-medium text-text-primary">
                  Phỏng vấn giọng nói (Voice STT/TTS)
                </span>
              </div>

              <button
                type="button"
                role="switch"
                aria-checked={config.voiceEnabled}
                onClick={() => onUpdateField('voiceEnabled', !config.voiceEnabled)}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors duration-300 ${
                  config.voiceEnabled ? 'bg-primary' : 'bg-control-hover'
                }`}
              >
                <span
                  className={`inline-block size-5 transform rounded-full shadow-card-nested transition-transform duration-300 ${
                    config.voiceEnabled ? 'translate-x-5.5 bg-primary-foreground' : 'translate-x-0.5 bg-text-muted'
                  }`}
                />
              </button>
            </div>

            <div className="flex items-center justify-between rounded-lg bg-recessed/55 p-3">
              <div className="flex items-center gap-2.5 pr-2">
                <Bot className="size-4 shrink-0 text-status-info" />
                <span className="text-xs font-medium text-text-primary">
                  Avatar 3D Simli (WebRTC)
                </span>
              </div>

              <button
                type="button"
                role="switch"
                aria-checked={config.simliAvatarEnabled}
                onClick={() => onUpdateField('simliAvatarEnabled', !config.simliAvatarEnabled)}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors duration-300 ${
                  config.simliAvatarEnabled ? 'bg-primary' : 'bg-control-hover'
                }`}
              >
                <span
                  className={`inline-block size-5 transform rounded-full shadow-card-nested transition-transform duration-300 ${
                    config.simliAvatarEnabled ? 'translate-x-5.5 bg-primary-foreground' : 'translate-x-0.5 bg-text-muted'
                  }`}
                />
              </button>
            </div>

            <div className="flex items-center justify-between rounded-lg bg-recessed/55 p-3">
              <div className="flex items-center gap-2.5 pr-2">
                <Zap className="size-4 shrink-0 text-orange-soft-text" />
                <label
                  htmlFor="daily_quota"
                  className="text-xs font-medium text-text-primary"
                >
                  Hạn mức phỏng vấn mỗi ngày
                </label>
              </div>

              <div className="flex shrink-0 items-center rounded-lg bg-surface px-2.5 py-1 shadow-card-nested">
                <input
                  id="daily_quota"
                  type="number"
                  min={0}
                  max={1000}
                  title="0 là không giới hạn"
                  value={config.dailyQuota}
                  onChange={(e) => onUpdateField('dailyQuota', Number(e.target.value))}
                  className="w-10 bg-transparent text-center font-mono text-xs font-semibold text-text-primary focus:outline-none"
                />
                <span className="text-[11px] text-text-secondary">phiên</span>
              </div>
            </div>
          </div>

          {/* GROUP 4: Read-only Academic Parameters */}
          <div className="flex flex-col gap-3 rounded-xl border border-orange-soft-border bg-recessed p-5 shadow-card-nested">
            <div className="flex items-center justify-between border-b border-orange-soft-border pb-2.5">
              <div className="flex items-center gap-2">
                <Lock className="size-4 text-text-muted" />
                <h3 className="text-sm font-semibold text-text-primary">
                  Tham số mô hình Skill Gap (Chỉ xem)
                </h3>
              </div>
            </div>

            <div className="flex flex-col gap-2">
              {!parameters.length && <p className="text-xs">Chưa nhận được tham số từ dịch vụ AI.</p>}
              {parameters.map((param) => (
                <div
                  key={param.key}
                  className="flex items-center justify-between rounded-lg bg-surface px-3 py-2.5 shadow-card-nested"
                >
                  <div className="pr-2">
                    <div className="font-mono text-xs font-semibold text-text-primary">
                      {param.key}
                    </div>
                  </div>
                  <span className="shrink-0 rounded bg-recessed px-2.5 py-1 font-mono text-xs font-bold text-text-primary">
                    {param.value}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* FOOTER ACTION BAR */}
      <div className="sticky bottom-4 z-30 flex flex-col items-center justify-between gap-3 rounded-xl border border-border-subtle bg-surface/95 p-3.5 shadow-popover backdrop-blur-md sm:flex-row">
        <button
          type="button"
          onClick={onResetDefault}
          disabled={isSaving}
          className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-recessed px-3.5 py-2 text-xs font-medium text-text-primary transition-colors hover:bg-control-hover sm:w-auto cursor-pointer"
        >
          <RotateCcw className="size-3.5" />
          <span>Khôi phục mặc định</span>
        </button>

        <div className="flex w-full items-center justify-end gap-2.5 sm:w-auto">
          <button
            type="button"
            onClick={onCancelChanges}
            disabled={isSaving}
            className="rounded-lg px-3.5 py-2 text-xs font-medium text-text-secondary transition-colors hover:text-text-primary cursor-pointer"
          >
            Hủy thay đổi
          </button>

          <button
            type="submit"
            disabled={isSaving}
            className="flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-card-nested transition-all hover:bg-primary-hover active:bg-primary-pressed disabled:opacity-60 cursor-pointer"
          >
            {isSaving ? (
              <>
                <RefreshCw className="size-3.5 animate-spin" />
                <span>Đang lưu...</span>
              </>
            ) : (
              <>
                <Save className="size-3.5" />
                <span>Lưu cấu hình</span>
              </>
            )}
          </button>
        </div>
      </div>
    </form>
  );
}

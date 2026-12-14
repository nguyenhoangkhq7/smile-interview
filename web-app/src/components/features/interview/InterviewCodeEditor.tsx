'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import CodeMirror, { EditorView } from '@uiw/react-codemirror';
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language';
import { tags } from '@lezer/highlight';
import {
  CheckCircle2,
  ChevronDown,
  Info,
  LoaderCircle,
  Play,
  RotateCcw,
  Terminal,
  X,
  XCircle,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import {
  type CodingLanguage,
  type PublicCodingSpec,
  type RunCodeResult,
  compiledCodingLanguages,
  evidenceInterview,
  interviewError,
} from '@/services/evidenceInterview';
import { createSandboxAutocomplete, createSandboxLanguage } from './codeCompletions';

const languageOptions: { value: CodingLanguage; label: string; shortHint: string }[] = [
  {
    value: 'python',
    label: 'Python',
    shortHint: 'Python 3.12 · Thư viện chuẩn, Pydantic, FastAPI/HTTPX, Redis & MongoDB giả lập trong RAM',
  },
  {
    value: 'javascript',
    label: 'JavaScript',
    shortHint: 'Node.js · Thư viện chuẩn (crypto, url, util, JSON, Map/Set)',
  },
  {
    value: 'sql',
    label: 'SQL',
    shortHint: 'SQLite trong bộ nhớ · Hỗ trợ SELECT, JOIN, CTE, Window Functions',
  },
  { value: 'java', label: 'Java', shortHint: 'Main.java · Thư viện chuẩn và Jackson' },
  { value: 'cpp', label: 'C++', shortHint: 'C++20 · Thư viện chuẩn và nlohmann/json' },
  { value: 'go', label: 'Go', shortHint: 'package main · Thư viện chuẩn và google/uuid' },
];

const editorChromeTheme = EditorView.theme({
  '&': {
    fontSize: '13.5px',
    color: 'var(--text-primary)',
    backgroundColor: 'var(--bg-surface)',
  },
  '.cm-scroller': {
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace',
    lineHeight: '1.6',
    padding: '8px 0',
  },
  '.cm-content': {
    padding: '0 12px 0 6px',
    caretColor: 'var(--text-primary)',
  },
  '.cm-cursor, .cm-dropCursor': {
    borderLeftColor: 'var(--text-primary)',
  },
  '.cm-selectionBackground, &.cm-focused .cm-selectionBackground': {
    backgroundColor: 'var(--accent)',
  },
  '.cm-selectionMatch, &.cm-focused .cm-matchingBracket': {
    backgroundColor: 'var(--accent)',
  },
  '&.cm-focused .cm-nonmatchingBracket': {
    backgroundColor: 'var(--destructive-soft-bg)',
    color: 'var(--destructive)',
  },
  '.cm-tooltip': {
    backgroundColor: 'var(--popover)',
    color: 'var(--popover-foreground)',
    borderColor: 'var(--border-control)',
    boxShadow: 'var(--shadow-floating)',
  },
  '.cm-tooltip-autocomplete > ul > li[aria-selected]': {
    backgroundColor: 'var(--accent)',
    color: 'var(--accent-foreground)',
  },
  '.cm-gutters': {
    backgroundColor: 'transparent',
    borderRight: '1px solid var(--border-subtle)',
    color: 'var(--text-muted)',
    minWidth: '38px',
  },
  '.cm-lineNumbers .cm-gutterElement': {
    padding: '0 10px 0 8px',
    fontSize: '12px',
  },
  '.cm-activeLine': {
    backgroundColor: 'var(--bg-recessed)',
  },
  '.cm-activeLineGutter': {
    backgroundColor: 'transparent',
    color: 'inherit',
    fontWeight: '600',
  },
  '&.cm-focused': {
    outline: '2px solid var(--ring)',
    outlineOffset: '-2px',
  },
});

const editorSyntax = syntaxHighlighting(HighlightStyle.define([
  { tag: [tags.comment, tags.meta], color: 'var(--text-muted)' },
  { tag: [tags.keyword, tags.operatorKeyword, tags.modifier], color: 'var(--status-info-text)', fontWeight: '600' },
  { tag: [tags.string, tags.regexp], color: 'var(--brand-emerald-text)' },
  { tag: [tags.number, tags.bool, tags.null, tags.typeName, tags.className], color: 'var(--brand-orange-soft-text)' },
  { tag: tags.invalid, color: 'var(--destructive)' },
]));

function detectNonSandboxLanguage(spec: PublicCodingSpec | null | undefined, hintText: string): string | null {
  if (spec) return null;
  const lower = hintText.toLowerCase();
  if (/\b(?:java|spring\s*boot|springboot|jvm)\b/.test(lower)) return 'Java / Spring';
  if (/\b(?:golang|go\s+func|func\s+\w+\s*\([^)]*\)\s*(?:\[|error|int|string))\b/.test(lower)) return 'Go';
  if (/\b(?:c#|csharp|\.net|dotnet|asp\.net)\b/.test(lower)) return 'C# / .NET';
  if (/\b(?:c\+\+|cpp|std::)\b/.test(lower)) return 'C++';
  if (/\b(?:react|next\.?js|jsx|tsx)\b/.test(lower)) return 'React / TypeScript';
  if (/\btypescript\b/.test(lower)) return 'TypeScript';
  return null;
}

function inferLanguage(spec: PublicCodingSpec | null | undefined, hintText: string): CodingLanguage {
  if (spec?.language) return spec.language;
  const lower = hintText.toLowerCase();
  if (/\b(?:sql|select\b|postgres|mysql|sqlite|index|query|truy vấn)\b/.test(lower)) return 'sql';
  if (/\b(?:javascript|typescript|node\.?js|react|next\.?js|const\s+\w+|function\s+\w+|java|spring|golang|c#|c\+\+)\b/.test(lower)) return 'javascript';
  return 'python';
}

interface InterviewCodeEditorProps {
  sessionId: string;
  turnId: string;
  value: string;
  onChange: (next: string) => void;
  codingSpec?: PublicCodingSpec | null;
  lockedLanguage?: CodingLanguage | null;
  questionHint?: string;
  disabled?: boolean;
  readOnly?: boolean;
  compact?: boolean;
  defaultAutocomplete?: boolean;
}

export function InterviewCodeEditor({
  sessionId,
  turnId,
  value,
  onChange,
  codingSpec,
  lockedLanguage,
  questionHint = '',
  disabled = false,
  readOnly = false,
  compact = false,
  defaultAutocomplete = true,
}: InterviewCodeEditorProps) {
  const nonSandboxLabel = detectNonSandboxLanguage(codingSpec, questionHint);
  const questionLanguage = codingSpec?.language ?? lockedLanguage;
  const [language, setLanguage] = useState<CodingLanguage>(() => questionLanguage ?? inferLanguage(codingSpec, questionHint));
  const [sandboxOverride, setSandboxOverride] = useState(false);
  const [autocompleteOn, setAutocompleteOn] = useState(defaultAutocomplete);
  const setupSql = codingSpec?.setup_sql ?? '';
  const hasSetupSql = Boolean(setupSql.trim());
  const [showSamples, setShowSamples] = useState(() => hasSetupSql);
  const [running, setRunning] = useState(false);
  const [runResult, setRunResult] = useState<RunCodeResult | null>(null);
  const [runError, setRunError] = useState('');
  const activeRun = useRef<AbortController | null>(null);
  useEffect(() => () => activeRun.current?.abort(), [turnId]);

  const langMeta = languageOptions.find(opt => opt.value === language) ?? languageOptions[0];
  const sampleCount = codingSpec?.sample_tests?.length ?? 0;
  const hasSchemaOrSamples = sampleCount > 0 || hasSetupSql;
  const isSqlWithoutSchema = language === 'sql' && !hasSetupSql;
  const isSemanticOnly = (Boolean(nonSandboxLabel) || isSqlWithoutSchema) && !sandboxOverride;
  const semanticBadgeLabel = nonSandboxLabel ?? (isSqlWithoutSchema ? 'SQL' : null);
  const canSwitchToSandbox = !nonSandboxLabel || !questionLanguage;

  const extensions = useMemo(() => {
    const list = [createSandboxLanguage(language, isSemanticOnly), EditorView.lineWrapping, editorChromeTheme, editorSyntax];
    if (autocompleteOn && !readOnly && !disabled && !isSemanticOnly) {
      list.push(createSandboxAutocomplete(language, setupSql));
    }
    return list;
  }, [language, setupSql, isSemanticOnly, autocompleteOn, readOnly, disabled]);

  async function handleRun() {
    if (!value.trim() || running || disabled) return;
    setRunning(true);
    setRunError('');
    const controller = new AbortController();
    activeRun.current = controller;
    try {
      const outcome = await evidenceInterview.runCode(sessionId, {
        turn_id: turnId,
        code: value,
        language,
      }, controller.signal);
      if (!controller.signal.aborted) setRunResult(outcome);
    } catch (cause) {
      if (controller.signal.aborted) return;
      const busyError = axios.isAxiosError(cause) && cause.response?.status === 429;
      setRunError(busyError ? 'Hàng đợi chạy thử đang đầy. Vui lòng thử lại sau.' : interviewError(cause));
      setRunResult(null);
    } finally {
      if (activeRun.current === controller) {
        activeRun.current = null;
        setRunning(false);
      }
    }
  }

  const hasConsole = Boolean(runError || runResult);
  const freeRunSuccess = Boolean(runResult && !runResult.compile_error && runResult.total === 0);

  return (
    <div
      data-code-editor="codemirror"
      className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border/90 bg-background shadow-card-nested transition-shadow focus-within:border-brand-green/60 focus-within:ring-2 focus-within:ring-brand-green/15"
    >
      {/* Single-row IDE toolbar */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b bg-muted/35 px-2.5 py-1.5 text-xs">
        <div className="flex min-w-0 items-center gap-2">
          {(!isSemanticOnly || questionLanguage) && (
            <div className="relative shrink-0">
              <select
                aria-label="Ngôn ngữ lập trình"
                title={langMeta.shortHint}
                className="h-7 appearance-none rounded-md border border-border/80 bg-background pr-6 pl-2.5 text-xs font-semibold text-foreground outline-none transition-colors hover:border-foreground/30 focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
                value={language}
                disabled={disabled || readOnly || Boolean(questionLanguage)}
                onChange={e => { setLanguage(e.target.value as CodingLanguage); setSandboxOverride(true); }}
              >
                {languageOptions.filter(opt => questionLanguage === opt.value || !compiledCodingLanguages.includes(opt.value)).map(opt => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
              <ChevronDown
                size={13}
                aria-hidden="true"
                className="pointer-events-none absolute top-1/2 right-1.5 -translate-y-1/2 text-muted-foreground"
              />
            </div>
          )}

          {hasSchemaOrSamples ? (
            <button
              type="button"
              aria-expanded={showSamples}
              onClick={() => setShowSamples(prev => !prev)}
              className="inline-flex min-w-0 cursor-pointer items-center gap-1 truncate rounded-md bg-emerald-soft px-2 py-0.5 text-[11px] font-medium text-emerald-soft-text transition-colors hover:bg-emerald-soft"
              title={sampleCount > 0
                ? (codingSpec?.entry_point
                    ? `Xem ${sampleCount} ca thử mẫu · Hàm kỳ vọng: ${codingSpec.entry_point}()`
                    : `Xem ${sampleCount} ca thử mẫu`)
                : 'Xem lược đồ bảng mẫu (SQLite)'}
            >
              <span className="shrink-0">
                {sampleCount > 0
                  ? (hasSetupSql ? `${sampleCount} ca mẫu · Schema` : `${sampleCount} ca mẫu`)
                  : 'Schema bảng mẫu'}
              </span>
              {codingSpec?.entry_point && (
                <>
                  <span aria-hidden="true">·</span>
                  <code className="truncate font-mono text-[11px]">{codingSpec.entry_point}()</code>
                </>
              )}
              <ChevronDown
                size={12}
                aria-hidden="true"
                className={`shrink-0 transition-transform ${showSamples ? 'rotate-180' : ''}`}
              />
            </button>
          ) : isSemanticOnly ? (
            <Tooltip>
              <TooltipTrigger
                render={
                  <span
                    tabIndex={0}
                    className="inline-flex min-w-0 cursor-help items-center gap-1 truncate rounded-md bg-orange-soft px-2 py-0.5 text-[11px] font-semibold text-orange-soft-text outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                }
              >
                <span className="truncate">{semanticBadgeLabel} · Chấm ý tưởng</span>
                <Info size={12} aria-hidden="true" className="shrink-0 opacity-75" />
              </TooltipTrigger>
              <TooltipContent side="bottom" align="start" className="leading-relaxed">
                {nonSandboxLabel
                  ? `Lượt này không chạy test tự động cho ${nonSandboxLabel}. Nếu mã không chạy được, bạn cứ nộp bài — hệ thống sẽ chấm dựa trên ý tưởng và logic của bạn.`
                  : 'Lượt này sandbox SQLite không có bảng dữ liệu mẫu tạo sẵn. Bạn cứ viết truy vấn và nộp bài — hệ thống sẽ chấm theo logic SQL của bạn, hoặc bấm Dùng sandbox để tự tạo bảng bằng CREATE TABLE.'}
              </TooltipContent>
            </Tooltip>
          ) : (
            <Tooltip>
              <TooltipTrigger
                render={
                  <span
                    tabIndex={0}
                    className="inline-flex min-w-0 cursor-help items-center gap-1 truncate rounded-md bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                }
              >
                <span className="truncate">
                  {codingSpec?.entry_point ? `Hàm ${codingSpec.entry_point}() · Chấm ý tưởng` : 'Chấm ý tưởng'}
                </span>
                <Info size={12} aria-hidden="true" className="shrink-0 opacity-75" />
              </TooltipTrigger>
              <TooltipContent side="bottom" align="start" className="leading-relaxed">
                Bạn có thể chạy thử tự do để kiểm tra. Nếu mã không chạy được, cứ nộp bài — hệ thống sẽ chấm dựa trên ý tưởng và logic mã nguồn của bạn.
              </TooltipContent>
            </Tooltip>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {!readOnly && isSemanticOnly && canSwitchToSandbox && (
            <button
              type="button"
              disabled={disabled}
              title="Chuyển sang trình chạy thử Python / JavaScript / SQL"
              onClick={() => setSandboxOverride(true)}
              className="inline-flex h-7 cursor-pointer items-center gap-1 rounded-md border border-border/70 px-2 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:pointer-events-none disabled:opacity-50"
            >
              Dùng sandbox
            </button>
          )}
          {!readOnly && !isSemanticOnly && (
            <button
              type="button"
              aria-pressed={autocompleteOn}
              disabled={disabled}
              title={autocompleteOn ? 'Tắt gợi ý mã · Ctrl+Space để mở danh sách' : 'Bật gợi ý mã'}
              onClick={() => setAutocompleteOn(prev => !prev)}
              className={`inline-flex h-7 cursor-pointer items-center rounded-md border px-2 text-[11px] font-medium whitespace-nowrap transition-colors disabled:pointer-events-none disabled:opacity-50 ${
                autocompleteOn
                  ? 'border-brand-green/35 bg-brand-green/10 text-brand-green'
                  : 'border-transparent text-muted-foreground hover:bg-muted hover:text-foreground'
              }`}
            >
              Gợi ý mã
            </button>
          )}
          {codingSpec?.starter_code && !readOnly && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-[11px] text-muted-foreground hover:text-foreground"
              disabled={disabled || running}
              title="Khôi phục mã mẫu ban đầu"
              onClick={() => onChange(codingSpec.starter_code)}
            >
              <RotateCcw size={12} aria-hidden="true" />
              <span className="hidden sm:inline">Mã mẫu</span>
            </Button>
          )}
          {!readOnly && !isSemanticOnly && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 px-2.5 text-xs"
              disabled={disabled || running || !value.trim()}
              onClick={() => void handleRun()}
            >
              {running
                ? <LoaderCircle size={13} className="animate-spin" aria-hidden="true" />
                : <Play size={12} className="fill-current" aria-hidden="true" />}
              {running ? 'Đang chạy…' : 'Chạy thử'}
            </Button>
          )}
        </div>
      </div>

      {/* Collapsible sample test & SQL schema preview */}
      {showSamples && hasSchemaOrSamples && (
        <div className="max-h-36 shrink-0 space-y-1.5 overflow-y-auto border-b bg-muted/20 px-3 py-2 text-[11px]">
          {codingSpec?.setup_sql?.trim() && (
            <div className="rounded-md border border-border/70 bg-background px-2.5 py-1.5">
              <p className="font-semibold text-foreground">Lược đồ bảng mẫu (SQLite)</p>
              <pre className="mt-1 overflow-x-auto font-mono text-[11px] whitespace-pre-wrap text-muted-foreground">
                {codingSpec.setup_sql.trim()}
              </pre>
            </div>
          )}
          {(codingSpec?.sample_tests ?? []).map((sample, idx) => (
            <div key={`${sample.name}-${idx}`} className="rounded-md border border-border/70 bg-background px-2.5 py-1.5">
              <p className="font-semibold text-foreground">{sample.name}</p>
              <div className="mt-1 grid gap-1 font-mono text-muted-foreground sm:grid-cols-2">
                {sample.input_data && (
                  <span className="break-all">Đầu vào: <strong className="text-foreground">{sample.input_data}</strong></span>
                )}
                <span className="break-all">Kỳ vọng: <strong className="text-foreground">{sample.expected_output}</strong></span>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Main CodeMirror 6 surface */}
      <div
        className={`flex-1 overflow-auto ${
          hasConsole
            ? (compact ? 'min-h-24 max-h-40' : 'min-h-24')
            : (compact ? 'min-h-36 max-h-56' : 'min-h-44')
        }`}
      >
        <CodeMirror
          className="h-full"
          value={value}
          height="100%"
          minHeight={hasConsole ? '88px' : (compact ? '144px' : '176px')}
          theme="none"
          extensions={extensions}
          editable={!disabled && !readOnly}
          basicSetup={{
            lineNumbers: true,
            highlightActiveLine: true,
            autocompletion: false,
            foldGutter: false,
          }}
          onChange={onChange}
        />
      </div>

      {/* Docked collapsible console drawer */}
      {hasConsole && (
        <div
          role="status"
          className={`flex min-h-0 shrink-0 flex-col border-t bg-muted/25 text-xs ${compact ? '' : 'max-h-[55%]'}`}
        >
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border/60 px-3 py-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 font-semibold text-foreground">
                <Terminal size={13} className="text-muted-foreground" aria-hidden="true" />
                Kết quả chạy thử
              </span>
              {runResult && (
                <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] font-semibold text-muted-foreground uppercase">
                  {runResult.language}
                </span>
              )}
              {runResult && runResult.total > 0 && (
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  runResult.passed === runResult.total
                    ? 'bg-emerald-soft text-emerald-soft-text'
                    : 'bg-orange-soft text-orange-soft-text'
                }`}>
                  Đạt {runResult.passed}/{runResult.total} ca mẫu
                </span>
              )}
              {freeRunSuccess && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-soft px-2 py-0.5 text-[11px] font-semibold text-emerald-soft-text">
                  <CheckCircle2 size={11} aria-hidden="true" />
                  Chạy thành công
                </span>
              )}
            </div>
            <button
              type="button"
              aria-label="Đóng kết quả chạy thử"
              onClick={() => { setRunResult(null); setRunError(''); }}
              className="rounded p-0.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>

          <div className={`min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain px-3 py-2.5 ${compact ? 'max-h-52' : ''}`}>
            {runError && (
              <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 px-2.5 py-2 text-xs text-destructive">
                {runError}
              </p>
            )}
            {runResult?.environment_notice && (
              <p
                role="note"
                className="flex items-start gap-2 rounded-lg border border-orange-soft-border bg-orange-soft px-2.5 py-2 text-xs leading-relaxed text-orange-soft-text"
              >
                <Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                <span>{runResult.environment_notice}</span>
              </p>
            )}
            {runResult?.compile_error && (
              <pre className="overflow-x-auto rounded-lg bg-destructive/10 p-2 font-mono text-[11px] whitespace-pre-wrap text-destructive">
                {runResult.compile_error}
              </pre>
            )}
            {freeRunSuccess && (
              (runResult?.stdout ?? '').trim() ? (
                <pre className="overflow-x-auto rounded-lg bg-elevated px-3 py-2 font-mono text-[11px] whitespace-pre-wrap text-text-primary">
                  {(runResult?.stdout ?? '').trim()}
                </pre>
              ) : (
                <p className="text-[11px] text-muted-foreground">
                  Mã thực thi không có lỗi và không in ra stdout (thêm <code className="rounded bg-muted px-1 py-0.5 font-mono text-foreground">print(...)</code> nếu muốn xem giá trị trả về khi chạy tự do).
                </p>
              )
            )}
            {(runResult?.results ?? []).length > 0 && (
              <ul className="space-y-1.5">
                {(runResult?.results ?? []).map(item => {
                  const sampleInput = codingSpec?.sample_tests?.find(s => s.name === item.name)?.input_data;
                  return (
                    <li key={item.name} className="rounded-lg border bg-background px-2.5 py-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1.5 font-medium">
                          {item.passed
                            ? <CheckCircle2 size={13} className="text-emerald-soft-text" aria-hidden="true" />
                            : <XCircle size={13} className="text-destructive" aria-hidden="true" />}
                          {item.name}
                        </span>
                        <span className="tabular-nums text-[11px] text-muted-foreground">{item.elapsed_ms} ms</span>
                      </div>
                      {sampleInput && (
                        <p className="mt-1 font-mono text-[11px] break-all text-muted-foreground">
                          Đầu vào: <strong className="text-foreground">{sampleInput}</strong>
                        </p>
                      )}
                      {item.error ? (
                        <p className="mt-1 font-mono text-[11px] break-words text-destructive">{item.error}</p>
                      ) : !item.passed ? (
                        <div className="mt-1 grid gap-1 font-mono text-[11px] text-muted-foreground sm:grid-cols-2">
                          <span>Thực tế: <strong className="text-foreground">{item.actual_output || '(rỗng)'}</strong></span>
                          <span>Kỳ vọng: <strong className="text-foreground">{item.expected_output}</strong></span>
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

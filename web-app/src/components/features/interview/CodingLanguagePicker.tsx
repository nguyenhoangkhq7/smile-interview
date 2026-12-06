'use client';

import { useId, useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogTitle } from '@/components/ui/dialog';
import { codingLanguageLabels, type CodingLanguage } from '@/services/evidenceInterview';

interface CodingLanguagePickerProps {
  options: readonly CodingLanguage[];
  busy: boolean;
  error: string;
  inDialog?: boolean;
  onSelect: (language: CodingLanguage) => void;
  onStop: () => void;
}

export function CodingLanguagePicker({ options, busy, error, inDialog = false, onSelect, onStop }: CodingLanguagePickerProps) {
  const [language, setLanguage] = useState<CodingLanguage | ''>('');
  const selectId = useId();
  const Title = inDialog ? DialogTitle : 'h2';
  return (
    <form className={inDialog ? 'space-y-4' : 'mx-auto max-w-lg space-y-4 rounded-2xl border bg-card p-5 sm:p-6'} onSubmit={event => {
      event.preventDefault();
      if (language && !busy) onSelect(language);
    }}>
      <Title className="text-lg font-semibold">Chọn ngôn ngữ cho câu thuật toán</Title>
      <div className="space-y-2">
        <label htmlFor={selectId} className="block text-sm font-medium">Ngôn ngữ lập trình</label>
        <select id={selectId} value={language} disabled={busy}
          onChange={event => setLanguage(options.find(option => option === event.target.value) ?? '')}
          className="min-h-10 w-full rounded-md border border-input bg-background px-3 text-sm">
          <option value="" disabled>Chọn ngôn ngữ</option>
          {options.map(option => <option key={option} value={option}>{codingLanguageLabels[option]}</option>)}
        </select>
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button type="button" variant="outline" disabled={busy} onClick={onStop}>Kết thúc phiên</Button>
        <Button type="submit" disabled={!language || busy}>{busy ? 'Đang tạo câu hỏi…' : 'Tạo câu hỏi'}</Button>
      </div>
    </form>
  );
}

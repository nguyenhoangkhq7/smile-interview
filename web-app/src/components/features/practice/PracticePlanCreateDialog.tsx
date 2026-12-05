'use client';

import { useRef, useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import { isAxiosError } from 'axios';
import { Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogClose, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { studyPlans } from '@/services/studyPlans';

export function PracticePlanCreateDialog() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const submitting = useRef(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    const form = new FormData(event.currentTarget);
    const title = String(form.get('title') ?? '').trim();
    const jdText = String(form.get('jdText') ?? '').trim();
    if (jdText.length < 20) {
      setError('Hãy nhập ít nhất 20 ký tự mô tả công việc hoặc kỹ năng yêu cầu.');
      return;
    }

    submitting.current = true;
    setPending(true);
    setError('');
    try {
      const { id } = await studyPlans.createFromJd({ title, jdText });
      setOpen(false);
      router.push(`/practice/${id}`);
    } catch (error) {
      const message = isAxiosError<{ message?: string }>(error) ? error.response?.data?.message : undefined;
      setError(message || 'Không tạo được kế hoạch. Vui lòng thử lại.');
    } finally {
      submitting.current = false;
      setPending(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(nextOpen) => {
      if (submitting.current) return;
      setError('');
      setOpen(nextOpen);
    }}>
      <DialogTrigger render={<Button type="button" className="w-fit shrink-0 bg-(--practice-primary) hover:bg-(--practice-primary-hover)" />}>
        <Plus aria-hidden="true" /> Tạo kế hoạch từ JD
      </DialogTrigger>
      <DialogContent showCloseButton={false} className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="text-lg font-semibold">Tạo kế hoạch từ JD</DialogTitle>
        </DialogHeader>
        <form onSubmit={submit} aria-busy={pending} className="space-y-4">
          <fieldset disabled={pending} className="space-y-4">
            <label className="grid gap-1.5 font-medium">
              Mô tả công việc (JD)
              <Textarea name="jdText" required minLength={20} maxLength={30000} rows={7}
                className="max-h-[42dvh] resize-y field-sizing-fixed font-normal"
                placeholder="Dán nội dung JD, gồm phần mô tả công việc và kỹ năng yêu cầu." />
            </label>
            <label className="grid gap-1.5 font-medium">
              <span>Tên kế hoạch <span className="font-normal text-muted-foreground">(tùy chọn)</span></span>
              <Input name="title" maxLength={200} className="font-normal" />
            </label>
          </fieldset>
          {error && <p role="alert" className="text-destructive">{error}</p>}
          <div className="flex justify-end gap-2">
            <DialogClose render={<Button type="button" variant="outline" disabled={pending} />}>Hủy</DialogClose>
            <Button type="submit" disabled={pending}>{pending ? 'Đang phân tích JD…' : 'Tạo kế hoạch'}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

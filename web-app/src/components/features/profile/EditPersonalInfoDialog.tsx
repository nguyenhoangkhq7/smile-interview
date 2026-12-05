'use client';

import { useId } from 'react';
import { LoaderCircle, PencilLine } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { usePersonalInfoEdit } from '@/hooks/usePersonalInfoEdit';
import type { User } from '@/store/authStore';

interface EditPersonalInfoDialogProps {
  user: User;
  onUserUpdated: (partial: Partial<User>) => void;
}

export function EditPersonalInfoDialog({ user, onUserUpdated }: EditPersonalInfoDialogProps) {
  const edit = usePersonalInfoEdit(user, onUserUpdated);
  const id = useId();

  return (
    <Dialog open={edit.open} onOpenChange={edit.handleOpenChange}>
      <DialogTrigger render={<Button type="button" variant="outline" className="h-9 px-3" />}>
        <PencilLine aria-hidden="true" />
        Chỉnh sửa
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-md" showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>Chỉnh sửa thông tin cá nhân</DialogTitle>
          <DialogDescription>Cập nhật họ tên hoặc số điện thoại của bạn.</DialogDescription>
        </DialogHeader>
        <form onSubmit={edit.handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor={`${id}-name`} className="block font-medium">Họ và tên</label>
            <Input id={`${id}-name`} autoComplete="name" required maxLength={120} disabled={edit.saving}
              value={edit.fullName} onChange={(event) => edit.setFullName(event.target.value)}
              placeholder="Nhập họ và tên" className="h-10" />
          </div>
          <div className="space-y-1.5">
            <label htmlFor={`${id}-phone`} className="block font-medium">Số điện thoại <span className="font-normal text-muted-foreground">(không bắt buộc)</span></label>
            <Input id={`${id}-phone`} type="tel" autoComplete="tel" maxLength={50} disabled={edit.saving}
              value={edit.phone} onChange={(event) => edit.setPhone(event.target.value)}
              placeholder="Nhập số điện thoại" className="h-10" />
          </div>
          {edit.error && <p role="alert" className="text-sm text-destructive">{edit.error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" disabled={edit.saving} onClick={() => edit.handleOpenChange(false)}>Hủy</Button>
            <Button type="submit" disabled={edit.saving}>
              {edit.saving && <LoaderCircle className="motion-safe:animate-spin" aria-hidden="true" />}
              {edit.saving ? 'Đang lưu…' : 'Lưu thay đổi'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

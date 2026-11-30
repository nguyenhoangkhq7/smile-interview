import { History, Search } from 'lucide-react';

export function EmptyHistory({ filtered }: { filtered: boolean }) {
  const Icon = filtered ? Search : History;
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-12 text-center">
      <Icon size={24} aria-hidden="true" className="mb-1 text-muted-foreground" />
      <p className="text-sm font-semibold">{filtered ? 'Không tìm thấy phiên phù hợp' : 'Chưa có phiên phỏng vấn'}</p>
      <p className="text-sm text-muted-foreground">{filtered
        ? 'Thử từ khóa khác hoặc xóa bộ lọc để xem lại danh sách.'
        : 'Các phiên luyện tập của bạn sẽ xuất hiện ở đây.'}</p>
    </div>
  );
}

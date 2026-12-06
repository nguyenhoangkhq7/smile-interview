# Hợp đồng Design System

Chuẩn tham chiếu là Kanban **Ôn tập** tại `/practice/[planId]`. Áp dụng cùng thứ bậc thị giác và trạng thái tương tác ở Light Mode và Dark Mode. Giữ nguyên luồng thao tác, phân quyền, API và cấu trúc dữ liệu.

## Nguồn token

[src/globals.css](src/globals.css) lưu giá trị gốc ở `:root` (Light) và `.dark` trong `@media screen` (Dark). Dark kế thừa những token có cùng giá trị ở hai theme. `@theme inline` ánh xạ token sang tiện ích Tailwind. CSS Module có thể dùng bí danh cục bộ nếu giá trị được lấy từ token gốc.

Trong TSX dùng lớp semantic như `bg-canvas`, `bg-card-nested`, `border-border-subtle` và `text-text-secondary`. Trong CSS và các thuộc tính SVG dùng `var(--tên-token)`.

### Nền, viền và chữ

| Token | Light | Dark |
| --- | --- | --- |
| `--bg-canvas` | `#F7F7F8` | `#09090B` |
| `--bg-surface` | `#FFFFFF` | `#121215` |
| `--bg-recessed` | `#F1F1F4` | `#101013` |
| `--bg-card-nested` | `#FFFFFF` | `#1B1B20` |
| `--bg-input` | `#F1F1F4` | `#1B1B20` |
| `--bg-control` | `#FFFFFF` | `#1B1B20` |
| `--bg-control-hover` | `#F4F4F5` | `#27272A` |
| `--bg-segmented-track` | `#EFEFF2` | `#101013` |
| `--bg-segmented-active` | `#FFFFFF` | `#1B1B20` |
| `--bg-elevated` | `#FFFFFF` | `#1B1B20` |
| `--bg-elevated-hover` | `#F4F4F5` | `#27272A` |
| `--border-subtle` | `#E4E4E7` | `rgba(255, 255, 255, 0.08)` |
| `--border-control` | `#D4D4D8` | `rgba(255, 255, 255, 0.14)` |
| `--border-strong` | `#D4D4D8` | `rgba(255, 255, 255, 0.16)` |
| `--border-dropzone` | `#D4D4D8` | `rgba(255, 255, 255, 0.12)` |
| `--border-segmented-active` | `transparent` | `rgba(255, 255, 255, 0.10)` |
| `--text-primary` | `#18181B` | `#F4F4F5` |
| `--text-secondary` | `#52525B` | `#A1A1AA` |
| `--text-muted` | `#71717A` | `#7E7E8A` |

Skeleton dùng `--bg-skeleton`, ánh xạ sang `--border-subtle` ở Light và `--bg-control-hover` ở Dark. Chỉ chạy hiệu ứng pulse khi người dùng cho phép chuyển động.

### Thương hiệu và trạng thái

| Token | Light | Dark |
| --- | --- | --- |
| `--brand-emerald` | `#047857` | `#10B981` |
| `--brand-emerald-hover` | `#065F46` | `#34D399` |
| `--brand-emerald-pressed` | `#064E3B` | `#059669` |
| `--brand-emerald-ink` | `#FFFFFF` | `#052E16` |
| `--brand-emerald-text` | `#047857` | `#34D399` |
| `--brand-emerald-soft-bg` | `#ECFDF5` | `rgba(16, 185, 129, 0.12)` |
| `--brand-emerald-soft-border` | `#A7F3D0` | `rgba(52, 211, 153, 0.28)` |
| `--brand-emerald-soft-text` | `#047857` | `#34D399` |
| `--brand-orange-accent` | `#EA580C` | `#FB923C` |
| `--brand-orange-soft-bg` | `#FFF7ED` | `rgba(249, 115, 22, 0.14)` |
| `--brand-orange-soft-hover` | `#FFEDD5` | `rgba(249, 115, 22, 0.22)` |
| `--brand-orange-soft-border` | `#FED7AA` | `rgba(251, 146, 60, 0.32)` |
| `--brand-orange-soft-text` | `#C2410C` | `#FDBA74` |
| `--tertiary-foreground` | `#FFFFFF` | `#2A1200` |
| `--tertiary-hover` | `#C2410C` | `#FDBA74` |
| `--tertiary-pressed` | `#9A3412` | `#F97316` |
| `--status-info-text` | `#2563EB` | `#60A5FA` |
| `--destructive-text` | `#DC2626` | `#F87171` |
| `--destructive-soft-bg` | `#FEF2F2` | `rgba(239, 68, 68, 0.12)` |

| Bí danh dùng chung | Vai trò gốc theo cùng thứ tự |
| --- | --- |
| `--background`, `--foreground` | `--bg-canvas`, `--text-primary` |
| `--card`, `--card-foreground` | `--bg-surface`, `--text-primary` |
| `--popover`, `--popover-foreground` | `--bg-surface`, `--text-primary` |
| `--secondary`, `--secondary-foreground` | `--bg-control`, `--text-primary` |
| `--muted`, `--muted-foreground` | `--bg-recessed`, `--text-secondary` |
| `--primary`, `--primary-foreground`, `--primary-hover`, `--primary-pressed` | `--brand-emerald`, `--brand-emerald-ink`, `--brand-emerald-hover`, `--brand-emerald-pressed` |
| `--accent`, `--accent-foreground` | `--brand-emerald-soft-bg`, `--brand-emerald-soft-text` |
| `--tertiary`, `--tertiary-container`, `--tertiary-container-foreground` | `--brand-orange-accent`, `--brand-orange-soft-bg`, `--brand-orange-soft-text` |
| `--destructive`, `--border`, `--input`, `--ring` | `--destructive-text`, `--border-subtle`, `--border-strong`, `--brand-emerald-text` |

## Tỷ lệ 85–10–5

- **Khoảng 85% Neutral.** Dùng zinc/charcoal trung tính cho canvas, nền khối nội dung, cột Kanban, card, viền và phần lớn chữ ở cả hai theme.
- **Tối đa 10% Green.** Dành emerald cho Primary CTA, focus, trạng thái thành công và điểm tương tác cần ưu tiên như vị trí thả thẻ đang hoạt động.
- **Tối đa 5% Orange.** Dùng trên nền trung tính để nhấn cảnh báo, việc cần xem lại hoặc điểm dữ liệu có ý nghĩa. Giữ nhãn hoặc biểu tượng đi cùng tín hiệu màu khi màu biểu thị trạng thái.

## Nút bấm và trạng thái

- Mỗi trang có tối đa **một Primary CTA** nổi bật ở một thời điểm. Dùng `--primary` và `--primary-foreground`. Hover dùng `--primary-hover`, nhấn dùng `--primary-pressed`. Trong hộp thoại đang mở, áp dụng cùng nguyên tắc cho hành động chính của hộp thoại.
- Secondary và Outline dùng `--bg-control`, `--border-control` và `--text-primary`. Hover dùng `--bg-control-hover`, có thể tăng viền lên `--border-strong`. Ghost dùng nền trong suốt và `--text-secondary`, chuyển sang `--text-primary` khi hover.
- Cam dành cho vai trò Tertiary và điểm nhấn. Hành động nguy hiểm dùng `--destructive` và `--destructive-soft-bg`.
- `focus-visible` dùng viền/ring thương hiệu `--ring` dày 2 px, mặc định cách 2 px. Disabled dùng trạng thái ngữ nghĩa `disabled` hoặc `aria-disabled` theo component, giảm độ đậm và vô hiệu hóa tương tác. Trạng thái nhấn, mở, được chọn và lỗi phải thể hiện rõ bằng token tương ứng.

## Segmented Control

Track trung tính dùng `--bg-segmented-track`, viền `--border-subtle`, đệm 3 px. Mỗi segment cao tối thiểu 32 px theo mẫu Kanban. Mục thường dùng `--text-secondary` và weight 400. Hover giữ nền trong suốt và nâng chữ lên `--text-primary`.

Mục đang chọn dùng `--bg-segmented-active`, `--border-segmented-active`, `--shadow-segmented-active` và `--text-primary` weight 500. Viền của mục đang chọn trong suốt ở Light và sáng nhẹ ở Dark. Dùng `aria-pressed` cho nhóm chuyển chế độ và cơ chế chọn/điều hướng bàn phím của Tabs cho nhóm điều khiển panel.

## Empty State nét đứt

Mẫu cột Kanban dùng `rounded-lg border border-dashed border-border-dropzone px-3 py-5 text-center text-xs text-text-muted` trên nền cột trung tính. Nội dung ngắn và đúng trạng thái, ví dụ chưa có đầu việc, bộ lọc không có kết quả hoặc có thể thả thẻ vào đây. Hành động bổ sung chỉ hiển thị khi có bước tiếp theo. Vị trí thả đang hoạt động dùng `--brand-emerald-soft-bg` và `--brand-emerald-soft-border`.

## Elevation

| Token | Light | Dark |
| --- | --- | --- |
| `--shadow-nested` | `0 1px 2px rgba(0, 0, 0, 0.05)` | `none` |
| `--shadow-segmented-active` | `0 1px 2px rgba(0, 0, 0, 0.06)` | `0 1px 2px rgba(0, 0, 0, 0.35)` |
| `--shadow-floating` | `0 12px 32px rgba(24, 24, 27, 0.10)` | `0 18px 40px rgba(0, 0, 0, 0.55)` |
| `--overlay-scrim` | `rgba(24, 24, 27, 0.35)` | `rgba(0, 0, 0, 0.65)` |
| `--scrollbar-thumb` | `rgba(24, 24, 27, 0.16)` | `rgba(255, 255, 255, 0.14)` |
| `--scrollbar-thumb-hover` | `rgba(24, 24, 27, 0.28)` | `rgba(255, 255, 255, 0.24)` |

- **Canvas → vùng lõm → card.** Cột dùng `--bg-recessed`, viền `--border-subtle`. Thẻ trong cột dùng `--bg-card-nested`, viền nhẹ và `--shadow-nested`. Hover tăng độ rõ của viền. Dark tạo chiều sâu bằng độ sáng của từng lớp nền và viền.
- **Lớp nổi.** Dialog, menu và popover dùng nền semantic và `--shadow-floating`. Lớp che của modal dùng `--overlay-scrim`.

## Biểu đồ và media

- Gridline, chữ trục, series, điểm, gradient và Tooltip của biểu đồ đọc CSS variables theo theme. SVG dùng các vai trò `--chart-grid`, `--chart-axis` và `--chart-series-*`. Tooltip dùng `chart-tooltip` với nền, chữ, viền và bóng của lớp nổi. Với Canvas, đọc giá trị đã resolve từ CSS và vẽ lại khi đổi theme. Giữ nguyên dữ liệu và công thức tổng hợp.
- Khung media/video trong phòng phỏng vấn dùng `--bg-interview-media` bằng `#121215` ở cả hai theme. Chữ và điều khiển bên ngoài khung theo theme chung. Chữ trên khung và CTA dùng foreground semantic tương ứng.

# Kiểm kê màu frontend và kế hoạch triển khai

Phạm vi giao diện là `src` và mã trong `public`. Bảng đường cơ sở ghi lại kết quả sau khi gom token ở Giai đoạn 1, kèm hai fixture kiểm thử để tham chiếu. Các route và component HR đã xóa nằm ngoài phạm vi.

## Đường cơ sở trước Giai đoạn 4

| Tiêu chí | Tệp | Dòng khớp |
| --- | ---: | ---: |
| Lớp nền/viền và các lớp tương ứng thuộc `emerald`, `teal`, `green` mức 800–999 | 13 | 25 |
| Màu hex, RGB/RGBA và các hàm màu tương đương trong TSX/JSX | 58 | 668 |
| `text-white` hoặc `bg-black` | 14 | 23 |
| Màu trực tiếp trong CSS, TS, JS và MJS, bổ sung cho audit TSX/JSX | 19 | 414 |

Có **78 tệp mã giao diện** và **2 tệp kiểm thử** khớp ít nhất một tiêu chí. Một tệp hoặc một dòng có thể khớp nhiều tiêu chí. Cột Trắng/đen ghi toàn bộ kết quả tìm kiếm để kiểm tra ngữ cảnh. Có một dòng thuộc nút mặc định “Chạy thử” trong trình soạn thảo. Các kết quả ở backdrop, avatar tài khoản, hội thoại, drawer, nút hủy/xóa và điều khiển phục hồi giọng nói nằm ngoài khung video hoặc vai trò Primary. Chuẩn khi triển khai là dùng foreground semantic và `--overlay-scrim` để các trường hợp này cũng qua được phép quét.

## Kế hoạch Batch

| Batch | Màn hình còn hiện diện | Trọng tâm nghiệm thu |
| --- | --- | --- |
| **A** | Layout gốc và layout Quản trị dùng chung, Trang chủ `/`, `/login`, `/register`, `/setup-password`, điều hướng, bộ chọn theme, modal dùng chung, trình xem PDF dùng chung và toast | Phân cấp CTA, navigation và theme picker, Auth ở hai theme, trạng thái modal/toast, focus bàn phím. |
| **B** | Tab Chính sách AI và phần cấu hình bộ vòng phỏng vấn hiện có trong `/admin` | Danh sách cấu hình, tab, biểu mẫu, xác nhận và trạng thái tải/lỗi. Các màn hình từng thuộc `/hr` và quản lý Luyện ngay đã xóa. |
| **C** | `/applications`, chi tiết, tài liệu và thùng rác hồ sơ, `/profile`, `/history`, chuẩn bị CV/JD ở `/interview/new`, phần chọn bộ vòng trước khi vào phòng và xem kết quả phiên | Hồ sơ, CV/JD và biểu đồ năng lực. Kiểm tra gridline, trục, series, điểm và Tooltip theo CSS variables, kể cả khi đổi theme lúc biểu đồ đang mở. |
| **D** | Phòng `/interview/session/[id]` (văn bản, giọng nói, editor và các modal của phiên), các màn Quản trị còn lại, `/admin/documents` và phần còn sót lại ở Ôn tập (Mind Map, hiệu ứng, xuất PNG) | Dùng `--bg-interview-media` (`#121215`) cho khung video ở cả hai theme. Chữ và điều khiển ngoài khung theo theme chung. Áp dụng cùng chuẩn biểu đồ cho dashboard Quản trị. Giữ giao diện Kanban làm mốc đối chiếu. |

## Checklist nghiệm thu từng Batch

- Quét lại cả thư mục màn hình, component, CSS Module và helper hiển thị thuộc Batch sau khi sửa. Đạt **0 dòng khớp** ở cả ba quy tắc, gồm các dạng màu trực tiếp trong CSS/TS/JS được kiểm tra bổ sung.
- Soát Light và Dark, kể cả chuyển theme trên màn hình đang mở. Kiểm tra một Primary CTA, màu trung tính, accent đúng vai trò, empty state nét đứt và elevation theo hợp đồng.
- Kiểm tra hover, nhấn, focus bàn phím, disabled, loading, empty và lỗi ở các luồng có những trạng thái đó.
- Kiểm tra lại hành động, điều hướng, dữ liệu hiển thị và quyền như trước. Áp dụng thêm các kiểm tra biểu đồ và media đã ghi trong bảng.
- Báo cáo phạm vi thử, kết quả quét và các mục còn vướng trước khi chuyển Batch.

## Kết quả Giai đoạn 4

| Batch | Xanh rêu | Màu trực tiếp | Trắng/đen | Hạng mục đã xử lý |
| --- | ---: | ---: | ---: | --- |
| A | 0 | 0 | 0 | Trang chủ, Auth, layout, toast và trình xem PDF dùng chung |
| B | 0 | 0 | 0 | Chính sách AI và mẫu vòng phỏng vấn trong Quản trị |
| C | 0 | 0 | 0 | Hồ sơ, CV/JD, lịch sử, kết quả và biểu đồ năng lực |
| D | 0 | 0 | 0 | Phòng AI, các màn Quản trị, biểu đồ dashboard và phần phụ Ôn tập |

Quét gộp mã giao diện trong `src` và `public` cũng đạt 0 ở cả ba quy tắc. Các stylesheet cũ của lịch sử, bước tạo phiên và phòng phỏng vấn được bỏ sau khi xác nhận đã hết nơi import.

## Lệnh quét lại

Chạy từ `web-app` với PowerShell và `rg`. Giữ `$auditScope = @('src', 'public')` để quét toàn bộ mã giao diện. Khi nghiệm thu, điền các đường dẫn thuộc Batch, gồm cả tệp mới. `rg` trả mã 1 khi không có dòng khớp, và mã lớn hơn 1 khi lệnh gặp lỗi.

```powershell
$auditScope = @('src', 'public')
$auditGlobs = @(
  '-g', '*.{ts,tsx,js,jsx,mjs,cjs,css,scss,sass,less,html,svg,mdx}',
  '-g', '!*.d.ts', '-g', '!src/globals.css', '-g', '!node_modules/**',
  '-g', '!.next/**', '-g', '!build/**', '-g', '!dist/**', '-g', '!coverage/**'
)
$auditRules = [ordered]@{
  'Xanh rêu'   = '(?<![\w-])(?:bg|border(?:-[trblxyse])?|from|via|to|ring(?:-offset)?|outline|divide(?:-[xy])?)-(?:emerald|teal|green)-[89][0-9]{2}\b'
  'Màu trực tiếp' = '(?i)(?<![\w#])#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{4}|[0-9a-f]{3})(?![\w-])|(?<![a-z0-9-])(?:rgba?|hsla?|oklch|oklab|lch|lab|hwb)\(\s*[+.-]?[0-9]'
  'Trắng/đen' = '(?<![\w-])(?:text-white|bg-black)(?![\w-])'
}
foreach ($rule in $auditRules.GetEnumerator()) {
  $matchesByFile = @(rg --hidden --pcre2 --count --sort path @auditGlobs -e $rule.Value @auditScope)
  if ($LASTEXITCODE -gt 1) { throw "Không chạy được phép quét $($rule.Key)" }
  $matchesByFile
  Write-Output "$($rule.Key) — $($matchesByFile.Count) tệp"
}
```

Đổi `--count` thành `--line-number` để lấy số dòng và nội dung khớp. Khi xem riêng kết quả TSX/JSX, thay glob đầu tiên bằng `*.{tsx,jsx}`. Phép quét cơ học này tìm ba nhóm lỗi đã nêu. Checklist theo theme vẫn cần soát các class màu khác như `bg-white` và các nhánh trạng thái mà biểu thức chính quy không xác định được.

## Tệp khớp trong đường cơ sở

Các cột số là số dòng khớp. “Màu trực tiếp” bao gồm phần kiểm kê bổ sung ngoài TSX/JSX.

### Batch A (14 tệp)

| Tệp | Xanh rêu | Màu trực tiếp | Trắng/đen |
| --- | ---: | ---: | ---: |
| [`src/app/(main)/login/login.module.css`](src/app/%28main%29/login/login.module.css) | — | 1 | — |
| [`src/app/(main)/login/page.tsx`](src/app/%28main%29/login/page.tsx) | — | 3 | — |
| [`src/app/(main)/register/page.tsx`](src/app/%28main%29/register/page.tsx) | — | 6 | — |
| [`src/app/(main)/register/register.module.css`](src/app/%28main%29/register/register.module.css) | — | 1 | — |
| [`src/components/common/PdfViewerModal.tsx`](src/components/common/PdfViewerModal.tsx) | — | 38 | — |
| [`src/components/features/admin/layout/admin-theme.module.css`](src/components/features/admin/layout/admin-theme.module.css) | — | 8 | — |
| [`src/components/features/admin/layout/AdminBreadcrumbBar.tsx`](src/components/features/admin/layout/AdminBreadcrumbBar.tsx) | — | 6 | — |
| [`src/components/features/home/ComparisonSection.tsx`](src/components/features/home/ComparisonSection.tsx) | 2 | 5 | — |
| [`src/components/features/home/FeatureMockPanels.tsx`](src/components/features/home/FeatureMockPanels.tsx) | 8 | 22 | — |
| [`src/components/features/home/FeaturesSection.tsx`](src/components/features/home/FeaturesSection.tsx) | — | 1 | — |
| [`src/components/features/home/HeroSection.tsx`](src/components/features/home/HeroSection.tsx) | — | 1 | — |
| [`src/components/features/home/homeData.ts`](src/components/features/home/homeData.ts) | 3 | 2 | — |
| [`src/components/features/home/StepsSection.tsx`](src/components/features/home/StepsSection.tsx) | 1 | 4 | — |
| [`src/components/layout/ThemePicker/pixel-office.js`](src/components/layout/ThemePicker/pixel-office.js) | — | 18 | — |

### Batch B (7 tệp)

| Tệp | Xanh rêu | Màu trực tiếp | Trắng/đen |
| --- | ---: | ---: | ---: |
| [`src/components/features/admin/ai-policy/AdaptivePolicyForm.tsx`](src/components/features/admin/ai-policy/AdaptivePolicyForm.tsx) | — | 67 | — |
| [`src/components/features/admin/ai-policy/AiModelsForm.tsx`](src/components/features/admin/ai-policy/AiModelsForm.tsx) | 1 | 18 | — |
| [`src/components/features/admin/ai-policy/AiPolicyHeader.tsx`](src/components/features/admin/ai-policy/AiPolicyHeader.tsx) | — | 3 | — |
| [`src/components/features/admin/ai-policy/AiPolicyView.tsx`](src/components/features/admin/ai-policy/AiPolicyView.tsx) | — | 5 | — |
| [`src/components/features/admin/ai-policy/ApiKeyPasskeyModal.tsx`](src/components/features/admin/ai-policy/ApiKeyPasskeyModal.tsx) | — | 19 | 1 |
| [`src/components/features/admin/ai-policy/InterviewPresetsSection.tsx`](src/components/features/admin/ai-policy/InterviewPresetsSection.tsx) | — | 13 | — |
| [`src/components/features/admin/ai-policy/ServiceHealthGrid.tsx`](src/components/features/admin/ai-policy/ServiceHealthGrid.tsx) | — | 6 | — |

### Batch C (6 tệp)

| Tệp | Xanh rêu | Màu trực tiếp | Trắng/đen |
| --- | ---: | ---: | ---: |
| `src/app/(main)/history/history.module.css` (đã bỏ) | — | 52 | — |
| `src/app/(main)/interview/new/new.module.css` (đã bỏ) | — | 106 | — |
| [`src/components/features/applications/application-folder-card.module.css`](src/components/features/applications/application-folder-card.module.css) | — | 9 | — |
| [`src/components/features/applications/CandidateCvJdSummary.tsx`](src/components/features/applications/CandidateCvJdSummary.tsx) | 1 | — | — |
| [`src/components/features/applications/CompetencyProgressTimeline.tsx`](src/components/features/applications/CompetencyProgressTimeline.tsx) | — | 3 | — |
| [`src/components/features/applications/eligibility/EligibilityPanel.tsx`](src/components/features/applications/eligibility/EligibilityPanel.tsx) | 1 | — | — |

### Batch D (51 tệp)

| Tệp | Xanh rêu | Màu trực tiếp | Trắng/đen |
| --- | ---: | ---: | ---: |
| `src/app/interview/session/[id]/session.module.css` (đã bỏ) | — | 75 | — |
| [`src/components/features/admin/audit-logs/auditDisplay.ts`](src/components/features/admin/audit-logs/auditDisplay.ts) | — | 1 | — |
| [`src/components/features/admin/audit-logs/AuditLogDetailDrawer.tsx`](src/components/features/admin/audit-logs/AuditLogDetailDrawer.tsx) | — | 17 | — |
| [`src/components/features/admin/audit-logs/AuditLogsFilterBar.tsx`](src/components/features/admin/audit-logs/AuditLogsFilterBar.tsx) | — | 14 | — |
| [`src/components/features/admin/audit-logs/AuditLogsHeader.tsx`](src/components/features/admin/audit-logs/AuditLogsHeader.tsx) | — | 10 | — |
| [`src/components/features/admin/audit-logs/AuditLogsTable.tsx`](src/components/features/admin/audit-logs/AuditLogsTable.tsx) | — | 24 | 1 |
| [`src/components/features/admin/dashboard/AdminDashboardView.tsx`](src/components/features/admin/dashboard/AdminDashboardView.tsx) | — | 1 | — |
| [`src/components/features/admin/dashboard/AdminOverviewPanel.tsx`](src/components/features/admin/dashboard/AdminOverviewPanel.tsx) | — | 2 | — |
| [`src/components/features/admin/dashboard/AiEvaluationV2Section.tsx`](src/components/features/admin/dashboard/AiEvaluationV2Section.tsx) | — | 13 | — |
| [`src/components/features/admin/dashboard/DashboardHeader.tsx`](src/components/features/admin/dashboard/DashboardHeader.tsx) | — | 5 | — |
| [`src/components/features/admin/dashboard/KpiGrid.tsx`](src/components/features/admin/dashboard/KpiGrid.tsx) | — | 17 | — |
| [`src/components/features/admin/dashboard/MethodTerminationCard.tsx`](src/components/features/admin/dashboard/MethodTerminationCard.tsx) | — | 12 | — |
| [`src/components/features/admin/dashboard/SkillGapInsightsSection.tsx`](src/components/features/admin/dashboard/SkillGapInsightsSection.tsx) | — | 12 | — |
| [`src/components/features/admin/dashboard/VolumeTelemetryChart.tsx`](src/components/features/admin/dashboard/VolumeTelemetryChart.tsx) | — | 17 | — |
| [`src/components/features/admin/queue-storage/QueueFilterActionBar.tsx`](src/components/features/admin/queue-storage/QueueFilterActionBar.tsx) | — | 6 | 1 |
| [`src/components/features/admin/queue-storage/QueueJobDetailDialog.tsx`](src/components/features/admin/queue-storage/QueueJobDetailDialog.tsx) | — | 1 | 1 |
| [`src/components/features/admin/queue-storage/QueueKpiBento.tsx`](src/components/features/admin/queue-storage/QueueKpiBento.tsx) | 1 | 6 | — |
| [`src/components/features/admin/queue-storage/QueueStorageHeader.tsx`](src/components/features/admin/queue-storage/QueueStorageHeader.tsx) | — | 2 | — |
| [`src/components/features/admin/queue-storage/QueueStorageView.tsx`](src/components/features/admin/queue-storage/QueueStorageView.tsx) | — | 2 | 2 |
| [`src/components/features/admin/queue-storage/SkillGapQueueTable.tsx`](src/components/features/admin/queue-storage/SkillGapQueueTable.tsx) | 1 | 20 | — |
| [`src/components/features/admin/queue-storage/StorageAllocationSection.tsx`](src/components/features/admin/queue-storage/StorageAllocationSection.tsx) | — | 15 | 1 |
| [`src/components/features/admin/reports/AdminReportsView.tsx`](src/components/features/admin/reports/AdminReportsView.tsx) | 3 | 95 | — |
| [`src/components/features/admin/reports/printAdminReport.ts`](src/components/features/admin/reports/printAdminReport.ts) | — | 8 | — |
| [`src/components/features/admin/sessions/AdminInterviewDetail.tsx`](src/components/features/admin/sessions/AdminInterviewDetail.tsx) | — | 11 | 3 |
| [`src/components/features/admin/sessions/InterviewAiQuality.tsx`](src/components/features/admin/sessions/InterviewAiQuality.tsx) | — | 1 | — |
| [`src/components/features/admin/sessions/InterviewEvaluation.tsx`](src/components/features/admin/sessions/InterviewEvaluation.tsx) | — | 9 | — |
| [`src/components/features/admin/sessions/InterviewInputs.tsx`](src/components/features/admin/sessions/InterviewInputs.tsx) | — | 3 | — |
| [`src/components/features/admin/sessions/InterviewMatching.tsx`](src/components/features/admin/sessions/InterviewMatching.tsx) | 1 | 1 | — |
| [`src/components/features/admin/sessions/InterviewSessionList.tsx`](src/components/features/admin/sessions/InterviewSessionList.tsx) | — | 11 | — |
| [`src/components/features/admin/sessions/InterviewTranscript.tsx`](src/components/features/admin/sessions/InterviewTranscript.tsx) | — | 16 | 1 |
| [`src/components/features/admin/sessions/printInterviewReport.ts`](src/components/features/admin/sessions/printInterviewReport.ts) | — | 2 | — |
| [`src/components/features/admin/sessions/sessionDisplay.ts`](src/components/features/admin/sessions/sessionDisplay.ts) | — | 1 | — |
| [`src/components/features/admin/sessions/SessionInspectorView.tsx`](src/components/features/admin/sessions/SessionInspectorView.tsx) | — | 2 | — |
| [`src/components/features/admin/sessions/SessionsFilterBar.tsx`](src/components/features/admin/sessions/SessionsFilterBar.tsx) | — | 4 | — |
| [`src/components/features/admin/sessions/SessionsHeader.tsx`](src/components/features/admin/sessions/SessionsHeader.tsx) | — | 2 | — |
| [`src/components/features/admin/users/PasswordSetupLinkDialog.tsx`](src/components/features/admin/users/PasswordSetupLinkDialog.tsx) | — | 1 | 1 |
| [`src/components/features/admin/users/UserDetailDrawer.tsx`](src/components/features/admin/users/UserDetailDrawer.tsx) | 1 | 46 | 3 |
| [`src/components/features/admin/users/UserManagementView.tsx`](src/components/features/admin/users/UserManagementView.tsx) | — | 1 | — |
| [`src/components/features/admin/users/UserModals.tsx`](src/components/features/admin/users/UserModals.tsx) | — | 4 | 1 |
| [`src/components/features/admin/users/UsersFilterBar.tsx`](src/components/features/admin/users/UsersFilterBar.tsx) | — | 7 | — |
| [`src/components/features/admin/users/UsersHeader.tsx`](src/components/features/admin/users/UsersHeader.tsx) | — | 4 | — |
| [`src/components/features/admin/users/UsersStatsBento.tsx`](src/components/features/admin/users/UsersStatsBento.tsx) | — | 7 | — |
| [`src/components/features/admin/users/UsersTable.tsx`](src/components/features/admin/users/UsersTable.tsx) | 1 | 21 | — |
| [`src/components/features/interview/EvidenceInterview.tsx`](src/components/features/interview/EvidenceInterview.tsx) | — | 1 | 2 |
| [`src/components/features/interview/EvidenceVoiceInterview.module.css`](src/components/features/interview/EvidenceVoiceInterview.module.css) | — | 95 | — |
| [`src/components/features/interview/InterviewCodeEditor.tsx`](src/components/features/interview/InterviewCodeEditor.tsx) | — | 3 | 1 |
| [`src/components/features/interview/VoiceInterviewControls.tsx`](src/components/features/interview/VoiceInterviewControls.tsx) | — | — | 4 |
| [`src/components/features/practice/exportMindMapPng.ts`](src/components/features/practice/exportMindMapPng.ts) | — | 26 | — |
| [`src/components/features/practice/practice.module.css`](src/components/features/practice/practice.module.css) | — | 2 | — |
| [`src/components/features/practice/PracticeMindMap.tsx`](src/components/features/practice/PracticeMindMap.tsx) | — | 2 | — |
| [`src/components/features/practice/studyPlan.ts`](src/components/features/practice/studyPlan.ts) | — | 3 | — |

### Fixture kiểm thử (2 tệp)

| Tệp | Xanh rêu | Màu trực tiếp | Trắng/đen |
| --- | ---: | ---: | ---: |
| [`scripts/fixtures/simli-client.ts`](scripts/fixtures/simli-client.ts) | — | 2 | — |
| [`scripts/voice-smoke.mjs`](scripts/voice-smoke.mjs) | — | 2 | — |


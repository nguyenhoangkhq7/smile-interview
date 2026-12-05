import type { AdminReportData } from '@/services/adminReports';
import { queueFailure } from '../queue-storage/queueStorageFormat';

function el(
  doc: Document,
  tag: string,
  text?: string,
  className?: string,
): HTMLElement {
  const node = doc.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function fmtPercent(value: number | null): string {
  return value == null ? '—' : `${value.toLocaleString('vi-VN', { maximumFractionDigits: 1 })}%`;
}

function fmtDuration(seconds: number | null): string {
  if (seconds == null) return '—';
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return mins > 0 ? `${mins} phút ${secs} giây` : `${secs} giây`;
}

function addTable(doc: Document, parent: HTMLElement, headers: string[], rows: string[][]) {
  const table = el(doc, 'table');
  const thead = el(doc, 'thead');
  const headTr = el(doc, 'tr');
  headers.forEach((h) => headTr.appendChild(el(doc, 'th', h)));
  thead.appendChild(headTr);
  table.appendChild(thead);

  const tbody = el(doc, 'tbody');
  rows.forEach((cells) => {
    const tr = el(doc, 'tr');
    cells.forEach((cell) => tr.appendChild(el(doc, 'td', cell)));
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  parent.appendChild(table);
}

export function printAdminReport(report: AdminReportData, rangeLabel: string): boolean {
  const iframe = document.createElement('iframe');
  iframe.setAttribute('aria-hidden', 'true');
  iframe.style.position = 'fixed';
  iframe.style.right = '0';
  iframe.style.bottom = '0';
  iframe.style.width = '0';
  iframe.style.height = '0';
  iframe.style.border = '0';
  document.body.appendChild(iframe);

  const win = iframe.contentWindow;
  const doc = iframe.contentDocument;
  if (!win || !doc) {
    iframe.remove();
    return false;
  }

  doc.open();
  doc.write('<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Báo cáo & Thống kê — Smile Interview</title></head><body></body></html>');
  doc.close();

  const style = doc.createElement('style');
  style.textContent = `
    body { font-family: "Segoe UI", Arial, sans-serif; color: #141b2c; margin: 28px; line-height: 1.5; }
    h1 { font-size: 22px; margin: 0 0 4px; }
    h2 { font-size: 15px; margin: 22px 0 8px; padding-bottom: 4px; border-bottom: 1px solid #dbe2f9; color: #186392; }
    .meta { color: #5c4039; font-size: 12px; margin-bottom: 16px; }
    .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 16px; }
    .kpi { border: 1px solid #dbe2f9; border-radius: 8px; padding: 10px 12px; background: #f9f9ff; }
    .kpi-label { font-size: 11px; text-transform: uppercase; color: #5c4039; font-weight: 600; }
    .kpi-val { font-size: 18px; font-weight: 700; margin-top: 4px; }
    .kpi-sub { font-size: 11px; color: #5c4039; margin-top: 2px; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }
    th, td { border: 1px solid #dbe2f9; padding: 6px 10px; text-align: left; }
    th { background: #f1f3ff; font-weight: 600; }
    @media print { body { margin: 12mm; } }
  `;
  doc.head.appendChild(style);

  const body = doc.body;
  body.appendChild(el(doc, 'h1', 'Báo cáo & Thống kê vận hành — Smile Interview'));
  const generated = new Intl.DateTimeFormat('vi-VN', {
    dateStyle: 'short',
    timeStyle: 'short',
    timeZone: 'Asia/Ho_Chi_Minh',
  }).format(new Date(report.generatedAt));
  body.appendChild(el(doc, 'p', `Kỳ thống kê: ${rangeLabel} · Thời điểm xuất: ${generated}`, 'meta'));

  // KPI strip
  const kpis = el(doc, 'div', undefined, 'kpis');
  const cards: [string, string, string][] = [
    ['Điểm sẵn sàng TB', fmtPercent(report.readiness.avgReadiness), `${report.readiness.scoredSessions} phiên có điểm`],
    [
      'Cải thiện khi PV lại',
      report.readiness.avgDelta == null
        ? '—'
        : `${report.readiness.avgDelta > 0 ? '+' : ''}${report.readiness.avgDelta}%`,
      `${report.readiness.improvedProfiles}/${report.readiness.retakeProfiles} hồ sơ tiến bộ`,
    ],
    [
      'Chất lượng AI (HR chấm)',
      report.quality.avgHrScore == null ? '—' : `${report.quality.avgHrScore} / 5`,
      `${report.quality.hrEvaluations} lượt HR chấm`,
    ],
    [
      'Độ chính xác Luyện ngay',
      fmtPercent(report.drills.accuracyRate),
      `${report.drills.submittedAttempts}/${report.drills.totalAttempts} lượt nộp`,
    ],
  ];
  cards.forEach(([label, val, sub]) => {
    const box = el(doc, 'div', undefined, 'kpi');
    box.appendChild(el(doc, 'div', label, 'kpi-label'));
    box.appendChild(el(doc, 'div', val, 'kpi-val'));
    box.appendChild(el(doc, 'div', sub, 'kpi-sub'));
    kpis.appendChild(box);
  });
  body.appendChild(kpis);

  // Funnel
  body.appendChild(el(doc, 'h2', '1. Phễu hành trình ứng viên'));
  addTable(
    doc,
    body,
    ['Giai đoạn', 'Số ứng viên', 'Tỷ lệ chuyển đổi'],
    report.funnel.map((s) => [s.label, s.users.toLocaleString('vi-VN'), fmtPercent(s.conversionRate)]),
  );

  // Readiness histogram
  body.appendChild(el(doc, 'h2', '2. Phân bố điểm sẵn sàng & Mức cải thiện'));
  addTable(
    doc,
    body,
    ['Nhóm điểm sẵn sàng', 'Số phiên', 'Tỷ lệ'],
    report.readiness.histogram.map((b) => [b.label, b.count.toLocaleString('vi-VN'), `${b.percentage}%`]),
  );

  // HR AI Quality
  body.appendChild(el(doc, 'h2', '3. Đánh giá chất lượng AI từ HR (1–5)'));
  addTable(
    doc,
    body,
    ['Giai đoạn AI', 'Số lượt HR chấm', 'Điểm trung bình'],
    report.quality.hrStageScores.map((s) => [
      s.label,
      s.count.toLocaleString('vi-VN'),
      s.avgScore == null ? '—' : `${s.avgScore} / 5`,
    ]),
  );

  // Mode comparison
  body.appendChild(el(doc, 'h2', '4. So sánh chế độ Văn bản (Text) vs Giọng nói (Voice)'));
  addTable(
    doc,
    body,
    ['Chế độ', 'Tổng phiên', 'Hoàn thành', 'Tỷ lệ hoàn thành', 'Sẵn sàng TB', 'Thời lượng TB'],
    report.quality.modeComparison.map((m) => [
      m.mode === 'TEXT' ? 'Văn bản (Text)' : 'Giọng nói (Voice)',
      m.sessions.toLocaleString('vi-VN'),
      m.completed.toLocaleString('vi-VN'),
      fmtPercent(m.completionRate),
      fmtPercent(m.avgReadiness),
      fmtDuration(m.avgDurationSeconds),
    ]),
  );

  // Drills
  body.appendChild(el(doc, 'h2', '5. Ôn tập & Top kỹ năng Luyện ngay'));
  addTable(
    doc,
    body,
    ['Kỹ năng', 'Tổng lượt luyện', 'Đã nộp', 'Độ chính xác'],
    report.drills.topSkills.length
      ? report.drills.topSkills.map((s) => [
          s.skill,
          s.attempts.toLocaleString('vi-VN'),
          s.submitted.toLocaleString('vi-VN'),
          fmtPercent(s.accuracyRate),
        ])
      : [['Chưa có lượt luyện ngay trong kỳ này', '0', '0', '—']],
  );

  // AI SLA
  body.appendChild(el(doc, 'h2', '6. Vận hành & SLA hệ thống AI'));
  addTable(
    doc,
    body,
    ['Tổng Jobs', 'Thành công', 'Thất bại', 'Suy giảm (Degraded)', 'Xử lý TB', 'P95 xử lý'],
    [[
      report.aiSla.totalJobs.toLocaleString('vi-VN'),
      `${report.aiSla.succeededJobs.toLocaleString('vi-VN')} (${fmtPercent(report.aiSla.successRate)})`,
      report.aiSla.failedJobs.toLocaleString('vi-VN'),
      `${report.aiSla.degradedJobs.toLocaleString('vi-VN')} (${fmtPercent(report.aiSla.degradedRate)})`,
      report.aiSla.avgProcessingSeconds == null ? '—' : `${report.aiSla.avgProcessingSeconds}s`,
      report.aiSla.p95ProcessingSeconds == null ? '—' : `${report.aiSla.p95ProcessingSeconds}s`,
    ]],
  );

  if (report.aiSla.failureCodes.length > 0) {
    addTable(
      doc,
      body,
      ['Mã lỗi AI', 'Mô tả', 'Số lượt', 'Tỷ lệ'],
      report.aiSla.failureCodes.map((f) => [
        f.code,
        queueFailure(f.code) ?? 'Lỗi khác',
        f.count.toLocaleString('vi-VN'),
        `${f.percentage}%`,
      ]),
    );
  }

  const cleanup = () => {
    iframe.remove();
  };
  win.addEventListener('afterprint', cleanup, { once: true });
  window.setTimeout(cleanup, 60_000);
  win.focus();
  win.print();
  return true;
}

const decimals = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 });
const signedDecimals = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1, signDisplay: 'exceptZero' });

export function formatPercent(value: number | null): string {
  return value == null ? '—' : `${decimals.format(value)}%`;
}

export function formatReadinessDelta(value: number | null): string {
  return value == null ? '—' : `${signedDecimals.format(value)} điểm phần trăm`;
}

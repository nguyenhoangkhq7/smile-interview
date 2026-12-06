export function applyPrintTheme(target: Document) {
  const palette = getComputedStyle(document.documentElement);
  for (const name of ['ink', 'muted', 'border', 'recessed', 'accent']) {
    const token = `--print-${name}`;
    target.documentElement.style.setProperty(token, palette.getPropertyValue(token).trim());
  }
}

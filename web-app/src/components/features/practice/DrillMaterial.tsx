import type { DrillAttempt } from '@/services/studyDrills';

function GuidedInstructions({ material }: { material: string }) {
  // Older exercises store the scenario and all numbered instructions in a single string.
  const sections = material.split(/(?:^|(?<=[.!?;:])\s+|\n+)Bước\s+(\d{1,2})\s*[:.\-]\s*/iu);
  const introduction = sections[0].trim();
  const steps = [];
  for (let i = 1; i < sections.length; i += 2) {
    steps.push(<li key={i} value={Number(sections[i])} className="pl-1 marker:font-semibold">
      {sections[i + 1].trim()}
    </li>);
  }
  return <div className="space-y-4 whitespace-pre-line text-sm leading-6">
    {introduction && <p>{introduction}</p>}
    {!!steps.length && <ol className="list-decimal space-y-2.5 pl-5">{steps}</ol>}
  </div>;
}

export function DrillMaterial({ attempt }: { attempt: DrillAttempt }) {
  const guided = attempt.kind === 'GUIDED';
  return <section className="min-w-0 space-y-4" aria-label="Đề bài">
    <h3 className="text-base font-semibold">{guided ? 'Tình huống và yêu cầu' : 'Dữ liệu của đề'}</h3>
    {guided ? <GuidedInstructions material={attempt.material} /> :
      <pre className="overflow-x-auto rounded-lg border bg-muted/50 p-3 font-mono text-sm leading-6">{attempt.material}</pre>}
    {attempt.source && <details className="border-t pt-3 text-sm">
      <summary className="cursor-pointer font-medium text-muted-foreground">Yêu cầu từ JD</summary>
      <blockquote className="mt-2 border-l-2 pl-3 leading-6 text-muted-foreground">{attempt.source}</blockquote>
    </details>}
  </section>;
}

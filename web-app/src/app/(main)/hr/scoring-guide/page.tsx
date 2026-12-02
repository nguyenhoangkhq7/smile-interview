import type { Metadata } from 'next';
import { ScoringGuide } from '@/components/features/hr/scoring/ScoringGuide';

export const metadata: Metadata = { title: 'Cách AI đánh giá' };

export default async function ScoringGuidePage({
  searchParams,
}: { searchParams: Promise<{ candidate?: string; tab?: string }> }) {
  const { candidate, tab } = await searchParams;
  return <ScoringGuide candidate={candidate} tab={tab} />;
}

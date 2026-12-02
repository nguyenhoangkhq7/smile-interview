import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { candidates, positions } from '@/components/features/hr/data/sampleRecruitment';
import { PositionSettings } from '@/components/features/hr/PositionSettings';

type Props = {
  params: Promise<{ positionId: string }>;
  searchParams: Promise<{ candidate?: string | string[]; tab?: string }>;
};

async function getDetail({ params, searchParams }: Props) {
  const [{ positionId }, { candidate: candidateId, tab }] = await Promise.all([params, searchParams]);
  const position = positions.find(item => item.id === positionId) ?? notFound();
  const candidate = candidateId === undefined ? undefined
    : candidates.find(item => item.id === candidateId && item.position === position.id) ?? notFound();
  return { position, candidate, initialTab: tab === 'interview' ? 'interview' : candidate ? 'analysis' : 'criteria' };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { position, candidate } = await getDetail(props);
  return { title: (candidate?.name ?? position.title) + ' · Tuyển dụng' };
}

export default async function PositionPage(props: Props) {
  const { position, candidate, initialTab } = await getDetail(props);
  return <PositionSettings key={(candidate?.id ?? position.id) + initialTab} position={position} candidate={candidate} initialTab={initialTab} />;
}

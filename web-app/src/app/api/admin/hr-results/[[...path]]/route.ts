import type { NextRequest } from 'next/server';
import { proxyBackend } from '@/lib/server/proxyBackend';

type Context = { params: Promise<{ path?: string[] }> };
const base = '/api/v1/admin/hr-results';

export async function GET(request: NextRequest, { params }: Context) {
  const { path = [] } = await params;
  if (path.length === 0) return proxyBackend(request, base);
  if (path.length === 1 && path[0] === 'export') return proxyBackend(request, base + '/export');
  return Response.json({ message: 'Not found' }, { status: 404 });
}

import type { NextRequest } from 'next/server';
import { proxyBackend } from '@/lib/server/proxyBackend';

type Context = { params: Promise<{ path?: string[] }> };
async function route(request: NextRequest, { params }: Context) {
  const { path = [] } = await params;
  const suffix = path.join('/');
  if (!/^(?:preview|report|[a-f0-9-]{36}\/(?:manage|download|submit))?$/.test(suffix)) {
    return Response.json({ message: 'Không tìm thấy' }, { status: 404 });
  }
  return proxyBackend(request, '/api/v1/admin/hr-batches' + (suffix ? '/' + suffix : ''), {
    requireAuth: true, timeoutMs: 120_000,
  });
}

export { route as GET, route as POST };

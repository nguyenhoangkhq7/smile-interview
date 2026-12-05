import type { NextRequest } from 'next/server';
import { proxyBackend } from '@/lib/server/proxyBackend';

const uuid = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;
const integer = /^[1-9]\d*$/;

async function forward(request: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const [scope, group, id, attempt] = path;
  if (scope === 'task' && uuid.test(group) && integer.test(id)) {
    const base = `/api/v1/application-profiles/${group}/study-plan/tasks/${id}/drills`;
    if (path.length === 3 && ['GET', 'POST'].includes(request.method)) return proxyBackend(request, base, true, request.method === 'POST' ? 120_000 : 30_000);
    if (path.length === 4 && uuid.test(attempt) && request.method === 'PUT') return proxyBackend(request, base + '/' + attempt);
  }
  if (['hr', 'admin'].includes(scope) && group === 'suggest' && path.length === 2 && request.method === 'POST') {
    return proxyBackend(request, `/api/v1/${scope}/study-drills/suggest`, true, 120_000);
  }
  if (['hr', 'admin'].includes(scope) && ['templates', 'reviews', 'quality'].includes(group)) {
    const base = `/api/v1/${scope}/study-drills/${group}`;
    if (group === 'templates' && path.length === 4 && integer.test(id) && attempt === 'preview' && request.method === 'POST') {
      return proxyBackend(request, base + '/' + id + '/preview', true, 120_000);
    }
    if (path.length === 2 && (request.method === 'GET' || (group === 'templates' && request.method === 'POST'))) return proxyBackend(request, base, true, request.method === 'POST' ? 120_000 : 30_000);
    if (path.length === 3 && group !== 'quality' && (group === 'reviews' ? uuid : integer).test(id) && ['PUT', 'DELETE'].includes(request.method)) {
      if (request.method === 'DELETE' && group !== 'templates') return Response.json({ message: 'Không tìm thấy đường dẫn.' }, { status: 404 });
      return proxyBackend(request, base + '/' + id);
    }
  }
  return Response.json({ message: 'Không tìm thấy đường dẫn.' }, { status: 404 });
}
export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const DELETE = forward;

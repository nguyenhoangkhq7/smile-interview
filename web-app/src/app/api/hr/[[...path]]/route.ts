import type { NextRequest } from 'next/server';
import { proxyBackend } from '@/lib/server/proxyBackend';

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const actions: Record<string, string[]> = {
  assignment: ['PUT'], decision: ['PUT'], findings: ['PUT'], criteria: ['GET', 'PUT'], comparison: ['POST'],
  'stage-evaluations': ['GET', 'PUT'], 'interview-monitor': ['GET'], 'ai-runs': ['GET'],
};

async function forward(request: NextRequest, context: { params: Promise<{ path?: string[] }> }) {
  const { path = [] } = await context.params;
  const [group, id, action, runId] = path;
  const method = request.method;
  if ((path.length === 1 && ['cases', 'reviewers'].includes(group) && method === 'GET')
    || (path.length === 2 && group === 'cases' && uuid.test(id) && method === 'GET')
    || (path.length === 3 && group === 'cases' && uuid.test(id) && Object.hasOwn(actions, action) && actions[action].includes(method))
    || (path.length === 4 && group === 'cases' && uuid.test(id) && action === 'ai-runs' && uuid.test(runId) && method === 'GET')) {
    return proxyBackend(request, '/api/v1/hr/' + path.join('/'));
  }
  return Response.json({ message: 'Không tìm thấy đường dẫn.' }, { status: 404 });
}

export const GET = forward;
export const PUT = forward;
export const POST = forward;

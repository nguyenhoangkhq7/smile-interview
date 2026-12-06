import type { NextRequest } from 'next/server';
import { proxyBackend } from '@/lib/server/proxyBackend';

type Context = { params: Promise<{ path?: string[] }> };
const base = '/api/v1/admin/interview-sessions';
const resources = new Set(['detail', 'quality', 'matching', 'document', 'document-file', 'export-audit']);
const EXPORT_TIMEOUT_MS = 120_000;

export async function GET(request: NextRequest, { params }: Context) {
  const { path = [] } = await params;
  if (!path.length) return proxyBackend(request, base);
  if (path.length === 1 && resources.has(path[0])) {
    const timeoutMs = path[0] === 'export-audit' ? EXPORT_TIMEOUT_MS : undefined;
    return proxyBackend(request, base + '/' + path[0], true, timeoutMs);
  }
  if (path.length === 2 && path[0] === 'export-audit' && path[1] === 'preview') {
    return proxyBackend(request, base + '/export-audit/preview');
  }
  return Response.json({ message: 'Not found' }, { status: 404 });
}

export async function POST(request: NextRequest, { params }: Context) {
  const { path = [] } = await params;
  if (path.length === 1 && path[0] === 'force-stop') {
    return proxyBackend(request, base + '/force-stop');
  }
  return Response.json({ message: 'Not found' }, { status: 404 });
}

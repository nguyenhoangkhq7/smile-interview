import type { NextRequest } from 'next/server';
import { PUBLIC_SESSION_PATHS, SESSION_PATHS, SESSION_REQUEST_HEADER } from '@/lib/sessionRoutes';
import { proxyBackend } from '@/lib/server/proxyBackend';

export async function POST(request: NextRequest, { params }: { params: Promise<{ action: string }> }) {
  const { action } = await params;
  const path = `/api/auth/${action}`;
  if (!SESSION_PATHS.has(path)) {
    return Response.json({ message: 'Not found' }, { status: 404 });
  }
  if (request.headers.get(SESSION_REQUEST_HEADER) !== '1') {
    return Response.json({ message: 'Forbidden' }, { status: 403 });
  }
  return proxyBackend(request, path, {
    requireAuth: !PUBLIC_SESSION_PATHS.has(path),
    forwardRefreshCookie: true,
  });
}

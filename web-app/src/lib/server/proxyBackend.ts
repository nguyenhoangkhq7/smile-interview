import type { NextRequest } from 'next/server';

interface ProxyOptions {
  requireAuth?: boolean;
  timeoutMs?: number;
  forwardRefreshCookie?: boolean;
}

export async function proxyBackend(
  request: NextRequest,
  path: string,
  { requireAuth = true, timeoutMs = 30_000, forwardRefreshCookie = false }: ProxyOptions = {},
) {
  const headers = new Headers({ 'Cache-Control': 'no-store' });
  const authorization = request.headers.get('authorization');
  if (requireAuth && !authorization) {
    return Response.json({ message: 'Authentication required' }, { status: 401, headers });
  }

  try {
    const baseUrl = process.env.BACKEND_INTERNAL_URL
      || process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8081';
    const target = new URL(path, baseUrl);
    target.search = request.nextUrl.search;
    const outgoing = new Headers();
    if (requireAuth && authorization) outgoing.set('Authorization', authorization);
    const cookieName = forwardRefreshCookie
      ? process.env.JWT_REFRESH_COOKIE_NAME || 'smile_refresh_token'
      : null;
    if (cookieName) {
      const cookie = request.cookies.get(cookieName);
      if (cookie) outgoing.set('Cookie', `${cookie.name}=${encodeURIComponent(cookie.value)}`);
    }
    if (path.startsWith('/api/v1/hr-review/')) {
      const key = request.headers.get('x-hr-key');
      if (key) outgoing.set('x-hr-key', key);
    }
    const contentType = request.headers.get('content-type');
    if (contentType) outgoing.set('Content-Type', contentType);
    const forwardedFor = request.headers.get('x-forwarded-for');
    const realIp = request.headers.get('x-real-ip');
    if (forwardedFor) outgoing.set('X-Forwarded-For', forwardedFor);
    if (realIp) outgoing.set('X-Real-IP', realIp);

    const response = await fetch(target, {
      method: request.method,
      headers: outgoing,
      body: request.method === 'GET' ? undefined : await request.arrayBuffer(),
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(timeoutMs)]),
    });
    for (const name of ['Content-Type', 'Content-Disposition']) {
      const value = response.headers.get(name);
      if (value) headers.set(name, value);
    }
    if (cookieName) {
      for (const cookie of response.headers.getSetCookie()) {
        if (cookie.startsWith(`${cookieName}=`)) headers.append('Set-Cookie', cookie);
      }
    }
    const body = response.status === 204 || response.status === 205 || response.status === 304
      ? null
      : response.body;
    return new Response(body, { status: response.status, headers });
  } catch (error) {
    if (!request.signal.aborted) console.error('Backend request failed', error);
    return Response.json({ message: 'Backend unavailable' }, { status: 502, headers });
  }
}

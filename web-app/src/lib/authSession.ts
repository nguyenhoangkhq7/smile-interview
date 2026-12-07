import { useAuthStore, type User } from '../store/authStore';
import { SESSION_REQUEST_HEADER } from './sessionRoutes';

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8081';

export const ACCESS_TOKEN_REFRESH_BUFFER_MS = 60_000;
const MIN_REQUEST_TTL_MS = 30_000;
const SESSION_EXPIRED_NOTICE_KEY = 'smile_session_expired_notice';

interface RefreshAuthPayload {
  accessToken?: string;
  token?: string;
  id: string;
  username: string;
  email: string;
  role: string;
  phoneNumber?: string | null;
  avatarUrl?: string | null;
  defaultResumeId?: string | null;
}

let inFlightRefresh: Promise<string | null> | null = null;

export function consumeSessionExpiredNotice(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    const message = window.sessionStorage.getItem(SESSION_EXPIRED_NOTICE_KEY);
    if (message) window.sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY);
    return message;
  } catch {
    return null;
  }
}

// This only reads expiry for client UX; the backend verifies the JWT signature.
export function getTokenExpiresAt(token: string): number | null {
  try {
    const parts = token.split('.');
    if (parts.length !== 3) return null;
    const payload = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const { exp } = JSON.parse(atob(payload)) as { exp?: unknown };
    if (typeof exp !== 'number' || !Number.isFinite(exp)) return null;
    const expiresAt = exp * 1000;
    return Number.isFinite(expiresAt) ? expiresAt : null;
  } catch {
    return null;
  }
}

export function isAccessTokenFresh(token: string, minTtlMs = MIN_REQUEST_TTL_MS): boolean {
  const expiresAt = getTokenExpiresAt(token);
  return expiresAt !== null && expiresAt - Date.now() > minTtlMs;
}

/**
 * Single-flight refresh call using the HttpOnly refresh token cookie.
 * Concurrent callers share the same in-flight request to avoid rotation races.
 */
export async function refreshAccessToken(): Promise<string | null> {
  if (inFlightRefresh) {
    return inFlightRefresh;
  }

  inFlightRefresh = (async () => {
    try {
      const response = await fetch('/api/auth/refresh', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { [SESSION_REQUEST_HEADER]: '1' },
        cache: 'no-store',
      });
      if (!response.ok) {
        return null;
      }

      const data = (await response.json()) as RefreshAuthPayload;
      const nextToken = data.accessToken ?? data.token ?? null;
      if (!nextToken) {
        return null;
      }

      const user: User = {
        id: data.id,
        username: data.username,
        email: data.email,
        role: data.role,
        phoneNumber: data.phoneNumber ?? null,
        avatarUrl: data.avatarUrl ?? null,
        defaultResumeId: data.defaultResumeId ?? null,
      };
      useAuthStore.getState().login(user, nextToken);
      return nextToken;
    } catch {
      return null;
    } finally {
      inFlightRefresh = null;
    }
  })();

  return inFlightRefresh;
}

export async function ensureValidAccessToken(minTtlMs = MIN_REQUEST_TTL_MS): Promise<string | null> {
  const currentToken = useAuthStore.getState().token;
  if (!currentToken) {
    return null;
  }
  if (isAccessTokenFresh(currentToken, minTtlMs)) {
    return currentToken;
  }
  return refreshAccessToken();
}

export async function performLogout(): Promise<void> {
  try {
    await fetch('/api/auth/logout', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { [SESSION_REQUEST_HEADER]: '1' },
      cache: 'no-store',
    });
  } catch {
    // Always clear client auth state even if network is unreachable.
  } finally {
    useAuthStore.getState().logout();
  }
}

export function analysisResultSearch(): string {
  const params = new URLSearchParams(window.location.search);
  const profileId = params.get('profileId');
  const jobId = params.get('jobId');
  return profileId && jobId ? '?' + new URLSearchParams({ profileId, jobId }) : '';
}

export function loginPath(): string {
  return '/login' + (window.location.pathname === '/interview/new' ? analysisResultSearch() : '');
}

export function expireSession(token: string, reason?: string): void {
  // Ignore failures/timers belonging to a previous login.
  if (useAuthStore.getState().token !== token) return;
  useAuthStore.getState().logout();
  if (typeof window !== 'undefined') {
    if (reason) {
      try {
        window.sessionStorage.setItem(SESSION_EXPIRED_NOTICE_KEY, reason);
      } catch {
        // Ignore storage errors
      }
    }
    if (window.location.pathname !== '/login' && window.location.pathname !== '/setup-password') {
      window.location.replace(loginPath());
    }
  }
}

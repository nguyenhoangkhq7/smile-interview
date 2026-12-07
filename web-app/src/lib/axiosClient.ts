import axios, { type InternalAxiosRequestConfig } from 'axios';
import { useAuthStore } from '../store/authStore';
import {
  API_BASE_URL,
  expireSession,
  isAccessTokenFresh,
  refreshAccessToken,
} from './authSession';
import { PUBLIC_SESSION_PATHS, SESSION_PATHS, SESSION_REQUEST_HEADER } from './sessionRoutes';

export { API_BASE_URL };

interface RetriableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

function isPublicAuthPath(url?: string): boolean {
  if (!url) return false;
  return PUBLIC_SESSION_PATHS.has(url) ||
    url.includes('/api/auth/password-setup') ||
    url.includes('/api/auth/forgot-password');
}

const axiosClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 180000, // 180s (3 minutes) timeout for long-running AI / Skill-Gap / Interview pipelines
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor: attach a fresh access token, refreshing silently via HttpOnly cookie when needed
axiosClient.interceptors.request.use(
  async (config) => {
    if (config.url && SESSION_PATHS.has(config.url)) {
      config.baseURL = '/';
      config.headers.set(SESSION_REQUEST_HEADER, '1');
    }

    if (isPublicAuthPath(config.url)) {
      return config;
    }

    const storedToken = useAuthStore.getState().token;
    if (!storedToken) {
      return config;
    }

    let activeToken: string | null = storedToken;
    if (!isAccessTokenFresh(storedToken)) {
      activeToken = await refreshAccessToken();
      if (!activeToken) {
        expireSession(storedToken, 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
        return Promise.reject(new axios.CanceledError('Session expired'));
      }
    }

    if (config.headers) {
      config.headers.Authorization = `Bearer ${activeToken}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor: on 401, attempt a single refresh-and-retry before expiring the session.
// A 403 means insufficient permissions and must not log the user out.
axiosClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalConfig = error.config as RetriableRequestConfig | undefined;
    const authorization = originalConfig?.headers?.Authorization;
    const sentBearer = typeof authorization === 'string' && authorization.startsWith('Bearer ');

    if (
      error.response?.status === 401 &&
      originalConfig &&
      sentBearer &&
      !originalConfig._retry &&
      !isPublicAuthPath(originalConfig.url)
    ) {
      originalConfig._retry = true;
      const previousToken = authorization.slice(7);
      const refreshedToken = await refreshAccessToken();

      if (refreshedToken) {
        originalConfig.headers.Authorization = `Bearer ${refreshedToken}`;
        return axiosClient(originalConfig);
      }

      expireSession(
        previousToken,
        'Tài khoản của bạn đã bị khóa hoặc phiên đăng nhập đã hết hiệu lực.'
      );
    }

    return Promise.reject(error);
  }
);

export default axiosClient;

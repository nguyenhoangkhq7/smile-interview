export const PUBLIC_SESSION_PATHS = new Set([
  '/api/auth/login',
  '/api/auth/register',
  '/api/auth/register-otp',
  '/api/auth/refresh',
  '/api/auth/logout',
]);

export const SESSION_PATHS = new Set([
  ...PUBLIC_SESSION_PATHS,
  '/api/auth/logout-all',
  '/api/auth/change-password',
]);

// Browser requests from another origin would need a CORS preflight to send this header.
export const SESSION_REQUEST_HEADER = 'X-Smile-Session';

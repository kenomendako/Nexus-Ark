export class ApiError extends Error {
  constructor(status, detail, retryAfter = null) {
    super(`HTTP ${status}`);
    this.status = status;
    this.code = detail?.code;
    this.apiMessage = typeof detail?.message==='string' ? detail.message : typeof detail==='string' ? detail : null;
    this.retryAfterMs = status === 429
      ? (retryAfter && /^\d+$/.test(retryAfter) ? Math.max(1, Number(retryAfter)) * 1000 : 60000)
      : 0;
  }
}

export function roomPath(room, suffix) { return `/api/v1/rooms/${encodeURIComponent(room)}/${suffix}`; }

export function requestHeaders(token, body) {
  const headers = {Authorization: `Bearer ${token}`};
  if (!(body instanceof FormData)) headers['Content-Type'] = 'application/json';
  return headers;
}

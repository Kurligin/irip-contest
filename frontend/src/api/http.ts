// Общие запросы к бэкенду: куки сессии, JSON, текст ошибки из {"detail": ...} FastAPI.

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export const OPEN_FROM_SDO = "Откройте практику из курса в СДО";
const UNAVAILABLE = "Сервер не отвечает, попробуйте ещё раз";

/** Сбой, а не отказ: нет сети или сервер упал — тот же запрос можно повторить. */
export const isOutage = (e: unknown) =>
  !(e instanceof ApiError) || e.status >= 500;

/** Текст ошибки для человека: рядом с действием и на странице, которая не загрузилась. */
export function errorText(e: unknown): string {
  if (!(e instanceof ApiError)) return UNAVAILABLE;
  return e.status === 401 || e.status === 403 ? OPEN_FROM_SDO : e.message;
}

async function request<T>(
  method: string,
  url: string,
  body?: unknown,
): Promise<T> {
  const init: RequestInit = { method, credentials: "include" };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "Content-Type": "application/json" };
  }
  const response = await fetch(url, init);
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = typeof data?.detail === "string" ? data.detail : null;
    // без текста от сервера: 5xx — он не ответил, 422 от FastAPI — список ошибок полей
    const text = response.status >= 500 ? UNAVAILABLE : "Проверьте введённое";
    throw new ApiError(response.status, detail ?? text);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const api = {
  get: <T>(url: string) => request<T>("GET", url),
  post: <T>(url: string, body?: unknown) => request<T>("POST", url, body),
  put: <T>(url: string, body?: unknown) => request<T>("PUT", url, body),
  del: (url: string) => request<void>("DELETE", url),
};

import type {
  AuthSession,
  CoachEmailItem,
  CohortRecord,
  EmailSyncOutcome,
  NotificationItem,
  Role,
  ScoreBreakdown,
  TrainerRecord,
} from './types';

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// Strict in-memory token store (never localStorage)
let memoryAccessToken: string | null = null;
let memoryCsrfToken: string | null = null;
let onSessionExpiredCallback: (() => void) | null = null;
let inFlightRefresh: Promise<AuthSession | null> | null = null;

export function setMemoryTokens(accessToken: string | null, csrfToken: string | null): void {
  memoryAccessToken = accessToken;
  memoryCsrfToken = csrfToken;
}

export function getMemoryAccessToken(): string | null {
  return memoryAccessToken;
}

export function setSessionExpiredHandler(cb: (() => void) | null): void {
  onSessionExpiredCallback = cb;
}

function getCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(^| )${name}=([^;]+)`));
  return match ? decodeURIComponent(match[2]) : null;
}

async function parseError(res: Response): Promise<ApiClientError> {
  try {
    const body = (await res.json()) as { code?: string; message?: string };
    return new ApiClientError(
      res.status,
      body.code ?? `http_${res.status}`,
      body.message ?? `Request failed (${res.status})`,
    );
  } catch {
    return new ApiClientError(res.status, `http_${res.status}`, `Request failed (${res.status})`);
  }
}

export async function refreshSessionRequest(): Promise<AuthSession | null> {
  if (inFlightRefresh) {
    return inFlightRefresh;
  }
  inFlightRefresh = (async () => {
    const csrf = memoryCsrfToken ?? getCookie('tm_csrf');
    if (!csrf) return null;
    const res = await fetch('/api/auth/refresh', {
      method: 'POST',
      credentials: 'include',
      headers: { 'X-CSRF-Token': csrf },
    });
    if (!res.ok) return null;
    const data = (await res.json()) as AuthSession;
    setMemoryTokens(data.access_token, data.csrf_token);
    return data;
  })().finally(() => {
    inFlightRefresh = null;
  });
  return inFlightRefresh;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  retryAuth = true,
): Promise<T> {
  const usedToken = memoryAccessToken;
  const headers = new Headers(init.headers);
  if (usedToken) {
    headers.set('Authorization', `Bearer ${usedToken}`);
  }
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(path, {
    ...init,
    credentials: 'include',
    headers,
  });

  if (res.status === 401 && retryAuth) {
    if (memoryAccessToken && memoryAccessToken !== usedToken) {
      return apiFetch<T>(path, init, false);
    }
    const refreshed = await refreshSessionRequest();
    if (refreshed) {
      return apiFetch<T>(path, init, false);
    }
    setMemoryTokens(null, null);
    onSessionExpiredCallback?.();
  }

  if (!res.ok) {
    throw await parseError(res);
  }
  return (await res.json()) as T;
}

export async function loginRequest(identifier: string, password: string): Promise<AuthSession> {
  const res = await fetch('/api/auth/login', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ identifier, password }),
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  const session = (await res.json()) as AuthSession;
  setMemoryTokens(session.access_token, session.csrf_token);
  return session;
}

export async function logoutRequest(): Promise<void> {
  const csrf = memoryCsrfToken ?? getCookie('tm_csrf') ?? '';
  try {
    await fetch('/api/auth/logout', {
      method: 'POST',
      credentials: 'include',
      headers: {
        ...(memoryAccessToken ? { Authorization: `Bearer ${memoryAccessToken}` } : {}),
        ...(csrf ? { 'X-CSRF-Token': csrf } : {}),
      },
    });
  } finally {
    setMemoryTokens(null, null);
  }
}

export async function switchRoleRequest(role: Role): Promise<AuthSession> {
  const session = await apiFetch<AuthSession>('/api/auth/switch-role', {
    method: 'POST',
    body: JSON.stringify({ role }),
  });
  setMemoryTokens(session.access_token, session.csrf_token);
  return session;
}

export async function streamChatTurn(
  params: { threadId: string; message: string; idempotencyKey: string; signal?: AbortSignal },
  onEvent: (eventName: string, data: Record<string, unknown>) => void,
  retryAuth = true,
): Promise<void> {
  const usedToken = memoryAccessToken;
  const res = await fetch('/api/agent/chat', {
    method: 'POST',
    credentials: 'include',
    signal: params.signal,
    headers: {
      'Content-Type': 'application/json',
      'Idempotency-Key': params.idempotencyKey,
      ...(usedToken ? { Authorization: `Bearer ${usedToken}` } : {}),
    },
    body: JSON.stringify({ thread_id: params.threadId, message: params.message }),
  });

  if (res.status === 401 && retryAuth) {
    if (memoryAccessToken && memoryAccessToken !== usedToken) {
      return streamChatTurn(params, onEvent, false);
    }
    const refreshed = await refreshSessionRequest();
    if (refreshed) {
      return streamChatTurn(params, onEvent, false);
    }
    setMemoryTokens(null, null);
    onSessionExpiredCallback?.();
  }

  if (!res.ok) {
    throw await parseError(res);
  }

  const reader = res.body?.getReader();
  if (!reader) {
    throw new ApiClientError(500, 'stream_unavailable', 'Response stream unavailable');
  }

  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let splitIdx = buffer.indexOf('\n\n');
    while (splitIdx !== -1) {
      const rawBlock = buffer.slice(0, splitIdx);
      buffer = buffer.slice(splitIdx + 2);
      splitIdx = buffer.indexOf('\n\n');

      let eventName = 'message';
      const dataLines: string[] = [];
      for (const line of rawBlock.split('\n')) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length > 0) {
        try {
          const parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
          onEvent(eventName, parsed);
        } catch {
          // ignore malformed chunk
        }
      }
    }
  }
}

export async function confirmHitlRequest(body: {
  hitl_id: string;
  thread_id: string;
  decision: 'APPROVE' | 'REJECT';
}): Promise<{ hitl_id: string; status: string; idempotent_replay: boolean; result: unknown }> {
  return apiFetch('/api/agent/confirm', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export async function fetchHistory(threadId: string): Promise<{
  thread_id: string;
  messages: Array<{
    message_id: number;
    role: 'user' | 'assistant' | 'system';
    content: string;
    tool_events?: Array<Record<string, unknown>>;
    cards?: Array<Record<string, unknown>>;
    hitl_id?: string | null;
    hitl_status?: string | null;
    hitl_action_name?: string | null;
    hitl_consequence_summary?: string | null;
    hitl_expires_at?: string | null;
    hitl_target_ids?: string[] | null;
    created_at: string;
  }>;
}> {
  return apiFetch(`/api/agent/history?thread_id=${encodeURIComponent(threadId)}`);
}

export async function fetchThreads(): Promise<{
  threads: Array<{
    thread_id: string;
    title: string | null;
    active_role: Role;
    updated_at: string;
  }>;
}> {
  return apiFetch('/api/agent/threads');
}

export async function fetchUnreadCount(): Promise<{ unread_count: number }> {
  return apiFetch('/api/notifications/unread-count');
}

export async function fetchNotifications(
  unreadOnly = false,
): Promise<{ notifications: NotificationItem[] }> {
  return apiFetch(`/api/notifications?unread_only=${unreadOnly ? 'true' : 'false'}`);
}

export async function markNotificationsRead(
  notificationIds?: number[],
): Promise<{ marked_read: number }> {
  return apiFetch('/api/notifications/mark-read', {
    method: 'POST',
    body: JSON.stringify({ notification_ids: notificationIds ?? null }),
  });
}

export async function fetchCoachInbox(): Promise<{ emails: CoachEmailItem[] }> {
  return apiFetch('/api/coach/emails');
}

export async function runEmailSync(): Promise<{
  processed_count: number;
  outcomes: EmailSyncOutcome[];
}> {
  return apiFetch('/api/agent/email-sync', { method: 'POST' });
}

export async function fetchAdminCoaches(): Promise<{
  coaches: Array<{ user_id: number; name: string; email: string }>;
}> {
  return apiFetch('/api/admin/coaches');
}

export async function sendAdminEmail(body: {
  recipient_coach_user_id: number;
  subject: string;
  body: string;
}): Promise<{ email: CoachEmailItem }> {
  return apiFetch('/api/admin/emails', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export async function fetchCohorts(
  query?: string,
): Promise<{ count: number; cohorts: CohortRecord[] }> {
  const qs = query ? `?query=${encodeURIComponent(query)}` : '';
  return apiFetch(`/api/cohorts${qs}`);
}

export async function fetchCohortDetail(cohortId: number): Promise<{
  cohort: CohortRecord;
  persisted_score?: number | null;
  persisted_explanation?: string | null;
  allocation_type?: string | null;
  assigned_breakdown?: ScoreBreakdown | null;
  eligible_candidates?: Array<Record<string, unknown>>;
}> {
  return apiFetch(`/api/cohorts/${cohortId}`);
}

export async function fetchTrainers(): Promise<{ count: number; trainers: TrainerRecord[] }> {
  return apiFetch('/api/trainers');
}

export async function fetchTrainerDetail(trainerId: number): Promise<{ trainer: TrainerRecord }> {
  return apiFetch(`/api/trainers/${trainerId}`);
}

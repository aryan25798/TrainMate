import type {
  AdminUserItem,
  AuditLogItem,
  AuthSession,
  BulkJobStatus,
  CoachEmailItem,
  CoachOption,
  CohortRecord,
  EmailSyncOutcome,
  HITLRequest,
  HistoryMessage,
  NotificationItem,
  Role,
  ScoreBreakdown,
  SnapshotRowsPage,
  ThreadStateResponse,
  ThreadSummary,
  TrainerRecord,
  UserDeletePreview,
} from './types';

export class ApiClientError extends Error {
  status: number;
  code: string;
  requestId?: string;

  constructor(status: number, code: string, message: string, requestId?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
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
  const headerReqId = res.headers.get('x-request-id') ?? undefined;
  try {
    const body = (await res.json()) as { code?: string; message?: string; request_id?: string };
    return new ApiClientError(
      res.status,
      body.code ?? `http_${res.status}`,
      body.message ?? `Request failed (${res.status})`,
      body.request_id ?? headerReqId,
    );
  } catch {
    return new ApiClientError(
      res.status,
      `http_${res.status}`,
      `Request failed (${res.status})`,
      headerReqId,
    );
  }
}

function mergeAbortSignals(
  signalA?: AbortSignal | null,
  signalB?: AbortSignal | null,
): AbortSignal | undefined {
  if (!signalA) return signalB ?? undefined;
  if (!signalB) return signalA;
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  if (signalA.aborted || signalB.aborted) {
    controller.abort();
    return controller.signal;
  }
  signalA.addEventListener('abort', onAbort, { once: true });
  signalB.addEventListener('abort', onAbort, { once: true });
  return controller.signal;
}

function sleepWithAbort(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const timer = window.setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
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
  init: RequestInit & { timeoutMs?: number } = {},
  retryAuth = true,
  retryTransient = true,
): Promise<T> {
  const usedToken = memoryAccessToken;
  const { timeoutMs = 10000, ...fetchInit } = init;
  const headers = new Headers(fetchInit.headers);
  if (usedToken) {
    headers.set('Authorization', `Bearer ${usedToken}`);
  }
  if (fetchInit.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const method = (fetchInit.method ?? 'GET').toUpperCase();
  const isSafeGet = method === 'GET' || method === 'HEAD';
  const timeoutCtrl = new AbortController();
  const timeoutId = window.setTimeout(() => timeoutCtrl.abort(), timeoutMs);
  const combinedSignal = mergeAbortSignals(fetchInit.signal, timeoutCtrl.signal);

  let res: Response;
  try {
    res = await fetch(path, {
      ...fetchInit,
      signal: combinedSignal,
      credentials: 'include',
      headers,
    });
  } catch (err) {
    window.clearTimeout(timeoutId);
    if (isSafeGet && retryTransient && !fetchInit.signal?.aborted) {
      await sleepWithAbort(400, fetchInit.signal ?? undefined);
      return apiFetch<T>(path, init, retryAuth, false);
    }
    throw err;
  } finally {
    window.clearTimeout(timeoutId);
  }

  if (
    isSafeGet &&
    retryTransient &&
    (res.status === 502 || res.status === 503 || res.status === 504)
  ) {
    await sleepWithAbort(500, fetchInit.signal ?? undefined);
    return apiFetch<T>(path, init, retryAuth, false);
  }

  if (res.status === 401 && retryAuth) {
    if (memoryAccessToken && memoryAccessToken !== usedToken) {
      return apiFetch<T>(path, init, false, retryTransient);
    }
    const refreshed = await refreshSessionRequest();
    if (refreshed) {
      return apiFetch<T>(path, init, false, retryTransient);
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

function waitForOnline(signal: AbortSignal | undefined, deadline: number): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    if (typeof navigator === 'undefined' || navigator.onLine) {
      resolve();
      return;
    }
    const remaining = Math.max(250, deadline - Date.now());
    const timer = window.setTimeout(() => {
      cleanup();
      resolve();
    }, remaining);
    const onOnline = () => {
      cleanup();
      resolve();
    };
    const onAbort = () => {
      cleanup();
      reject(new DOMException('Aborted', 'AbortError'));
    };
    const cleanup = () => {
      window.clearTimeout(timer);
      window.removeEventListener('online', onOnline);
      signal?.removeEventListener('abort', onAbort);
    };
    window.addEventListener('online', onOnline, { once: true });
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export async function streamChatTurn(
  params: {
    threadId: string;
    message: string;
    idempotencyKey: string;
    editedMessageId?: number;
    signal?: AbortSignal;
    onStatus?: (status: 'waking' | 'reconnecting' | 'offline' | 'connected') => void;
  },
  onEvent: (eventName: string, data: Record<string, unknown>) => void,
  retryAuth = true,
): Promise<void> {
  const deadline = Date.now() + 90_000;
  let backoffMs = 1000;
  let hasConnectedOnce = false;
  let receivedDone = false;
  let authRetried = !retryAuth;
  let lastSeq = 0;

  while (true) {
    if (params.signal?.aborted) {
      throw new DOMException('Aborted', 'AbortError');
    }
    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      params.onStatus?.('offline');
      await waitForOnline(params.signal, deadline);
      if (Date.now() >= deadline) {
        throw new ApiClientError(0, 'offline', 'Network is offline. Please reconnect and retry.');
      }
      continue;
    }

    let res: Response;
    const usedToken = memoryAccessToken;
    try {
      res = await fetch('/api/agent/chat', {
        method: 'POST',
        credentials: 'include',
        signal: params.signal,
        headers: {
          'Content-Type': 'application/json',
          'Idempotency-Key': params.idempotencyKey,
          ...(lastSeq > 0 ? { 'Last-Event-ID': String(lastSeq) } : {}),
          ...(usedToken ? { Authorization: `Bearer ${usedToken}` } : {}),
        },
        body: JSON.stringify({
          thread_id: params.threadId,
          message: params.message,
          ...(params.editedMessageId ? { edited_message_id: params.editedMessageId } : {}),
        }),
      });
    } catch (err) {
      if (params.signal?.aborted || Date.now() >= deadline) {
        throw err;
      }
      params.onStatus?.(
        typeof navigator !== 'undefined' && !navigator.onLine
          ? 'offline'
          : hasConnectedOnce
            ? 'reconnecting'
            : 'waking',
      );
      if (hasConnectedOnce && lastSeq === 0) {
        onEvent('stream_reset', {});
      }
      await sleepWithAbort(
        Math.min(backoffMs, Math.max(250, deadline - Date.now())),
        params.signal,
      );
      backoffMs = Math.min(backoffMs * 2, 6000);
      continue;
    }

    if (res.status === 401 && !authRetried) {
      authRetried = true;
      const refreshed = await refreshSessionRequest();
      if (refreshed) {
        continue;
      }
      setMemoryTokens(null, null);
      onSessionExpiredCallback?.();
    }

    const isRetryableHttp = res.status === 502 || res.status === 503 || res.status === 504;
    if (isRetryableHttp && Date.now() < deadline) {
      params.onStatus?.(hasConnectedOnce ? 'reconnecting' : 'waking');
      if (hasConnectedOnce && lastSeq === 0) {
        onEvent('stream_reset', {});
      }
      await sleepWithAbort(
        Math.min(backoffMs, Math.max(250, deadline - Date.now())),
        params.signal,
      );
      backoffMs = Math.min(backoffMs * 2, 6000);
      continue;
    }

    if (res.status === 409 && Date.now() < deadline) {
      const parsedErr = await parseError(res);
      if (parsedErr.code === 'request_in_progress') {
        params.onStatus?.('reconnecting');
        if (hasConnectedOnce && lastSeq === 0) {
          onEvent('stream_reset', {});
        }
        await sleepWithAbort(
          Math.min(backoffMs, Math.max(250, deadline - Date.now())),
          params.signal,
        );
        backoffMs = Math.min(backoffMs * 1.5, 4000);
        continue;
      }
      throw parsedErr;
    }

    if (!res.ok) {
      throw await parseError(res);
    }

    hasConnectedOnce = true;
    backoffMs = 1000;
    params.onStatus?.('connected');
    const reader = res.body?.getReader();
    if (!reader) {
      throw new ApiClientError(500, 'stream_unavailable', 'Response stream unavailable');
    }

    const decoder = new TextDecoder();
    let buffer = '';
    try {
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
            if (line.startsWith(':')) {
              continue;
            }
            if (line.startsWith('event:')) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith('id:')) {
              const parsedId = Number(line.slice(3).trim());
              if (Number.isFinite(parsedId) && parsedId > lastSeq) {
                lastSeq = parsedId;
              }
            } else if (line.startsWith('data:')) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (dataLines.length > 0) {
            try {
              const parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
              if (typeof parsed.seq === 'number' && parsed.seq > lastSeq) {
                lastSeq = parsed.seq;
              }
              if (eventName === 'started') {
                params.onStatus?.('connected');
              }
              if (eventName === 'done') {
                receivedDone = true;
              }
              onEvent(eventName, parsed);
            } catch {
              // ignore malformed chunk
            }
          }
        }
      }
    } catch (readErr) {
      if (params.signal?.aborted || receivedDone || Date.now() >= deadline) {
        if (!receivedDone) throw readErr;
        return;
      }
      params.onStatus?.(
        typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'reconnecting',
      );
      if (lastSeq === 0) {
        onEvent('stream_reset', {});
      }
      await sleepWithAbort(
        Math.min(backoffMs, Math.max(250, deadline - Date.now())),
        params.signal,
      );
      backoffMs = Math.min(backoffMs * 2, 6000);
      continue;
    }

    if (receivedDone) {
      return;
    }
    if (params.signal?.aborted) {
      throw new DOMException('Aborted', 'AbortError');
    }
    if (Date.now() >= deadline) {
      throw new ApiClientError(
        504,
        'stream_interrupted',
        'Connection lost before response finished.',
      );
    }
    params.onStatus?.('reconnecting');
    if (lastSeq === 0) {
      onEvent('stream_reset', {});
    }
    await sleepWithAbort(Math.min(backoffMs, Math.max(250, deadline - Date.now())), params.signal);
    backoffMs = Math.min(backoffMs * 2, 6000);
  }
}

export async function confirmHitlRequest(body: {
  hitl_id: string;
  thread_id: string;
  decision: 'APPROVE' | 'REJECT';
  proceed_valid_only?: boolean;
  confirmed_mismatch?: boolean;
  apply_to_linked_record?: boolean;
}): Promise<{
  hitl_id: string;
  status: string;
  idempotent_replay: boolean;
  confirmation_message?: string;
  reason_code?: string | null;
  failed_step?: string | null;
  retryable?: boolean;
  result: unknown;
}> {
  return apiFetch('/api/agent/confirm', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export async function fetchSuggestions(): Promise<{ suggestions: string[] }> {
  return apiFetch('/api/agent/suggestions');
}

export async function restoreTrainerAdmin(
  trainerId: number,
): Promise<{ restored: boolean; trainer: Record<string, unknown> }> {
  return apiFetch(`/api/trainers/${trainerId}/restore`, { method: 'POST', body: '{}' });
}

export async function hardDeleteTrainerAdmin(
  trainerId: number,
  confirmName: string,
): Promise<{ hard_deleted: boolean; trainer_id: number }> {
  return apiFetch(`/api/trainers/${trainerId}/hard-delete`, {
    method: 'POST',
    body: JSON.stringify({ confirm_name: confirmName }),
  });
}

export async function fetchHistory(
  threadId: string,
  opts?: { beforeCursor?: string | null; limit?: number; signal?: AbortSignal },
): Promise<{
  thread_id: string;
  thread_title?: string | null;
  thread_version?: number;
  messages: HistoryMessage[];
  next_cursor?: string | null;
  has_more?: boolean;
  pending_hitl?: HITLRequest | null;
  active_bulk_jobs?: BulkJobStatus[];
}> {
  const params = new URLSearchParams({ thread_id: threadId });
  if (opts?.limit) params.set('limit', String(opts.limit));
  if (opts?.beforeCursor) params.set('before_cursor', opts.beforeCursor);
  return apiFetch(`/api/agent/history?${params.toString()}`, { signal: opts?.signal });
}

export async function renameThread(
  threadId: string,
  title: string,
): Promise<{ thread_id: string; title: string }> {
  return apiFetch(`/api/agent/threads/${encodeURIComponent(threadId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ title: title.trim().slice(0, 40) }),
  });
}

export async function fetchThreads(opts?: {
  cursor?: string | null;
  q?: string;
  limit?: number;
  signal?: AbortSignal;
}): Promise<{
  threads: ThreadSummary[];
  next_cursor?: string | null;
  has_more?: boolean;
  pending_hitl?: HITLRequest | null;
}> {
  const params = new URLSearchParams();
  params.set('limit', String(opts?.limit ?? 20));
  if (opts?.cursor) params.set('cursor', opts.cursor);
  if (opts?.q?.trim()) params.set('q', opts.q.trim());
  return apiFetch(`/api/agent/threads?${params.toString()}`, { signal: opts?.signal });
}

export async function fetchUnreadCount(): Promise<{ unread_count: number }> {
  return apiFetch('/api/notifications/unread-count');
}

export async function fetchNotifications(
  unreadOnly = false,
  opts?: { cursor?: string | null; limit?: number; signal?: AbortSignal },
): Promise<{
  notifications: NotificationItem[];
  next_cursor?: string | null;
  has_more?: boolean;
  pending_hitl?: HITLRequest | null;
}> {
  const params = new URLSearchParams({
    unread_only: unreadOnly ? 'true' : 'false',
    limit: String(opts?.limit ?? 20),
  });
  if (opts?.cursor) params.set('cursor', opts.cursor);
  return apiFetch(`/api/notifications?${params.toString()}`, { signal: opts?.signal });
}

export async function markNotificationsRead(
  notificationIds?: number[],
): Promise<{ marked_read: number }> {
  return apiFetch('/api/notifications/mark-read', {
    method: 'POST',
    body: JSON.stringify({ notification_ids: notificationIds ?? null }),
  });
}

export async function fetchCoachInbox(opts?: {
  cursor?: string | null;
  limit?: number;
  signal?: AbortSignal;
}): Promise<{
  emails: CoachEmailItem[];
  next_cursor?: string | null;
  has_more?: boolean;
  pending_hitl?: HITLRequest | null;
}> {
  const params = new URLSearchParams({ limit: String(opts?.limit ?? 20) });
  if (opts?.cursor) params.set('cursor', opts.cursor);
  return apiFetch(`/api/coach/emails?${params.toString()}`, { signal: opts?.signal });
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
  opts?: { limit?: number; offset?: number; signal?: AbortSignal },
): Promise<{ count: number; cohorts: CohortRecord[] }> {
  const params = new URLSearchParams();
  if (query?.trim()) params.set('query', query.trim());
  params.set('limit', String(opts?.limit ?? 24));
  params.set('offset', String(opts?.offset ?? 0));
  return apiFetch(`/api/cohorts?${params.toString()}`, { signal: opts?.signal });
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

export async function fetchTrainers(
  query?: string,
  opts?: { limit?: number; offset?: number; signal?: AbortSignal },
): Promise<{ count: number; trainers: TrainerRecord[] }> {
  const params = new URLSearchParams();
  if (query?.trim()) params.set('query', query.trim());
  params.set('limit', String(opts?.limit ?? 24));
  params.set('offset', String(opts?.offset ?? 0));
  return apiFetch(`/api/trainers?${params.toString()}`, { signal: opts?.signal });
}

export async function fetchTrainerDetail(trainerId: number): Promise<{ trainer: TrainerRecord }> {
  return apiFetch(`/api/trainers/${trainerId}`);
}

export interface InsightsSummary {
  role: Role;
  total_cohorts: number;
  pending_allocations?: number;
  active_trainers?: number;
  total_trainers?: number;
  pending_emails?: number;
  total_emails?: number;
  trainer_profile?: {
    current_workload: number;
    max_workload: number;
    available_from: string;
    available_till: string;
  } | null;
}

export async function fetchInsightsSummary(signal?: AbortSignal): Promise<InsightsSummary> {
  return apiFetch('/api/insights/summary', { signal });
}

export interface HitlOrResultResponse {
  status?: string;
  hitl_request?: HITLRequest;
  [key: string]: unknown;
}

export async function createCohort(body: {
  cohort_code: string;
  service_line: string;
  stream: string;
  required_skill: string;
  trainee_count: number;
  start_date: string;
  end_date: string;
  location: string;
  vertical?: string;
  coach_user_id?: number | null;
  leave_unassigned?: boolean;
}): Promise<{ cohort: CohortRecord }> {
  return apiFetch('/api/cohorts', { method: 'POST', body: JSON.stringify(body) });
}

export async function updateCohort(
  cohortId: number,
  body: Record<string, unknown>,
): Promise<{ cohort: CohortRecord; reallocated?: boolean }> {
  return apiFetch(`/api/cohorts/${cohortId}`, { method: 'PATCH', body: JSON.stringify(body) });
}

export async function deleteCohort(
  cohortId: number,
  expectedVersion?: number,
): Promise<HitlOrResultResponse> {
  const qs = expectedVersion !== undefined ? `?expected_version=${expectedVersion}` : '';
  return apiFetch(`/api/cohorts/${cohortId}${qs}`, { method: 'DELETE' });
}

export async function updateCohortStatus(
  cohortId: number,
  body: { status: string; reason?: string; trainer_id?: number; expected_version?: number },
): Promise<HitlOrResultResponse> {
  return apiFetch(`/api/cohorts/${cohortId}/status`, { method: 'PUT', body: JSON.stringify(body) });
}

export async function overrideCohortTrainer(
  cohortId: number,
  body: { trainer_id: number; reason: string },
): Promise<HitlOrResultResponse> {
  return apiFetch(`/api/cohorts/${cohortId}/override-trainer`, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export async function allocateCohort(cohortId: number): Promise<{ cohort: CohortRecord }> {
  return apiFetch(`/api/cohorts/${cohortId}/allocate`, { method: 'POST' });
}

export async function reallocateCohort(cohortId: number): Promise<{ cohort: CohortRecord }> {
  return apiFetch(`/api/cohorts/${cohortId}/reallocate`, { method: 'POST' });
}

export async function createTrainer(body: {
  name: string;
  email: string;
  password: string;
  skill_set: string;
  experience_years: number;
  available_from: string;
  available_till: string;
  max_workload: number;
}): Promise<{ trainer: TrainerRecord }> {
  return apiFetch('/api/trainers', { method: 'POST', body: JSON.stringify(body) });
}

export async function updateTrainer(
  trainerId: number,
  body: Record<string, unknown>,
): Promise<HitlOrResultResponse> {
  return apiFetch(`/api/trainers/${trainerId}`, { method: 'PATCH', body: JSON.stringify(body) });
}

export async function deleteTrainer(trainerId: number): Promise<HitlOrResultResponse> {
  return apiFetch(`/api/trainers/${trainerId}`, { method: 'DELETE' });
}

export async function fetchUsers(opts?: {
  query?: string;
  role?: Role | '';
  limit?: number;
  offset?: number;
  signal?: AbortSignal;
}): Promise<{ count: number; users: AdminUserItem[] }> {
  const params = new URLSearchParams();
  if (opts?.query?.trim()) params.set('query', opts.query.trim());
  if (opts?.role) params.set('role', opts.role);
  params.set('limit', String(opts?.limit ?? 30));
  params.set('offset', String(opts?.offset ?? 0));
  return apiFetch(`/api/users?${params.toString()}`, { signal: opts?.signal });
}

export async function createUser(body: {
  name: string;
  email: string;
  password?: string;
  role: Role;
}): Promise<{ user: AdminUserItem; invite_status?: string; invite_expires_at?: string | null }> {
  return apiFetch('/api/users', { method: 'POST', body: JSON.stringify(body) });
}

export async function updateUser(
  userId: number,
  body: {
    name?: string;
    email?: string;
    role?: Role;
    active?: boolean;
    confirm_email_change?: boolean;
  },
): Promise<HitlOrResultResponse & { user?: AdminUserItem }> {
  return apiFetch(`/api/users/${userId}`, { method: 'PATCH', body: JSON.stringify(body) });
}

export async function deleteUser(userId: number): Promise<HitlOrResultResponse> {
  return apiFetch(`/api/users/${userId}`, { method: 'DELETE' });
}

export async function executeSafeDeleteUser(
  userId: number,
  body: {
    confirm_email: string;
    delete_chat_history: boolean;
    cohort_reassignments: Record<string, number | null>;
  },
): Promise<{ deleted: boolean; user_id: number; email: string; summary: Record<string, number> }> {
  return apiFetch(`/api/users/${userId}`, { method: 'DELETE', body: JSON.stringify(body) });
}

export async function fetchUserDeletePreview(userId: number): Promise<UserDeletePreview> {
  return apiFetch(`/api/users/${encodeURIComponent(String(userId))}/delete-preview`);
}

export async function sendPasswordResetLink(userId: number): Promise<{
  user_id: number;
  email: string;
  reset_link_sent: boolean;
  sent_at: string;
  expires_at: string;
  message: string;
}> {
  return apiFetch(`/api/users/${userId}/password-reset`, { method: 'POST', body: '{}' });
}

export async function fetchCoaches(
  query?: string,
): Promise<{ count: number; coaches: CoachOption[] }> {
  const qs = query?.trim() ? `?query=${encodeURIComponent(query.trim())}` : '';
  return apiFetch(`/api/coaches${qs}`);
}

export async function fetchThreadState(
  threadId: string,
  afterSequence = 0,
  signal?: AbortSignal,
): Promise<ThreadStateResponse> {
  return apiFetch(
    `/api/agent/threads/${encodeURIComponent(threadId)}/state?after_sequence=${afterSequence}`,
    { signal },
  );
}

export async function resetUserPassword(
  userId: number,
  newPassword: string,
): Promise<{ user_id: number; password_reset: boolean }> {
  return apiFetch(`/api/users/${userId}/reset-password`, {
    method: 'POST',
    body: JSON.stringify({ new_password: newPassword }),
  });
}

export async function createNotification(body: {
  receiver_user_id: number;
  cohort_id?: number | null;
  notification_type: string;
  message: string;
}): Promise<{ created: boolean }> {
  return apiFetch('/api/notifications', { method: 'POST', body: JSON.stringify(body) });
}

export async function deleteNotification(notificationId: number): Promise<{ deleted: boolean }> {
  return apiFetch(`/api/notifications/${notificationId}`, { method: 'DELETE' });
}

export async function fetchAuditLogs(opts?: {
  actor_user_id?: number;
  tool_name?: string;
  date_from?: string;
  date_to?: string;
  limit?: number;
  before_id?: number;
  signal?: AbortSignal;
}): Promise<{ logs: AuditLogItem[]; next_id: number | null; has_more: boolean }> {
  const params = new URLSearchParams();
  if (opts?.actor_user_id) params.set('actor_user_id', String(opts.actor_user_id));
  if (opts?.tool_name?.trim()) params.set('tool_name', opts.tool_name.trim());
  if (opts?.date_from?.trim()) params.set('date_from', opts.date_from.trim());
  if (opts?.date_to?.trim()) params.set('date_to', opts.date_to.trim());
  if (opts?.before_id) params.set('before_id', String(opts.before_id));
  params.set('limit', String(opts?.limit ?? 30));
  return apiFetch(`/api/audit?${params.toString()}`, { signal: opts?.signal });
}

export async function fetchSnapshotRows(
  snapshotId: string,
  limit = 50,
  offset = 0,
): Promise<SnapshotRowsPage> {
  return apiFetch(
    `/api/agent/snapshots/${encodeURIComponent(snapshotId)}/rows?limit=${limit}&offset=${offset}`,
  );
}

export async function fetchBulkJobStatus(jobId: string): Promise<BulkJobStatus> {
  return apiFetch(`/api/agent/bulk-jobs/${encodeURIComponent(jobId)}`);
}

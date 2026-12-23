import { useQuery, useQueryClient, type InfiniteData } from '@tanstack/react-query';
import { useVirtualizer } from '@tanstack/react-virtual';
import {
  ArrowDown,
  ArrowUp,
  Check,
  Copy,
  Menu,
  PanelRight,
  Pencil,
  Plus,
  RotateCcw,
  Square,
  X,
} from 'lucide-react';
import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { CoachSelectorCard } from '../../components/CoachSelectorCard';
import { CohortCard } from '../../components/CohortCard';
import { CohortResultList } from '../../components/CohortResultList';
import { ConfirmationCard } from '../../components/ConfirmationCard';
import { InsightsPanel } from '../../components/InsightsPanel';
import { MarkdownContent } from '../../components/MarkdownContent';
import { ResultTable } from '../../components/ResultTable';
import { ScoreBreakdownCard } from '../../components/ScoreBreakdownCard';
import { StatusBadge } from '../../components/StatusBadge';
import { ToolActivity } from '../../components/ToolActivity';
import { TrainerCard } from '../../components/TrainerCard';
import { TrainMateLogo } from '../../components/TrainMateLogo';
import {
  confirmHitlRequest,
  fetchHistory,
  fetchSuggestions,
  fetchThreadState,
  renameThread,
  streamChatTurn,
} from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { useShell } from '../../lib/shellContext';
import type {
  BulkJobStatus,
  CardData,
  ChatMessage,
  HITLRequest,
  HistoryMessage,
  ThreadSummary,
  ToolEvent,
} from '../../lib/types';

function mapHistoryMessages(threadId: string, rows: HistoryMessage[]): ChatMessage[] {
  return rows.map((m) => {
    const pendingHitl: HITLRequest | null = m.hitl_id
      ? {
          hitl_id: m.hitl_id,
          thread_id: threadId,
          action_name: m.hitl_action_name ?? 'Protected Action',
          tool_name: '',
          target_ids: m.hitl_target_ids ?? [],
          consequence_summary: m.hitl_consequence_summary ?? '',
          status: (m.hitl_status as HITLRequest['status']) ?? 'PENDING',
          expires_at: m.hitl_expires_at ?? new Date().toISOString(),
        }
      : null;
    return {
      id: String(m.message_id),
      role: m.role,
      content: m.content,
      tool_events: (m.tool_events ?? []) as unknown as ToolEvent[],
      cards: (m.cards ?? []) as unknown as CardData[],
      pending_hitl: pendingHitl,
      created_at: m.created_at,
    };
  });
}

function formatMessageTime(iso?: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function makeId(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const INSIGHTS_STORAGE_KEY = 'tm_insights_collapsed';

function readDraft(tid: string): string {
  try {
    return window.localStorage.getItem(`tm_draft_${tid}`) ?? '';
  } catch {
    return '';
  }
}

function writeDraft(tid: string, value: string): void {
  try {
    if (value) {
      window.localStorage.setItem(`tm_draft_${tid}`, value);
    } else {
      window.localStorage.removeItem(`tm_draft_${tid}`);
    }
  } catch {
    // ignore storage errors
  }
}

function removeDraft(tid: string): void {
  try {
    window.localStorage.removeItem(`tm_draft_${tid}`);
  } catch {
    // ignore storage errors
  }
}

type ConnectionStatus = 'idle' | 'waking' | 'reconnecting' | 'offline';

interface ChatMessageRowProps {
  msg: ChatMessage;
  isStreamingRow: boolean;
  connectionStatus: ConnectionStatus;
  userInitial: string;
  isCopied: boolean;
  onCopy: (id: string, text: string) => void;
  renderCard: (card: CardData, idx: number) => ReactNode;
  onConfirm: (
    hitlId: string,
    tid: string,
    decision: 'APPROVE' | 'REJECT',
    opts?: {
      proceed_valid_only?: boolean;
      confirmed_mismatch?: boolean;
      apply_to_linked_record?: boolean;
    },
  ) => Promise<void>;
}

const ChatMessageRow = memo(function ChatMessageRow({
  msg,
  isStreamingRow,
  connectionStatus,
  userInitial,
  isCopied,
  onCopy,
  renderCard,
  onConfirm,
}: ChatMessageRowProps) {
  const showTyping = isStreamingRow && msg.role === 'assistant' && !msg.content;
  const ts = formatMessageTime(msg.created_at);

  if (msg.role === 'user') {
    return (
      <div className="msg-row-user" data-testid="chat-message-row">
        <div className="msg-bubble-user">
          <div>{msg.content}</div>
          {ts || msg.status === 'sending' || msg.status === 'failed' ? (
            <div
              className="num"
              style={{
                fontSize: '11px',
                color: msg.status === 'failed' ? 'var(--status-danger-fg)' : 'var(--ink-muted)',
                textAlign: 'right',
                marginTop: '4px',
              }}
            >
              {msg.status === 'failed' ? 'Not sent' : msg.status === 'sending' ? 'Sending...' : ts}
            </div>
          ) : null}
        </div>
        <span
          aria-hidden="true"
          style={{
            width: '28px',
            height: '28px',
            borderRadius: '50%',
            background: 'var(--brand)',
            color: 'var(--ink-on-brand)',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: '12px',
            fontWeight: 700,
            flexShrink: 0,
          }}
        >
          {userInitial}
        </span>
      </div>
    );
  }

  if (msg.role === 'system') {
    return (
      <div
        data-testid="chat-message-row"
        style={{
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-secondary)',
          padding: '6px 12px',
          background: 'var(--bg-subtle)',
          borderRadius: 'var(--radius-md)',
          alignSelf: 'flex-start',
        }}
      >
        {msg.content}
      </div>
    );
  }

  return (
    <div className="msg-row-assistant" data-testid="chat-message-row">
      <span className="hide-on-xs" style={{ flexShrink: 0 }}>
        <TrainMateLogo compact size={26} />
      </span>
      <div className="msg-bubble-assistant">
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 'var(--space-2)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'baseline',
              gap: 'var(--space-2)',
            }}
          >
            <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600 }}>TrainMate</span>
            {ts ? (
              <span className="num" style={{ fontSize: '11px', color: 'var(--ink-muted)' }}>
                {ts}
              </span>
            ) : null}
          </div>

          {msg.content && !showTyping ? (
            <button
              type="button"
              className="btn btn-ghost"
              style={{
                minHeight: '28px',
                padding: '0 8px',
                fontSize: '11px',
                color: 'var(--ink-muted)',
              }}
              onClick={() => onCopy(msg.id, msg.content)}
              aria-label="Copy assistant response"
            >
              {isCopied ? (
                <>
                  <Check size={12} strokeWidth={2} aria-hidden="true" />
                  <span>Copied</span>
                </>
              ) : (
                <>
                  <Copy size={12} strokeWidth={1.75} aria-hidden="true" />
                  <span>Copy</span>
                </>
              )}
            </button>
          ) : null}
        </div>

        {msg.tool_events && msg.tool_events.length > 0 ? (
          <ToolActivity events={msg.tool_events} />
        ) : null}

        {showTyping ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
            <div className="typing-dots" aria-label="Assistant is thinking">
              <span />
              <span />
              <span />
            </div>
            {connectionStatus !== 'idle' ? (
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                {connectionStatus === 'offline'
                  ? 'Waiting for network...'
                  : connectionStatus === 'reconnecting'
                    ? 'Connection lost — reconnecting...'
                    : 'Waking up server...'}
              </span>
            ) : null}
          </div>
        ) : isStreamingRow ? (
          <div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.65 }}>{msg.content}</div>
        ) : (
          <MarkdownContent content={msg.content} />
        )}

        {msg.cards && msg.cards.length > 0 ? (
          <div
            style={{
              width: '100%',
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-2)',
            }}
          >
            {msg.cards.map((c, cIdx) => renderCard(c, cIdx))}
          </div>
        ) : null}

        {msg.pending_hitl ? (
          <div style={{ width: '100%', maxWidth: '580px' }}>
            <ConfirmationCard hitl={msg.pending_hitl} onDecide={onConfirm} />
          </div>
        ) : null}
      </div>
    </div>
  );
});

export default function ChatWorkspace() {
  const { user } = useAuth();
  const { openMobileSidebar, online } = useShell();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { threadId: paramThread } = useParams<{ threadId?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();

  const urlThread = paramThread || searchParams.get('thread');
  const urlNew = searchParams.get('new');

  const [threadId, setThreadId] = useState<string>(() => urlThread || makeId());
  const [threadTitle, setThreadTitle] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState<boolean>(false);
  const [titleDraft, setTitleDraft] = useState<string>('');
  const [savingTitle, setSavingTitle] = useState<boolean>(false);
  const [isLocalNewThread, setIsLocalNewThread] = useState<boolean>(() => !urlThread);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeBulkJobs, setActiveBulkJobs] = useState<BulkJobStatus[]>([]);
  const [draft, setDraft] = useState<string>(() => readDraft(urlThread || 'new'));
  const [streaming, setStreaming] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>('idle');
  const [streamError, setStreamError] = useState<string | null>(null);
  const [lastFailedSend, setLastFailedSend] = useState<{
    message: string;
    key: string;
    assistantMsgId: string;
  } | null>(null);
  const [contextOpen, setContextOpen] = useState(false);
  const [insightsCollapsed, setInsightsCollapsed] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return window.localStorage.getItem(INSIGHTS_STORAGE_KEY) === 'true';
  });
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const [oldestCursor, setOldestCursor] = useState<string | null>(null);
  const [hasOlder, setHasOlder] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [loadOlderError, setLoadOlderError] = useState<string | null>(null);

  const toggleInsightsCollapsed = () => {
    setInsightsCollapsed((prev) => {
      const next = !prev;
      window.localStorage.setItem(INSIGHTS_STORAGE_KEY, String(next));
      return next;
    });
  };

  const handleCopyMessage = useCallback(async (id: string, text: string) => {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedMsgId(id);
      window.setTimeout(() => {
        setCopiedMsgId((curr) => (curr === id ? null : curr));
      }, 1800);
    } catch {
      // clipboard unavailable
    }
  }, []);

  useEffect(() => {
    if (!contextOpen) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') setContextOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [contextOpen]);

  const activeBreakdownCard = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      const cards = messages[i]?.cards ?? [];
      for (let j = cards.length - 1; j >= 0; j -= 1) {
        const card = cards[j];
        if (card?.type === 'score_breakdown' && card.breakdown) {
          return card;
        }
      }
    }
    return null;
  }, [messages]);

  const activeHitl = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      const hitl = messages[i]?.pending_hitl;
      if (hitl) return hitl;
    }
    return null;
  }, [messages]);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const activeThreadRef = useRef<string>(threadId);
  const isLocalNewRef = useRef<boolean>(isLocalNewThread);
  const threadVersionRef = useRef<number | null>(null);
  const lastSequenceRef = useRef<number>(0);
  const lastAppliedHistoryAtRef = useRef<number>(0);
  const tokenBufferRef = useRef<string>('');
  const rafIdRef = useRef<number | null>(null);
  const nearBottomRef = useRef(true);
  const pendingPrependAdjustRef = useRef<{
    prevScrollHeight: number;
    prevScrollTop: number;
  } | null>(null);

  useEffect(() => {
    activeThreadRef.current = threadId;
    setDraft(readDraft(threadId));
  }, [threadId]);

  useEffect(() => {
    isLocalNewRef.current = isLocalNewThread;
  }, [isLocalNewThread]);

  useEffect(() => {
    return () => {
      if (rafIdRef.current !== null) {
        window.cancelAnimationFrame(rafIdRef.current);
      }
    };
  }, []);

  // Sync URL thread selection or "New Chat" trigger from sidebar
  useEffect(() => {
    if (urlThread && urlThread !== threadId) {
      abortRef.current?.abort();
      if (rafIdRef.current !== null) {
        window.cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
      tokenBufferRef.current = '';
      setStreaming(false);
      setConnectionStatus('idle');
      setIsLocalNewThread(false);
      setThreadId(urlThread);
      setThreadTitle(null);
      setEditingTitle(false);
      setMessages([]);
      setActiveBulkJobs([]);
      threadVersionRef.current = null;
      lastSequenceRef.current = 0;
      lastAppliedHistoryAtRef.current = 0;
      setStreamError(null);
      setOldestCursor(null);
      setHasOlder(false);
      setLoadingOlder(false);
      setLoadOlderError(null);
      nearBottomRef.current = true;
    }
  }, [urlThread, threadId]);

  useEffect(() => {
    if (!urlNew) return;
    abortRef.current?.abort();
    if (rafIdRef.current !== null) {
      window.cancelAnimationFrame(rafIdRef.current);
      rafIdRef.current = null;
    }
    tokenBufferRef.current = '';
    setStreaming(false);
    setConnectionStatus('idle');
    setIsLocalNewThread(true);
    setThreadId(makeId());
    setThreadTitle(null);
    setEditingTitle(false);
    setMessages([]);
    setActiveBulkJobs([]);
    threadVersionRef.current = null;
    lastSequenceRef.current = 0;
    lastAppliedHistoryAtRef.current = 0;
    setStreamError(null);
    setLastFailedSend(null);
    setOldestCursor(null);
    setHasOlder(false);
    setLoadingOlder(false);
    setLoadOlderError(null);
    nearBottomRef.current = true;
    setSearchParams({}, { replace: true });
    textareaRef.current?.focus();
  }, [urlNew, setSearchParams]);

  const historyQuery = useQuery({
    queryKey: ['history', threadId],
    queryFn: ({ signal }) => fetchHistory(threadId, { limit: 50, signal }),
    enabled: Boolean(user) && Boolean(threadId) && !isLocalNewThread && !streaming,
    staleTime: 30_000,
  });

  const suggestionsQuery = useQuery({
    queryKey: ['agent-suggestions', user?.role],
    queryFn: fetchSuggestions,
    enabled: Boolean(user) && messages.length === 0,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (!historyQuery.data || isLocalNewThread || streaming) return;
    if (historyQuery.data.thread_id && historyQuery.data.thread_id !== threadId) return;
    if (historyQuery.dataUpdatedAt <= lastAppliedHistoryAtRef.current) return;
    lastAppliedHistoryAtRef.current = historyQuery.dataUpdatedAt;
    const mapped = mapHistoryMessages(threadId, historyQuery.data.messages);
    let maxSeq = 0;
    for (const m of historyQuery.data.messages) {
      if (typeof m.sequence === 'number' && m.sequence > maxSeq) maxSeq = m.sequence;
    }
    lastSequenceRef.current = maxSeq;
    if (typeof historyQuery.data.thread_title === 'string' && historyQuery.data.thread_title) {
      setThreadTitle(historyQuery.data.thread_title);
    }
    if (typeof historyQuery.data.thread_version === 'number') {
      threadVersionRef.current = historyQuery.data.thread_version;
    }
    setActiveBulkJobs(historyQuery.data.active_bulk_jobs ?? []);
    const pending = historyQuery.data.pending_hitl;
    if (
      pending &&
      !mapped.some((m) =>
        m.cards?.some((c) => c.type === 'hitl_confirmation' && c.hitl?.hitl_id === pending.hitl_id),
      )
    ) {
      mapped.push({
        id: `hitl-pending-${pending.hitl_id}`,
        role: 'assistant',
        content: `Pending confirmation: ${pending.action_name}. Use the Confirm or Cancel button below.`,
        cards: [{ type: 'hitl_confirmation', hitl: pending }],
      });
    }
    setMessages(mapped);
    setOldestCursor(historyQuery.data.next_cursor ?? null);
    setHasOlder(Boolean(historyQuery.data.has_more));
    setLoadOlderError(null);
  }, [historyQuery.data, historyQuery.dataUpdatedAt, threadId, isLocalNewThread, streaming]);

  // Multi-tab sync (Section 11.4): poll thread version every 4s while visible and idle
  useEffect(() => {
    if (!user || !threadId || isLocalNewThread || streaming) return;
    let cancelled = false;
    const poll = async () => {
      if (document.visibilityState !== 'visible' || cancelled) return;
      try {
        const state = await fetchThreadState(threadId, lastSequenceRef.current);
        if (cancelled || activeThreadRef.current !== threadId) return;
        const versionChanged =
          threadVersionRef.current !== null && state.version !== threadVersionRef.current;
        threadVersionRef.current = state.version;
        setActiveBulkJobs(state.active_bulk_jobs ?? []);

        if (state.new_messages && state.new_messages.length > 0) {
          const incoming = mapHistoryMessages(threadId, state.new_messages);
          let maxSeq = lastSequenceRef.current;
          for (const m of state.new_messages) {
            if (typeof m.sequence === 'number' && m.sequence > maxSeq) maxSeq = m.sequence;
          }
          lastSequenceRef.current = maxSeq;
          setMessages((prev) => {
            const seen = new Set(prev.map((p) => p.id));
            const fresh = incoming.filter((m) => !seen.has(m.id));
            return fresh.length > 0 ? [...prev, ...fresh] : prev;
          });
        }

        const remoteHitlId = state.pending_hitl?.hitl_id ?? null;
        const remoteHitlStatus = state.pending_hitl?.status ?? null;
        const localHitlId = activeHitl?.hitl_id ?? null;
        const localHitlStatus = activeHitl?.status ?? null;
        if (
          versionChanged ||
          remoteHitlId !== localHitlId ||
          remoteHitlStatus !== localHitlStatus
        ) {
          void queryClient.invalidateQueries({ queryKey: ['history', threadId] });
        }
      } catch {
        // Ignore transient polling failures
      }
    };
    const timer = window.setInterval(() => void poll(), 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [user, threadId, isLocalNewThread, streaming, activeHitl, queryClient]);

  const loadOlderMessages = useCallback(async () => {
    if (!threadId || !hasOlder || !oldestCursor || loadingOlder) return;
    const el = scrollRef.current;
    if (el) {
      pendingPrependAdjustRef.current = {
        prevScrollHeight: el.scrollHeight,
        prevScrollTop: el.scrollTop,
      };
    }
    setLoadingOlder(true);
    setLoadOlderError(null);
    try {
      const res = await fetchHistory(threadId, { beforeCursor: oldestCursor, limit: 50 });
      const older = mapHistoryMessages(threadId, res.messages);
      setMessages((prev) => {
        const existingIds = new Set(prev.map((m) => m.id));
        const deduped = older.filter((m) => !existingIds.has(m.id));
        return [...deduped, ...prev];
      });
      setOldestCursor(res.next_cursor ?? null);
      setHasOlder(Boolean(res.has_more));
    } catch (err) {
      pendingPrependAdjustRef.current = null;
      setLoadOlderError(err instanceof Error ? err.message : 'Failed to load older messages');
    } finally {
      setLoadingOlder(false);
    }
  }, [threadId, hasOlder, oldestCursor, loadingOlder]);

  // Auto-grow textarea height smoothly
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [draft]);

  // Smart auto-scroll + load older messages when scrolling near top
  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    nearBottomRef.current = distance < 120;
    setShowScrollBottom(distance > 220);

    if (el.scrollTop < 120 && hasOlder && !loadingOlder && !historyQuery.isLoading) {
      void loadOlderMessages();
    }
  }, [hasOlder, loadingOlder, historyQuery.isLoading, loadOlderMessages]);

  const scrollToBottom = () => {
    const el = scrollRef.current;
    if (!el) return;
    nearBottomRef.current = true;
    setShowScrollBottom(false);
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
  };

  useLayoutEffect(() => {
    const adj = pendingPrependAdjustRef.current;
    const el = scrollRef.current;
    if (adj && el) {
      const delta = el.scrollHeight - adj.prevScrollHeight;
      el.scrollTop = adj.prevScrollTop + delta;
      pendingPrependAdjustRef.current = null;
      return;
    }
    if (el && nearBottomRef.current) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, streaming]);

  const isVirtualized = messages.length > 80;
  const virtualizer = useVirtualizer({
    count: isVirtualized ? messages.length : 0,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 112,
    overscan: 6,
    getItemKey: (index) => messages[index]?.id ?? index,
  });

  const sendMessage = useCallback(
    async (text: string, existingKey?: string, existingAssistantId?: string) => {
      const trimmed = text.trim();
      if (!trimmed || streaming) return;

      const activeThreadId = threadId;
      const idempotencyKey = existingKey ?? makeId();
      const userMsgId = `u-${makeId()}`;
      const assistantMsgId = existingAssistantId ?? `a-${makeId()}`;

      nearBottomRef.current = true;
      setStreamError(null);
      setLastFailedSend(null);
      setConnectionStatus('idle');
      const wasLocalNew = isLocalNewRef.current;
      if (wasLocalNew) {
        navigate(`/chat/${encodeURIComponent(activeThreadId)}`, { replace: true });
      }
      if (!existingKey) {
        setDraft('');
        removeDraft(activeThreadId);
        setMessages((prev) => [
          ...prev,
          { id: userMsgId, role: 'user', content: trimmed, status: 'sending' },
          { id: assistantMsgId, role: 'assistant', content: '', tool_events: [], cards: [] },
        ]);
      } else if (existingAssistantId) {
        // Reuse the failed assistant bubble in-place (never append duplicate empty bubbles!)
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === existingAssistantId
              ? { ...msg, content: '', tool_events: [], cards: [] }
              : msg,
          ),
        );
      } else {
        setMessages((prev) => [
          ...prev,
          { id: assistantMsgId, role: 'assistant', content: '', tool_events: [], cards: [] },
        ]);
      }

      // Keep composer focused after sending
      textareaRef.current?.focus();

      setStreaming(true);
      const controller = new AbortController();
      abortRef.current = controller;
      tokenBufferRef.current = '';
      const wakingTimer = window.setTimeout(() => {
        if (activeThreadRef.current === activeThreadId) {
          setConnectionStatus((curr) => (curr === 'idle' ? 'waking' : curr));
        }
      }, 3000);

      const flushTokens = () => {
        rafIdRef.current = null;
        const buffered = tokenBufferRef.current;
        tokenBufferRef.current = '';
        if (!buffered || activeThreadRef.current !== activeThreadId) return;
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantMsgId ? { ...msg, content: msg.content + buffered } : msg,
          ),
        );
      };

      try {
        await streamChatTurn(
          {
            threadId: activeThreadId,
            message: trimmed,
            idempotencyKey,
            signal: controller.signal,
            onStatus: (status) => {
              if (activeThreadRef.current !== activeThreadId) return;
              if (status === 'connected') {
                window.clearTimeout(wakingTimer);
                setConnectionStatus('idle');
              } else {
                setConnectionStatus(status);
              }
            },
          },
          (eventName, data) => {
            if (activeThreadRef.current !== activeThreadId) return;
            if (data.thread_id && String(data.thread_id) !== activeThreadRef.current) return;

            if (eventName === 'stream_reset') {
              if (rafIdRef.current !== null) {
                window.cancelAnimationFrame(rafIdRef.current);
                rafIdRef.current = null;
              }
              tokenBufferRef.current = '';
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? { ...msg, content: '', tool_events: [], cards: [] }
                    : msg,
                ),
              );
              return;
            }

            if (eventName === 'started') {
              window.clearTimeout(wakingTimer);
              setConnectionStatus('idle');
              if (!existingKey) {
                setMessages((prev) =>
                  prev.map((msg) =>
                    msg.id === userMsgId
                      ? {
                          ...msg,
                          status: 'sent',
                          server_id:
                            typeof data.user_message_id === 'number'
                              ? data.user_message_id
                              : msg.server_id,
                        }
                      : msg,
                  ),
                );
              }
              return;
            }

            if (eventName === 'token') {
              tokenBufferRef.current += String(data.delta ?? '');
              if (rafIdRef.current === null) {
                rafIdRef.current = window.requestAnimationFrame(flushTokens);
              }
              return;
            }

            if (eventName === 'done') {
              if (rafIdRef.current !== null) {
                window.cancelAnimationFrame(rafIdRef.current);
                rafIdRef.current = null;
              }
              const leftover = tokenBufferRef.current;
              tokenBufferRef.current = '';
              lastAppliedHistoryAtRef.current = Date.now();
              if (isLocalNewRef.current) {
                isLocalNewRef.current = false;
                setIsLocalNewThread(false);
              }
              if (typeof data.thread_title === 'string' && data.thread_title) {
                setThreadTitle(data.thread_title);
              }
              setMessages((prev) =>
                prev.map((msg) => {
                  if (msg.id === userMsgId) {
                    return { ...msg, status: 'sent' };
                  }
                  if (msg.id === assistantMsgId) {
                    return {
                      ...msg,
                      server_id:
                        typeof data.assistant_message_id === 'number'
                          ? data.assistant_message_id
                          : msg.server_id,
                      content: String(data.content ?? msg.content + leftover),
                      tool_events: (data.tool_events as ToolEvent[] | undefined) ?? msg.tool_events,
                      cards: (data.cards as CardData[] | undefined) ?? msg.cards,
                      pending_hitl:
                        (data.pending_hitl as HITLRequest | null | undefined) ?? msg.pending_hitl,
                    };
                  }
                  return msg;
                }),
              );
              return;
            }

            setMessages((prev) =>
              prev.map((msg) => {
                if (msg.id !== assistantMsgId) return msg;
                if (eventName === 'tool_started') {
                  const nextEvents: ToolEvent[] = [
                    ...(msg.tool_events ?? []),
                    { tool: String(data.tool ?? 'tool'), status: 'running' },
                  ];
                  return { ...msg, tool_events: nextEvents };
                }
                if (eventName === 'tool_finished') {
                  const toolName = String(data.tool ?? 'tool');
                  const updated = [...(msg.tool_events ?? [])];
                  const idx = updated.findIndex(
                    (e) => e.tool === toolName && e.status === 'running',
                  );
                  const entry: ToolEvent = {
                    tool: toolName,
                    ok: Boolean(data.ok),
                    summary: data.summary ? String(data.summary) : undefined,
                    error: data.error ? String(data.error) : undefined,
                    status: data.ok ? 'done' : 'error',
                  };
                  if (idx >= 0) updated[idx] = entry;
                  else updated.push(entry);
                  return { ...msg, tool_events: updated };
                }
                if (eventName === 'confirmation_required') {
                  return { ...msg, pending_hitl: data as unknown as HITLRequest };
                }
                if (eventName === 'error') {
                  setStreamError(String(data.message ?? 'Error occurred'));
                  return msg;
                }
                return msg;
              }),
            );
          },
        );

        // Update local threads cache immediately instead of forcing a blocking round-trip
        queryClient.setQueriesData<
          InfiniteData<{
            threads: ThreadSummary[];
            next_cursor?: string | null;
            has_more?: boolean;
          }>
        >({ queryKey: ['threads', user?.user_id] }, (old) => {
          if (!old || old.pages.length === 0) return old;
          const nowIso = new Date().toISOString();
          const existing = old.pages
            .flatMap((p) => p.threads)
            .find((t) => t.thread_id === activeThreadId);
          const updatedItem: ThreadSummary = existing
            ? { ...existing, updated_at: nowIso }
            : {
                thread_id: activeThreadId,
                title: trimmed.slice(0, 80),
                active_role: user?.role ?? 'COACH',
                updated_at: nowIso,
              };
          const pages = old.pages.map((p, idx) => {
            const filtered = p.threads.filter((t) => t.thread_id !== activeThreadId);
            return idx === 0
              ? { ...p, threads: [updatedItem, ...filtered] }
              : { ...p, threads: filtered };
          });
          return { ...old, pages };
        });
        void queryClient.invalidateQueries({ queryKey: ['unread-count'] });
      } catch (err) {
        if (controller.signal.aborted) {
          if (activeThreadRef.current === activeThreadId) {
            setMessages((prev) =>
              prev.map((msg) =>
                msg.id === assistantMsgId && !msg.content
                  ? { ...msg, content: 'Response stream stopped by user.' }
                  : msg,
              ),
            );
          }
        } else if (activeThreadRef.current === activeThreadId) {
          const msgText = err instanceof Error ? err.message : 'Unable to reach server';
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id === userMsgId && !existingKey) {
                return { ...m, status: 'failed' };
              }
              if (m.id === assistantMsgId) {
                return {
                  ...m,
                  tool_events: (m.tool_events ?? []).map((ev) =>
                    ev.status === 'running'
                      ? { ...ev, status: 'error', ok: false, error: 'Connection interrupted' }
                      : ev,
                  ),
                };
              }
              return m;
            }),
          );
          setStreamError(msgText);
          setLastFailedSend({ message: trimmed, key: idempotencyKey, assistantMsgId });
        }
      } finally {
        window.clearTimeout(wakingTimer);
        if (rafIdRef.current !== null) {
          window.cancelAnimationFrame(rafIdRef.current);
          rafIdRef.current = null;
        }
        if (activeThreadRef.current === activeThreadId) {
          setStreaming(false);
          setConnectionStatus('idle');
          abortRef.current = null;
          textareaRef.current?.focus();
        }
      }
    },
    [navigate, queryClient, streaming, threadId, user?.role, user?.user_id],
  );

  // Automatically resume a failed send when network connectivity comes back (ChatGPT-style)
  useEffect(() => {
    const onOnline = () => {
      if (lastFailedSend && !streaming) {
        void sendMessage(lastFailedSend.message, lastFailedSend.key, lastFailedSend.assistantMsgId);
      }
    };
    window.addEventListener('online', onOnline);
    return () => window.removeEventListener('online', onOnline);
  }, [lastFailedSend, streaming, sendMessage]);

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleConfirm = async (
    hitlId: string,
    tid: string,
    decision: 'APPROVE' | 'REJECT',
    opts?: {
      proceed_valid_only?: boolean;
      confirmed_mismatch?: boolean;
      apply_to_linked_record?: boolean;
    },
  ) => {
    const res = await confirmHitlRequest({
      hitl_id: hitlId,
      thread_id: tid,
      decision,
      ...opts,
    });
    setMessages((prev) => {
      const updated = prev.map((m) =>
        m.pending_hitl?.hitl_id === hitlId
          ? {
              ...m,
              pending_hitl: {
                ...m.pending_hitl,
                status: res.status as HITLRequest['status'],
                reason_code: res.reason_code ?? m.pending_hitl.reason_code,
                failed_step: res.failed_step ?? m.pending_hitl.failed_step,
                error_message:
                  res.status === 'FAILED' ? (res.confirmation_message ?? 'Action failed') : null,
              },
            }
          : m,
      );
      if (res.confirmation_message) {
        return [
          ...updated,
          {
            id: `sys-${hitlId}-${Date.now()}`,
            role: 'system' as const,
            content: res.confirmation_message,
            created_at: new Date().toISOString(),
          },
        ];
      }
      return updated;
    });
    await queryClient.invalidateQueries({ queryKey: ['history', threadId] });
    await queryClient.invalidateQueries({ queryKey: ['unread-count'] });
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (streaming) {
      handleStop();
      return;
    }
    void sendMessage(draft);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!streaming && draft.trim()) void sendMessage(draft);
    }
  };

  const renderCard = (card: CardData, idx: number) => {
    if (card.type === 'result_table' && card.entity && Array.isArray(card.rows)) {
      return (
        <ResultTable
          key={`rt-${idx}`}
          entity={card.entity}
          totalCount={Number(card.total_count ?? card.rows.length)}
          initialRows={card.rows}
          nextCursor={card.next_cursor}
          snapshotId={card.snapshot_id}
          filterSummary={card.filter_summary}
          definitionUsed={card.definition_used}
        />
      );
    }
    if (card.type === 'coach_selector' && Array.isArray(card.coaches)) {
      return (
        <CoachSelectorCard
          key={`cs-${idx}`}
          coaches={card.coaches}
          disabled={streaming}
          onSelect={(text) => void sendMessage(text)}
        />
      );
    }
    if (card.type === 'cohort' && card.cohort) {
      return <CohortCard key={`c-${idx}`} cohort={card.cohort} />;
    }
    if (card.type === 'cohort_list' && Array.isArray(card.cohorts)) {
      return (
        <CohortResultList
          key={`cl-${idx}`}
          cohorts={card.cohorts}
          onInspectAllocation={() => setContextOpen(true)}
        />
      );
    }
    if (card.type === 'trainer' && card.trainer) {
      return <TrainerCard key={`t-${idx}`} trainer={card.trainer} />;
    }
    if (card.type === 'trainer_list' && Array.isArray(card.trainers)) {
      return (
        <div
          key={`tl-${idx}`}
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 300px), 1fr))',
            gap: 'var(--space-2)',
          }}
        >
          {card.trainers.map((t) => (
            <TrainerCard key={t.trainer_id} trainer={t} />
          ))}
        </div>
      );
    }
    if (card.type === 'score_breakdown' && card.breakdown) {
      return (
        <ScoreBreakdownCard
          key={`sb-${idx}`}
          cohortCode={card.cohort_code}
          trainerName={card.trainer_name}
          breakdown={card.breakdown}
        />
      );
    }
    if (card.type === 'notifications' && Array.isArray(card.notifications)) {
      const notifs = card.notifications;
      return (
        <div
          key={`nf-${idx}`}
          className="card"
          style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}
        >
          {notifs.map((n) => (
            <div
              key={n.notification_id}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: 'var(--space-2)',
                flexWrap: 'wrap',
                paddingBottom: '6px',
                borderBottom: '1px solid var(--border-subtle)',
                fontSize: 'var(--text-xs)',
              }}
            >
              <div>
                <div
                  style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '2px' }}
                >
                  <StatusBadge status={n.notification_type} />
                  <span>{n.is_read ? 'Read' : 'Unread'}</span>
                </div>
                <div style={{ fontSize: 'var(--text-sm)' }}>{n.message}</div>
              </div>
              <span className="num" style={{ color: 'var(--ink-muted)' }}>
                {new Date(n.created_date).toLocaleString()}
              </span>
            </div>
          ))}
        </div>
      );
    }
    return null;
  };

  const userInitial = (user?.name?.[0] ?? 'U').toUpperCase();

  return (
    <div className="chat-stage">
      <div className="chat-workspace-grid">
        {/* Center Floating Liquid Glass Chat Panel */}
        <div className="chat-panel">
          <div className="chat-panel-header">
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
              <button
                type="button"
                className="btn btn-ghost mobile-menu-btn"
                style={{ width: '40px', minHeight: '40px', padding: 0, flexShrink: 0 }}
                onClick={openMobileSidebar}
                aria-label="Open navigation menu"
              >
                <Menu size={18} strokeWidth={1.75} />
              </button>
              {(() => {
                const GREETINGS = new Set([
                  'hi',
                  'hello',
                  'hey',
                  'hii',
                  'hola',
                  'namaste',
                  'good morning',
                  'good afternoon',
                  'good evening',
                  'yo',
                  'sup',
                  'thanks',
                  'thank you',
                  'ok',
                  'okay',
                ]);
                const firstRealUserMsg = messages.find(
                  (m) =>
                    m.role === 'user' &&
                    !GREETINGS.has(
                      m.content
                        .trim()
                        .toLowerCase()
                        .replace(/[!.?,]+$/g, ''),
                    ),
                );
                const fullTitle =
                  threadTitle ||
                  firstRealUserMsg?.content?.trim().slice(0, 40) ||
                  'New conversation';

                const commitTitle = async () => {
                  const trimmed = titleDraft.trim().slice(0, 40);
                  if (!trimmed || !threadId || isLocalNewThread) {
                    setEditingTitle(false);
                    return;
                  }
                  setSavingTitle(true);
                  try {
                    await renameThread(threadId, trimmed);
                    setThreadTitle(trimmed);
                    setEditingTitle(false);
                    void queryClient.invalidateQueries({ queryKey: ['threads'] });
                    void queryClient.invalidateQueries({ queryKey: ['history', threadId] });
                  } finally {
                    setSavingTitle(false);
                  }
                };

                if (editingTitle && !isLocalNewThread && threadId) {
                  return (
                    <div
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                        minWidth: 0,
                        flex: 1,
                        maxWidth: '380px',
                      }}
                    >
                      <input
                        type="text"
                        value={titleDraft}
                        maxLength={40}
                        autoFocus
                        disabled={savingTitle}
                        aria-label="Conversation title"
                        onChange={(e) => setTitleDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            void commitTitle();
                          } else if (e.key === 'Escape') {
                            setEditingTitle(false);
                          }
                        }}
                        className="input"
                        style={{
                          minHeight: '32px',
                          height: '32px',
                          padding: '0 8px',
                          fontSize: 'var(--text-sm)',
                          minWidth: 0,
                          flex: 1,
                        }}
                      />
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{ width: '32px', minHeight: '32px', padding: 0, flexShrink: 0 }}
                        disabled={savingTitle || !titleDraft.trim()}
                        onClick={() => void commitTitle()}
                        aria-label="Save conversation title"
                      >
                        <Check size={14} strokeWidth={2} />
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{ width: '32px', minHeight: '32px', padding: 0, flexShrink: 0 }}
                        disabled={savingTitle}
                        onClick={() => setEditingTitle(false)}
                        aria-label="Cancel renaming conversation"
                      >
                        <X size={14} strokeWidth={2} />
                      </button>
                    </div>
                  );
                }

                return (
                  <div
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '4px',
                      minWidth: 0,
                    }}
                  >
                    <span
                      className="truncate"
                      style={{ fontSize: 'var(--text-sm)', fontWeight: 600, maxWidth: '340px' }}
                      title={fullTitle}
                    >
                      {fullTitle.length > 40 ? `${fullTitle.slice(0, 39)}…` : fullTitle}
                    </span>
                    {!isLocalNewThread && threadId ? (
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{
                          width: '28px',
                          minHeight: '28px',
                          padding: 0,
                          flexShrink: 0,
                          color: 'var(--ink-secondary)',
                        }}
                        onClick={() => {
                          setTitleDraft(fullTitle === 'New conversation' ? '' : fullTitle);
                          setEditingTitle(true);
                        }}
                        aria-label="Rename conversation"
                        title="Rename conversation"
                      >
                        <Pencil size={13} strokeWidth={1.75} />
                      </button>
                    ) : null}
                  </div>
                );
              })()}
              {!online || connectionStatus !== 'idle' ? (
                <span
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '5px',
                    fontSize: 'var(--text-xs)',
                    color: 'var(--status-warning-fg)',
                    flexShrink: 0,
                  }}
                >
                  <span
                    aria-hidden="true"
                    style={{
                      width: '6px',
                      height: '6px',
                      borderRadius: '50%',
                      background: 'var(--status-warning-fg)',
                    }}
                  />
                  <span>
                    {!online
                      ? 'Offline'
                      : connectionStatus === 'reconnecting'
                        ? 'Reconnecting'
                        : 'Connecting'}
                  </span>
                </span>
              ) : null}
            </div>

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                flexShrink: 0,
              }}
            >
              <button
                type="button"
                className="btn btn-ghost mobile-menu-btn"
                style={{ width: '40px', minHeight: '40px', padding: 0 }}
                onClick={() => navigate(`/?new=${Date.now()}`)}
                aria-label="New conversation"
              >
                <Plus size={16} strokeWidth={2} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="btn"
                style={{ minHeight: '34px', padding: '0 10px', fontSize: 'var(--text-xs)' }}
                onClick={() => {
                  if (window.innerWidth >= 1200) {
                    toggleInsightsCollapsed();
                  } else {
                    setContextOpen(true);
                  }
                }}
                aria-label="Toggle insights panel"
              >
                <PanelRight size={14} strokeWidth={1.75} aria-hidden="true" />
                <span className="hide-on-mobile">Insights</span>
              </button>
            </div>
          </div>

          {/* Scrollable Conversation Area */}
          <div
            ref={scrollRef}
            onScroll={handleScroll}
            className="chat-scroll"
            aria-live="polite"
            aria-busy={streaming}
          >
            <div className="chat-inner">
              {historyQuery.isLoading ? (
                <div
                  aria-busy="true"
                  aria-label="Loading conversation"
                  style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}
                >
                  {[0, 1, 2].map((i) => (
                    <div
                      key={i}
                      style={{
                        height: i === 1 ? '72px' : '44px',
                        width: i === 0 ? '60%' : i === 1 ? '85%' : '48%',
                        alignSelf: i === 0 ? 'flex-end' : 'flex-start',
                        borderRadius: 'var(--radius-md)',
                        background: 'var(--glass-secondary)',
                        border: '1px solid var(--glass-border)',
                        opacity: 0.7,
                      }}
                    />
                  ))}
                </div>
              ) : null}

              {historyQuery.isError ? (
                <div
                  role="alert"
                  className="card"
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 'var(--space-2)',
                    fontSize: 'var(--text-xs)',
                    color: 'var(--status-danger-fg)',
                    marginBottom: 'var(--space-3)',
                  }}
                >
                  <span>Unable to load conversation history. Your draft is preserved.</span>
                  <button
                    type="button"
                    className="btn"
                    style={{ minHeight: '32px', fontSize: 'var(--text-xs)' }}
                    onClick={() => void historyQuery.refetch()}
                  >
                    <RotateCcw size={13} strokeWidth={1.75} aria-hidden="true" />
                    <span>Retry</span>
                  </button>
                </div>
              ) : null}

              {/* Centered Empty Thread State (Section 11.6) */}
              {messages.length === 0 && !historyQuery.isLoading ? (
                <section
                  style={{
                    minHeight: 'clamp(220px, 44vh, 420px)',
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    textAlign: 'center',
                    gap: '10px',
                    maxWidth: '520px',
                    margin: '0 auto',
                    padding: '16px 8px',
                  }}
                >
                  <TrainMateLogo compact size={36} />
                  <h1
                    style={{
                      margin: 0,
                      fontSize: 'var(--text-lg)',
                      fontWeight: 600,
                      letterSpacing: '-0.02em',
                    }}
                  >
                    What can I help with?
                  </h1>
                  {(suggestionsQuery.data?.suggestions?.length ?? 0) > 0 ? (
                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        justifyContent: 'center',
                        gap: '8px',
                        marginTop: '6px',
                      }}
                    >
                      {suggestionsQuery.data!.suggestions.slice(0, 4).map((prompt) => (
                        <button
                          key={prompt}
                          type="button"
                          className="btn"
                          style={{
                            minHeight: '36px',
                            padding: '0 12px',
                            fontSize: 'var(--text-xs)',
                            borderRadius: '8px',
                            background: 'var(--glass-secondary)',
                            borderColor: 'var(--glass-border)',
                          }}
                          onClick={() => void sendMessage(prompt)}
                        >
                          {prompt}
                        </button>
                      ))}
                    </div>
                  ) : null}
                  <p
                    style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}
                  >
                    Ask about cohorts, trainers, allocations, or operational tasks.
                  </p>
                </section>
              ) : null}

              {/* Older messages loader / error */}
              {hasOlder || loadingOlder || loadOlderError ? (
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'center',
                    marginBottom: 'var(--space-2)',
                  }}
                >
                  {loadOlderError ? (
                    <button
                      type="button"
                      className="btn"
                      style={{ minHeight: '32px', fontSize: 'var(--text-xs)' }}
                      onClick={() => void loadOlderMessages()}
                    >
                      Retry loading older messages
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-ghost"
                      disabled={loadingOlder}
                      style={{
                        minHeight: '32px',
                        fontSize: 'var(--text-xs)',
                        color: 'var(--ink-secondary)',
                      }}
                      onClick={() => void loadOlderMessages()}
                    >
                      {loadingOlder ? 'Loading older messages...' : 'Load older messages'}
                    </button>
                  )}
                </div>
              ) : null}

              {/* Conversation Turns */}
              {(() => {
                const renderRow = (msg: ChatMessage, idx: number) => (
                  <ChatMessageRow
                    key={msg.id}
                    msg={msg}
                    isStreamingRow={streaming && idx === messages.length - 1}
                    connectionStatus={connectionStatus}
                    userInitial={userInitial}
                    isCopied={copiedMsgId === msg.id}
                    onCopy={(id, text) => void handleCopyMessage(id, text)}
                    renderCard={renderCard}
                    onConfirm={handleConfirm}
                  />
                );

                if (isVirtualized) {
                  return (
                    <div
                      style={{
                        height: `${virtualizer.getTotalSize()}px`,
                        width: '100%',
                        position: 'relative',
                      }}
                    >
                      {virtualizer.getVirtualItems().map((vItem) => {
                        const msg = messages[vItem.index];
                        if (!msg) return null;
                        return (
                          <div
                            key={vItem.key}
                            data-index={vItem.index}
                            ref={virtualizer.measureElement}
                            style={{
                              position: 'absolute',
                              top: 0,
                              left: 0,
                              width: '100%',
                              transform: `translateY(${vItem.start}px)`,
                              paddingBottom: 'var(--space-4)',
                            }}
                          >
                            {renderRow(msg, vItem.index)}
                          </div>
                        );
                      })}
                    </div>
                  );
                }

                return messages.map((msg, idx) => renderRow(msg, idx));
              })()}
            </div>
          </div>

          {/* Scroll to Bottom Button */}
          {showScrollBottom ? (
            <button
              type="button"
              className="scroll-bottom-btn"
              onClick={scrollToBottom}
              aria-label="Scroll to latest message"
            >
              <ArrowDown size={14} strokeWidth={2} aria-hidden="true" />
              <span>Latest</span>
            </button>
          ) : null}

          {/* Active Bulk Job Progress Banner (Section 11.2) */}
          {activeBulkJobs.length > 0 ? (
            <div style={{ padding: '0 var(--space-3) var(--space-2)' }}>
              <div
                style={{
                  maxWidth: '820px',
                  margin: '0 auto',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '6px',
                }}
              >
                {activeBulkJobs.map((job) => {
                  const pct =
                    job.total_rows > 0
                      ? Math.min(100, Math.round((job.processed_rows / job.total_rows) * 100))
                      : 0;
                  return (
                    <div
                      key={job.job_id}
                      className="card"
                      style={{
                        padding: '8px 12px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '4px',
                        fontSize: 'var(--text-xs)',
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: 'var(--space-2)',
                        }}
                      >
                        <span style={{ fontWeight: 600 }}>
                          {job.operation} ({job.entity})
                        </span>
                        <span className="num" style={{ color: 'var(--ink-secondary)' }}>
                          {job.processed_rows} / {job.total_rows} · {job.status}
                        </span>
                      </div>
                      <div
                        style={{
                          height: '4px',
                          borderRadius: '999px',
                          background: 'var(--border-subtle)',
                          overflow: 'hidden',
                        }}
                      >
                        <div
                          style={{
                            width: `${pct}%`,
                            height: '100%',
                            background: 'var(--brand)',
                            transition: 'width 200ms ease',
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}

          {/* Stream Error Banner with Retry */}
          {streamError ? (
            <div style={{ padding: '0 var(--space-3) var(--space-2)' }}>
              <div
                role="alert"
                style={{
                  maxWidth: '820px',
                  margin: '0 auto',
                  padding: 'var(--space-2) var(--space-3)',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--status-danger-bg)',
                  color: 'var(--status-danger-fg)',
                  border: '1px solid var(--status-danger-border)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 'var(--space-2)',
                  fontSize: 'var(--text-xs)',
                }}
              >
                <span>{streamError}</span>
                {lastFailedSend ? (
                  <button
                    type="button"
                    className="btn"
                    style={{ minHeight: '36px', padding: '0 10px' }}
                    onClick={() =>
                      void sendMessage(
                        lastFailedSend.message,
                        lastFailedSend.key,
                        lastFailedSend.assistantMsgId,
                      )
                    }
                  >
                    <RotateCcw size={14} strokeWidth={1.75} />
                    <span>Retry</span>
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}

          {/* Bottom Message Composer */}
          <form onSubmit={handleFormSubmit} className="composer-bar">
            <div className="composer-inner">
              <label htmlFor="chat-input" className="sr-only">
                Message
              </label>
              <textarea
                ref={textareaRef}
                id="chat-input"
                rows={1}
                className="composer-textarea"
                value={draft}
                onChange={(e) => {
                  const val = e.target.value;
                  setDraft(val);
                  writeDraft(threadId, val);
                }}
                onKeyDown={handleKeyDown}
                placeholder="Message TrainMate..."
                enterKeyHint="send"
                maxLength={4000}
              />
              {streaming ? (
                <button
                  type="button"
                  className="composer-action-btn composer-stop-btn"
                  onClick={handleStop}
                  aria-label="Stop generating"
                  title="Stop generating"
                >
                  <Square size={14} strokeWidth={2} fill="currentColor" aria-hidden="true" />
                </button>
              ) : (
                <button
                  type="submit"
                  className="composer-action-btn composer-send-btn"
                  disabled={!draft.trim()}
                  aria-label="Send message"
                  title="Send message"
                >
                  <ArrowUp size={20} strokeWidth={2.25} aria-hidden="true" />
                </button>
              )}
            </div>
          </form>
        </div>

        <InsightsPanel
          collapsed={insightsCollapsed}
          sheetOpen={contextOpen}
          onToggleCollapse={toggleInsightsCollapsed}
          onCloseSheet={() => setContextOpen(false)}
          activeBreakdownCard={activeBreakdownCard}
          activeHitl={activeHitl}
          onConfirmHitl={handleConfirm}
          onQuickPrompt={(p) => void sendMessage(p)}
        />
      </div>
    </div>
  );
}

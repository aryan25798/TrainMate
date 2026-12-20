import { useQuery, useQueryClient, type InfiniteData } from '@tanstack/react-query';
import { useVirtualizer } from '@tanstack/react-virtual';
import { ArrowDown, ArrowUp, Check, Copy, PanelRight, Plus, RotateCcw, Square } from 'lucide-react';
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
import { useNavigate, useSearchParams } from 'react-router-dom';
import { CohortCard } from '../../components/CohortCard';
import { CohortResultList } from '../../components/CohortResultList';
import { ConfirmationCard } from '../../components/ConfirmationCard';
import { InsightsPanel } from '../../components/InsightsPanel';
import { MarkdownContent } from '../../components/MarkdownContent';
import { ScoreBreakdownCard } from '../../components/ScoreBreakdownCard';
import { StatusBadge } from '../../components/StatusBadge';
import { ToolActivity } from '../../components/ToolActivity';
import { TrainerCard } from '../../components/TrainerCard';
import { confirmHitlRequest, fetchHistory, streamChatTurn } from '../../lib/api';
import { useAuth } from '../../lib/authContext';
import { useShell } from '../../lib/shellContext';
import type {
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

function formatDayLabel(iso?: string): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const now = new Date();
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();
  if (sameDay(d, now)) return 'Today';
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (sameDay(d, yesterday)) return 'Yesterday';
  return d.toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
}

const INSIGHTS_STORAGE_KEY = 'tm_insights_collapsed';

interface ChatMessageRowProps {
  msg: ChatMessage;
  dayLabel?: string | null;
  isStreamingRow: boolean;
  wakingServer: boolean;
  isCopied: boolean;
  onCopy: (id: string, text: string) => void;
  renderCard: (card: CardData, idx: number) => ReactNode;
  onConfirm: (hitlId: string, tid: string, decision: 'APPROVE' | 'REJECT') => Promise<void>;
}

const ChatMessageRow = memo(function ChatMessageRow({
  msg,
  dayLabel,
  isStreamingRow,
  wakingServer,
  isCopied,
  onCopy,
  renderCard,
  onConfirm,
}: ChatMessageRowProps) {
  const showTyping = isStreamingRow && msg.role === 'assistant' && !msg.content;
  const exactTime = formatMessageTime(msg.created_at);

  return (
    <>
      {dayLabel ? (
        <div className="day-separator" role="separator" aria-label={dayLabel}>
          <span>{dayLabel}</span>
        </div>
      ) : null}

      {msg.role === 'user' ? (
        <div className="msg-row-user" data-testid="chat-message-row" title={exactTime || undefined}>
          <div className="msg-bubble-user">{msg.content}</div>
        </div>
      ) : msg.role === 'system' ? (
        <div className="msg-system" data-testid="chat-message-row" title={exactTime || undefined}>
          {msg.content}
        </div>
      ) : (
        <div
          className="msg-row-assistant"
          data-testid="chat-message-row"
          title={exactTime || undefined}
        >
          {msg.tool_events && msg.tool_events.length > 0 ? (
            <ToolActivity events={msg.tool_events} />
          ) : null}

          <div className="msg-assistant-content">
            {showTyping ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                <div className="typing-dots" aria-label="Assistant is thinking">
                  <span />
                  <span />
                  <span />
                </div>
                {wakingServer ? (
                  <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-muted)' }}>
                    Waking server...
                  </span>
                ) : null}
              </div>
            ) : isStreamingRow ? (
              <div style={{ whiteSpace: 'pre-wrap' }}>{msg.content}</div>
            ) : (
              <MarkdownContent content={msg.content} />
            )}
          </div>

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

          {msg.content && !showTyping ? (
            <div className="msg-actions">
              <button
                type="button"
                className="msg-copy-btn"
                onClick={() => onCopy(msg.id, msg.content)}
                aria-label={isCopied ? 'Copied' : 'Copy message'}
                title={isCopied ? 'Copied' : 'Copy message'}
              >
                {isCopied ? (
                  <Check size={15} strokeWidth={1.75} aria-hidden="true" />
                ) : (
                  <Copy size={15} strokeWidth={1.75} aria-hidden="true" />
                )}
              </button>
            </div>
          ) : null}
        </div>
      )}
    </>
  );
});

export default function ChatWorkspace() {
  const { user } = useAuth();
  const { online, setMobileHeaderActions } = useShell();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const urlThread = searchParams.get('thread');
  const urlNew = searchParams.get('new');

  const [threadId, setThreadId] = useState<string>(() => urlThread || makeId());
  const [isLocalNewThread, setIsLocalNewThread] = useState<boolean>(() => !urlThread);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [wakingServer, setWakingServer] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [lastFailedSend, setLastFailedSend] = useState<{ message: string; key: string } | null>(
    null,
  );
  const [contextOpen, setContextOpen] = useState(false);
  const [insightsCollapsed, setInsightsCollapsed] = useState<boolean>(() => {
    if (typeof window === 'undefined') return true;
    return window.localStorage.getItem(INSIGHTS_STORAGE_KEY) !== 'false';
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
  const tokenBufferRef = useRef<string>('');
  const rafIdRef = useRef<number | null>(null);
  const nearBottomRef = useRef(true);
  const pendingPrependAdjustRef = useRef<{
    prevScrollHeight: number;
    prevScrollTop: number;
  } | null>(null);

  useEffect(() => {
    activeThreadRef.current = threadId;
  }, [threadId]);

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
      setWakingServer(false);
      setIsLocalNewThread(false);
      setThreadId(urlThread);
      setMessages([]);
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
    setWakingServer(false);
    setIsLocalNewThread(true);
    setThreadId(makeId());
    setMessages([]);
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
    queryFn: ({ signal }) => fetchHistory(threadId, { limit: 30, signal }),
    enabled: Boolean(user) && Boolean(threadId) && !isLocalNewThread,
    staleTime: 30_000,
  });

  useEffect(() => {
    if (!historyQuery.data || isLocalNewThread) return;
    if (historyQuery.data.thread_id && historyQuery.data.thread_id !== threadId) return;
    const mapped = mapHistoryMessages(threadId, historyQuery.data.messages);
    setMessages(mapped);
    setOldestCursor(historyQuery.data.next_cursor ?? null);
    setHasOlder(Boolean(historyQuery.data.has_more));
    setLoadOlderError(null);
  }, [historyQuery.data, threadId, isLocalNewThread]);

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
      const res = await fetchHistory(threadId, { beforeCursor: oldestCursor, limit: 30 });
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

  // Auto-grow textarea height smoothly up to 40% of visible viewport height
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    const vh = window.visualViewport?.height ?? window.innerHeight;
    const maxPx = Math.max(96, Math.floor(vh * 0.4));
    el.style.height = `${Math.min(el.scrollHeight, maxPx)}px`;
  }, [draft]);

  // Keep latest message in view when mobile keyboard shrinks visual viewport
  useEffect(() => {
    const onResize = () => {
      const el = scrollRef.current;
      if (el && nearBottomRef.current) {
        el.scrollTop = el.scrollHeight;
      }
    };
    window.addEventListener('tm:viewport-resize', onResize);
    return () => window.removeEventListener('tm:viewport-resize', onResize);
  }, []);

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

  useEffect(() => {
    setMobileHeaderActions(
      <>
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          onClick={() => navigate(`/?new=${Date.now()}`)}
          aria-label="New Chat"
        >
          <Plus size={19} strokeWidth={1.75} aria-hidden="true" />
        </button>
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          onClick={() => setContextOpen(true)}
          aria-label="Open details panel"
        >
          <PanelRight size={18} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </>,
    );
    return () => setMobileHeaderActions(null);
  }, [navigate, setMobileHeaderActions]);

  const roleSuggestions = useMemo(() => {
    if (user?.role === 'ADMIN' || user?.role === 'COACH') {
      return [
        { label: 'Active cohorts', prompt: 'Show active cohorts' },
        { label: 'Available trainers', prompt: 'Find available trainers' },
        { label: 'Pending allocations', prompt: 'Check pending allocations' },
        { label: 'Notifications', prompt: 'View my notifications' },
      ];
    }
    return [
      { label: 'My cohorts', prompt: 'Show my assigned cohorts' },
      { label: 'My capacity', prompt: 'What is my current workload capacity?' },
      { label: 'Notifications', prompt: 'View my notifications' },
    ];
  }, [user?.role]);

  const sendMessage = async (text: string, existingKey?: string) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;

    const activeThreadId = threadId;
    const idempotencyKey = existingKey ?? makeId();
    const userMsgId = `u-${makeId()}`;
    const assistantMsgId = `a-${makeId()}`;

    nearBottomRef.current = true;
    setStreamError(null);
    setLastFailedSend(null);
    setWakingServer(false);
    if (!existingKey) {
      setDraft('');
      setMessages((prev) => [
        ...prev,
        { id: userMsgId, role: 'user', content: trimmed },
        { id: assistantMsgId, role: 'assistant', content: '', tool_events: [], cards: [] },
      ]);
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
        setWakingServer(true);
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
            if (status === 'waking') {
              setWakingServer(true);
            } else if (status === 'connected') {
              window.clearTimeout(wakingTimer);
              setWakingServer(false);
            }
          },
        },
        (eventName, data) => {
          if (activeThreadRef.current !== activeThreadId) return;

          if (eventName === 'started') {
            window.clearTimeout(wakingTimer);
            setWakingServer(false);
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
            setMessages((prev) =>
              prev.map((msg) =>
                msg.id === assistantMsgId
                  ? {
                      ...msg,
                      content: String(data.content ?? msg.content + leftover),
                      tool_events: (data.tool_events as ToolEvent[] | undefined) ?? msg.tool_events,
                      cards: (data.cards as CardData[] | undefined) ?? msg.cards,
                      pending_hitl:
                        (data.pending_hitl as HITLRequest | null | undefined) ?? msg.pending_hitl,
                    }
                  : msg,
              ),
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
                const idx = updated.findIndex((e) => e.tool === toolName && e.status === 'running');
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
        InfiniteData<{ threads: ThreadSummary[]; next_cursor?: string | null; has_more?: boolean }>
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
        const msg = err instanceof Error ? err.message : 'Unable to reach server';
        setStreamError(msg);
        setLastFailedSend({ message: trimmed, key: idempotencyKey });
      }
    } finally {
      window.clearTimeout(wakingTimer);
      if (rafIdRef.current !== null) {
        window.cancelAnimationFrame(rafIdRef.current);
        rafIdRef.current = null;
      }
      if (activeThreadRef.current === activeThreadId) {
        setStreaming(false);
        setWakingServer(false);
        abortRef.current = null;
        textareaRef.current?.focus();
      }
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleConfirm = async (hitlId: string, tid: string, decision: 'APPROVE' | 'REJECT') => {
    const res = await confirmHitlRequest({ hitl_id: hitlId, thread_id: tid, decision });
    setMessages((prev) => {
      const updated = prev.map((m) =>
        m.pending_hitl?.hitl_id === hitlId
          ? {
              ...m,
              pending_hitl: {
                ...m.pending_hitl,
                status: res.status as HITLRequest['status'],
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

  return (
    <div className="chat-stage">
      <div className="chat-panel">
        <div className="chat-panel-header">
          <div className="chat-panel-header-title">
            <span
              className="chat-status-dot"
              aria-hidden="true"
              style={{ background: online ? 'var(--brand)' : 'var(--status-warning-fg)' }}
              title={online ? 'Online' : 'Offline'}
            />
            <span className="truncate">Chat</span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                if (window.innerWidth >= 1024) {
                  toggleInsightsCollapsed();
                } else {
                  setContextOpen(true);
                }
              }}
              aria-label="Toggle details panel"
            >
              <PanelRight size={17} strokeWidth={1.75} aria-hidden="true" />
              <span>Details</span>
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
              <div style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                Loading conversation...
              </div>
            ) : null}

            {/* Quiet Empty State (centered, single short heading, concise actions) */}
            {messages.length === 0 && !historyQuery.isLoading ? (
              <section className="chat-empty">
                <h1 className="chat-empty-heading">How can I help?</h1>
                <div className="chat-suggestions">
                  {roleSuggestions.map((s) => (
                    <button
                      key={s.prompt}
                      type="button"
                      className="chat-suggestion-btn"
                      onClick={() => void sendMessage(s.prompt)}
                    >
                      {s.label}
                    </button>
                  ))}
                </div>
              </section>
            ) : null}

            {/* Older messages loader / error */}
            {hasOlder || loadingOlder || loadOlderError ? (
              <div style={{ display: 'flex', justifyContent: 'center' }}>
                {loadOlderError ? (
                  <button type="button" className="btn" onClick={() => void loadOlderMessages()}>
                    Retry older messages
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    disabled={loadingOlder}
                    onClick={() => void loadOlderMessages()}
                  >
                    {loadingOlder ? 'Loading...' : 'Load older messages'}
                  </button>
                )}
              </div>
            ) : null}

            {/* Conversation Turns with Day Separators */}
            {(() => {
              const dayLabels = messages.map((m, i) => {
                const curr = formatDayLabel(m.created_at);
                if (!curr) return null;
                const prev = i > 0 ? formatDayLabel(messages[i - 1]?.created_at) : null;
                return curr !== prev ? curr : null;
              });

              const renderRow = (msg: ChatMessage, idx: number) => (
                <ChatMessageRow
                  key={msg.id}
                  msg={msg}
                  dayLabel={dayLabels[idx]}
                  isStreamingRow={streaming && idx === messages.length - 1}
                  wakingServer={wakingServer}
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
                  onClick={() => void sendMessage(lastFailedSend.message, lastFailedSend.key)}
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
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Message..."
              enterKeyHint="send"
              autoComplete="off"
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
                <ArrowUp size={18} strokeWidth={2} aria-hidden="true" />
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
  );
}

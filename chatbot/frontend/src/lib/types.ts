export type Role = 'ADMIN' | 'COACH' | 'TRAINER';

export interface UserProfile {
  user_id: number;
  email: string;
  name: string;
  role: Role;
  available_roles: Role[];
  coach_id: number | null;
  trainer_id: number | null;
  permissions?: string[];
}

export function hasPermission(user: UserProfile | null | undefined, perm: string): boolean {
  if (!user) return false;
  if (Array.isArray(user.permissions) && user.permissions.length > 0) {
    return user.permissions.includes(perm);
  }
  if (user.role === 'ADMIN') {
    return (
      perm !== 'email:sync' && perm !== 'email:list_unprocessed' && perm !== 'email:record_sync'
    );
  }
  if (user.role === 'COACH') {
    return [
      'cohort:read',
      'cohort:create',
      'cohort:update',
      'cohort:change_status',
      'allocation:run',
      'allocation:explain',
      'allocation:reallocate',
      'trainer:read',
      'trainer:capacity',
      'trainer:eligibility',
      'email:sync',
      'notification:read',
      'notification:mark_read',
    ].includes(perm);
  }
  return ['cohort:read', 'trainer:read', 'notification:read', 'notification:mark_read'].includes(
    perm,
  );
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_in: number;
  csrf_token: string;
  user: UserProfile;
}

export interface ToolEvent {
  agent?: string;
  tool: string;
  ok?: boolean;
  summary?: string;
  error?: string | null;
  status?: 'running' | 'done' | 'error';
}

export interface ScoreBreakdown {
  skill_score: number;
  availability_score: number;
  workload_score: number;
  experience_score: number;
  previous_cohorts_score: number;
  total_score: number;
  matched_skills_count?: number;
  total_required_skills?: number;
  previous_cohorts_count?: number;
  explanation: string;
}

export interface CohortRecord {
  cohort_id: number;
  cohort_code: string;
  service_line: string;
  stream: string;
  required_skill: string;
  trainee_count: number;
  start_date: string;
  end_date: string;
  location: string;
  vertical?: string;
  coach_user_id: number;
  coach_name?: string;
  assigned_trainer_id?: number | null;
  assigned_trainer_name?: string | null;
  status: string;
  allocation_score?: number | null;
  allocation_explanation?: string | null;
  allocation_type?: string | null;
  version: number;
}

export interface TrainerRecord {
  trainer_id: number;
  user_id: number;
  name: string;
  email: string;
  skill_set: string;
  experience_years: number;
  available_from: string;
  available_till: string;
  current_workload: number;
  max_workload: number;
  workload_ratio?: string;
}

export interface HITLPreviewRow {
  target: string;
  field: string;
  old_value: string;
  new_value: string;
}

export interface HITLRequest {
  hitl_id: string;
  thread_id: string;
  action_name: string;
  tool_name: string;
  target_ids: string[];
  consequence_summary: string;
  warnings?: string[];
  preview_rows?: HITLPreviewRow[];
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXPIRED' | 'EXECUTED' | 'FAILED' | 'SUPERSEDED';
  expires_at: string;
  destructive?: boolean;
  decided_at?: string | null;
  payload_hash?: string | null;
  snapshot_id?: string | null;
  total_count?: number | null;
  scope_total_count?: number | null;
  valid_count?: number | null;
  invalid_count?: number | null;
  invalid_rows?: Array<{ row_number?: number; row_index?: number; reason?: string }>;
  requested_name?: string | null;
  matched_name?: string | null;
  requires_second_click?: boolean;
  linked_user?: { user_id: number; name: string; email: string; role: string } | null;
  linked_trainer?: { trainer_id: number; skill_set?: string } | null;
  reason_code?: string | null;
  failed_step?: string | null;
  error_message?: string | null;
  staged_operation?: string | null;
  filter_summary?: string | null;
  bulk_job_id?: string | null;
  view_all_url?: string | null;
  blocked_count?: number | null;
  batch_info?: string | null;
  metadata?: Record<string, unknown>;
}

export interface BulkJobStatus {
  job_id: string;
  entity: string;
  operation: string;
  status: string;
  total_rows: number;
  processed_rows: number;
  succeeded_rows: number;
  failed_rows: number;
  skipped_rows: number;
  last_committed_chunk: number;
  failed_items: Array<{ entity_id?: number | null; row_index: number; reason?: string | null }>;
}

export interface SnapshotRowsPage {
  snapshot_id: string;
  entity: string;
  filter_summary: string;
  total_count: number;
  offset: number;
  limit: number;
  rows: Array<Record<string, unknown>>;
  has_more: boolean;
}

export interface AdminUserItem {
  user_id: number;
  name: string;
  email: string;
  role: Role;
  active?: boolean;
  deleted_at?: string | null;
  invite_status?: string | null;
  password_reset_sent_at?: string | null;
  password_reset_expires_at?: string | null;
  trainer_id?: number | null;
  created_date?: string | null;
  updated_date?: string | null;
  version: number;
}

export interface CoachOption {
  user_id: number;
  name: string;
  email: string;
  cohort_count: number;
}

export interface UserDeletePreview {
  user: AdminUserItem;
  remove_automatically: {
    sessions: number;
    password_reset_tokens: number;
    notifications: number;
    synced_emails: number;
  };
  optional_chat_history: { threads: number; messages: number };
  soft_delete_trainer: { trainer_id: number; skill_set: string } | null;
  blocking_cohorts: Array<{ cohort_id: number; cohort_code: string; status: string }>;
  kept_history: { audit_logs: number; bulk_jobs: number };
  blocked: boolean;
}

export interface ThreadStateResponse {
  thread_id: string;
  version: number;
  new_messages: HistoryMessage[];
  pending_hitl: HITLRequest | null;
  active_bulk_jobs: BulkJobStatus[];
}

export interface AuditLogItem {
  audit_id: number;
  actor_user_id: number;
  actor_name?: string | null;
  actor_email?: string | null;
  actor_role: string;
  action_type: string;
  tool_name: string;
  redacted_args: Record<string, unknown>;
  result_status: string;
  result_summary: Record<string, unknown>;
  thread_id?: string | null;
  request_id?: string | null;
  created_at: string;
}

export interface CardData {
  type: string;
  cohort?: CohortRecord;
  cohorts?: CohortRecord[];
  trainer?: TrainerRecord;
  trainers?: TrainerRecord[];
  cohort_id?: number;
  cohort_code?: string;
  trainer_id?: number;
  trainer_name?: string;
  breakdown?: ScoreBreakdown;
  hitl?: HITLRequest;
  notifications?: NotificationItem[];
  summary?: Record<string, unknown>;
  coaches?: CoachOption[];
  entity?: 'trainer' | 'cohort';
  total_count?: number;
  returned_count?: number;
  next_cursor?: string | null;
  snapshot_id?: string | null;
  filter_summary?: string | null;
  definition_used?: string | null;
  rows?: Array<Record<string, unknown>>;
}

export interface ChatMessage {
  id: string;
  server_id?: number;
  role: 'user' | 'assistant' | 'system';
  content: string;
  status?: 'sending' | 'sent' | 'failed';
  tool_events?: ToolEvent[];
  cards?: CardData[];
  pending_hitl?: HITLRequest | null;
  created_at?: string;
}

export interface CoachEmailItem {
  email_id: number;
  sender_email: string;
  subject: string;
  body: string;
  received_at: string;
  outcome?: string | null;
  cohort_id?: number | null;
  cohort_code?: string | null;
  details?: Record<string, unknown> | null;
  processed_at?: string | null;
}

export interface EmailSyncOutcome {
  email_id: number;
  subject: string;
  cohort_id?: number | null;
  cohort_code?: string | null;
  outcome: 'CREATED' | 'SKIPPED_DUPLICATE' | 'REJECTED_INCOMPLETE' | 'REJECTED_SENDER' | 'FAILED';
  status?: string;
  assigned_trainer_name?: string | null;
  allocation_score?: number | null;
  reason?: string;
  missing_fields?: string[];
}

export interface NotificationItem {
  notification_id: number;
  cohort_id: number | null;
  cohort_code?: string | null;
  notification_type: string;
  message: string;
  is_read: boolean;
  created_date: string;
}

export interface ThreadSummary {
  thread_id: string;
  title: string | null;
  active_role: Role;
  updated_at: string;
}

export interface HistoryMessage {
  message_id: number;
  sequence?: number;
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
}

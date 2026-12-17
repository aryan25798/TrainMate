export type Role = 'ADMIN' | 'COACH' | 'TRAINER';

export interface UserProfile {
  user_id: number;
  email: string;
  name: string;
  role: Role;
  available_roles: Role[];
  coach_id: number | null;
  trainer_id: number | null;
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

export interface HITLRequest {
  hitl_id: string;
  thread_id: string;
  action_name: string;
  tool_name: string;
  target_ids: string[];
  consequence_summary: string;
  status: 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXPIRED' | 'EXECUTED' | 'FAILED';
  expires_at: string;
  destructive?: boolean;
  decided_at?: string | null;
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
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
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

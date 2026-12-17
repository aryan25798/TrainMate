-- Composite keyset pagination indexes for conversations, messages, inbox, and notifications

CREATE INDEX IF NOT EXISTS idx_conv_thread_user_updated_id
    ON chatbot.conversation_thread (user_id, updated_at DESC, thread_id DESC);

CREATE INDEX IF NOT EXISTS idx_conv_msg_thread_user_id
    ON chatbot.conversation_message (thread_id, user_id, message_id DESC);

CREATE INDEX IF NOT EXISTS idx_sim_email_coach_id
    ON chatbot.simulated_email (recipient_coach_user_id, email_id DESC);

CREATE INDEX IF NOT EXISTS idx_notification_receiver_id
    ON public.notification (receiver_user_id, notification_id DESC);

-- ==============================================================================
-- Optional Migration 004: PostgreSQL NOTIFY Trigger (OFF BY DEFAULT)
-- Apply only when ENABLE_PG_NOTIFY=true and live Angular/Chatbot push is desired.
-- ==============================================================================

CREATE OR REPLACE FUNCTION chatbot.notify_trainmate_change()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    payload JSONB;
BEGIN
    payload := jsonb_build_object(
        'table', TG_TABLE_NAME,
        'operation', TG_OP,
        'id', COALESCE(
            CASE WHEN TG_TABLE_NAME = 'cohort' THEN COALESCE(NEW.cohort_id, OLD.cohort_id) END,
            CASE WHEN TG_TABLE_NAME = 'trainer' THEN COALESCE(NEW.trainer_id, OLD.trainer_id) END,
            CASE WHEN TG_TABLE_NAME = 'notification' THEN COALESCE(NEW.notification_id, OLD.notification_id) END
        ),
        'ts', NOW()
    );
    PERFORM pg_notify('trainmate_events', payload::text);
    RETURN COALESCE(NEW, OLD);
END;
$$;

DROP TRIGGER IF EXISTS trg_cohort_notify ON public.cohort;
CREATE TRIGGER trg_cohort_notify
    AFTER INSERT OR UPDATE OR DELETE ON public.cohort
    FOR EACH ROW EXECUTE FUNCTION chatbot.notify_trainmate_change();

DROP TRIGGER IF EXISTS trg_trainer_notify ON public.trainer;
CREATE TRIGGER trg_trainer_notify
    AFTER UPDATE ON public.trainer
    FOR EACH ROW EXECUTE FUNCTION chatbot.notify_trainmate_change();

-- Migration 008: Revoke public/anon/authenticated EXECUTE on SECURITY DEFINER helper
-- Already applied live on Supabase project greldskajfizicwgijdw to clear Security Advisor lints 0028 & 0029.

REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM PUBLIC, anon, authenticated;

import { ArrowRight, Eye, EyeOff, Lock, Mail } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { TrainMateLogo } from '../../components/TrainMateLogo';
import { useAuth } from '../../lib/authContext';

export function SignInPage() {
  const { login } = useAuth();
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [keepSignedIn, setKeepSignedIn] = useState(false);
  const [showResetHint, setShowResetHint] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!identifier.trim() || !password) {
      setError('Enter your email or login ID and password.');
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await login(identifier.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-shell-v2">
      {/* Subtle Atmospheric Lighting */}
      <div className="ambient-canvas" aria-hidden="true">
        <span className="ambient-orb ambient-orb-teal" />
        <span className="ambient-orb ambient-orb-cyan" />
        <span className="ambient-orb ambient-orb-center" />
      </div>

      {/* Desktop Left Brand Section (>=1024px) */}
      <aside className="login-split-brand" aria-label="TrainMate brand overview">
        <div className="login-split-photo" aria-hidden="true" />
        <div style={{ position: 'relative', zIndex: 1 }}>
          <TrainMateLogo size={34} pill="Operations" onDark />
        </div>

        <div style={{ position: 'relative', zIndex: 1, maxWidth: '400px' }}>
          <h2 className="login-brand-statement">Training Operations, Unified.</h2>
          <p className="login-brand-copy">
            Coordinate cohorts, deterministic trainer allocations, and coach approvals across
            Cognizant Learning Academy.
          </p>
        </div>

        <div className="login-brand-meta" style={{ position: 'relative', zIndex: 1 }}>
          Role-scoped access · Auditable workflows
        </div>
      </aside>

      {/* Mobile / Tablet Compact Header (<1024px) */}
      <header className="login-compact-header">
        <TrainMateLogo size={28} pill="Operations" onDark />
      </header>

      {/* Focused Authentication Stage */}
      <main className="login-split-main">
        <section className="login-glass" aria-labelledby="login-heading">
          <div className="login-card-header">
            <TrainMateLogo compact size={36} onDark />
            <h1 id="login-heading" className="login-heading">
              Welcome back
            </h1>
            <p className="login-subtitle">Sign in to access your training operations workspace.</p>
          </div>

          <form onSubmit={handleSubmit} noValidate className="login-form">
            <div>
              <label htmlFor="login-identifier" className="login-label">
                Email or Login ID
              </label>
              <div className="login-input-wrap">
                <Mail
                  size={16}
                  strokeWidth={1.75}
                  className="login-input-icon"
                  aria-hidden="true"
                />
                <input
                  id="login-identifier"
                  name="identifier"
                  type="text"
                  autoComplete="username"
                  className="input login-input"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="name@cognizant.com"
                  required
                />
              </div>
            </div>

            <div>
              <div className="login-label-row">
                <label htmlFor="login-password" className="login-label" style={{ marginBottom: 0 }}>
                  Password
                </label>
                <button
                  type="button"
                  className="login-text-btn"
                  onClick={() => setShowResetHint((prev) => !prev)}
                >
                  Forgot password?
                </button>
              </div>
              <div className="login-input-wrap">
                <Lock
                  size={16}
                  strokeWidth={1.75}
                  className="login-input-icon"
                  aria-hidden="true"
                />
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  className="input login-input login-input-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  required
                />
                <button
                  type="button"
                  className="login-eye-btn"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? (
                    <EyeOff size={16} strokeWidth={1.75} aria-hidden="true" />
                  ) : (
                    <Eye size={16} strokeWidth={1.75} aria-hidden="true" />
                  )}
                </button>
              </div>
              {showResetHint ? (
                <p className="login-hint">
                  Contact your TrainMate Operations Administrator to reset directory credentials.
                </p>
              ) : null}
            </div>

            <label className="login-checkbox-row">
              <input
                type="checkbox"
                checked={keepSignedIn}
                onChange={(e) => setKeepSignedIn(e.target.checked)}
                className="login-checkbox"
              />
              <span>Keep me signed in on this device</span>
            </label>

            {error ? (
              <div role="alert" className="login-error">
                {error}
              </div>
            ) : null}

            <button type="submit" className="btn btn-primary login-submit" disabled={submitting}>
              <span>{submitting ? 'Signing in...' : 'Sign In'}</span>
              {!submitting ? <ArrowRight size={16} strokeWidth={2} aria-hidden="true" /> : null}
            </button>
          </form>

          <footer className="login-card-footer">
            Authorized corporate access only · TrainMate Directory
          </footer>
        </section>
      </main>
    </div>
  );
}

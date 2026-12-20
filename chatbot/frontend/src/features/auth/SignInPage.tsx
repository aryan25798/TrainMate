import { Eye, EyeOff } from 'lucide-react';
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
    <main className="login-page">
      <section className="login-card" aria-labelledby="login-heading">
        <div>
          <TrainMateLogo size={24} />
          <h1 id="login-heading" className="login-heading" style={{ marginTop: 'var(--space-4)' }}>
            Sign in
          </h1>
        </div>

        <form onSubmit={handleSubmit} noValidate className="login-form">
          <div>
            <label htmlFor="login-identifier" className="login-label">
              Email or Login ID
            </label>
            <input
              id="login-identifier"
              name="identifier"
              type="text"
              autoComplete="username"
              className="input"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="name@cognizant.com"
              required
            />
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
              <input
                id="login-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                className="input login-input-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <button
                type="button"
                className="login-eye-btn"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                onClick={() => setShowPassword((prev) => !prev)}
              >
                {showPassword ? (
                  <EyeOff size={18} strokeWidth={1.75} aria-hidden="true" />
                ) : (
                  <Eye size={18} strokeWidth={1.75} aria-hidden="true" />
                )}
              </button>
            </div>
            {showResetHint ? (
              <p className="login-hint">Contact your administrator to reset credentials.</p>
            ) : null}
          </div>

          <label className="login-checkbox-row">
            <input
              type="checkbox"
              checked={keepSignedIn}
              onChange={(e) => setKeepSignedIn(e.target.checked)}
              className="login-checkbox"
            />
            <span>Keep me signed in</span>
          </label>

          {error ? (
            <div role="alert" className="login-error">
              {error}
            </div>
          ) : null}

          <button type="submit" className="btn btn-primary login-submit" disabled={submitting}>
            {submitting ? 'Signing in...' : 'Sign in'}
          </button>
        </form>
      </section>
    </main>
  );
}

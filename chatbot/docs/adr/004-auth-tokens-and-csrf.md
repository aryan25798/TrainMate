# ADR-004: Token Transport, Refresh Cookies, and CSRF Protection

- **Status**: Accepted
- **Date**: 2026-12-17

## Context
Section 6.1 requires short-lived JWT access tokens, refresh tokens, no `localStorage` persistence, and CSRF protection whenever cookies authenticate state-changing requests.

## Decision
1. **Access tokens** (`HS256` or `RS256`, 15-minute default TTL) are returned in the login/refresh JSON response and stored strictly in JavaScript memory inside the React SPA, sent via `Authorization: Bearer <token>`.
2. **Refresh tokens** (opaque random secret hashed with SHA-256 in `chatbot.refresh_token`, 7-day default TTL, rotated on every refresh) are stored in an `HttpOnly`, `SameSite=Lax`, `Secure` (configurable for local HTTP dev) cookie scoped to `/api`.
3. **CSRF double-submit protection**: `/api/auth/login` and `/api/auth/refresh` set a readable `tm_csrf` cookie; state-changing cookie-authenticated endpoints (`/api/auth/refresh`, `/api/auth/logout`) require the matching `X-CSRF-Token` header.

## Consequences
- Access tokens are immune to `localStorage` XSS exfiltration.
- Refresh/logout endpoints are protected against CSRF even in cross-origin dev setups.

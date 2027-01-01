"""
Divya's Collection — Professional Security Middleware
Rate limiting, CSP, security headers, and WAF protection
"""
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
import time
from collections import defaultdict
import re


class SecurityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.request_counts = defaultdict(list)
        # Stricter limits for sensitive endpoints
        self.endpoint_limits = {
            "/api/customer/login": 10,      # 10 per minute
            "/api/customer/signup": 5,       # 5 per minute
            "/api/customer/google-login": 10,
            "/api/orders": 30,               # 30 per minute
            "/api/track": 20,                # 20 per minute
            "/admin/login": 5,               # 5 per minute
        }
        self.default_limit = 100  # 100 per minute default

    def _get_limit(self, path: str) -> int:
        for endpoint, limit in self.endpoint_limits.items():
            if path.startswith(endpoint):
                return limit
        return self.default_limit

    async def dispatch(self, request: Request, call_next):
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()
        path = request.url.path

        # ---- RATE LIMITING (Sliding window) ----
        limit = self._get_limit(path)
        self.request_counts[client_ip] = [t for t in self.request_counts[client_ip] if now - t < 60]

        if len(self.request_counts[client_ip]) >= limit:
            return Response(
                content='{"error": "Rate limit exceeded. Please slow down."}',
                status_code=429,
                media_type="application/json",
                headers={"Retry-After": "60"}
            )

        self.request_counts[client_ip].append(now)

        # ---- WAF: BLOCK SUSPICIOUS PAYLOADS ----
        # Check query params and path for injection attempts
        suspicious_patterns = [
            r"(?i)(union\s+select|select\s+.*\s+from|insert\s+into|delete\s+from|drop\s+table)",
            r"(?i)(<script|javascript:|onerror=|onload=|eval\(|alert\()",
            r"(\.\./|\.\.\\|/etc/passwd|/proc/|cmd\.exe|powershell)",
            r"(?i)(benchmark\s*\(|sleep\s*\(|pg_sleep)",
        ]

        full_check = path + "?" + str(request.query_params)
        for pattern in suspicious_patterns:
            if re.search(pattern, full_check):
                return Response(
                    content='{"error": "Request blocked by security firewall"}',
                    status_code=403,
                    media_type="application/json"
                )

        # Check POST body for API endpoints (only for JSON/form)
        if request.method in ("POST", "PUT", "PATCH") and path.startswith("/api/"):
            # We can't easily read body here without consuming it, so we rely on
            # the existing firewall middleware for body inspection
            pass

        response = await call_next(request)

        # ---- SECURITY HEADERS ----
        # Content Security Policy (strict)
        csp = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://www.googletagmanager.com https://fonts.googleapis.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' https://res.cloudinary.com https://lh3.googleusercontent.com data:; "
            "connect-src 'self' https://www.google-analytics.com https://www.googletagmanager.com; "
            "frame-src https://www.google.com; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'; "
            "object-src 'none';"
        )
        response.headers["Content-Security-Policy"] = csp

        # Additional security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"

        # Remove server header
        if "server" in response.headers:
            del response.headers["server"]

        return response


# ---- CSRF PROTECTION MIDDLEWARE ----
class CSRFMiddleware(BaseHTTPMiddleware):
    """CSRF protection for state-changing operations"""
    def __init__(self, app):
        super().__init__(app)
        self.exempt_paths = {"/api/customer/login", "/api/customer/signup", "/api/customer/google-login"}

    async def dispatch(self, request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            path = request.url.path

            # Skip for exempt paths and GET-only APIs
            if path in self.exempt_paths:
                return await call_next(request)

            # Check for CSRF token in header or form
            csrf_token = request.headers.get("X-CSRF-Token")
            if not csrf_token:
                # Try form data
                form = await request.form()
                csrf_token = form.get("csrf_token")

            # Validate token against session
            session_token = request.session.get("csrf_token")
            if not session_token or not csrf_token or csrf_token != session_token:
                # For API endpoints, return JSON error
                if path.startswith("/api/") or path.startswith("/admin/"):
                    return Response(
                        content='{"error": "CSRF token missing or invalid"}',
                        status_code=403,
                        media_type="application/json"
                    )

        return await call_next(request)


def generate_csrf_token(request: Request) -> str:
    """Generate and store CSRF token in session"""
    import secrets
    token = secrets.token_urlsafe(32)
    request.session["csrf_token"] = token
    return token


def validate_csrf_token(request: Request, token: str) -> bool:
    """Validate CSRF token from request"""
    session_token = request.session.get("csrf_token")
    return session_token and token == session_token
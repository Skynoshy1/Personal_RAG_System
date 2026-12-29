"""Stub xác thực whitelist Gmail (ALLOWED_EMAILS)."""

from fastapi import Header, HTTPException, status

from .config import settings


def require_allowed_email(x_user_email: str | None = Header(default=None)) -> str:
    """Stub: sau này thay bằng verify JWT từ Supabase Auth / Google ID token."""
    allowed = settings.allowed_email_set
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="ALLOWED_EMAILS chưa được cấu hình.",
        )
    email = (x_user_email or "").strip().lower()
    if email not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email không nằm trong danh sách được phép truy cập.",
        )
    return email

"""Xác thực Google Sign-In (id_token) + whitelist Gmail; fallback X-User-Email chỉ khi ALLOW_DEV_AUTH=true."""

from fastapi import Header, HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from .config import settings


def require_allowed_email(
    authorization: str | None = Header(default=None),
    x_user_email: str | None = Header(default=None),
) -> str:
    allowed = settings.allowed_email_set
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="ALLOWED_EMAILS chưa được cấu hình.",
        )

    if authorization:
        if not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authorization header không hợp lệ.",
            )
        token = authorization[7:].strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Thiếu Google ID token.",
            )
        if not settings.google_web_client_id.strip():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="GOOGLE_WEB_CLIENT_ID chưa được cấu hình.",
            )
        try:
            idinfo = id_token.verify_oauth2_token(
                token,
                google_requests.Request(),
                settings.google_web_client_id.strip(),
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google ID token không hợp lệ hoặc đã hết hạn.",
            ) from exc

        if not idinfo.get("email_verified"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email Google chưa được xác minh.",
            )
        email = str(idinfo.get("email", "")).strip().lower()
        if email not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Email không nằm trong danh sách được phép truy cập.",
            )
        return email

    if settings.allow_dev_auth:
        email = (x_user_email or "").strip().lower()
        if email and email in allowed:
            return email
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email không nằm trong danh sách được phép truy cập.",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Vui lòng đăng nhập bằng Google.",
    )

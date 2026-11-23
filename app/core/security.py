from datetime import timedelta
from functools import lru_cache

import bcrypt
import jwt

from app.core.config import get_settings
from app.core.exceptions import UnauthorizedError
from app.core.timeutils import utc_now
from app.models.enums import VaiTro
from app.schemas.auth import TokenPayload

settings = get_settings()


# ---------- Mật khẩu ----------
def hash_password(mat_khau: str) -> str:
    return bcrypt.hashpw(mat_khau.encode("utf-8"), bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)).decode("ascii")


def verify_password(mat_khau: str, mat_khau_ma_hoa: str) -> bool:
    try:
        return bcrypt.checkpw(mat_khau.encode("utf-8"), mat_khau_ma_hoa.encode("ascii"))
    except ValueError:  # mật khẩu > 72 byte hoặc hash hỏng
        return False


@lru_cache
def dummy_hash() -> str:
    """Hash giả để vẫn tốn thời gian bcrypt khi email không tồn tại (chống dò email qua timing)."""
    return hash_password("dummy-password-1")


# ---------- JWT ----------
def _tao_token(sub: str, loai_token: str, ttl: timedelta, vai_tro: VaiTro | None = None) -> str:
    now = utc_now()
    payload: dict = {"sub": sub, "type": loai_token, "iat": now, "exp": now + ttl}
    if vai_tro is not None:
        payload["vai_tro"] = vai_tro.value
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def tao_access_token(ma_nguoi_dung: str, vai_tro: VaiTro) -> str:
    return _tao_token(ma_nguoi_dung, "access", timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES), vai_tro)


def tao_refresh_token(ma_nguoi_dung: str) -> str:
    return _tao_token(ma_nguoi_dung, "refresh", timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))


def giai_ma_token(token: str, loai_mong_doi: str) -> TokenPayload:
    try:
        data = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM], options={"require": ["exp", "sub", "type"]}
        )
    except jwt.ExpiredSignatureError:
        raise UnauthorizedError("Token đã hết hạn", code="TOKEN_HET_HAN") from None
    except jwt.InvalidTokenError:
        raise UnauthorizedError("Token không hợp lệ", code="TOKEN_KHONG_HOP_LE") from None
    if data["type"] != loai_mong_doi:  # chặn dùng refresh token làm access token và ngược lại
        raise UnauthorizedError("Loại token không đúng", code="TOKEN_KHONG_HOP_LE")
    return TokenPayload(sub=data["sub"], exp=data["exp"], type=data["type"], vai_tro=data.get("vai_tro"))

import asyncio

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError, UnauthorizedError
from app.core.security import (
    dummy_hash, giai_ma_token, hash_password, tao_access_token, tao_refresh_token, verify_password,
)
from app.models import NguoiDung
from app.models.enums import TrangThaiNguoiDung
from app.schemas.auth import Token
from app.schemas.nguoi_dung import NguoiDungDangKy
from app.services.danh_muc_service import tao_danh_muc_mac_dinh

settings = get_settings()

# bcrypt tốn ~100-300ms CPU: chạy trong thread để không chặn event loop của server.


def tao_cap_token(user: NguoiDung) -> Token:
    return Token(
        access_token=tao_access_token(user.ma_nguoi_dung, user.vai_tro),
        refresh_token=tao_refresh_token(user.ma_nguoi_dung),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


async def dang_ky(session: AsyncSession, data: NguoiDungDangKy) -> NguoiDung:
    if await session.scalar(select(NguoiDung.ma_nguoi_dung).where(NguoiDung.email == data.email)):
        raise ConflictError("Email đã được đăng ký", code="EMAIL_DA_TON_TAI")
    user = NguoiDung(
        email=data.email, ho_ten=data.ho_ten, mat_khau_ma_hoa=await asyncio.to_thread(hash_password, data.mat_khau)
    )
    session.add(user)
    await session.flush()
    session.add_all(tao_danh_muc_mac_dinh(user.ma_nguoi_dung))
    try:
        await session.commit()
    except IntegrityError:  # race: 2 request đăng ký cùng email
        await session.rollback()
        raise ConflictError("Email đã được đăng ký", code="EMAIL_DA_TON_TAI") from None
    return user


async def dang_nhap(session: AsyncSession, email: str, mat_khau: str) -> Token:
    user = await session.scalar(select(NguoiDung).where(NguoiDung.email == email.strip().lower()))
    hop_le = await asyncio.to_thread(verify_password, mat_khau, user.mat_khau_ma_hoa if user else dummy_hash())
    if user is None or not hop_le:
        raise UnauthorizedError("Email hoặc mật khẩu không đúng", code="SAI_THONG_TIN_DANG_NHAP")
    if user.trang_thai == TrangThaiNguoiDung.CHAN:
        raise ForbiddenError("Tài khoản đã bị chặn", code="TAI_KHOAN_BI_CHAN")
    return tao_cap_token(user)


async def lam_moi_token(session: AsyncSession, refresh_token: str) -> Token:
    payload = giai_ma_token(refresh_token, "refresh")
    user = await session.get(NguoiDung, payload.sub)
    if user is None:
        raise UnauthorizedError("Token không hợp lệ", code="TOKEN_KHONG_HOP_LE")
    if user.trang_thai == TrangThaiNguoiDung.CHAN:
        raise ForbiddenError("Tài khoản đã bị chặn", code="TAI_KHOAN_BI_CHAN")
    return tao_cap_token(user)

import asyncio
import logging
import secrets
import time

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.email_utils import gui_email_otp
from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security import (
    giai_ma_token,
    hash_password,
    tao_access_token,
    tao_refresh_token,
    verify_password,
)
from app.models import NguoiDung
from app.models.enums import TrangThaiNguoiDung
from app.schemas.auth import (
    DangNhapGoogleRequest,
    DatLaiMatKhauRequest,
    QuenMatKhauResponse,
    ThongBaoResponse,
    Token,
)
from app.schemas.nguoi_dung import NguoiDungDangKy
from app.services.danh_muc_service import tao_danh_muc_mac_dinh

settings = get_settings()
logger = logging.getLogger("app.auth")

# Lưu OTP tạm thời trong bộ nhớ: {email: (ma_otp, het_han_monotonic)}
_OTP_STORE: dict[str, tuple[str, float]] = {}
_OTP_TTL_SECONDS = 600  # 10 phút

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
    if user is None:
        raise UnauthorizedError("Tài khoản không tồn tại", code="TAI_KHOAN_KHONG_TON_TAI")
    hop_le = await asyncio.to_thread(verify_password, mat_khau, user.mat_khau_ma_hoa)
    if not hop_le:
        raise UnauthorizedError("Mật khẩu không chính xác", code="SAI_MAT_KHAU")
    if user.trang_thai == TrangThaiNguoiDung.CHAN:
        raise ForbiddenError("Tài khoản đã bị khóa/chặn", code="TAI_KHOAN_BI_CHAN")
    return tao_cap_token(user)


async def lam_moi_token(session: AsyncSession, refresh_token: str) -> Token:
    payload = giai_ma_token(refresh_token, "refresh")
    user = await session.get(NguoiDung, payload.sub)
    if user is None:
        raise UnauthorizedError("Token không hợp lệ", code="TOKEN_KHONG_HOP_LE")
    if user.trang_thai == TrangThaiNguoiDung.CHAN:
        raise ForbiddenError("Tài khoản đã bị khóa/chặn", code="TAI_KHOAN_BI_CHAN")
    return tao_cap_token(user)


async def quen_mat_khau(session: AsyncSession, email: str) -> QuenMatKhauResponse:
    email_norm = email.strip().lower()
    user = await session.scalar(select(NguoiDung).where(NguoiDung.email == email_norm))
    if user is None:
        raise NotFoundError("Tài khoản không tồn tại trong hệ thống", code="TAI_KHOAN_KHONG_TON_TAI")
    if user.trang_thai == TrangThaiNguoiDung.CHAN:
        raise ForbiddenError("Tài khoản đã bị khóa/chặn", code="TAI_KHOAN_BI_CHAN")

    otp = f"{secrets.randbelow(900000) + 100000}"
    _OTP_STORE[email_norm] = (otp, time.monotonic() + _OTP_TTL_SECONDS)
    logger.info("OTP đặt lại mật khẩu cho %s: %s", email_norm, otp)
    sent = await gui_email_otp(email_norm, user.ho_ten, otp)
    return QuenMatKhauResponse(
        thong_bao=f"Mã OTP 6 số đã được gửi tới email {email_norm} (có hiệu lực trong 10 phút)",
        otp_demo=None if sent else otp,
    )


async def dat_lai_mat_khau(session: AsyncSession, data: DatLaiMatKhauRequest) -> ThongBaoResponse:
    email_norm = data.email.strip().lower()
    record = _OTP_STORE.get(email_norm)
    if record is None:
        raise BusinessRuleError("Bạn chưa yêu cầu mã OTP hoặc mã đã hết hạn", code="OTP_HET_HAN")

    saved_otp, expires_at = record
    if time.monotonic() > expires_at:
        _OTP_STORE.pop(email_norm, None)
        raise BusinessRuleError("Mã OTP đã hết hạn. Vui lòng yêu cầu mã mới", code="OTP_HET_HAN")

    if saved_otp != data.ma_otp.strip():
        raise BusinessRuleError("Mã OTP không chính xác", code="OTP_KHONG_HOP_LE")

    user = await session.scalar(select(NguoiDung).where(NguoiDung.email == email_norm))
    if user is None:
        raise NotFoundError("Tài khoản không tồn tại", code="TAI_KHOAN_KHONG_TON_TAI")

    user.mat_khau_ma_hoa = await asyncio.to_thread(hash_password, data.mat_khau_moi)
    await session.commit()
    _OTP_STORE.pop(email_norm, None)
    return ThongBaoResponse(thong_bao="Đặt lại mật khẩu thành công. Vui lòng đăng nhập lại.")


async def dang_nhap_google(session: AsyncSession, data: DangNhapGoogleRequest) -> Token:
    info: dict = {}

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            if data.id_token:
                resp = await client.get(
                    "https://oauth2.googleapis.com/tokeninfo",
                    params={"id_token": data.id_token},
                )
                if resp.status_code != 200:
                    raise UnauthorizedError(
                        "Google ID Token không hợp lệ hoặc đã hết hạn",
                        code="GOOGLE_TOKEN_KHONG_HOP_LE",
                    )
                info = resp.json()
                if settings.GOOGLE_CLIENT_IDS and info.get("aud") not in settings.GOOGLE_CLIENT_IDS:
                    raise UnauthorizedError(
                        "Google Client ID không khớp với cấu hình hệ thống",
                        code="GOOGLE_CLIENT_KHONG_HOP_LE",
                    )
            elif data.access_token:
                resp = await client.get(
                    "https://www.googleapis.com/oauth2/v3/userinfo",
                    headers={"Authorization": f"Bearer {data.access_token}"},
                )
                if resp.status_code != 200:
                    raise UnauthorizedError(
                        "Google Access Token không hợp lệ hoặc đã hết hạn",
                        code="GOOGLE_TOKEN_KHONG_HOP_LE",
                    )
                info = resp.json()
            else:
                raise BusinessRuleError(
                    "Thiếu id_token hoặc access_token từ Google",
                    code="THIEU_THONG_TIN_GOOGLE",
                )
    except httpx.HTTPError as exc:
        logger.warning("Lỗi kết nối Google OAuth: %s", exc)
        raise UnauthorizedError(
            "Không thể kết nối tới máy chủ xác thực Google",
            code="GOOGLE_KET_NOI_THAT_BAI",
        ) from None

    email_raw = info.get("email")
    email_verified = info.get("email_verified")
    is_verified = email_verified is True or str(email_verified).lower() == "true"

    if not email_raw:
        raise UnauthorizedError(
            "Không lấy được địa chỉ email từ tài khoản Google",
            code="THIEU_EMAIL_GOOGLE",
        )
    if not is_verified:
        raise UnauthorizedError(
            "Email tài khoản Google chưa được xác thực bởi Google",
            code="GOOGLE_EMAIL_CHUA_XAC_THUC",
        )

    ho_ten = info.get("name")
    anh_dai_dien = info.get("picture")

    email_norm = str(email_raw).strip().lower()
    user = await session.scalar(select(NguoiDung).where(NguoiDung.email == email_norm))
    if user is None:
        ten_hien_thi = (ho_ten or email_norm.split("@")[0]).strip()[:100]
        random_pw = secrets.token_urlsafe(24)
        user = NguoiDung(
            email=email_norm,
            ho_ten=ten_hien_thi,
            anh_dai_dien=anh_dai_dien,
            mat_khau_ma_hoa=await asyncio.to_thread(hash_password, random_pw),
        )
        session.add(user)
        await session.flush()
        session.add_all(tao_danh_muc_mac_dinh(user.ma_nguoi_dung))
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            user = await session.scalar(select(NguoiDung).where(NguoiDung.email == email_norm))
            if user is None:
                raise
    else:
        if user.trang_thai == TrangThaiNguoiDung.CHAN:
            raise ForbiddenError("Tài khoản đã bị khóa/chặn", code="TAI_KHOAN_BI_CHAN")
        if anh_dai_dien and not user.anh_dai_dien:
            user.anh_dai_dien = anh_dai_dien
            await session.commit()

    return tao_cap_token(user)

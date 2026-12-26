from typing import Annotated

from fastapi import Depends, Path, Query
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import giai_ma_token
from app.ai.rate_limit import limiter
from app.db.session import get_db, get_session_factory
from app.models import NguoiDung
from app.models.enums import GoiDichVu, TrangThaiNguoiDung, VaiTro
from app.schemas.common import UUID_PATTERN, PhanTrangParams

settings = get_settings()

# tokenUrl trỏ tới endpoint form để nút "Authorize" của Swagger UI dùng được.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_PREFIX}/auth/token")

DbSession = Annotated[AsyncSession, Depends(get_db)]
MaPath = Annotated[str, Path(pattern=UUID_PATTERN, description="UUID")]


def _phan_trang(trang: int = Query(1, ge=1), kich_thuoc: int = Query(20, ge=1, le=100)) -> PhanTrangParams:
    # Không dùng `Annotated[PhanTrangParams, Query()]`: model đó có extra="forbid" nên sẽ từ chối
    # mọi query param khác của route (tu_khoa, da_xem...). Để FastAPI tự validate từng param.
    return PhanTrangParams(trang=trang, kich_thuoc=kich_thuoc)


PhanTrang = Annotated[PhanTrangParams, Depends(_phan_trang)]


async def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], db: DbSession) -> NguoiDung:
    payload = giai_ma_token(token, "access")
    user = await db.get(NguoiDung, payload.sub)
    if user is None:
        raise UnauthorizedError("Token không hợp lệ", code="TOKEN_KHONG_HOP_LE")
    if user.trang_thai == TrangThaiNguoiDung.CHAN:  # kiểm tra mỗi request -> bị chặn là có hiệu lực ngay
        raise ForbiddenError("Tài khoản đã bị chặn", code="TAI_KHOAN_BI_CHAN")
    return user


async def require_admin(user: Annotated[NguoiDung, Depends(get_current_user)]) -> NguoiDung:
    if user.vai_tro != VaiTro.QUANTRIVIEN:
        raise ForbiddenError("Chỉ quản trị viên được thực hiện thao tác này")
    return user


CurrentUser = Annotated[NguoiDung, Depends(get_current_user)]
AdminUser = Annotated[NguoiDung, Depends(require_admin)]


async def get_ai_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> NguoiDung:
    """Xác thực + giới hạn tần suất cho endpoint tốn tiền LLM. Dùng session ngắn rồi đóng NGAY:
    không giữ kết nối DB trong suốt lúc chờ/stream LLM. Trả về object đã nạp đủ thuộc tính (detached)."""
    payload = giai_ma_token(token, "access")
    async with factory() as s:
        user = await s.get(NguoiDung, payload.sub)
    if user is None:
        raise UnauthorizedError("Token không hợp lệ", code="TOKEN_KHONG_HOP_LE")
    if user.trang_thai == TrangThaiNguoiDung.CHAN:
        raise ForbiddenError("Tài khoản đã bị chặn", code="TAI_KHOAN_BI_CHAN")
    if user.goi_dich_vu != GoiDichVu.TRAPHI and user.vai_tro != VaiTro.QUANTRIVIEN:
        raise ForbiddenError(
            "Tính năng AI chỉ dành cho tài khoản trả phí (PRO). Vui lòng nâng cấp để sử dụng.",
            code="CAN_GOI_PRO",
        )
    limiter.check(user.ma_nguoi_dung, moi_phut=settings.AI_GIOI_HAN_MOI_PHUT, moi_gio=settings.AI_GIOI_HAN_MOI_GIO)
    return user


AiUser = Annotated[NguoiDung, Depends(get_ai_user)]
SessionFactory = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]

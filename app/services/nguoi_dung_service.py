import asyncio

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.core.security import hash_password, verify_password
from app.models import NguoiDung
from app.models.enums import GoiDichVu
from app.schemas.common import PhanTrangParams
from app.schemas.nguoi_dung import NguoiDungCapNhat, NguoiDungDoiMatKhau, NguoiDungQuanTriCapNhat


async def cap_nhat_ho_so(session: AsyncSession, user: NguoiDung, data: NguoiDungCapNhat) -> NguoiDung:
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    await session.commit()
    return user


async def doi_mat_khau(session: AsyncSession, user: NguoiDung, data: NguoiDungDoiMatKhau) -> None:
    if not await asyncio.to_thread(verify_password, data.mat_khau_cu, user.mat_khau_ma_hoa):
        raise BusinessRuleError("Mật khẩu cũ không đúng", code="MAT_KHAU_CU_SAI")
    user.mat_khau_ma_hoa = await asyncio.to_thread(hash_password, data.mat_khau_moi)
    await session.commit()


async def nang_cap_pro(session: AsyncSession, user: NguoiDung) -> NguoiDung:
    user.goi_dich_vu = GoiDichVu.TRAPHI
    await session.commit()
    return user


# ---------- Quản trị viên ----------
async def danh_sach_quan_tri(session: AsyncSession, tu_khoa: str | None, p: PhanTrangParams):
    cond = []
    if tu_khoa:
        kw = tu_khoa.strip().lower()
        cond.append(
            or_(
                func.lower(NguoiDung.email).contains(kw, autoescape=True),
                func.lower(NguoiDung.ho_ten).contains(kw, autoescape=True),
                func.lower(NguoiDung.ma_nguoi_dung).contains(kw, autoescape=True),
            )
        )
    tong = await session.scalar(select(func.count()).select_from(NguoiDung).where(*cond))
    rows = (
        await session.scalars(
            select(NguoiDung).where(*cond).order_by(NguoiDung.ngay_tao.desc()).limit(p.kich_thuoc).offset(p.offset)
        )
    ).all()
    return rows, tong or 0


async def quan_tri_cap_nhat(
    session: AsyncSession, admin: NguoiDung, ma_nguoi_dung: str, data: NguoiDungQuanTriCapNhat
) -> NguoiDung:
    if ma_nguoi_dung == admin.ma_nguoi_dung:
        raise BusinessRuleError("Không thể tự đổi vai trò hoặc chặn chính mình", code="KHONG_THE_TU_THAO_TAC")
    user = await session.get(NguoiDung, ma_nguoi_dung)
    if user is None:
        raise NotFoundError("Không tìm thấy người dùng")
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    await session.commit()
    return user

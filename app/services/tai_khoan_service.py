from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models import ChiTietTietKiem, GiaoDich, TaiKhoanNganHang
from app.schemas.tai_khoan_ngan_hang import TaiKhoanNganHangCreate, TaiKhoanNganHangUpdate


async def lay(session: AsyncSession, ma_nguoi_dung: str, ma_vi: str) -> TaiKhoanNganHang:
    vi = await session.scalar(
        select(TaiKhoanNganHang).where(TaiKhoanNganHang.ma_vi == ma_vi, TaiKhoanNganHang.ma_nguoi_dung == ma_nguoi_dung)
    )
    if vi is None:
        raise NotFoundError("Không tìm thấy ví / tài khoản")
    return vi


async def danh_sach(session: AsyncSession, ma_nguoi_dung: str) -> list[TaiKhoanNganHang]:
    stmt = select(TaiKhoanNganHang).where(TaiKhoanNganHang.ma_nguoi_dung == ma_nguoi_dung)
    return list((await session.scalars(stmt.order_by(TaiKhoanNganHang.ngay_tao))).all())


async def tao(session: AsyncSession, ma_nguoi_dung: str, data: TaiKhoanNganHangCreate) -> TaiKhoanNganHang:
    vi = TaiKhoanNganHang(ma_nguoi_dung=ma_nguoi_dung, **data.model_dump())
    session.add(vi)
    await session.commit()
    return vi


async def cap_nhat(session: AsyncSession, ma_nguoi_dung: str, ma_vi: str, data: TaiKhoanNganHangUpdate) -> TaiKhoanNganHang:
    """Đổi `so_du` ở đây là hiệu chỉnh trực tiếp (đối soát với ngân hàng), KHÔNG tạo giao dịch."""
    vi = await lay(session, ma_nguoi_dung, ma_vi)
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(vi, k, v)
    await session.commit()
    return vi


async def xoa(session: AsyncSession, ma_nguoi_dung: str, ma_vi: str) -> None:
    vi = await lay(session, ma_nguoi_dung, ma_vi)
    co_gd = await session.scalar(select(GiaoDich.ma_giao_dich).where(GiaoDich.ma_vi == ma_vi).limit(1))
    co_tk = await session.scalar(select(ChiTietTietKiem.ma_chi_tiet_tiet_kiem).where(ChiTietTietKiem.ma_vi == ma_vi).limit(1))
    if co_gd is not None or co_tk is not None:
        raise ConflictError("Ví đã có giao dịch, không thể xóa", code="VI_DANG_DUOC_DUNG")
    await session.delete(vi)
    await session.commit()

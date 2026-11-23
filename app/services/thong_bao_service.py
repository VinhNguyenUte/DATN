from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models import ThongBao
from app.models.enums import LoaiThongBao
from app.schemas.common import PhanTrangParams


def tao_thong_bao(session: AsyncSession, ma_nguoi_dung: str, tieu_de: str, noi_dung: str, loai: LoaiThongBao) -> ThongBao:
    """Chỉ add vào session; transaction gọi hàm này sẽ commit chung -> thông báo và giao dịch cùng nguyên tử."""
    tb = ThongBao(ma_nguoi_dung=ma_nguoi_dung, tieu_de=tieu_de[:100], noi_dung=noi_dung, loai=loai)
    session.add(tb)
    return tb


async def danh_sach(session: AsyncSession, ma_nguoi_dung: str, da_xem: bool | None, p: PhanTrangParams):
    cond = [ThongBao.ma_nguoi_dung == ma_nguoi_dung]
    if da_xem is not None:
        cond.append(ThongBao.da_xem == da_xem)
    tong = await session.scalar(select(func.count()).select_from(ThongBao).where(*cond))
    rows = (
        await session.scalars(
            select(ThongBao).where(*cond).order_by(ThongBao.ngay_tao.desc()).limit(p.kich_thuoc).offset(p.offset)
        )
    ).all()
    return rows, tong or 0


async def dem_chua_doc(session: AsyncSession, ma_nguoi_dung: str) -> int:
    return (
        await session.scalar(
            select(func.count()).select_from(ThongBao).where(
                ThongBao.ma_nguoi_dung == ma_nguoi_dung, ThongBao.da_xem.is_(False)
            )
        )
    ) or 0


async def lay(session: AsyncSession, ma_nguoi_dung: str, ma_thong_bao: str) -> ThongBao:
    tb = await session.scalar(
        select(ThongBao).where(ThongBao.ma_thong_bao == ma_thong_bao, ThongBao.ma_nguoi_dung == ma_nguoi_dung)
    )
    if tb is None:
        raise NotFoundError("Không tìm thấy thông báo")
    return tb


async def danh_dau(session: AsyncSession, ma_nguoi_dung: str, ma_thong_bao: str, da_xem: bool) -> ThongBao:
    tb = await lay(session, ma_nguoi_dung, ma_thong_bao)
    tb.da_xem = da_xem
    await session.commit()
    return tb


async def danh_dau_tat_ca(session: AsyncSession, ma_nguoi_dung: str) -> int:
    res = await session.execute(
        update(ThongBao)
        .where(ThongBao.ma_nguoi_dung == ma_nguoi_dung, ThongBao.da_xem.is_(False))
        .values(da_xem=True)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return res.rowcount or 0


async def xoa(session: AsyncSession, ma_nguoi_dung: str, ma_thong_bao: str) -> None:
    tb = await lay(session, ma_nguoi_dung, ma_thong_bao)
    await session.delete(tb)
    await session.commit()

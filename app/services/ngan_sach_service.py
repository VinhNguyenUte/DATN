from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.core.timeutils import khoang_ngay_utc
from app.models import DanhMuc, NganSach
from app.models.enums import LoaiDanhMuc, TrangThaiDanhMuc
from app.schemas.common import PhanTrangParams
from app.schemas.ngan_sach import NganSachCreate, NganSachRead, NganSachTienDo, NganSachUpdate
from app.services import thong_ke

settings = get_settings()


async def _kiem_tra_danh_muc(session: AsyncSession, ma_nguoi_dung: str, ma_danh_muc: str) -> None:
    dm = await session.scalar(
        select(DanhMuc).where(DanhMuc.ma_danh_muc == ma_danh_muc, DanhMuc.ma_nguoi_dung == ma_nguoi_dung)
    )
    if dm is None:
        raise NotFoundError("Không tìm thấy danh mục")
    if dm.loai != LoaiDanhMuc.CHI:
        raise BusinessRuleError("Ngân sách chỉ áp dụng cho danh mục CHI", code="NGAN_SACH_SAI_LOAI")
    if dm.trang_thai == TrangThaiDanhMuc.TUCHOI:
        raise BusinessRuleError("Danh mục đã bị từ chối", code="DANH_MUC_BI_TU_CHOI")


async def _kiem_tra_chong_lan(
    session: AsyncSession, ma_nguoi_dung: str, ma_danh_muc: str | None, tu: date, den: date, tru: str | None = None
) -> None:
    """Mỗi (user, danh mục) không được có 2 ngân sách chồng khoảng thời gian (NULL = ngân sách tổng)."""
    stmt = select(NganSach.ma_ngan_sach).where(
        NganSach.ma_nguoi_dung == ma_nguoi_dung,
        NganSach.ngay_bat_dau <= den,
        NganSach.ngay_ket_thuc >= tu,
        NganSach.ma_danh_muc.is_(None) if ma_danh_muc is None else NganSach.ma_danh_muc == ma_danh_muc,
    )
    if tru:
        stmt = stmt.where(NganSach.ma_ngan_sach != tru)
    if (await session.scalar(stmt.limit(1))) is not None:
        raise ConflictError("Đã có ngân sách trùng khoảng thời gian cho danh mục này", code="NGAN_SACH_CHONG_LAN")


async def tien_do(session: AsyncSession, ns: NganSach) -> NganSachTienDo:
    """Tiến độ chi tiêu của ngân sách, tính trên các ví cùng tiền tệ mặc định (ngân sách không có cột tiền tệ)."""
    tu, den = khoang_ngay_utc(ns.ngay_bat_dau, ns.ngay_ket_thuc)
    da_chi = await thong_ke.tong_chi(
        session, ns.ma_nguoi_dung, tu, den, settings.TIEN_TE_MAC_DINH, ma_danh_muc=ns.ma_danh_muc
    )
    gioi_han = Decimal(ns.gioi_han_ngan_sach)
    return NganSachTienDo(
        **NganSachRead.model_validate(ns).model_dump(),
        ten_danh_muc=ns.danh_muc.ten if ns.danh_muc else None,
        da_chi=da_chi,
        con_lai=gioi_han - da_chi,
        ti_le_su_dung=round(float(da_chi / gioi_han * 100), 2),
        vuot_han_muc=da_chi > gioi_han,
    )


def _co_san(ma_nguoi_dung: str, ma_ngan_sach: str):
    return select(NganSach).options(selectinload(NganSach.danh_muc)).where(
        NganSach.ma_ngan_sach == ma_ngan_sach, NganSach.ma_nguoi_dung == ma_nguoi_dung
    )


async def lay(session: AsyncSession, ma_nguoi_dung: str, ma_ngan_sach: str) -> NganSach:
    ns = await session.scalar(_co_san(ma_nguoi_dung, ma_ngan_sach))
    if ns is None:
        raise NotFoundError("Không tìm thấy ngân sách")
    return ns


async def tao(session: AsyncSession, ma_nguoi_dung: str, data: NganSachCreate) -> NganSachTienDo:
    if data.ma_danh_muc:
        await _kiem_tra_danh_muc(session, ma_nguoi_dung, data.ma_danh_muc)
    await _kiem_tra_chong_lan(session, ma_nguoi_dung, data.ma_danh_muc, data.ngay_bat_dau, data.ngay_ket_thuc)
    ns = NganSach(ma_nguoi_dung=ma_nguoi_dung, **data.model_dump())
    session.add(ns)
    await session.commit()
    ns = await lay(session, ma_nguoi_dung, ns.ma_ngan_sach)  # nạp kèm danh_muc (async không lazy-load)
    return await tien_do(session, ns)


async def cap_nhat(session: AsyncSession, ma_nguoi_dung: str, ma_ngan_sach: str, data: NganSachUpdate) -> NganSachTienDo:
    ns = await lay(session, ma_nguoi_dung, ma_ngan_sach)
    moi = data.model_dump(exclude_none=True)
    bat_dau = moi.get("ngay_bat_dau", ns.ngay_bat_dau)
    ket_thuc = moi.get("ngay_ket_thuc", ns.ngay_ket_thuc)
    if ket_thuc < bat_dau:  # schema chỉ kiểm tra được khi gửi đủ 2 ngày; ở đây kiểm tra với giá trị đã gộp
        raise BusinessRuleError("ngay_ket_thuc phải >= ngay_bat_dau", code="NGAY_KHONG_HOP_LE")
    await _kiem_tra_chong_lan(session, ma_nguoi_dung, ns.ma_danh_muc, bat_dau, ket_thuc, tru=ns.ma_ngan_sach)
    for k, v in moi.items():
        setattr(ns, k, v)
    await session.commit()
    return await tien_do(session, ns)


async def xoa(session: AsyncSession, ma_nguoi_dung: str, ma_ngan_sach: str) -> None:
    ns = await lay(session, ma_nguoi_dung, ma_ngan_sach)
    await session.delete(ns)
    await session.commit()


async def danh_sach(
    session: AsyncSession, ma_nguoi_dung: str, ma_danh_muc: str | None, hieu_luc_tai: date | None, p: PhanTrangParams
) -> tuple[list[NganSachTienDo], int]:
    cond = [NganSach.ma_nguoi_dung == ma_nguoi_dung]
    if ma_danh_muc:
        cond.append(NganSach.ma_danh_muc == ma_danh_muc)
    if hieu_luc_tai:
        cond.append(and_(NganSach.ngay_bat_dau <= hieu_luc_tai, NganSach.ngay_ket_thuc >= hieu_luc_tai))
    tong = await session.scalar(select(func.count()).select_from(NganSach).where(*cond)) or 0
    rows = (
        await session.scalars(
            select(NganSach).options(selectinload(NganSach.danh_muc)).where(*cond)
            .order_by(NganSach.ngay_bat_dau.desc(), NganSach.ngay_tao.desc()).limit(p.kich_thuoc).offset(p.offset)
        )
    ).all()
    # Mỗi ngân sách 1 truy vấn tổng hợp; số ngân sách/user nhỏ nên chấp nhận được.
    return [await tien_do(session, ns) for ns in rows], tong

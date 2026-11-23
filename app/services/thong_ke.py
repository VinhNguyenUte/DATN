"""Truy vấn tổng hợp dùng chung (ngân sách, cảnh báo, dashboard)."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChiTietGiaoDich, DanhMuc, GiaoDich, TaiKhoanNganHang
from app.models.enums import LoaiDanhMuc

HAI_SO = Decimal("0.01")


def luong(v) -> Decimal:
    return Decimal(v or 0).quantize(HAI_SO)


def chi_tiet_trong_ky(ma_nguoi_dung: str, tu_utc: datetime, den_utc: datetime, tien_te: str, *cols) -> Select:
    """SELECT <cols> FROM chi_tiet JOIN giao_dich JOIN danh_muc JOIN ví, lọc theo user/kỳ/tiền tệ.
    `den_utc` là cận trên loại trừ."""
    return (
        select(*cols)
        .select_from(ChiTietGiaoDich)
        .join(GiaoDich, GiaoDich.ma_giao_dich == ChiTietGiaoDich.ma_giao_dich)
        .join(DanhMuc, DanhMuc.ma_danh_muc == ChiTietGiaoDich.ma_danh_muc)
        .join(TaiKhoanNganHang, TaiKhoanNganHang.ma_vi == GiaoDich.ma_vi)
        .where(
            GiaoDich.ma_nguoi_dung == ma_nguoi_dung,
            TaiKhoanNganHang.tien_te == tien_te,
            GiaoDich.ngay_giao_dich >= tu_utc,
            GiaoDich.ngay_giao_dich < den_utc,
        )
    )


async def tong_chi(
    session: AsyncSession, ma_nguoi_dung: str, tu_utc: datetime, den_utc: datetime, tien_te: str,
    ma_danh_muc: str | None = None,
) -> Decimal:
    """Tổng CHI trong kỳ; ma_danh_muc=None -> mọi danh mục."""
    stmt = chi_tiet_trong_ky(
        ma_nguoi_dung, tu_utc, den_utc, tien_te, func.coalesce(func.sum(ChiTietGiaoDich.thanh_tien), 0)
    ).where(DanhMuc.loai == LoaiDanhMuc.CHI)
    if ma_danh_muc is not None:
        stmt = stmt.where(ChiTietGiaoDich.ma_danh_muc == ma_danh_muc)
    return luong(await session.scalar(stmt))

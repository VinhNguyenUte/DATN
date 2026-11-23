from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.timeutils import khoang_ngay_utc, to_vn
from app.models import ChiTietGiaoDich, DanhMuc, GiaoDich, NganSach, TaiKhoanNganHang
from app.models.enums import LoaiDanhMuc
from app.schemas.dashboard import (
    DashboardTruyVan, DiemXuHuong, KyThongKe, SoSanhKyTruoc, ThongKeDanhMuc, TongQuanTaiChinh, ky_truoc,
)
from app.schemas.tai_khoan_ngan_hang import TaiKhoanNganHangRead
from app.services import ngan_sach_service
from app.services.thong_ke import chi_tiet_trong_ky, luong

settings = get_settings()
KHONG = Decimal("0.00")


def _phan_tram(so: Decimal, tong: Decimal) -> float:
    return round(float(so / tong * 100), 2) if tong else 0.0


def _thay_doi(hien_tai: Decimal, truoc: Decimal) -> float | None:
    return round(float((hien_tai - truoc) / truoc * 100), 2) if truoc else None


async def _tong_theo_loai(session: AsyncSession, uid: str, tu: date, den: date, tien_te: str) -> dict[LoaiDanhMuc, Decimal]:
    a, b = khoang_ngay_utc(tu, den)
    stmt = chi_tiet_trong_ky(uid, a, b, tien_te, DanhMuc.loai, func.sum(ChiTietGiaoDich.thanh_tien)).group_by(DanhMuc.loai)
    kq = {loai: KHONG for loai in LoaiDanhMuc}
    for loai, tong in (await session.execute(stmt)).all():
        kq[loai] = luong(tong)
    return kq


async def tong_quan(session: AsyncSession, ma_nguoi_dung: str, q: DashboardTruyVan) -> TongQuanTaiChinh:
    tu, den = q.khoang()
    tien_te = q.tien_te or settings.TIEN_TE_MAC_DINH
    tu_utc, den_utc = khoang_ngay_utc(tu, den)

    # --- Ví & số dư hiện tại ---
    vis = list(
        (await session.scalars(
            select(TaiKhoanNganHang).where(TaiKhoanNganHang.ma_nguoi_dung == ma_nguoi_dung).order_by(TaiKhoanNganHang.ngay_tao)
        )).all()
    )
    tong_so_du = sum((Decimal(v.so_du) for v in vis if v.tien_te == tien_te), KHONG)

    # --- Thu/chi theo danh mục trong kỳ ---
    stmt = (
        chi_tiet_trong_ky(
            ma_nguoi_dung, tu_utc, den_utc, tien_te,
            DanhMuc.ma_danh_muc, DanhMuc.ten, DanhMuc.bieu_tuong, DanhMuc.loai, func.sum(ChiTietGiaoDich.thanh_tien),
        ).group_by(DanhMuc.ma_danh_muc, DanhMuc.ten, DanhMuc.bieu_tuong, DanhMuc.loai)
    )
    theo_loai: dict[LoaiDanhMuc, list[tuple]] = {LoaiDanhMuc.THU: [], LoaiDanhMuc.CHI: []}
    for ma, ten, icon, loai, tong in (await session.execute(stmt)).all():
        theo_loai[loai].append((ma, ten, icon, luong(tong)))
    tong_thu = sum((r[3] for r in theo_loai[LoaiDanhMuc.THU]), KHONG)
    tong_chi = sum((r[3] for r in theo_loai[LoaiDanhMuc.CHI]), KHONG)

    def _bang(loai: LoaiDanhMuc, tong: Decimal) -> list[ThongKeDanhMuc]:
        rows = sorted(theo_loai[loai], key=lambda r: r[3], reverse=True)
        return [ThongKeDanhMuc(ma_danh_muc=m, ten=t, bieu_tuong=i, tong=s, ti_le=_phan_tram(s, tong)) for m, t, i, s in rows]

    # --- Số giao dịch ---
    so_gd = await session.scalar(
        select(func.count(distinct(GiaoDich.ma_giao_dich)))
        .join(TaiKhoanNganHang, TaiKhoanNganHang.ma_vi == GiaoDich.ma_vi)
        .where(
            GiaoDich.ma_nguoi_dung == ma_nguoi_dung, TaiKhoanNganHang.tien_te == tien_te,
            GiaoDich.ngay_giao_dich >= tu_utc, GiaoDich.ngay_giao_dich < den_utc,
        )
    )

    # --- So với kỳ trước ---
    tu_t, den_t = ky_truoc(tu, den)
    truoc = await _tong_theo_loai(session, ma_nguoi_dung, tu_t, den_t, tien_te)
    so_sanh = SoSanhKyTruoc(
        ky=KyThongKe(tu_ngay=tu_t, den_ngay=den_t),
        tong_thu=truoc[LoaiDanhMuc.THU], tong_chi=truoc[LoaiDanhMuc.CHI],
        thay_doi_thu_phan_tram=_thay_doi(tong_thu, truoc[LoaiDanhMuc.THU]),
        thay_doi_chi_phan_tram=_thay_doi(tong_chi, truoc[LoaiDanhMuc.CHI]),
    )

    # --- Xu hướng theo ngày (nhóm theo NGÀY GIỜ VN ở Python để không phụ thuộc hàm timezone của từng DB) ---
    homnay: dict[date, dict[LoaiDanhMuc, Decimal]] = defaultdict(lambda: {LoaiDanhMuc.THU: KHONG, LoaiDanhMuc.CHI: KHONG})
    rows = await session.execute(
        chi_tiet_trong_ky(ma_nguoi_dung, tu_utc, den_utc, tien_te, GiaoDich.ngay_giao_dich, DanhMuc.loai, ChiTietGiaoDich.thanh_tien)
    )
    for ngay_gd, loai, tien in rows.all():
        homnay[to_vn(ngay_gd).date()][loai] += luong(tien)
    xu_huong = [
        DiemXuHuong(ngay=d, thu=homnay[d][LoaiDanhMuc.THU], chi=homnay[d][LoaiDanhMuc.CHI])
        for d in (tu + timedelta(days=i) for i in range((den - tu).days + 1))
    ]

    # --- Ngân sách có hiệu lực trong kỳ ---
    ngan_sachs = (
        await session.scalars(
            select(NganSach).options(selectinload(NganSach.danh_muc)).where(
                NganSach.ma_nguoi_dung == ma_nguoi_dung, and_(NganSach.ngay_bat_dau <= den, NganSach.ngay_ket_thuc >= tu)
            ).order_by(NganSach.ngay_bat_dau)
        )
    ).all()

    return TongQuanTaiChinh(
        ky=KyThongKe(tu_ngay=tu, den_ngay=den),
        tien_te=tien_te,
        tong_so_du=tong_so_du,
        tong_thu=tong_thu,
        tong_chi=tong_chi,
        chenh_lech=tong_thu - tong_chi,
        ti_le_tiet_kiem=round(float((tong_thu - tong_chi) / tong_thu * 100), 2) if tong_thu else None,
        so_giao_dich=so_gd or 0,
        so_voi_ky_truoc=so_sanh,
        chi_theo_danh_muc=_bang(LoaiDanhMuc.CHI, tong_chi),
        thu_theo_danh_muc=_bang(LoaiDanhMuc.THU, tong_thu),
        xu_huong_theo_ngay=xu_huong,
        ngan_sach=[await ngan_sach_service.tien_do(session, ns) for ns in ngan_sachs],
        tai_khoan=[TaiKhoanNganHangRead.model_validate(v) for v in vis],
    )

"""Giao dịch + cập nhật số dư ví NGUYÊN TỬ.

Quy tắc nghiệp vụ:
- Mọi dòng chi tiết của 1 giao dịch phải cùng loại (cùng THU hoặc cùng CHI); loại suy ra từ DanhMuc.loai.
- THU cộng vào số dư ví, CHI trừ đi. Số dư được cập nhật bằng `UPDATE ... SET so_du = so_du + :delta`
  (không đọc-sửa-ghi trong Python) nên không mất cập nhật khi nhiều request chạy song song.
- Số dư được phép âm (người dùng có thể quên nhập số dư đầu kỳ); thay vào đó sinh thông báo NGUYCOTHAMHUT.
- Danh mục TUCHOI không dùng được cho giao dịch mới.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from app.core.config import get_settings
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.core.format import dinh_dang_tien
from app.core.timeutils import khoang_ngay_utc, to_utc, to_vn
from app.models import ChiTietGiaoDich, DanhMuc, GiaoDich, NganSach, TaiKhoanNganHang
from app.models.enums import LoaiDanhMuc, LoaiTaiKhoan, LoaiThongBao, TrangThaiDanhMuc
from app.models.giao_dich import tinh_thanh_tien
from app.schemas.giao_dich import ChiTietGiaoDichCreate, GiaoDichBoLoc, GiaoDichCreate, GiaoDichTruyVan, GiaoDichUpdate
from app.services import thong_bao_service, thong_ke
from app.services.tai_khoan_service import lay as lay_vi

settings = get_settings()


# ---------- Helper ----------
def _dau(loai: LoaiDanhMuc) -> int:
    return 1 if loai == LoaiDanhMuc.THU else -1


async def _lay_danh_muc_hop_le(
    session: AsyncSession, ma_nguoi_dung: str, dong: list[ChiTietGiaoDichCreate]
) -> tuple[dict[str, DanhMuc], LoaiDanhMuc]:
    ids = {d.ma_danh_muc for d in dong}
    dms = {
        dm.ma_danh_muc: dm
        for dm in (
            await session.scalars(
                select(DanhMuc).where(DanhMuc.ma_danh_muc.in_(ids), DanhMuc.ma_nguoi_dung == ma_nguoi_dung)
            )
        ).all()
    }
    if ids - dms.keys():
        raise NotFoundError("Có danh mục không tồn tại hoặc không thuộc về bạn", code="DANH_MUC_KHONG_TON_TAI")
    bi_tu_choi = [dm.ten for dm in dms.values() if dm.trang_thai == TrangThaiDanhMuc.TUCHOI]
    if bi_tu_choi:
        raise BusinessRuleError(f"Danh mục đã bị từ chối: {', '.join(bi_tu_choi)}", code="DANH_MUC_BI_TU_CHOI")
    loais = {dm.loai for dm in dms.values()}
    if len(loais) != 1:
        raise BusinessRuleError(
            "Một giao dịch chỉ được chứa các khoản cùng loại (toàn THU hoặc toàn CHI)", code="GIAO_DICH_LAN_LOAI"
        )
    return dms, loais.pop()


def _tao_dong(dong: list[ChiTietGiaoDichCreate]) -> list[ChiTietGiaoDich]:
    return [
        ChiTietGiaoDich(
            ma_danh_muc=d.ma_danh_muc, ten_mat_hang=d.ten_mat_hang, so_luong=d.so_luong, don_gia=d.don_gia,
            thanh_tien=tinh_thanh_tien(d.so_luong, d.don_gia),
        )
        for d in dong
    ]


async def _hieu_ung_so_du(session: AsyncSession, gd: GiaoDich) -> Decimal:
    """Ảnh hưởng (có dấu) của giao dịch lên số dư ví: +tổng nếu THU, -tổng nếu CHI."""
    if not gd.chi_tiets:
        return Decimal("0")
    loai = await session.scalar(
        select(DanhMuc.loai).where(DanhMuc.ma_danh_muc == gd.chi_tiets[0].ma_danh_muc)
    )
    return _dau(loai) * gd.tong_tien


async def _cong_so_du(session: AsyncSession, vi: TaiKhoanNganHang, delta: Decimal) -> Decimal:
    """Cộng `delta` vào số dư bằng 1 câu UPDATE nguyên tử, trả về số dư mới."""
    moi = await session.scalar(
        update(TaiKhoanNganHang)
        .where(TaiKhoanNganHang.ma_vi == vi.ma_vi)
        .values(so_du=TaiKhoanNganHang.so_du + delta)
        .returning(TaiKhoanNganHang.so_du)
        .execution_options(synchronize_session=False)
    )
    moi = Decimal(moi).quantize(Decimal("0.01"))
    set_committed_value(vi, "so_du", moi)  # đồng bộ object trong session mà không đánh dấu dirty
    return moi


async def _lay_giao_dich(session: AsyncSession, ma_nguoi_dung: str, ma_giao_dich: str, khoa: bool = False) -> GiaoDich:
    stmt = select(GiaoDich).where(GiaoDich.ma_giao_dich == ma_giao_dich, GiaoDich.ma_nguoi_dung == ma_nguoi_dung)
    if khoa:  # khoá hàng: 2 request sửa/xóa cùng giao dịch không thể cùng hoàn/áp số dư
        stmt = stmt.with_for_update(of=GiaoDich)
    gd = await session.scalar(stmt)
    if gd is None:
        raise NotFoundError("Không tìm thấy giao dịch")
    return gd


# ---------- Cảnh báo ----------
async def _canh_bao_sau_khi_chi(
    session: AsyncSession, ma_nguoi_dung: str, gd: GiaoDich, vi: TaiKhoanNganHang, so_du_moi: Decimal, chi: Decimal
) -> None:
    # 1) Ví vừa chuyển từ >= 0 sang < 0 (thẻ tín dụng âm là bình thường nên bỏ qua)
    if vi.loai != LoaiTaiKhoan.THETINDUNG and so_du_moi < 0 <= so_du_moi + chi:
        thong_bao_service.tao_thong_bao(
            session, ma_nguoi_dung, "Nguy cơ thâm hụt",
            f"Số dư ví “{vi.ten}” đã xuống {dinh_dang_tien(so_du_moi, vi.tien_te)}.", LoaiThongBao.NGUYCOTHAMHUT,
        )
    # 2) Ngân sách vừa bị vượt do CHÍNH giao dịch này (chỉ báo 1 lần, tại thời điểm vượt)
    if vi.tien_te != settings.TIEN_TE_MAC_DINH:
        return
    ngay = to_vn(gd.ngay_giao_dich).date()
    theo_dm: dict[str, Decimal] = {}
    for ct in gd.chi_tiets:
        theo_dm[ct.ma_danh_muc] = theo_dm.get(ct.ma_danh_muc, Decimal("0")) + ct.thanh_tien
    ngan_sachs = (
        await session.scalars(
            select(NganSach).options(selectinload(NganSach.danh_muc)).where(
                NganSach.ma_nguoi_dung == ma_nguoi_dung, NganSach.ngay_bat_dau <= ngay, NganSach.ngay_ket_thuc >= ngay,
                or_(NganSach.ma_danh_muc.is_(None), NganSach.ma_danh_muc.in_(list(theo_dm))),
            )
        )
    ).all()
    for ns in ngan_sachs:
        phan_gd = chi if ns.ma_danh_muc is None else theo_dm[ns.ma_danh_muc]
        tu, den = khoang_ngay_utc(ns.ngay_bat_dau, ns.ngay_ket_thuc)
        da_chi = await thong_ke.tong_chi(session, ma_nguoi_dung, tu, den, vi.tien_te, ma_danh_muc=ns.ma_danh_muc)
        if da_chi > ns.gioi_han_ngan_sach >= da_chi - phan_gd:
            ten = ns.danh_muc.ten if ns.danh_muc else "tổng"
            thong_bao_service.tao_thong_bao(
                session, ma_nguoi_dung, "Vượt hạn mức ngân sách",
                f"Chi tiêu {ten} đã đạt {dinh_dang_tien(da_chi)} / hạn mức {dinh_dang_tien(ns.gioi_han_ngan_sach)}.",
                LoaiThongBao.VUOTHANMUC,
            )


# ---------- CRUD ----------
async def tao(session: AsyncSession, ma_nguoi_dung: str, data: GiaoDichCreate, *, commit: bool = True) -> GiaoDich:
    vi = await lay_vi(session, ma_nguoi_dung, data.ma_vi)  # đảm bảo ví thuộc về user
    _, loai = await _lay_danh_muc_hop_le(session, ma_nguoi_dung, data.chi_tiets)

    gd = GiaoDich(
        ma_nguoi_dung=ma_nguoi_dung, ma_vi=vi.ma_vi, ngay_giao_dich=to_utc(data.ngay_giao_dich),
        ghi_chu=data.ghi_chu, chi_tiets=_tao_dong(data.chi_tiets),
    )
    session.add(gd)
    await session.flush()

    tong = gd.tong_tien
    so_du_moi = await _cong_so_du(session, vi, _dau(loai) * tong)
    if loai == LoaiDanhMuc.CHI:
        await _canh_bao_sau_khi_chi(session, ma_nguoi_dung, gd, vi, so_du_moi, tong)
    if commit:
        await session.commit()  # giao dịch + số dư + thông báo: cùng 1 transaction DB
    return gd  # commit=False: người gọi tự commit (vd nhập nhiều giao dịch cùng lúc, tất cả hoặc không)


async def lay(session: AsyncSession, ma_nguoi_dung: str, ma_giao_dich: str) -> GiaoDich:
    return await _lay_giao_dich(session, ma_nguoi_dung, ma_giao_dich)


async def cap_nhat(session: AsyncSession, ma_nguoi_dung: str, ma_giao_dich: str, data: GiaoDichUpdate) -> GiaoDich:
    gd = await _lay_giao_dich(session, ma_nguoi_dung, ma_giao_dich, khoa=True)
    vi_cu_id = gd.ma_vi
    hieu_ung_cu = await _hieu_ung_so_du(session, gd)

    vi_moi = await lay_vi(session, ma_nguoi_dung, data.ma_vi) if data.ma_vi is not None else None
    loai_moi: LoaiDanhMuc | None = None
    if data.chi_tiets is not None:
        _, loai_moi = await _lay_danh_muc_hop_le(session, ma_nguoi_dung, data.chi_tiets)
        gd.chi_tiets = _tao_dong(data.chi_tiets)  # thay toàn bộ dòng; dòng cũ bị xóa (delete-orphan)
    if vi_moi is not None:
        gd.ma_vi = vi_moi.ma_vi
    if data.ngay_giao_dich is not None:
        gd.ngay_giao_dich = to_utc(data.ngay_giao_dich)
    if data.ghi_chu is not None:
        gd.ghi_chu = data.ghi_chu
    await session.flush()

    if loai_moi is None:
        hieu_ung_moi = await _hieu_ung_so_du(session, gd)
    else:
        hieu_ung_moi = _dau(loai_moi) * gd.tong_tien

    if gd.ma_vi == vi_cu_id:
        delta = hieu_ung_moi - hieu_ung_cu
        if delta != 0:
            await _cong_so_du(session, vi_moi or await lay_vi(session, ma_nguoi_dung, vi_cu_id), delta)
    else:
        await _cong_so_du(session, await lay_vi(session, ma_nguoi_dung, vi_cu_id), -hieu_ung_cu)
        await _cong_so_du(session, vi_moi, hieu_ung_moi)
    await session.commit()
    return gd


async def xoa(session: AsyncSession, ma_nguoi_dung: str, ma_giao_dich: str) -> None:
    gd = await _lay_giao_dich(session, ma_nguoi_dung, ma_giao_dich, khoa=True)
    hieu_ung = await _hieu_ung_so_du(session, gd)
    vi = await lay_vi(session, ma_nguoi_dung, gd.ma_vi)
    await session.delete(gd)
    await session.flush()
    if hieu_ung != 0:
        await _cong_so_du(session, vi, -hieu_ung)  # hoàn lại số dư
    await session.commit()


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _dieu_kien_loc(ma_nguoi_dung: str, f: GiaoDichBoLoc) -> list:
    cond = [GiaoDich.ma_nguoi_dung == ma_nguoi_dung]
    if f.tu_ngay or f.den_ngay:
        # Ranh giới ngày tính theo giờ VN; thiếu 1 đầu thì dùng mốc rất xa.
        tu, den = khoang_ngay_utc(f.tu_ngay or date(1970, 1, 1), f.den_ngay or date(2999, 12, 31))
        cond += [GiaoDich.ngay_giao_dich >= tu, GiaoDich.ngay_giao_dich < den]
    if f.ma_vi:
        cond.append(GiaoDich.ma_vi == f.ma_vi)
    if f.ma_danh_muc:
        cond.append(GiaoDich.chi_tiets.any(ChiTietGiaoDich.ma_danh_muc == f.ma_danh_muc))
    if f.loai:
        cond.append(GiaoDich.chi_tiets.any(ChiTietGiaoDich.danh_muc.has(DanhMuc.loai == f.loai)))
    if f.tu_khoa:
        mau = f"%{_escape_like(f.tu_khoa)}%"
        cond.append(
            or_(
                GiaoDich.ghi_chu.ilike(mau, escape="\\"),
                GiaoDich.chi_tiets.any(ChiTietGiaoDich.ten_mat_hang.ilike(mau, escape="\\")),
            )
        )
    return cond


async def danh_sach(session: AsyncSession, ma_nguoi_dung: str, q: GiaoDichTruyVan) -> tuple[list[GiaoDich], int]:
    cond = _dieu_kien_loc(ma_nguoi_dung, q)
    tong = await session.scalar(select(func.count()).select_from(GiaoDich).where(and_(*cond))) or 0
    rows = (
        await session.scalars(
            select(GiaoDich).where(and_(*cond))
            .order_by(GiaoDich.ngay_giao_dich.desc(), GiaoDich.ngay_tao.desc())
            .limit(q.kich_thuoc).offset(q.offset)
        )
    ).all()
    return list(rows), tong

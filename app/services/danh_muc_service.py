import unicodedata

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError
from app.models import ChiTietGiaoDich, DanhMuc
from app.models.enums import LoaiDanhMuc, TrangThaiDanhMuc
from app.schemas.common import PhanTrangParams
from app.schemas.danh_muc import DanhMucCreate, DanhMucUpdate

# Bộ danh mục tạo sẵn cho mỗi user lúc đăng ký (ERD: DanhMuc.MaNguoiDung NOT NULL nên không có danh mục dùng chung).
DANH_MUC_MAC_DINH: list[tuple[str, LoaiDanhMuc, str]] = [
    ("Ăn uống", LoaiDanhMuc.CHI, "🍜"),
    ("Di chuyển", LoaiDanhMuc.CHI, "🚗"),
    ("Nhà ở", LoaiDanhMuc.CHI, "🏠"),
    ("Hóa đơn & tiện ích", LoaiDanhMuc.CHI, "💡"),
    ("Mua sắm", LoaiDanhMuc.CHI, "🛍️"),
    ("Giải trí", LoaiDanhMuc.CHI, "🎮"),
    ("Sức khỏe", LoaiDanhMuc.CHI, "💊"),
    ("Giáo dục", LoaiDanhMuc.CHI, "📚"),
    ("Quà tặng & từ thiện", LoaiDanhMuc.CHI, "🎁"),
    ("Chi tiêu khác", LoaiDanhMuc.CHI, "🧾"),
    ("Lương", LoaiDanhMuc.THU, "💰"),
    ("Thưởng", LoaiDanhMuc.THU, "🎉"),
    ("Đầu tư", LoaiDanhMuc.THU, "📈"),
    ("Thu nhập khác", LoaiDanhMuc.THU, "💵"),
]


def tao_danh_muc_mac_dinh(ma_nguoi_dung: str) -> list[DanhMuc]:
    return [
        DanhMuc(ma_nguoi_dung=ma_nguoi_dung, ten=ten, loai=loai, bieu_tuong=icon, trang_thai=TrangThaiDanhMuc.DADUYET)
        for ten, loai, icon in DANH_MUC_MAC_DINH
    ]


def _chuan(s: str) -> str:
    # So khớp không phân biệt hoa/thường bằng Python (casefold hiểu Unicode) thay vì lower() của DB:
    # lower() của SQLite chỉ xử lý ASCII, của PostgreSQL phụ thuộc locale -> "Ă" có thể không khớp "ă".
    # Mỗi user chỉ có vài chục danh mục nên lọc trong Python rất rẻ.
    return unicodedata.normalize("NFC", s).casefold()


async def _trung_ten(session: AsyncSession, ma_nguoi_dung: str, ten: str, loai: LoaiDanhMuc, tru: str | None = None) -> bool:
    rows = await session.execute(
        select(DanhMuc.ma_danh_muc, DanhMuc.ten).where(DanhMuc.ma_nguoi_dung == ma_nguoi_dung, DanhMuc.loai == loai)
    )
    dich = _chuan(ten)
    return any(ma != tru and _chuan(t) == dich for ma, t in rows.all())


async def lay(session: AsyncSession, ma_nguoi_dung: str, ma_danh_muc: str) -> DanhMuc:
    dm = await session.scalar(
        select(DanhMuc).where(DanhMuc.ma_danh_muc == ma_danh_muc, DanhMuc.ma_nguoi_dung == ma_nguoi_dung)
    )
    if dm is None:  # 404 thay vì 403: không tiết lộ sự tồn tại của dữ liệu người khác
        raise NotFoundError("Không tìm thấy danh mục")
    return dm


async def danh_sach(
    session: AsyncSession, ma_nguoi_dung: str, loai: LoaiDanhMuc | None, trang_thai: TrangThaiDanhMuc | None,
    tu_khoa: str | None,
) -> list[DanhMuc]:
    stmt = select(DanhMuc).where(DanhMuc.ma_nguoi_dung == ma_nguoi_dung)
    if loai:
        stmt = stmt.where(DanhMuc.loai == loai)
    if trang_thai:
        stmt = stmt.where(DanhMuc.trang_thai == trang_thai)
    rows = list((await session.scalars(stmt.order_by(DanhMuc.loai, DanhMuc.ten))).all())
    if tu_khoa:
        kw = _chuan(tu_khoa)
        rows = [d for d in rows if kw in _chuan(d.ten)]
    return rows


async def tao(session: AsyncSession, ma_nguoi_dung: str, data: DanhMucCreate) -> DanhMuc:
    if await _trung_ten(session, ma_nguoi_dung, data.ten, data.loai):
        raise ConflictError("Danh mục này đã tồn tại", code="DANH_MUC_TRUNG")
    dm = DanhMuc(ma_nguoi_dung=ma_nguoi_dung, ten=data.ten, loai=data.loai, bieu_tuong=data.bieu_tuong)
    session.add(dm)
    try:
        await session.commit()
    except IntegrityError:  # race: 2 request cùng tạo
        await session.rollback()
        raise ConflictError("Danh mục này đã tồn tại", code="DANH_MUC_TRUNG") from None
    return dm


async def cap_nhat(session: AsyncSession, ma_nguoi_dung: str, ma_danh_muc: str, data: DanhMucUpdate) -> DanhMuc:
    dm = await lay(session, ma_nguoi_dung, ma_danh_muc)
    if data.ten is not None and data.ten != dm.ten:
        if await _trung_ten(session, ma_nguoi_dung, data.ten, dm.loai, tru=dm.ma_danh_muc):
            raise ConflictError("Danh mục này đã tồn tại", code="DANH_MUC_TRUNG")
        dm.ten = data.ten
        dm.trang_thai = TrangThaiDanhMuc.CHUADUYET  # đổi tên -> cần duyệt lại (cũng là cách gửi lại danh mục bị từ chối)
    if data.bieu_tuong is not None:
        dm.bieu_tuong = data.bieu_tuong
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ConflictError("Danh mục này đã tồn tại", code="DANH_MUC_TRUNG") from None
    return dm


async def xoa(session: AsyncSession, ma_nguoi_dung: str, ma_danh_muc: str) -> None:
    dm = await lay(session, ma_nguoi_dung, ma_danh_muc)
    da_dung = await session.scalar(
        select(ChiTietGiaoDich.ma_chi_tiet_gd).where(ChiTietGiaoDich.ma_danh_muc == ma_danh_muc).limit(1)
    )
    if da_dung is not None:
        raise ConflictError("Danh mục đã có giao dịch, không thể xóa", code="DANH_MUC_DANG_DUOC_DUNG")
    await session.delete(dm)  # ngân sách gắn với danh mục bị xóa theo (ON DELETE CASCADE)
    await session.commit()


# ---------- Quản trị viên ----------
async def danh_sach_quan_tri(session: AsyncSession, trang_thai: TrangThaiDanhMuc, p: PhanTrangParams):
    cond = [DanhMuc.trang_thai == trang_thai]
    tong = await session.scalar(select(func.count()).select_from(DanhMuc).where(*cond))
    rows = (
        await session.scalars(
            select(DanhMuc)
            .options(selectinload(DanhMuc.nguoi_dung))
            .where(*cond)
            .order_by(DanhMuc.ngay_tao.desc())
            .limit(p.kich_thuoc)
            .offset(p.offset)
        )
    ).all()
    return rows, tong or 0


async def duyet(session: AsyncSession, ma_danh_muc: str, trang_thai: TrangThaiDanhMuc) -> DanhMuc:
    dm = await session.get(DanhMuc, ma_danh_muc)
    if dm is None:
        raise NotFoundError("Không tìm thấy danh mục")
    dm.trang_thai = trang_thai
    await session.commit()
    return dm

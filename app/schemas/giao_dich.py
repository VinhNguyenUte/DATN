from datetime import date, datetime
from decimal import Decimal

from pydantic import Field, field_validator, model_validator

from app.core.timeutils import ensure_aware, now_vn
from app.models.enums import LoaiDanhMuc
from app.schemas.common import DauVao, DocTuORM, MaDinhDanh, PhanTrangParams, SoLuong, TienKhongAm


# ---------- Chi tiết giao dịch ----------
class ChiTietGiaoDichCreate(DauVao):
    """`thanh_tien` KHÔNG nhận từ client: server tự tính = so_luong x don_gia."""

    ma_danh_muc: MaDinhDanh
    ten_mat_hang: str = Field(min_length=1, max_length=100)
    so_luong: SoLuong = Decimal("1")
    don_gia: TienKhongAm


class ChiTietGiaoDichRead(DocTuORM):
    ma_chi_tiet_gd: str
    ma_giao_dich: str
    ma_danh_muc: str
    ten_mat_hang: str
    so_luong: Decimal
    don_gia: Decimal
    thanh_tien: Decimal


# ---------- Giao dịch ----------
class GiaoDichCreate(DauVao):
    ma_vi: MaDinhDanh
    ngay_giao_dich: datetime = Field(default_factory=now_vn)
    ghi_chu: str = Field("", max_length=2000)
    chi_tiets: list[ChiTietGiaoDichCreate] = Field(min_length=1, max_length=100)

    @field_validator("ngay_giao_dich")
    @classmethod
    def _gan_mui_gio(cls, v: datetime) -> datetime:
        return ensure_aware(v)


class GiaoDichUpdate(DauVao):
    """PATCH: chỉ field nào gửi lên mới được đổi. Nếu gửi `chi_tiets` thì thay thế toàn bộ các dòng cũ."""

    ma_vi: MaDinhDanh | None = None
    ngay_giao_dich: datetime | None = None
    ghi_chu: str | None = Field(None, max_length=2000)
    chi_tiets: list[ChiTietGiaoDichCreate] | None = Field(None, min_length=1, max_length=100)

    @field_validator("ngay_giao_dich")
    @classmethod
    def _gan_mui_gio(cls, v: datetime | None) -> datetime | None:
        return ensure_aware(v) if v is not None else None


class GiaoDichRead(DocTuORM):
    ma_giao_dich: str
    ma_nguoi_dung: str
    ma_vi: str
    ngay_giao_dich: datetime
    ghi_chu: str
    chi_tiets: list[ChiTietGiaoDichRead]
    tong_tien: Decimal = Field(description="Tổng thanh_tien của các dòng chi tiết")


class GiaoDichBoLoc(DauVao):
    """Tham số lọc cho GET /giao-dich (dùng làm dependency ở Phần 2)."""

    tu_ngay: date | None = None
    den_ngay: date | None = None
    ma_vi: MaDinhDanh | None = None
    ma_danh_muc: MaDinhDanh | None = None
    loai: LoaiDanhMuc | None = Field(None, description="THU hoặc CHI (suy ra từ danh mục của dòng chi tiết)")
    tu_khoa: str | None = Field(None, max_length=100, description="Tìm trong ghi chú / tên mặt hàng")

    @model_validator(mode="after")
    def _kiem_tra_khoang_ngay(self):
        if self.tu_ngay and self.den_ngay and self.den_ngay < self.tu_ngay:
            raise ValueError("den_ngay phải >= tu_ngay")
        return self


class GiaoDichTruyVan(GiaoDichBoLoc, PhanTrangParams):
    """Bộ lọc + phân trang gộp một model để dùng `Annotated[GiaoDichTruyVan, Query()]`
    (hai model extra="forbid" tách rời sẽ từ chối param của nhau)."""

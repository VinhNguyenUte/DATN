from datetime import date, datetime
from decimal import Decimal

from pydantic import Field, computed_field, field_validator

from app.core.timeutils import now_vn
from app.models.enums import TrangThaiMucTieu
from app.schemas.common import DauVao, DocTuORM, MaDinhDanh, Tien, TienDuong


class MucTieuTietKiemCreate(DauVao):
    tieu_de: str = Field(min_length=1, max_length=100)
    so_tien_muc_tieu: TienDuong
    ngay_muc_tieu: date

    @field_validator("ngay_muc_tieu")
    @classmethod
    def _khong_o_qua_khu(cls, v: date) -> date:
        if v < now_vn().date():
            raise ValueError("ngay_muc_tieu không được ở quá khứ")
        return v


class MucTieuTietKiemUpdate(DauVao):
    tieu_de: str | None = Field(None, min_length=1, max_length=100)
    so_tien_muc_tieu: TienDuong | None = None
    ngay_muc_tieu: date | None = None
    trang_thai: TrangThaiMucTieu | None = None


class MucTieuTietKiemRead(DocTuORM):
    ma_muc_tieu: str
    ma_nguoi_dung: str
    tieu_de: str
    so_tien_muc_tieu: Decimal
    so_tien_hien_tai: Decimal
    ngay_muc_tieu: date
    trang_thai: TrangThaiMucTieu
    ngay_tao: datetime

    @computed_field
    @property
    def ti_le_hoan_thanh(self) -> float:
        if not self.so_tien_muc_tieu:
            return 0.0
        return round(float(self.so_tien_hien_tai / self.so_tien_muc_tieu * 100), 2)


class ChiTietTietKiemCreate(DauVao):
    """so_tien > 0: nạp vào mục tiêu; so_tien < 0: rút ra. `ma_muc_tieu` lấy từ path."""

    ma_vi: MaDinhDanh
    so_tien: Tien
    ghi_chu: str | None = Field(None, max_length=1000)

    @field_validator("so_tien")
    @classmethod
    def _khac_khong(cls, v: Decimal) -> Decimal:
        if v == 0:
            raise ValueError("so_tien phải khác 0")
        return v


class ChiTietTietKiemRead(DocTuORM):
    ma_chi_tiet_tiet_kiem: str
    ma_vi: str
    ma_muc_tieu: str
    so_tien: Decimal
    ghi_chu: str | None
    ngay_tao: datetime

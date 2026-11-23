from datetime import date, datetime
from decimal import Decimal

from pydantic import Field, model_validator

from app.schemas.common import DauVao, DocTuORM, MaDinhDanh, TienDuong


class NganSachCreate(DauVao):
    ma_danh_muc: MaDinhDanh | None = Field(None, description="Bỏ trống = ngân sách tổng cho mọi khoản chi")
    gioi_han_ngan_sach: TienDuong
    ngay_bat_dau: date
    ngay_ket_thuc: date

    @model_validator(mode="after")
    def _kiem_tra_ngay(self):
        if self.ngay_ket_thuc < self.ngay_bat_dau:
            raise ValueError("ngay_ket_thuc phải >= ngay_bat_dau")
        return self


class NganSachUpdate(DauVao):
    gioi_han_ngan_sach: TienDuong | None = None
    ngay_bat_dau: date | None = None
    ngay_ket_thuc: date | None = None

    @model_validator(mode="after")
    def _kiem_tra_ngay(self):
        if self.ngay_bat_dau and self.ngay_ket_thuc and self.ngay_ket_thuc < self.ngay_bat_dau:
            raise ValueError("ngay_ket_thuc phải >= ngay_bat_dau")
        return self


class NganSachRead(DocTuORM):
    ma_ngan_sach: str
    ma_nguoi_dung: str
    ma_danh_muc: str | None
    gioi_han_ngan_sach: Decimal
    ngay_bat_dau: date
    ngay_ket_thuc: date
    ngay_tao: datetime


class NganSachTienDo(NganSachRead):
    """Ngân sách kèm tiến độ chi tiêu (service tính từ ChiTietGiaoDich)."""

    ten_danh_muc: str | None = Field(None, description="None = ngân sách tổng")
    da_chi: Decimal = Decimal("0")
    con_lai: Decimal
    ti_le_su_dung: float = Field(description="Phần trăm đã dùng, có thể > 100")
    vuot_han_muc: bool

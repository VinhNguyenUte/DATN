from datetime import datetime
from decimal import Decimal

from pydantic import Field

from app.models.enums import LoaiTaiKhoan
from app.schemas.common import DauVao, DocTuORM, Tien


class TaiKhoanNganHangCreate(DauVao):
    ten: str = Field(min_length=1, max_length=100)
    loai: LoaiTaiKhoan
    so_du: Tien = Decimal("0")
    tien_te: str = Field("VND", pattern=r"^[A-Z]{2,10}$", description="Mã tiền tệ viết hoa: VND, USD...")


class TaiKhoanNganHangUpdate(DauVao):
    ten: str | None = Field(None, min_length=1, max_length=100)
    loai: LoaiTaiKhoan | None = None
    so_du: Tien | None = None


class TaiKhoanNganHangRead(DocTuORM):
    ma_vi: str
    ma_nguoi_dung: str
    ten: str
    loai: LoaiTaiKhoan
    so_du: Decimal
    tien_te: str
    ngay_tao: datetime

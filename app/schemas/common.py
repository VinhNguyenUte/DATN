import unicodedata
from decimal import Decimal
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"

# Kiểu dùng lại. Số tiền khớp DECIMAL(15,2), số lượng khớp DECIMAL(10,2) của ERD.
MaDinhDanh = Annotated[str, Field(pattern=UUID_PATTERN, description="UUID v4 (VARCHAR(36))")]
Tien = Annotated[Decimal, Field(max_digits=15, decimal_places=2)]
TienKhongAm = Annotated[Decimal, Field(max_digits=15, decimal_places=2, ge=0)]
TienDuong = Annotated[Decimal, Field(max_digits=15, decimal_places=2, gt=0)]
SoLuong = Annotated[Decimal, Field(max_digits=10, decimal_places=2, gt=0)]


class DauVao(BaseModel):
    """Base cho schema nhận dữ liệu từ client: tự trim chuỗi, từ chối field lạ (bắt lỗi gõ sai tên field,
    đồng thời là lớp validate chặt cho JSON do LLM sinh ra ở Phần 3)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def _chuan_hoa_unicode(cls, v):
        """Tiếng Việt có 2 cách mã hoá cùng một chữ (dựng sẵn NFC / tổ hợp NFD; iOS đôi khi sinh NFD).
        Chuẩn hoá về NFC để so sánh, tìm kiếm, chống trùng luôn nhất quán."""
        return unicodedata.normalize("NFC", v) if isinstance(v, str) else v


class DocTuORM(BaseModel):
    """Base cho schema trả dữ liệu ra: đọc trực tiếp từ đối tượng SQLAlchemy."""

    model_config = ConfigDict(from_attributes=True)


class PhanTrangParams(DauVao):
    trang: int = Field(1, ge=1)
    kich_thuoc: int = Field(20, ge=1, le=100)

    @property
    def offset(self) -> int:
        return (self.trang - 1) * self.kich_thuoc


T = TypeVar("T")


class KetQuaPhanTrang(BaseModel, Generic[T]):
    items: list[T]
    tong: int
    trang: int
    kich_thuoc: int

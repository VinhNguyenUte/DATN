from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid
from app.models.enums import LoaiDanhMuc, TrangThaiDanhMuc, enum_column

if TYPE_CHECKING:
    from app.models.giao_dich import ChiTietGiaoDich
    from app.models.ngan_sach import NganSach
    from app.models.nguoi_dung import NguoiDung


class DanhMuc(TimestampMixin, Base):
    __tablename__ = "danh_muc"
    # Mỗi user không có 2 danh mục trùng tên + loại -> tránh AI tạo trùng "Ăn uống" nhiều lần.
    __table_args__ = (UniqueConstraint("ma_nguoi_dung", "ten", "loai", name="uq_danh_muc_nguoi_dung_ten_loai"),)

    ma_danh_muc: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), index=True, nullable=False
    )
    ten: Mapped[str] = mapped_column(String(100), nullable=False)
    loai: Mapped[LoaiDanhMuc] = mapped_column(enum_column(LoaiDanhMuc, "loai_danh_muc"), nullable=False)
    bieu_tuong: Mapped[str | None] = mapped_column(String(255))
    trang_thai: Mapped[TrangThaiDanhMuc] = mapped_column(
        enum_column(TrangThaiDanhMuc, "trang_thai_danh_muc"),
        default=TrangThaiDanhMuc.CHUADUYET,
        server_default=TrangThaiDanhMuc.CHUADUYET.value,
        nullable=False,
    )

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="danh_mucs")
    # Danh mục đã có giao dịch thì không xoá được (DB chặn) -> API nên dùng TUCHOI/ẩn thay vì xoá.
    chi_tiet_giao_dichs: Mapped[list[ChiTietGiaoDich]] = relationship(back_populates="danh_muc", passive_deletes="all")
    ngan_sachs: Mapped[list[NganSach]] = relationship(
        back_populates="danh_muc", cascade="all, delete-orphan", passive_deletes=True
    )

    def __repr__(self) -> str:
        return f"<DanhMuc {self.ten} ({self.loai})>"

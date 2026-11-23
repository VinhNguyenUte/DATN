from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from app.models.danh_muc import DanhMuc
    from app.models.nguoi_dung import NguoiDung


class NganSach(TimestampMixin, Base):
    """Hạn mức chi tiêu theo danh mục trong một khoảng thời gian.
    ma_danh_muc = NULL nghĩa là ngân sách tổng (mọi khoản chi)."""

    __tablename__ = "ngan_sach"
    __table_args__ = (
        CheckConstraint("gioi_han_ngan_sach > 0", name="gioi_han_duong"),
        CheckConstraint("ngay_ket_thuc >= ngay_bat_dau", name="ngay_hop_le"),
        Index("ix_ngan_sach_nguoi_dung_ky", "ma_nguoi_dung", "ngay_bat_dau", "ngay_ket_thuc"),
    )

    ma_ngan_sach: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), nullable=False
    )
    ma_danh_muc: Mapped[str | None] = mapped_column(
        ForeignKey("danh_muc.ma_danh_muc", ondelete="CASCADE"), index=True
    )
    gioi_han_ngan_sach: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    ngay_bat_dau: Mapped[date] = mapped_column(Date, nullable=False)
    ngay_ket_thuc: Mapped[date] = mapped_column(Date, nullable=False)

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="ngan_sachs")
    danh_muc: Mapped[DanhMuc | None] = relationship(back_populates="ngan_sachs")

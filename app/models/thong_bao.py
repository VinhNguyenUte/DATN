from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid
from app.models.enums import LoaiThongBao, enum_column

if TYPE_CHECKING:
    from app.models.nguoi_dung import NguoiDung


class ThongBao(TimestampMixin, Base):
    __tablename__ = "thong_bao"
    # Truy vấn chính: "thông báo chưa đọc của user" (badge trên app mobile).
    __table_args__ = (Index("ix_thong_bao_nguoi_dung_da_xem", "ma_nguoi_dung", "da_xem"),)

    ma_thong_bao: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), nullable=False
    )
    tieu_de: Mapped[str] = mapped_column(String(100), nullable=False)
    noi_dung: Mapped[str] = mapped_column(Text, nullable=False)
    loai: Mapped[LoaiThongBao] = mapped_column(enum_column(LoaiThongBao, "loai_thong_bao"), nullable=False)
    da_xem: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="thong_baos")

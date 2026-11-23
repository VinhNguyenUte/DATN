from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid
from app.models.enums import LoaiPhanTich, NguoiGui, enum_column

if TYPE_CHECKING:
    from app.models.nguoi_dung import NguoiDung


class PhienHoiThoai(TimestampMixin, Base):
    """Một cuộc hội thoại với trợ lý AI. tieu_de có thể NULL cho tới khi AI tự đặt tên sau tin nhắn đầu."""

    __tablename__ = "phien_hoi_thoai"

    ma_phien: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), index=True, nullable=False
    )
    tieu_de: Mapped[str | None] = mapped_column(String(100))

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="phien_hoi_thoais")
    tin_nhans: Mapped[list[LichSuTuongTacAI]] = relationship(
        back_populates="phien",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="LichSuTuongTacAI.ngay_tao",
    )


class LichSuTuongTacAI(TimestampMixin, Base):
    """Từng tin nhắn trong phiên hội thoại. Sắp xếp theo ngay_tao để dựng lại ngữ cảnh gửi LLM."""

    __tablename__ = "lich_su_tuong_tac_ai"
    __table_args__ = (Index("ix_lich_su_ai_phien_ngay", "ma_phien", "ngay_tao"),)

    ma_hoi_thoai: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_phien: Mapped[str] = mapped_column(
        ForeignKey("phien_hoi_thoai.ma_phien", ondelete="CASCADE"), nullable=False
    )
    nguoi_gui: Mapped[NguoiGui] = mapped_column(enum_column(NguoiGui, "nguoi_gui"), nullable=False)
    noi_dung: Mapped[str] = mapped_column(Text, nullable=False)

    phien: Mapped[PhienHoiThoai] = relationship(back_populates="tin_nhans")


class AIPhanTich(TimestampMixin, Base):
    __tablename__ = "ai_phan_tich"
    __table_args__ = (Index("ix_ai_phan_tich_nguoi_dung_loai", "ma_nguoi_dung", "loai"),)

    ma_phan_tich: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), nullable=False
    )
    loai: Mapped[LoaiPhanTich] = mapped_column(enum_column(LoaiPhanTich, "loai_phan_tich"), nullable=False)
    noi_dung: Mapped[str] = mapped_column(Text, nullable=False)
    duoc_ap_dung: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="ai_phan_tichs")

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid
from app.models.enums import TrangThaiMucTieu, enum_column

if TYPE_CHECKING:
    from app.models.nguoi_dung import NguoiDung
    from app.models.tai_khoan_ngan_hang import TaiKhoanNganHang


class MucTieuTietKiem(TimestampMixin, Base):
    __tablename__ = "muc_tieu_tiet_kiem"
    __table_args__ = (
        CheckConstraint("so_tien_muc_tieu > 0", name="muc_tieu_duong"),
        CheckConstraint("so_tien_hien_tai >= 0", name="hien_tai_khong_am"),
    )

    ma_muc_tieu: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), index=True, nullable=False
    )
    tieu_de: Mapped[str] = mapped_column(String(100), nullable=False)
    so_tien_muc_tieu: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    # Denormalized = tổng ChiTietTietKiem.so_tien. Service layer phải cập nhật cùng transaction với khoản nạp/rút.
    so_tien_hien_tai: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    ngay_muc_tieu: Mapped[date] = mapped_column(Date, nullable=False)
    trang_thai: Mapped[TrangThaiMucTieu] = mapped_column(
        enum_column(TrangThaiMucTieu, "trang_thai_muc_tieu"),
        default=TrangThaiMucTieu.DANGTIENHANH,
        server_default=TrangThaiMucTieu.DANGTIENHANH.value,
        nullable=False,
    )

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="muc_tieu_tiet_kiems")
    chi_tiets: Mapped[list[ChiTietTietKiem]] = relationship(
        back_populates="muc_tieu",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ChiTietTietKiem.ngay_tao",
    )


class ChiTietTietKiem(TimestampMixin, Base):
    """Một lần nạp (so_tien > 0) hoặc rút (so_tien < 0) tiền vào mục tiêu từ một ví."""

    __tablename__ = "chi_tiet_tiet_kiem"
    __table_args__ = (CheckConstraint("so_tien <> 0", name="so_tien_khac_0"),)

    ma_chi_tiet_tiet_kiem: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_vi: Mapped[str] = mapped_column(ForeignKey("tai_khoan_ngan_hang.ma_vi"), index=True, nullable=False)
    ma_muc_tieu: Mapped[str] = mapped_column(
        ForeignKey("muc_tieu_tiet_kiem.ma_muc_tieu", ondelete="CASCADE"), index=True, nullable=False
    )
    so_tien: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    ghi_chu: Mapped[str | None] = mapped_column(Text)

    vi: Mapped[TaiKhoanNganHang] = relationship(back_populates="chi_tiet_tiet_kiems")
    muc_tieu: Mapped[MucTieuTietKiem] = relationship(back_populates="chi_tiets")

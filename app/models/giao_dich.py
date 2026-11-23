from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, event
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutils import utc_now
from app.db.base import Base, TimestampMixin, new_uuid

if TYPE_CHECKING:
    from app.models.danh_muc import DanhMuc
    from app.models.nguoi_dung import NguoiDung
    from app.models.tai_khoan_ngan_hang import TaiKhoanNganHang


class GiaoDich(TimestampMixin, Base):
    """Phiếu giao dịch (header). Loại THU/CHI và số tiền nằm ở các dòng ChiTietGiaoDich
    (loại suy ra từ DanhMuc.loai của từng dòng)."""

    __tablename__ = "giao_dich"
    __table_args__ = (
        # Truy vấn chủ đạo của Dashboard & AI: "giao dịch của user X trong khoảng thời gian".
        Index("ix_giao_dich_nguoi_dung_ngay", "ma_nguoi_dung", "ngay_giao_dich"),
    )

    ma_giao_dich: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), nullable=False
    )
    ma_vi: Mapped[str] = mapped_column(ForeignKey("tai_khoan_ngan_hang.ma_vi"), index=True, nullable=False)
    ngay_giao_dich: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    # ERD: GhiChu NOT NULL. Giữ NOT NULL nhưng mặc định chuỗi rỗng để người dùng không bắt buộc phải nhập.
    ghi_chu: Mapped[str] = mapped_column(Text, default="", server_default="", nullable=False)

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="giao_dichs")
    vi: Mapped[TaiKhoanNganHang] = relationship(back_populates="giao_dichs")
    # selectin: luôn nạp kèm các dòng chi tiết, an toàn với async (không lazy-load ngầm).
    chi_tiets: Mapped[list[ChiTietGiaoDich]] = relationship(
        back_populates="giao_dich",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
        order_by="ChiTietGiaoDich.ngay_tao",
    )

    @property
    def tong_tien(self) -> Decimal:
        return sum((ct.thanh_tien or Decimal("0") for ct in self.chi_tiets), Decimal("0"))

    def __repr__(self) -> str:
        return f"<GiaoDich {self.ma_giao_dich} {self.ngay_giao_dich}>"


class ChiTietGiaoDich(TimestampMixin, Base):
    __tablename__ = "chi_tiet_giao_dich"
    __table_args__ = (
        CheckConstraint("so_luong > 0", name="so_luong_duong"),
        CheckConstraint("don_gia >= 0", name="don_gia_khong_am"),
        CheckConstraint("thanh_tien >= 0", name="thanh_tien_khong_am"),
    )

    ma_chi_tiet_gd: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_giao_dich: Mapped[str] = mapped_column(
        ForeignKey("giao_dich.ma_giao_dich", ondelete="CASCADE"), index=True, nullable=False
    )
    ma_danh_muc: Mapped[str] = mapped_column(ForeignKey("danh_muc.ma_danh_muc"), index=True, nullable=False)
    ten_mat_hang: Mapped[str] = mapped_column(String(100), nullable=False)
    so_luong: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("1"), nullable=False)
    don_gia: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    # Cột denormalized theo ERD; luôn được tính lại tự động (xem event bên dưới), client không thể gửi sai.
    thanh_tien: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)

    giao_dich: Mapped[GiaoDich] = relationship(back_populates="chi_tiets")
    danh_muc: Mapped[DanhMuc] = relationship(back_populates="chi_tiet_giao_dichs")

    def __repr__(self) -> str:
        return f"<ChiTietGiaoDich {self.ten_mat_hang} x{self.so_luong} = {self.thanh_tien}>"


def tinh_thanh_tien(so_luong: Decimal | float | str, don_gia: Decimal | float | str) -> Decimal:
    return (Decimal(str(so_luong)) * Decimal(str(don_gia))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@event.listens_for(ChiTietGiaoDich, "before_insert")
@event.listens_for(ChiTietGiaoDich, "before_update")
def _dong_bo_thanh_tien(mapper, connection, target: ChiTietGiaoDich) -> None:
    """ThanhTien = SoLuong x DonGia, làm tròn 2 chữ số. Đảm bảo nhất quán dù ghi từ API, AI hay script."""
    # Default cấp cột (so_luong=1) chỉ được áp dụng lúc INSERT, SAU event này -> tự điền ở đây.
    if target.so_luong is None:
        target.so_luong = Decimal("1")
    if target.don_gia is not None:
        target.thanh_tien = tinh_thanh_tien(target.so_luong, target.don_gia)

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid
from app.models.enums import LoaiTaiKhoan, enum_column

if TYPE_CHECKING:
    from app.models.giao_dich import GiaoDich
    from app.models.nguoi_dung import NguoiDung
    from app.models.tiet_kiem import ChiTietTietKiem


class TaiKhoanNganHang(TimestampMixin, Base):
    """Ví / tài khoản tiền của người dùng (ngân hàng, ví điện tử, thẻ tín dụng).
    Thẻ tín dụng được phép có số dư âm (dư nợ) nên không đặt CHECK so_du >= 0."""

    __tablename__ = "tai_khoan_ngan_hang"

    ma_vi: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ma_nguoi_dung: Mapped[str] = mapped_column(
        ForeignKey("nguoi_dung.ma_nguoi_dung", ondelete="CASCADE"), index=True, nullable=False
    )
    ten: Mapped[str] = mapped_column(String(100), nullable=False)
    loai: Mapped[LoaiTaiKhoan] = mapped_column(enum_column(LoaiTaiKhoan, "loai_tai_khoan"), nullable=False)
    so_du: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), default=Decimal("0"), server_default="0", nullable=False
    )
    tien_te: Mapped[str] = mapped_column(String(10), default="VND", server_default="VND", nullable=False)

    nguoi_dung: Mapped[NguoiDung] = relationship(back_populates="tai_khoan_ngan_hangs")
    # Không cascade: ví còn giao dịch thì DB từ chối xoá (bảo vệ lịch sử tài chính).
    giao_dichs: Mapped[list[GiaoDich]] = relationship(back_populates="vi", passive_deletes="all")
    chi_tiet_tiet_kiems: Mapped[list[ChiTietTietKiem]] = relationship(back_populates="vi", passive_deletes="all")

    def __repr__(self) -> str:
        return f"<TaiKhoanNganHang {self.ten} {self.so_du} {self.tien_te}>"

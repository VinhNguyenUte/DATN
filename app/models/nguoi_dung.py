from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid
from app.models.enums import TrangThaiNguoiDung, VaiTro, enum_column

if TYPE_CHECKING:
    from app.models.ai import AIPhanTich, PhienHoiThoai
    from app.models.danh_muc import DanhMuc
    from app.models.giao_dich import GiaoDich
    from app.models.ngan_sach import NganSach
    from app.models.thong_bao import ThongBao
    from app.models.tai_khoan_ngan_hang import TaiKhoanNganHang
    from app.models.tiet_kiem import MucTieuTietKiem

# Quan hệ 1-N từ người dùng: xoá user -> DB tự xoá toàn bộ dữ liệu của user (ON DELETE CASCADE).
# passive_deletes=True: ORM không load cả collection ra chỉ để xoá.
_OWNED = dict(cascade="all, delete-orphan", passive_deletes=True)


class NguoiDung(TimestampMixin, Base):
    __tablename__ = "nguoi_dung"
    # ngay_cap_nhat do DB sinh khi UPDATE (onupdate=now()). eager_defaults: lấy luôn giá trị đó lúc flush (RETURNING)
    # để không bị expire -> tránh lazy-load ngầm (lỗi trong async) khi serialize response.
    __mapper_args__ = {"eager_defaults": True}

    ma_nguoi_dung: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    mat_khau_ma_hoa: Mapped[str] = mapped_column(String(255), nullable=False)
    ho_ten: Mapped[str] = mapped_column(String(100), nullable=False)
    anh_dai_dien: Mapped[str | None] = mapped_column(String(500))
    vai_tro: Mapped[VaiTro] = mapped_column(
        enum_column(VaiTro, "vai_tro"),
        default=VaiTro.NGUOIDUNG,
        server_default=VaiTro.NGUOIDUNG.value,
        nullable=False,
    )
    trang_thai: Mapped[TrangThaiNguoiDung] = mapped_column(
        enum_column(TrangThaiNguoiDung, "trang_thai_nguoi_dung"),
        default=TrangThaiNguoiDung.HOATDONG,
        server_default=TrangThaiNguoiDung.HOATDONG.value,
        nullable=False,
    )
    ngay_cap_nhat: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    tai_khoan_ngan_hangs: Mapped[list[TaiKhoanNganHang]] = relationship(back_populates="nguoi_dung", **_OWNED)
    giao_dichs: Mapped[list[GiaoDich]] = relationship(back_populates="nguoi_dung", **_OWNED)
    danh_mucs: Mapped[list[DanhMuc]] = relationship(back_populates="nguoi_dung", **_OWNED)
    ngan_sachs: Mapped[list[NganSach]] = relationship(back_populates="nguoi_dung", **_OWNED)
    muc_tieu_tiet_kiems: Mapped[list[MucTieuTietKiem]] = relationship(back_populates="nguoi_dung", **_OWNED)
    phien_hoi_thoais: Mapped[list[PhienHoiThoai]] = relationship(back_populates="nguoi_dung", **_OWNED)
    ai_phan_tichs: Mapped[list[AIPhanTich]] = relationship(back_populates="nguoi_dung", **_OWNED)
    thong_baos: Mapped[list[ThongBao]] = relationship(back_populates="nguoi_dung", **_OWNED)

    def __repr__(self) -> str:
        return f"<NguoiDung {self.email}>"

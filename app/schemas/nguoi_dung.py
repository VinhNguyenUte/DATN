import re
from datetime import datetime

from pydantic import EmailStr, Field, field_validator

from app.models.enums import GoiDichVu, TrangThaiNguoiDung, VaiTro
from app.schemas.common import DauVao, DocTuORM


def _kiem_tra_mat_khau(v: str) -> str:
    if len(v.encode("utf-8")) > 72:  # giới hạn của bcrypt
        raise ValueError("Mật khẩu tối đa 72 byte")
    if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
        raise ValueError("Mật khẩu phải chứa cả chữ và số")
    return v


class NguoiDungDangKy(DauVao):
    email: EmailStr
    mat_khau: str = Field(min_length=8, max_length=72)
    ho_ten: str = Field(min_length=1, max_length=100)

    @field_validator("email")
    @classmethod
    def _chuan_hoa_email(cls, v: str) -> str:
        v = str(v).strip().lower()
        if len(v) > 100:
            raise ValueError("Email tối đa 100 ký tự")
        return v

    _mk = field_validator("mat_khau")(_kiem_tra_mat_khau)


class NguoiDungCapNhat(DauVao):
    ho_ten: str | None = Field(None, min_length=1, max_length=100)
    anh_dai_dien: str | None = Field(None, max_length=500)


class NguoiDungDoiMatKhau(DauVao):
    mat_khau_cu: str = Field(min_length=1, max_length=72)
    mat_khau_moi: str = Field(min_length=8, max_length=72)

    _mk = field_validator("mat_khau_moi")(_kiem_tra_mat_khau)


class NguoiDungQuanTriCapNhat(DauVao):
    """Chỉ dành cho QUANTRIVIEN: đổi vai trò / chặn / nâng cấp gói PRO người dùng."""

    vai_tro: VaiTro | None = None
    trang_thai: TrangThaiNguoiDung | None = None
    goi_dich_vu: GoiDichVu | None = None


class NguoiDungRead(DocTuORM):
    """Không bao giờ chứa mat_khau_ma_hoa."""

    ma_nguoi_dung: str
    email: str
    ho_ten: str
    anh_dai_dien: str | None
    vai_tro: VaiTro
    trang_thai: TrangThaiNguoiDung
    goi_dich_vu: GoiDichVu = GoiDichVu.MIENPHI
    ngay_tao: datetime
    ngay_cap_nhat: datetime

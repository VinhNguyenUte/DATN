from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.models.enums import VaiTro
from app.schemas.common import DauVao
from app.schemas.nguoi_dung import _kiem_tra_mat_khau


class DangNhap(DauVao):
    email: EmailStr
    mat_khau: str = Field(min_length=1, max_length=128)


class LamMoiToken(DauVao):
    refresh_token: str = Field(min_length=10)


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Số giây access_token còn hiệu lực")


class TokenPayload(BaseModel):
    sub: str  # ma_nguoi_dung
    exp: int
    type: Literal["access", "refresh"]
    vai_tro: VaiTro | None = None


class QuenMatKhauRequest(DauVao):
    email: EmailStr


class QuenMatKhauResponse(BaseModel):
    thong_bao: str
    otp_demo: str | None = None


class DatLaiMatKhauRequest(DauVao):
    email: EmailStr
    ma_otp: str = Field(min_length=6, max_length=6)
    mat_khau_moi: str = Field(min_length=8, max_length=72)

    _mk = field_validator("mat_khau_moi")(_kiem_tra_mat_khau)


class DangNhapGoogleRequest(DauVao):
    id_token: str | None = Field(None, min_length=10)
    access_token: str | None = Field(None, min_length=10)

    @model_validator(mode="after")
    def _kiem_tra_token(self):
        if not self.id_token and not self.access_token:
            raise ValueError("Phải cung cấp id_token hoặc access_token từ Google để xác thực")
        return self


class ThongBaoResponse(BaseModel):
    thong_bao: str

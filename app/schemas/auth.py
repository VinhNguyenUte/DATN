from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import VaiTro
from app.schemas.common import DauVao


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

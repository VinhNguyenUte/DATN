from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import DbSession
from app.schemas.auth import (
    DangNhap,
    DangNhapGoogleRequest,
    DatLaiMatKhauRequest,
    LamMoiToken,
    QuenMatKhauRequest,
    QuenMatKhauResponse,
    ThongBaoResponse,
    Token,
)
from app.schemas.nguoi_dung import NguoiDungDangKy, NguoiDungRead
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Xác thực"])


@router.post("/dang-ky", response_model=NguoiDungRead, status_code=201, summary="Đăng ký (tự tạo sẵn bộ danh mục mặc định)")
async def dang_ky(data: NguoiDungDangKy, db: DbSession):
    return await auth_service.dang_ky(db, data)


@router.post("/dang-nhap", response_model=Token, summary="Đăng nhập (JSON) - dùng cho app mobile")
async def dang_nhap(data: DangNhap, db: DbSession):
    return await auth_service.dang_nhap(db, data.email, data.mat_khau)


@router.post("/token", response_model=Token, summary="Đăng nhập chuẩn OAuth2 (form) - dùng cho nút Authorize của Swagger")
async def token(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession):
    return await auth_service.dang_nhap(db, form.username, form.password)


@router.post("/lam-moi", response_model=Token, summary="Đổi refresh_token lấy cặp token mới")
async def lam_moi(data: LamMoiToken, db: DbSession):
    return await auth_service.lam_moi_token(db, data.refresh_token)


@router.post("/quen-mat-khau", response_model=QuenMatKhauResponse, summary="Yêu cầu mã OTP đặt lại mật khẩu")
async def quen_mat_khau(data: QuenMatKhauRequest, db: DbSession):
    return await auth_service.quen_mat_khau(db, data.email)


@router.post("/dat-lai-mat-khau", response_model=ThongBaoResponse, summary="Xác nhận mã OTP và đặt lại mật khẩu mới")
async def dat_lai_mat_khau(data: DatLaiMatKhauRequest, db: DbSession):
    return await auth_service.dat_lai_mat_khau(db, data)


@router.post("/google", response_model=Token, summary="Đăng nhập / Đăng ký nhanh bằng Google")
async def dang_nhap_google(data: DangNhapGoogleRequest, db: DbSession):
    return await auth_service.dang_nhap_google(db, data)

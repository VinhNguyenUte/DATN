from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, DbSession, MaPath
from app.schemas.tai_khoan_ngan_hang import TaiKhoanNganHangCreate, TaiKhoanNganHangRead, TaiKhoanNganHangUpdate
from app.services import tai_khoan_service as svc

router = APIRouter(prefix="/tai-khoan", tags=["Ví / Tài khoản"])


@router.post("", response_model=TaiKhoanNganHangRead, status_code=201)
async def tao(data: TaiKhoanNganHangCreate, user: CurrentUser, db: DbSession):
    return await svc.tao(db, user.ma_nguoi_dung, data)


@router.get("", response_model=list[TaiKhoanNganHangRead])
async def danh_sach(user: CurrentUser, db: DbSession):
    return await svc.danh_sach(db, user.ma_nguoi_dung)


@router.get("/{ma_vi}", response_model=TaiKhoanNganHangRead)
async def chi_tiet(ma_vi: MaPath, user: CurrentUser, db: DbSession):
    return await svc.lay(db, user.ma_nguoi_dung, ma_vi)


@router.patch("/{ma_vi}", response_model=TaiKhoanNganHangRead, summary="Sửa ví (đổi so_du = hiệu chỉnh trực tiếp, không tạo giao dịch)")
async def cap_nhat(ma_vi: MaPath, data: TaiKhoanNganHangUpdate, user: CurrentUser, db: DbSession):
    return await svc.cap_nhat(db, user.ma_nguoi_dung, ma_vi, data)


@router.delete("/{ma_vi}", status_code=204, summary="Xóa ví (409 nếu đã có giao dịch)")
async def xoa(ma_vi: MaPath, user: CurrentUser, db: DbSession):
    await svc.xoa(db, user.ma_nguoi_dung, ma_vi)
    return Response(status_code=204)

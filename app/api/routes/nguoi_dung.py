from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, DbSession
from app.schemas.nguoi_dung import NguoiDungCapNhat, NguoiDungDoiMatKhau, NguoiDungRead
from app.services import nguoi_dung_service

router = APIRouter(prefix="/nguoi-dung", tags=["Người dùng"])


@router.get("/toi", response_model=NguoiDungRead)
async def toi(user: CurrentUser):
    return user


@router.patch("/toi", response_model=NguoiDungRead)
async def cap_nhat(data: NguoiDungCapNhat, user: CurrentUser, db: DbSession):
    return await nguoi_dung_service.cap_nhat_ho_so(db, user, data)


@router.post("/toi/doi-mat-khau", status_code=204)
async def doi_mat_khau(data: NguoiDungDoiMatKhau, user: CurrentUser, db: DbSession):
    await nguoi_dung_service.doi_mat_khau(db, user, data)
    return Response(status_code=204)


@router.post("/toi/nang-cap-pro", response_model=NguoiDungRead, summary="Nâng cấp tài khoản hiện tại lên gói PRO")
async def nang_cap_pro(user: CurrentUser, db: DbSession):
    return await nguoi_dung_service.nang_cap_pro(db, user)

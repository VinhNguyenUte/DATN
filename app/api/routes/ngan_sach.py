from datetime import date

from fastapi import APIRouter, Response

from app.api.deps import PhanTrang, CurrentUser, DbSession, MaPath
from app.schemas.common import KetQuaPhanTrang, MaDinhDanh
from app.schemas.ngan_sach import NganSachCreate, NganSachTienDo, NganSachUpdate
from app.services import ngan_sach_service as svc

router = APIRouter(prefix="/ngan-sach", tags=["Ngân sách"])


@router.post("", response_model=NganSachTienDo, status_code=201)
async def tao(data: NganSachCreate, user: CurrentUser, db: DbSession):
    return await svc.tao(db, user.ma_nguoi_dung, data)


@router.get("", response_model=KetQuaPhanTrang[NganSachTienDo], summary="Danh sách ngân sách kèm tiến độ chi tiêu")
async def danh_sach(
    p: PhanTrang, user: CurrentUser, db: DbSession,
    ma_danh_muc: MaDinhDanh | None = None,
    hieu_luc_tai: date | None = None,
):
    items, tong = await svc.danh_sach(db, user.ma_nguoi_dung, ma_danh_muc, hieu_luc_tai, p)
    return KetQuaPhanTrang[NganSachTienDo](items=items, tong=tong, trang=p.trang, kich_thuoc=p.kich_thuoc)


@router.get("/{ma_ngan_sach}", response_model=NganSachTienDo)
async def chi_tiet(ma_ngan_sach: MaPath, user: CurrentUser, db: DbSession):
    return await svc.tien_do(db, await svc.lay(db, user.ma_nguoi_dung, ma_ngan_sach))


@router.patch("/{ma_ngan_sach}", response_model=NganSachTienDo)
async def cap_nhat(ma_ngan_sach: MaPath, data: NganSachUpdate, user: CurrentUser, db: DbSession):
    return await svc.cap_nhat(db, user.ma_nguoi_dung, ma_ngan_sach, data)


@router.delete("/{ma_ngan_sach}", status_code=204)
async def xoa(ma_ngan_sach: MaPath, user: CurrentUser, db: DbSession):
    await svc.xoa(db, user.ma_nguoi_dung, ma_ngan_sach)
    return Response(status_code=204)

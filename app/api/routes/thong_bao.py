from fastapi import APIRouter, Response

from app.api.deps import PhanTrang, CurrentUser, DbSession, MaPath
from app.schemas.common import KetQuaPhanTrang
from app.schemas.thong_bao import ThongBaoDanhDau, ThongBaoRead
from app.services import thong_bao_service as svc

router = APIRouter(prefix="/thong-bao", tags=["Thông báo"])


@router.get("", response_model=KetQuaPhanTrang[ThongBaoRead])
async def danh_sach(user: CurrentUser, db: DbSession, p: PhanTrang, da_xem: bool | None = None):
    rows, tong = await svc.danh_sach(db, user.ma_nguoi_dung, da_xem, p)
    return KetQuaPhanTrang[ThongBaoRead](
        items=[ThongBaoRead.model_validate(r) for r in rows], tong=tong, trang=p.trang, kich_thuoc=p.kich_thuoc
    )


# Route tĩnh phải khai báo TRƯỚC route có {ma_thong_bao}.
@router.get("/chua-doc/so-luong", summary="Số thông báo chưa đọc (badge)")
async def so_luong_chua_doc(user: CurrentUser, db: DbSession):
    return {"so_luong": await svc.dem_chua_doc(db, user.ma_nguoi_dung)}


@router.post("/danh-dau-tat-ca-da-doc")
async def danh_dau_tat_ca(user: CurrentUser, db: DbSession):
    return {"da_cap_nhat": await svc.danh_dau_tat_ca(db, user.ma_nguoi_dung)}


@router.patch("/{ma_thong_bao}", response_model=ThongBaoRead)
async def danh_dau(ma_thong_bao: MaPath, data: ThongBaoDanhDau, user: CurrentUser, db: DbSession):
    return await svc.danh_dau(db, user.ma_nguoi_dung, ma_thong_bao, data.da_xem)


@router.delete("/{ma_thong_bao}", status_code=204)
async def xoa(ma_thong_bao: MaPath, user: CurrentUser, db: DbSession):
    await svc.xoa(db, user.ma_nguoi_dung, ma_thong_bao)
    return Response(status_code=204)

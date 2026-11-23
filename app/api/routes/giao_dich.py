from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import CurrentUser, DbSession, MaPath
from app.schemas.common import KetQuaPhanTrang
from app.schemas.giao_dich import GiaoDichCreate, GiaoDichRead, GiaoDichTruyVan, GiaoDichUpdate
from app.services import giao_dich_service as svc

router = APIRouter(prefix="/giao-dich", tags=["Giao dịch"])


@router.post("", response_model=GiaoDichRead, status_code=201, summary="Tạo giao dịch (tự cập nhật số dư ví, sinh cảnh báo nếu có)")
async def tao(data: GiaoDichCreate, user: CurrentUser, db: DbSession):
    return GiaoDichRead.model_validate(await svc.tao(db, user.ma_nguoi_dung, data))


@router.get("", response_model=KetQuaPhanTrang[GiaoDichRead], summary="Danh sách + lọc + phân trang (mới nhất trước)")
async def danh_sach(q: Annotated[GiaoDichTruyVan, Query()], user: CurrentUser, db: DbSession):
    rows, tong = await svc.danh_sach(db, user.ma_nguoi_dung, q)
    return KetQuaPhanTrang[GiaoDichRead](
        items=[GiaoDichRead.model_validate(r) for r in rows], tong=tong, trang=q.trang, kich_thuoc=q.kich_thuoc
    )


@router.get("/{ma_giao_dich}", response_model=GiaoDichRead)
async def chi_tiet(ma_giao_dich: MaPath, user: CurrentUser, db: DbSession):
    return GiaoDichRead.model_validate(await svc.lay(db, user.ma_nguoi_dung, ma_giao_dich))


@router.patch("/{ma_giao_dich}", response_model=GiaoDichRead, summary="Sửa giao dịch (gửi chi_tiets = thay toàn bộ các dòng); số dư tự điều chỉnh")
async def cap_nhat(ma_giao_dich: MaPath, data: GiaoDichUpdate, user: CurrentUser, db: DbSession):
    return GiaoDichRead.model_validate(await svc.cap_nhat(db, user.ma_nguoi_dung, ma_giao_dich, data))


@router.delete("/{ma_giao_dich}", status_code=204, summary="Xóa giao dịch (hoàn lại số dư ví)")
async def xoa(ma_giao_dich: MaPath, user: CurrentUser, db: DbSession):
    await svc.xoa(db, user.ma_nguoi_dung, ma_giao_dich)
    return Response(status_code=204)

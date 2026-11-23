from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, DbSession, MaPath
from app.models.enums import LoaiDanhMuc, TrangThaiDanhMuc
from app.schemas.danh_muc import DanhMucCreate, DanhMucRead, DanhMucUpdate
from app.services import danh_muc_service as svc

router = APIRouter(prefix="/danh-muc", tags=["Danh mục"])


@router.post("", response_model=DanhMucRead, status_code=201, summary="Tạo danh mục (trạng thái CHUADUYET, vẫn dùng được ngay)")
async def tao(data: DanhMucCreate, user: CurrentUser, db: DbSession):
    return await svc.tao(db, user.ma_nguoi_dung, data)


@router.get("", response_model=list[DanhMucRead])
async def danh_sach(
    user: CurrentUser, db: DbSession,
    loai: LoaiDanhMuc | None = None, trang_thai: TrangThaiDanhMuc | None = None, tu_khoa: str | None = None,
):
    return await svc.danh_sach(db, user.ma_nguoi_dung, loai, trang_thai, tu_khoa)


@router.get("/{ma_danh_muc}", response_model=DanhMucRead)
async def chi_tiet(ma_danh_muc: MaPath, user: CurrentUser, db: DbSession):
    return await svc.lay(db, user.ma_nguoi_dung, ma_danh_muc)


@router.patch("/{ma_danh_muc}", response_model=DanhMucRead, summary="Sửa danh mục (đổi tên -> về CHUADUYET để duyệt lại)")
async def cap_nhat(ma_danh_muc: MaPath, data: DanhMucUpdate, user: CurrentUser, db: DbSession):
    return await svc.cap_nhat(db, user.ma_nguoi_dung, ma_danh_muc, data)


@router.delete("/{ma_danh_muc}", status_code=204, summary="Xóa danh mục (409 nếu đã có giao dịch)")
async def xoa(ma_danh_muc: MaPath, user: CurrentUser, db: DbSession):
    await svc.xoa(db, user.ma_nguoi_dung, ma_danh_muc)
    return Response(status_code=204)

from fastapi import APIRouter

from app.api.deps import PhanTrang, AdminUser, DbSession, MaPath
from app.models.enums import TrangThaiDanhMuc
from app.schemas.common import KetQuaPhanTrang
from app.schemas.danh_muc import DanhMucAdminRead, DanhMucDuyet, DanhMucRead
from app.schemas.nguoi_dung import NguoiDungQuanTriCapNhat, NguoiDungRead
from app.services import danh_muc_service, nguoi_dung_service

router = APIRouter(prefix="/admin", tags=["Quản trị"])


@router.get("/nguoi-dung", response_model=KetQuaPhanTrang[NguoiDungRead])
async def ds_nguoi_dung(_: AdminUser, db: DbSession, p: PhanTrang, tu_khoa: str | None = None):
    rows, tong = await nguoi_dung_service.danh_sach_quan_tri(db, tu_khoa, p)
    return KetQuaPhanTrang[NguoiDungRead](
        items=[NguoiDungRead.model_validate(r) for r in rows], tong=tong, trang=p.trang, kich_thuoc=p.kich_thuoc
    )


@router.patch("/nguoi-dung/{ma_nguoi_dung}", response_model=NguoiDungRead, summary="Đổi vai trò / chặn người dùng")
async def cap_nhat_nguoi_dung(ma_nguoi_dung: MaPath, data: NguoiDungQuanTriCapNhat, admin: AdminUser, db: DbSession):
    return await nguoi_dung_service.quan_tri_cap_nhat(db, admin, ma_nguoi_dung, data)


@router.get("/danh-muc", response_model=KetQuaPhanTrang[DanhMucAdminRead], summary="Danh mục theo trạng thái (mặc định: chờ duyệt)")
async def ds_danh_muc(
    _: AdminUser, db: DbSession, p: PhanTrang,
    trang_thai: TrangThaiDanhMuc = TrangThaiDanhMuc.CHUADUYET,
):
    rows, tong = await danh_muc_service.danh_sach_quan_tri(db, trang_thai, p)
    items = [
        DanhMucAdminRead(
            ma_danh_muc=r.ma_danh_muc,
            ma_nguoi_dung=r.ma_nguoi_dung,
            ten=r.ten,
            loai=r.loai,
            bieu_tuong=r.bieu_tuong,
            trang_thai=r.trang_thai,
            ten_nguoi_dung=r.nguoi_dung.ho_ten if r.nguoi_dung else None,
            email_nguoi_dung=r.nguoi_dung.email if r.nguoi_dung else None,
            ngay_tao=r.ngay_tao,
        )
        for r in rows
    ]
    return KetQuaPhanTrang[DanhMucAdminRead](items=items, tong=tong, trang=p.trang, kich_thuoc=p.kich_thuoc)


@router.patch("/danh-muc/{ma_danh_muc}/duyet", response_model=DanhMucRead)
async def duyet_danh_muc(ma_danh_muc: MaPath, data: DanhMucDuyet, _: AdminUser, db: DbSession):
    return await danh_muc_service.duyet(db, ma_danh_muc, data.trang_thai)

from datetime import datetime

from pydantic import Field

from app.models.enums import LoaiDanhMuc, TrangThaiDanhMuc
from app.schemas.common import DauVao, DocTuORM


class DanhMucCreate(DauVao):
    ten: str = Field(min_length=1, max_length=100)
    loai: LoaiDanhMuc
    bieu_tuong: str | None = Field(None, max_length=255, description="Emoji hoặc tên icon")


class DanhMucUpdate(DauVao):
    """Không cho đổi `loai` sau khi tạo: sẽ làm sai thống kê thu/chi của các giao dịch cũ."""

    ten: str | None = Field(None, min_length=1, max_length=100)
    bieu_tuong: str | None = Field(None, max_length=255)


class DanhMucDuyet(DauVao):
    """Quản trị viên duyệt / từ chối danh mục."""

    trang_thai: TrangThaiDanhMuc


class DanhMucRead(DocTuORM):
    ma_danh_muc: str
    ma_nguoi_dung: str
    ten: str
    loai: LoaiDanhMuc
    bieu_tuong: str | None
    trang_thai: TrangThaiDanhMuc


class DanhMucAdminRead(DanhMucRead):
    ten_nguoi_dung: str | None = None
    email_nguoi_dung: str | None = None
    ngay_tao: datetime | None = None

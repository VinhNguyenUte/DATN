from datetime import datetime

from pydantic import Field

from app.models.enums import LoaiPhanTich, NguoiGui
from app.schemas.common import DauVao, DocTuORM


class PhienHoiThoaiCreate(DauVao):
    tieu_de: str | None = Field(None, max_length=100)


class PhienHoiThoaiRead(DocTuORM):
    ma_phien: str
    ma_nguoi_dung: str
    tieu_de: str | None
    ngay_tao: datetime


class TinNhanRead(DocTuORM):
    """Một dòng trong bảng LichSuTuongTacAI."""

    ma_hoi_thoai: str
    ma_phien: str
    nguoi_gui: NguoiGui
    noi_dung: str
    ngay_tao: datetime


class AIPhanTichRead(DocTuORM):
    ma_phan_tich: str
    ma_nguoi_dung: str
    loai: LoaiPhanTich
    noi_dung: str
    duoc_ap_dung: bool
    ngay_tao: datetime


class AIPhanTichCapNhat(DauVao):
    duoc_ap_dung: bool


# ================= Nhập giao dịch bằng ngôn ngữ tự nhiên =================
from decimal import Decimal  # noqa: E402
from typing import Literal  # noqa: E402

from pydantic import BaseModel  # noqa: E402

from app.models.enums import LoaiDanhMuc  # noqa: E402
from app.schemas.common import MaDinhDanh  # noqa: E402
from app.schemas.giao_dich import GiaoDichRead  # noqa: E402


class NhapNhanhRequest(DauVao):
    van_ban: str = Field(min_length=1, max_length=1000, examples=["hôm nay ăn trưa 50k bằng momo"])
    ma_vi: MaDinhDanh | None = Field(None, description="Ép dùng ví này (bỏ qua việc AI đoán ví)")
    tu_dong_luu: bool = Field(True, description="false = chỉ xem trước (bản nháp), không bao giờ ghi DB")


class OcrHoaDonRequest(DauVao):
    hinh_anh_base64: str = Field(min_length=20, max_length=15_000_000, description="Ảnh hóa đơn dạng base64")
    mime_type: str = Field("image/jpeg", max_length=50)
    ma_vi: MaDinhDanh | None = Field(None, description="Ép dùng ví này (bỏ qua việc AI đoán ví)")
    tu_dong_luu: bool = Field(False, description="Mặc định false = trả bản nháp để người dùng xác nhận")


class LyDoXacNhan(BaseModel):
    ma: str = Field(description="Mã máy đọc được, vd AI_SO_TIEN_KHONG_KHOP")
    thong_diep: str


class BanNhapChiTiet(BaseModel):
    ma_danh_muc: str | None
    ten_danh_muc: str | None
    ten_mat_hang: str
    so_luong: Decimal
    don_gia: Decimal
    thanh_tien: Decimal


class BanNhapGiaoDich(BaseModel):
    """Có cùng hình dạng với GiaoDichCreate (+ loai, ten_*) nên client có thể sửa rồi gửi POST /giao-dich."""

    loai: LoaiDanhMuc
    ma_vi: str | None
    ten_vi: str | None
    ngay_giao_dich: datetime
    ghi_chu: str
    chi_tiets: list[BanNhapChiTiet]
    tong_tien: Decimal


class KetQuaNhapNhanh(BaseModel):
    trang_thai: Literal["DA_LUU", "CAN_XAC_NHAN", "XEM_TRUOC", "KHONG_PHAI_GIAO_DICH"]
    thong_diep: str | None = None
    ly_do: list[LyDoXacNhan] = []
    ban_nhap: list[BanNhapGiaoDich] = []
    giao_dichs: list[GiaoDichRead] = Field([], description="Các giao dịch đã lưu (khi DA_LUU)")


# ================= Trợ lý tài chính (chat) =================
class TroLyChatRequest(DauVao):
    noi_dung: str = Field(min_length=1, max_length=2000, examples=["Tháng này tôi tiêu nhiều nhất vào khoản gì?"])
    ma_phien: MaDinhDanh | None = Field(None, description="Bỏ trống = tạo phiên mới")


class PhienHoiThoaiCapNhat(DauVao):
    tieu_de: str = Field(min_length=1, max_length=100)


class PhienHoiThoaiChiTiet(PhienHoiThoaiRead):
    tin_nhans: list[TinNhanRead]


class PhanTichYeuCau(DauVao):
    loai: LoaiPhanTich
    thang: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Mặc định: tháng hiện tại")

import calendar
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from app.core.timeutils import now_vn
from app.schemas.common import DauVao
from app.schemas.ngan_sach import NganSachTienDo
from app.schemas.tai_khoan_ngan_hang import TaiKhoanNganHangRead

TOI_DA_SO_NGAY = 366


class DashboardTruyVan(DauVao):
    """Chọn kỳ thống kê: `thang=2026-11` HOẶC `tu_ngay`+`den_ngay`. Bỏ trống = tháng hiện tại (giờ VN)."""

    thang: str | None = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-11"])
    tu_ngay: date | None = None
    den_ngay: date | None = None
    tien_te: str | None = Field(None, pattern=r"^[A-Z]{2,10}$", description="Mặc định theo cấu hình (VND)")

    @model_validator(mode="after")
    def _kiem_tra(self):
        co_khoang = self.tu_ngay is not None or self.den_ngay is not None
        if self.thang and co_khoang:
            raise ValueError("Chỉ dùng `thang` hoặc `tu_ngay`+`den_ngay`, không dùng cả hai")
        if co_khoang:
            if self.tu_ngay is None or self.den_ngay is None:
                raise ValueError("Phải cung cấp đủ cả `tu_ngay` và `den_ngay`")
            if self.den_ngay < self.tu_ngay:
                raise ValueError("den_ngay phải >= tu_ngay")
            if (self.den_ngay - self.tu_ngay).days + 1 > TOI_DA_SO_NGAY:
                raise ValueError(f"Kỳ thống kê tối đa {TOI_DA_SO_NGAY} ngày")
        return self

    def khoang(self) -> tuple[date, date]:
        if self.thang:
            nam, thang = int(self.thang[:4]), int(self.thang[5:])
            return date(nam, thang, 1), date(nam, thang, calendar.monthrange(nam, thang)[1])
        if self.tu_ngay and self.den_ngay:
            return self.tu_ngay, self.den_ngay
        h = now_vn().date()
        return date(h.year, h.month, 1), date(h.year, h.month, calendar.monthrange(h.year, h.month)[1])


def ky_truoc(tu: date, den: date) -> tuple[date, date]:
    """Kỳ liền trước: nếu là nguyên một tháng -> tháng trước; ngược lại -> khoảng cùng độ dài ngay trước đó."""
    if tu.day == 1 and den == date(tu.year, tu.month, calendar.monthrange(tu.year, tu.month)[1]):
        cuoi_thang_truoc = tu - timedelta(days=1)
        return date(cuoi_thang_truoc.year, cuoi_thang_truoc.month, 1), cuoi_thang_truoc
    n = (den - tu).days + 1
    return tu - timedelta(days=n), tu - timedelta(days=1)


class KyThongKe(BaseModel):
    tu_ngay: date
    den_ngay: date


class ThongKeDanhMuc(BaseModel):
    ma_danh_muc: str
    ten: str
    bieu_tuong: str | None
    tong: Decimal
    ti_le: float = Field(description="% trên tổng thu hoặc tổng chi của kỳ")


class DiemXuHuong(BaseModel):
    ngay: date
    thu: Decimal
    chi: Decimal


class SoSanhKyTruoc(BaseModel):
    ky: KyThongKe
    tong_thu: Decimal
    tong_chi: Decimal
    thay_doi_thu_phan_tram: float | None = Field(None, description="None nếu kỳ trước = 0")
    thay_doi_chi_phan_tram: float | None = Field(None, description="None nếu kỳ trước = 0")


class TongQuanTaiChinh(BaseModel):
    ky: KyThongKe
    tien_te: str
    tong_so_du: Decimal = Field(description="Tổng số dư các ví cùng tiền tệ (hiện tại, không theo kỳ)")
    tong_thu: Decimal
    tong_chi: Decimal
    chenh_lech: Decimal = Field(description="tong_thu - tong_chi")
    ti_le_tiet_kiem: float | None = Field(None, description="(thu - chi) / thu x 100; None nếu không có thu")
    so_giao_dich: int
    so_voi_ky_truoc: SoSanhKyTruoc
    chi_theo_danh_muc: list[ThongKeDanhMuc]
    thu_theo_danh_muc: list[ThongKeDanhMuc]
    xu_huong_theo_ngay: list[DiemXuHuong]
    ngan_sach: list[NganSachTienDo] = Field(description="Ngân sách có hiệu lực trong kỳ, tiến độ tính theo kỳ của chính ngân sách")
    tai_khoan: list[TaiKhoanNganHangRead]

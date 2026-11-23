from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models import ChiTietGiaoDich, GiaoDich
from app.models.enums import LoaiDanhMuc
from app.schemas.giao_dich import GiaoDichBoLoc, GiaoDichCreate, GiaoDichRead
from app.schemas.ngan_sach import NganSachCreate
from app.schemas.nguoi_dung import NguoiDungDangKy, NguoiDungRead
from app.schemas.tiet_kiem import MucTieuTietKiemCreate, MucTieuTietKiemRead

ID = lambda: str(uuid4())  # noqa: E731


def line(**kw):
    return {"ma_danh_muc": ID(), "ten_mat_hang": "Cơm trưa", "don_gia": "50000", **kw}


def test_giao_dich_create_hop_le_va_gan_mui_gio():
    gd = GiaoDichCreate(ma_vi=ID(), ngay_giao_dich=datetime(2026, 10, 28, 12, 0), chi_tiets=[line()])
    assert gd.ngay_giao_dich.utcoffset() == timedelta(hours=7)   # naive -> giờ VN
    assert gd.chi_tiets[0].so_luong == Decimal("1")               # mặc định
    assert gd.ghi_chu == ""


@pytest.mark.parametrize("payload", [
    dict(chi_tiets=[]),                                   # phải có >= 1 dòng
    dict(chi_tiets=[line(don_gia="-1")]),                 # đơn giá âm
    dict(chi_tiets=[line(so_luong="0")]),                 # số lượng 0
    dict(chi_tiets=[line(don_gia="1.234")]),              # quá 2 chữ số thập phân
    dict(chi_tiets=[line(thanh_tien="1")]),               # client không được gửi thanh_tien
    dict(ma_vi="khong-phai-uuid", chi_tiets=[line()]),
])
def test_giao_dich_create_khong_hop_le(payload):
    base = {"ma_vi": ID()}
    with pytest.raises(ValidationError):
        GiaoDichCreate(**{**base, **payload})


def test_giao_dich_read_tu_orm_co_tong_tien():
    gd = GiaoDich(ma_giao_dich=ID(), ma_nguoi_dung=ID(), ma_vi=ID(), ngay_giao_dich=datetime.now(), ghi_chu="x")
    for t in ("10000.00", "5000.50"):
        gd.chi_tiets.append(ChiTietGiaoDich(
            ma_chi_tiet_gd=ID(), ma_giao_dich=gd.ma_giao_dich, ma_danh_muc=ID(), ten_mat_hang="a",
            so_luong=Decimal("1"), don_gia=Decimal(t), thanh_tien=Decimal(t)))
    out = GiaoDichRead.model_validate(gd)
    assert out.tong_tien == Decimal("15000.50")
    assert out.model_dump(mode="json")["tong_tien"] == "15000.50"   # Decimal -> string, không mất chính xác


def test_dang_ky_mat_khau_va_email():
    u = NguoiDungDangKy(email="  An@Example.COM ", mat_khau="abc12345", ho_ten="An")
    assert u.email == "an@example.com"
    for bad in ("12345678", "abcdefgh", "a1"):
        with pytest.raises(ValidationError):
            NguoiDungDangKy(email="a@example.com", mat_khau=bad, ho_ten="An")


def test_nguoi_dung_read_khong_lo_mat_khau():
    assert "mat_khau_ma_hoa" not in NguoiDungRead.model_fields


def test_ngan_sach_ngay_va_han_muc():
    with pytest.raises(ValidationError):
        NganSachCreate(gioi_han_ngan_sach="1000", ngay_bat_dau=date(2026, 10, 31), ngay_ket_thuc=date(2026, 10, 1))
    with pytest.raises(ValidationError):
        NganSachCreate(gioi_han_ngan_sach="0", ngay_bat_dau=date(2026, 10, 1), ngay_ket_thuc=date(2026, 10, 31))
    assert NganSachCreate(gioi_han_ngan_sach="5000000", ngay_bat_dau=date(2026, 10, 1),
                          ngay_ket_thuc=date(2026, 10, 31)).ma_danh_muc is None  # ngân sách tổng


def test_muc_tieu_ngay_qua_khu_va_ti_le():
    with pytest.raises(ValidationError):
        MucTieuTietKiemCreate(tieu_de="x", so_tien_muc_tieu="100", ngay_muc_tieu=date(2020, 1, 1))
    r = MucTieuTietKiemRead(ma_muc_tieu=ID(), ma_nguoi_dung=ID(), tieu_de="x", so_tien_muc_tieu=Decimal("200"),
                            so_tien_hien_tai=Decimal("50"), ngay_muc_tieu=date(2027, 1, 1),
                            trang_thai="DANGTIENHANH", ngay_tao=datetime.now())
    assert r.model_dump()["ti_le_hoan_thanh"] == 25.0


def test_bo_loc_khoang_ngay():
    with pytest.raises(ValidationError):
        GiaoDichBoLoc(tu_ngay=date(2026, 10, 10), den_ngay=date(2026, 10, 1))
    assert GiaoDichBoLoc(loai="CHI").loai is LoaiDanhMuc.CHI

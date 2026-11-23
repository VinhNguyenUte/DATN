"""Import toàn bộ model tại đây để SQLAlchemy đăng ký mapper đầy đủ và Alembic nhìn thấy metadata."""
from app.models.ai import AIPhanTich, LichSuTuongTacAI, PhienHoiThoai
from app.models.danh_muc import DanhMuc
from app.models.giao_dich import ChiTietGiaoDich, GiaoDich
from app.models.ngan_sach import NganSach
from app.models.nguoi_dung import NguoiDung
from app.models.tai_khoan_ngan_hang import TaiKhoanNganHang
from app.models.thong_bao import ThongBao
from app.models.tiet_kiem import ChiTietTietKiem, MucTieuTietKiem

__all__ = [
    "AIPhanTich", "ChiTietGiaoDich", "ChiTietTietKiem", "DanhMuc", "GiaoDich", "LichSuTuongTacAI",
    "MucTieuTietKiem", "NganSach", "NguoiDung", "PhienHoiThoai", "TaiKhoanNganHang", "ThongBao",
]

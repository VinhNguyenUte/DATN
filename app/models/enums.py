"""Enum dùng chung cho Model & Schema. Giá trị lưu trong DB = giá trị Enum (đúng như ERD)."""
import enum

from sqlalchemy import Enum as SAEnum


class VaiTro(str, enum.Enum):
    QUANTRIVIEN = "QUANTRIVIEN"
    NGUOIDUNG = "NGUOIDUNG"


class TrangThaiNguoiDung(str, enum.Enum):
    HOATDONG = "HOATDONG"
    CHAN = "CHAN"


class GoiDichVu(str, enum.Enum):
    MIENPHI = "MIENPHI"
    TRAPHI = "TRAPHI"


class LoaiTaiKhoan(str, enum.Enum):
    NGANHANG = "NGANHANG"
    VIDIENTU = "VIDIENTU"
    THETINDUNG = "THETINDUNG"


class LoaiDanhMuc(str, enum.Enum):
    THU = "THU"
    CHI = "CHI"


class TrangThaiDanhMuc(str, enum.Enum):
    DADUYET = "DADUYET"
    CHUADUYET = "CHUADUYET"
    TUCHOI = "TUCHOI"


class TrangThaiMucTieu(str, enum.Enum):
    DANGTIENHANH = "DANGTIENHANH"
    HOANTHANH = "HOANTHANH"
    THATBAI = "THATBAI"


class NguoiGui(str, enum.Enum):
    NGUOIDUNG = "NGUOIDUNG"
    TROLYTHONGMINH = "TROLYTHONGMINH"


class LoaiPhanTich(str, enum.Enum):
    PHANTICHHANHVI = "PHANTICHHANHVI"
    DEXUATCHITIEU = "DEXUATCHITIEU"
    KEHOACHTIETKIEM = "KEHOACHTIETKIEM"


class LoaiThongBao(str, enum.Enum):
    VUOTHANMUC = "VUOTHANMUC"
    NGUYCOTHAMHUT = "NGUYCOTHAMHUT"  
    HETHONG = "HETHONG"


def enum_column(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """Enum lưu dạng VARCHAR + CHECK constraint thay vì PostgreSQL native ENUM.
    Lý do: ALTER TYPE ... ADD VALUE khó migrate/rollback; VARCHAR+CHECK dễ sửa bằng Alembic."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=30,
        values_callable=lambda e: [m.value for m in e],
    )

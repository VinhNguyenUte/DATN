from datetime import datetime

from app.models.enums import LoaiThongBao
from app.schemas.common import DauVao, DocTuORM


class ThongBaoRead(DocTuORM):
    ma_thong_bao: str
    ma_nguoi_dung: str
    tieu_de: str
    noi_dung: str
    loai: LoaiThongBao
    da_xem: bool
    ngay_tao: datetime


class ThongBaoDanhDau(DauVao):
    da_xem: bool = True

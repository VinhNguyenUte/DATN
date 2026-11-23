"""Công cụ (tool calling) cho Trợ lý Tài chính. TẤT CẢ đều CHỈ ĐỌC và bị khoá theo người dùng.

Ranh giới bảo mật (quan trọng):
- `ma_nguoi_dung` lấy từ JWT, nằm trong ToolContext do SERVER dựng; LLM không có tham số nào để đổi nó
  (schema `extra="forbid"`: LLM thử truyền `ma_nguoi_dung` sẽ bị từ chối).
- Mỗi lần gọi mở session riêng; trên PostgreSQL đặt READ ONLY -> dù có lỗi logic cũng không ghi được.
- Kết quả trả cho LLM bỏ mọi UUID/cột kỹ thuật (giảm token, giảm bề mặt rò rỉ).
- Lỗi (tham số sai, không có dữ liệu) trả về DƯỚI DẠNG kết quả {"loi": ...} để model tự sửa, không làm sập luồng chat.
"""
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.schema_utils import tool_spec
from app.ai.vn_amount import bo_dau
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.timeutils import khoang_ngay_utc, to_vn
from app.models import ChiTietGiaoDich, DanhMuc, GiaoDich, TaiKhoanNganHang
from app.models.enums import LoaiDanhMuc, TrangThaiDanhMuc
from app.schemas.common import DauVao, PhanTrangParams
from app.schemas.dashboard import DashboardTruyVan
from app.services import dashboard_service, ngan_sach_service, tai_khoan_service
from app.services.giao_dich_service import _dieu_kien_loc
from app.schemas.giao_dich import GiaoDichBoLoc
from app.services.thong_ke import chi_tiet_trong_ky, luong

log = logging.getLogger(__name__)
settings = get_settings()
MAX_KET_QUA_KY_TU = 20_000
TOI_DA_NGAY_XU_HUONG = 731


@dataclass(frozen=True)
class ToolContext:
    factory: async_sessionmaker[AsyncSession]
    ma_nguoi_dung: str


# ---------- Tham số ----------
class TongQuanArgs(DashboardTruyVan):
    bao_gom_xu_huong: bool = Field(False, description="true = kèm thu/chi theo từng ngày (chỉ bật khi cần phân tích xu hướng)")


class KhoangNgay(DauVao):
    tu_ngay: date = Field(description="YYYY-MM-DD")
    den_ngay: date = Field(description="YYYY-MM-DD (tính cả ngày này)")

    @model_validator(mode="after")
    def _hop_le(self):
        if self.den_ngay < self.tu_ngay:
            raise ValueError("den_ngay phải >= tu_ngay")
        if (self.den_ngay - self.tu_ngay).days + 1 > TOI_DA_NGAY_XU_HUONG:
            raise ValueError(f"Khoảng thời gian tối đa {TOI_DA_NGAY_XU_HUONG} ngày")
        return self


class TimGiaoDichArgs(KhoangNgay):
    loai: LoaiDanhMuc | None = Field(None, description="THU hoặc CHI")
    ten_danh_muc: str | None = Field(None, description="Tên danh mục (xem lay_danh_muc)")
    ten_vi: str | None = Field(None, description="Tên ví/tài khoản (xem lay_tai_khoan)")
    tu_khoa: str | None = Field(None, max_length=100, description="Tìm trong ghi chú / tên mặt hàng")
    sap_xep: Literal["moi_nhat", "so_tien_giam_dan", "so_tien_tang_dan"] = "moi_nhat"
    gioi_han: int = Field(20, ge=1, le=50, description="Số giao dịch trả về tối đa")


class XuHuongArgs(KhoangNgay):
    nhom: Literal["ngay", "tuan", "thang"] = "thang"
    tien_te: str | None = Field(None, pattern=r"^[A-Z]{2,10}$")


class NganSachArgs(DauVao):
    hieu_luc_tai: date | None = Field(None, description="Chỉ lấy ngân sách đang có hiệu lực vào ngày này; bỏ trống = tất cả")


class DanhMucArgs(DauVao):
    loai: LoaiDanhMuc | None = None


class KhongThamSo(DauVao):
    pass


# ---------- Chuẩn hoá kết quả cho LLM ----------
def _default(o: Any) -> Any:
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, datetime):
        return to_vn(o).strftime("%Y-%m-%d %H:%M")
    if isinstance(o, date):
        return o.isoformat()
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, BaseModel):
        return o.model_dump()
    raise TypeError(f"không serialize được {type(o).__name__}")


def _sach(o: Any) -> Any:
    """Bỏ mọi khoá kỹ thuật (ma_*, ngay_tao) khỏi kết quả trả cho LLM."""
    if isinstance(o, dict):
        return {k: _sach(v) for k, v in o.items() if not k.startswith("ma_") and k != "ngay_tao"}
    if isinstance(o, list):
        return [_sach(v) for v in o]
    return o


async def _danh_muc_theo_ten(s: AsyncSession, uid: str, ten: str, loai: LoaiDanhMuc | None) -> str | dict:
    dms = (await s.scalars(select(DanhMuc).where(DanhMuc.ma_nguoi_dung == uid, DanhMuc.trang_thai != TrangThaiDanhMuc.TUCHOI))).all()
    khop = [d for d in dms if bo_dau(d.ten) == bo_dau(ten) and (loai is None or d.loai == loai)]
    if not khop:
        return {"loi": f"Không có danh mục “{ten}”", "danh_muc_hop_le": sorted({d.ten for d in dms})}
    return khop[0].ma_danh_muc


async def _vi_theo_ten(s: AsyncSession, uid: str, ten: str) -> str | dict:
    vis = await tai_khoan_service.danh_sach(s, uid)
    khop = [v for v in vis if bo_dau(ten) in bo_dau(v.ten)]
    if len(khop) != 1:
        return {"loi": f"Có {len(khop)} ví khớp “{ten}”", "vi_hop_le": [v.ten for v in vis]}
    return khop[0].ma_vi


# ---------- Hiện thực công cụ ----------
async def _lay_tong_quan(s: AsyncSession, ctx: ToolContext, a: TongQuanArgs) -> Any:
    d = (await dashboard_service.tong_quan(s, ctx.ma_nguoi_dung, a)).model_dump()
    if not a.bao_gom_xu_huong:
        d.pop("xu_huong_theo_ngay")
    return _sach(d)


async def _tim_giao_dich(s: AsyncSession, ctx: ToolContext, a: TimGiaoDichArgs) -> Any:
    uid = ctx.ma_nguoi_dung
    ma_dm = ma_vi = None
    if a.ten_danh_muc:
        ma_dm = await _danh_muc_theo_ten(s, uid, a.ten_danh_muc, a.loai)
        if isinstance(ma_dm, dict):
            return ma_dm
    if a.ten_vi:
        ma_vi = await _vi_theo_ten(s, uid, a.ten_vi)
        if isinstance(ma_vi, dict):
            return ma_vi
    cond = _dieu_kien_loc(uid, GiaoDichBoLoc(tu_ngay=a.tu_ngay, den_ngay=a.den_ngay, ma_vi=ma_vi, ma_danh_muc=ma_dm, loai=a.loai, tu_khoa=a.tu_khoa))

    tong_gd = (
        select(ChiTietGiaoDich.ma_giao_dich.label("gid"), func.sum(ChiTietGiaoDich.thanh_tien).label("tong"))
        .group_by(ChiTietGiaoDich.ma_giao_dich).subquery()
    )
    thu_tu = {
        "moi_nhat": (GiaoDich.ngay_giao_dich.desc(),),
        "so_tien_giam_dan": (tong_gd.c.tong.desc(), GiaoDich.ngay_giao_dich.desc()),
        "so_tien_tang_dan": (tong_gd.c.tong.asc(), GiaoDich.ngay_giao_dich.desc()),
    }[a.sap_xep]
    rows = (await s.execute(
        select(GiaoDich, tong_gd.c.tong).join(tong_gd, tong_gd.c.gid == GiaoDich.ma_giao_dich)
        .where(and_(*cond)).order_by(*thu_tu).limit(a.gioi_han)
    )).all()
    so_khop = await s.scalar(select(func.count()).select_from(GiaoDich).where(and_(*cond))) or 0

    dms = {d.ma_danh_muc: d for d in (await s.scalars(select(DanhMuc).where(DanhMuc.ma_nguoi_dung == uid))).all()}
    vis = {v.ma_vi: v for v in await tai_khoan_service.danh_sach(s, uid)}
    items = [
        {
            "ngay": g.ngay_giao_dich, "vi": vis[g.ma_vi].ten, "tien_te": vis[g.ma_vi].tien_te,
            "loai": dms[g.chi_tiets[0].ma_danh_muc].loai, "ghi_chu": g.ghi_chu, "tong_tien": luong(tong),
            "chi_tiets": [
                {"ten_mat_hang": c.ten_mat_hang, "danh_muc": dms[c.ma_danh_muc].ten, "so_luong": c.so_luong,
                 "don_gia": c.don_gia, "thanh_tien": c.thanh_tien}
                for c in g.chi_tiets
            ],
        }
        for g, tong in rows
    ]
    # Tổng trên TOÀN BỘ giao dịch khớp (không chỉ phần đang hiển thị), tách theo tiền tệ & loại
    stmt = (
        select(TaiKhoanNganHang.tien_te, DanhMuc.loai, func.sum(ChiTietGiaoDich.thanh_tien))
        .select_from(ChiTietGiaoDich)
        .join(GiaoDich, GiaoDich.ma_giao_dich == ChiTietGiaoDich.ma_giao_dich)
        .join(DanhMuc, DanhMuc.ma_danh_muc == ChiTietGiaoDich.ma_danh_muc)
        .join(TaiKhoanNganHang, TaiKhoanNganHang.ma_vi == GiaoDich.ma_vi)
        .where(and_(*cond))
        .group_by(TaiKhoanNganHang.tien_te, DanhMuc.loai)
    )
    if ma_dm:
        stmt = stmt.where(ChiTietGiaoDich.ma_danh_muc == ma_dm)
    tong = [{"tien_te": t, "loai": loai, "tong": luong(v)} for t, loai, v in (await s.execute(stmt)).all()]
    return {"tong_so_khop": so_khop, "dang_hien_thi": len(items), "da_cat_bot": so_khop > len(items),
            "tong_tien_cac_giao_dich_khop": tong, "giao_dichs": items}


def _nhan_ky(d: date, nhom: str) -> date:
    return d - timedelta(days=d.weekday()) if nhom == "tuan" else (d.replace(day=1) if nhom == "thang" else d)


async def _xu_huong(s: AsyncSession, ctx: ToolContext, a: XuHuongArgs) -> Any:
    tien_te = a.tien_te or settings.TIEN_TE_MAC_DINH
    tu, den = khoang_ngay_utc(a.tu_ngay, a.den_ngay)
    rows = await s.execute(chi_tiet_trong_ky(
        ctx.ma_nguoi_dung, tu, den, tien_te, GiaoDich.ngay_giao_dich, DanhMuc.loai, ChiTietGiaoDich.thanh_tien))
    gom: dict[date, dict[str, Decimal]] = defaultdict(lambda: {"thu": Decimal(0), "chi": Decimal(0)})
    for ngay, loai, tien in rows.all():
        gom[_nhan_ky(to_vn(ngay).date(), a.nhom)]["thu" if loai == LoaiDanhMuc.THU else "chi"] += luong(tien)

    ky, d = [], _nhan_ky(a.tu_ngay, a.nhom)
    while d <= a.den_ngay:
        ky.append(d)
        d = d + timedelta(days=1) if a.nhom == "ngay" else d + timedelta(days=7) if a.nhom == "tuan" else (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    nhan = {"ngay": "{:%Y-%m-%d}", "tuan": "tuần bắt đầu {:%Y-%m-%d}", "thang": "{:%Y-%m}"}[a.nhom]
    return {
        "tien_te": tien_te, "nhom": a.nhom,
        "cac_ky": [{"ky": nhan.format(k), "thu": gom[k]["thu"], "chi": gom[k]["chi"]} for k in ky],
        "tong_thu": sum((v["thu"] for v in gom.values()), Decimal(0)), "tong_chi": sum((v["chi"] for v in gom.values()), Decimal(0)),
        "luu_y": "Kỳ đầu/cuối có thể chỉ chứa một phần của tuần/tháng do khoảng ngày được chọn" if a.nhom != "ngay" else None,
    }


async def _lay_ngan_sach(s: AsyncSession, ctx: ToolContext, a: NganSachArgs) -> Any:
    items, tong = await ngan_sach_service.danh_sach(s, ctx.ma_nguoi_dung, None, a.hieu_luc_tai, PhanTrangParams(trang=1, kich_thuoc=100))
    return {"so_ngan_sach": tong, "ngan_sachs": _sach([i.model_dump() for i in items])}


async def _lay_tai_khoan(s: AsyncSession, ctx: ToolContext, a: KhongThamSo) -> Any:
    return {"tai_khoans": [{"ten": v.ten, "loai": v.loai, "so_du": v.so_du, "tien_te": v.tien_te}
                           for v in await tai_khoan_service.danh_sach(s, ctx.ma_nguoi_dung)]}


async def _lay_danh_muc(s: AsyncSession, ctx: ToolContext, a: DanhMucArgs) -> Any:
    stmt = select(DanhMuc).where(DanhMuc.ma_nguoi_dung == ctx.ma_nguoi_dung, DanhMuc.trang_thai != TrangThaiDanhMuc.TUCHOI)
    if a.loai:
        stmt = stmt.where(DanhMuc.loai == a.loai)
    return {"danh_mucs": [{"ten": d.ten, "loai": d.loai} for d in (await s.scalars(stmt.order_by(DanhMuc.loai, DanhMuc.ten))).all()]}


@dataclass(frozen=True)
class Tool:
    ten: str
    mo_ta: str
    args: type[BaseModel]
    xu_ly: Callable[[AsyncSession, ToolContext, Any], Awaitable[Any]]
    nhan_ui: str  # hiển thị trên app khi đang tra cứu


TOOLS: dict[str, Tool] = {t.ten: t for t in [
    Tool("lay_tong_quan",
         "Tổng quan tài chính của một kỳ: tổng thu, tổng chi, chênh lệch, tỷ lệ tiết kiệm, số giao dịch, chi/thu theo từng danh mục (đã sắp xếp giảm dần, kèm tỷ lệ %), so sánh với kỳ trước, ngân sách đang áp dụng và số dư các ví. "
         "Dùng cho câu hỏi tổng hợp như 'tháng này tiêu nhiều nhất vào đâu', 'tôi tiết kiệm được bao nhiêu'. Chọn kỳ bằng `thang` (YYYY-MM) hoặc `tu_ngay`+`den_ngay`; bỏ trống = tháng hiện tại.",
         TongQuanArgs, _lay_tong_quan, "Đang tính tổng quan thu chi…"),
    Tool("tim_giao_dich",
         "Tìm và liệt kê từng giao dịch cụ thể trong một khoảng ngày, có thể lọc theo loại, danh mục, ví, từ khóa; sắp xếp theo mới nhất hoặc theo số tiền. "
         "Dùng cho câu hỏi chi tiết như 'khoản chi lớn nhất tuần này', 'tôi đã mua gì ở Grab', 'tiền cà phê tháng này'. Kết quả kèm tổng tiền của TOÀN BỘ giao dịch khớp.",
         TimGiaoDichArgs, _tim_giao_dich, "Đang tra cứu giao dịch…"),
    Tool("xu_huong_thu_chi",
         "Chuỗi thu/chi theo ngày, tuần hoặc tháng trong một khoảng thời gian (tối đa ~2 năm). Dùng để so sánh nhiều kỳ, tìm xu hướng, tính mức chi trung bình.",
         XuHuongArgs, _xu_huong, "Đang phân tích xu hướng…"),
    Tool("lay_ngan_sach", "Danh sách ngân sách và tiến độ sử dụng (đã chi, còn lại, % đã dùng, có vượt hạn mức không).",
         NganSachArgs, _lay_ngan_sach, "Đang kiểm tra ngân sách…"),
    Tool("lay_tai_khoan", "Danh sách ví/tài khoản và số dư hiện tại.", KhongThamSo, _lay_tai_khoan, "Đang xem số dư ví…"),
    Tool("lay_danh_muc", "Danh sách tên danh mục thu/chi của người dùng (để biết tên đúng khi lọc).", DanhMucArgs, _lay_danh_muc, "Đang xem danh mục…"),
]}


def dinh_nghia_cong_cu() -> list[dict[str, Any]]:
    return [tool_spec(t.ten, t.mo_ta, t.args) for t in TOOLS.values()]


def nhan_ui(ten_cong_cu: str) -> str:
    t = TOOLS.get(ten_cong_cu)
    return t.nhan_ui if t else "Đang tra cứu dữ liệu…"


def _loi(thong_diep: str, **them: Any) -> str:
    return json.dumps({"loi": thong_diep, **them}, ensure_ascii=False)


async def thuc_thi(ten: str, tham_so_json: str, ctx: ToolContext) -> str:
    """Chạy công cụ do LLM yêu cầu và trả về CHUỖI JSON. Không bao giờ ném lỗi ra ngoài: lỗi cũng là một kết quả."""
    tool = TOOLS.get(ten)
    if tool is None:
        return _loi(f"Công cụ “{ten}” không tồn tại", cong_cu_hop_le=list(TOOLS))
    try:
        args = tool.args.model_validate(json.loads(tham_so_json.strip() or "{}"))
    except json.JSONDecodeError:
        return _loi("Tham số không phải JSON hợp lệ")
    except ValidationError as exc:
        return _loi("Tham số không hợp lệ", chi_tiet=[{"truong": ".".join(map(str, e["loc"])) or None, "thong_diep": e["msg"]} for e in exc.errors()])
    try:
        async with ctx.factory() as s:
            if s.get_bind().dialect.name == "postgresql":
                await s.execute(text("SET TRANSACTION READ ONLY"))  # phòng thủ nhiều lớp: công cụ không thể ghi
            ket_qua = await tool.xu_ly(s, ctx, args)
        out = json.dumps(ket_qua, default=_default, ensure_ascii=False)
    except AppError as exc:
        return _loi(exc.message)
    except Exception:  # noqa: BLE001
        log.exception("công cụ %s lỗi", ten)
        return _loi("Không truy xuất được dữ liệu, hãy thử lại hoặc thu hẹp phạm vi.")
    if len(out) > MAX_KET_QUA_KY_TU:
        return _loi("Kết quả quá lớn, hãy thu hẹp khoảng thời gian hoặc thêm bộ lọc.")
    return out

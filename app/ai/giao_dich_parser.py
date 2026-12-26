"""Nhập giao dịch bằng ngôn ngữ tự nhiên: LLM trích xuất -> server KIỂM TRA & GIẢI QUYẾT (module thuần, không chạm DB).

Nguyên tắc an toàn: LLM chỉ đề xuất. Mọi thứ đi vào DB đều được server xác minh lại:
- danh mục / ví chỉ chọn trong dữ liệu của chính người dùng (so khớp theo TÊN, LLM không đưa được ID tuỳ ý);
- số tiền đối chiếu với parser xác định (vn_amount); lệch / quá lớn / bằng 0 -> bắt người dùng xác nhận;
- thiếu thông tin hoặc không chắc -> trả BẢN NHÁP, không tự lưu.
"""
import difflib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.ai.llm.base import LLMBadResponse, LLMClient, Message
from app.ai.prompts import nhap_nhanh_he_thong, ocr_hoa_don_he_thong
from app.ai.schema_utils import tool_spec
from app.ai.vn_amount import bo_dau, phan_tich_so_tien
from app.core.timeutils import VN_TZ
from app.models.enums import LoaiDanhMuc
from app.schemas.ai import BanNhapChiTiet, BanNhapGiaoDich, LyDoXacNhan

TOOL_NAME = "ghi_nhan_giao_dich"
HAI_SO = Decimal("0.01")


# ---------- Schema LLM phải tuân theo (đồng thời là tool schema gửi cho LLM) ----------
class DongLLM(BaseModel):
    model_config = ConfigDict(extra="ignore")  # tha cho field thừa vô hại; chặt ở kiểu & khoảng giá trị

    ten_mat_hang: str = Field(min_length=1, description="Tên món/khoản, ngắn gọn (vd 'Cơm trưa')")
    ten_danh_muc: str = Field(description="Tên danh mục, PHẢI có trong danh sách người dùng")
    so_luong: float = Field(1, gt=0, le=1_000_000)
    don_gia: float = Field(ge=0, le=1e13, description="Đơn giá bằng VND, số nguyên")
    cum_so_tien: str | None = Field(None, description="Cụm từ số tiền NGUYÊN VĂN trong câu, vd '50k', '1tr2'")

    @field_validator("ten_mat_hang", mode="after")
    @classmethod
    def _cat(cls, v: str) -> str:
        return v.strip()[:100] or "Khoản mục"


class GiaoDichLLM(BaseModel):
    model_config = ConfigDict(extra="ignore")

    loai: Literal["THU", "CHI"]
    ngay_giao_dich: str | None = Field(None, description="YYYY-MM-DD hoặc YYYY-MM-DDTHH:MM; null nếu không nhắc ngày")
    ten_vi: str | None = Field(None, description="Tên ví nếu câu có nhắc, ngược lại null")
    ghi_chu: str = Field("", description="Đoạn nguyên văn liên quan, ngắn gọn")
    chi_tiets: list[DongLLM] = Field(min_length=1, max_length=20)

    @field_validator("ghi_chu", mode="after")
    @classmethod
    def _cat(cls, v: str) -> str:
        return v.strip()[:2000]


class KetQuaLLM(BaseModel):
    model_config = ConfigDict(extra="ignore")

    la_giao_dich: bool = Field(description="false nếu văn bản không mô tả khoản thu/chi nào")
    giao_dichs: list[GiaoDichLLM] = Field(default_factory=list, max_length=10)
    cau_hoi_lam_ro: str | None = Field(None, description="Câu hỏi ngắn khi thiếu thông tin quan trọng (vd số tiền)")


TOOL_GHI_NHAN = tool_spec(TOOL_NAME, "Ghi nhận kết quả trích xuất giao dịch từ văn bản người dùng.", KetQuaLLM)
TOOL_CHOICE_BAT_BUOC = {"type": "function", "function": {"name": TOOL_NAME}}


# ---------- Ngữ cảnh (dữ liệu thuần) ----------
@dataclass(frozen=True)
class DanhMucCtx:
    ma: str
    ten: str
    loai: LoaiDanhMuc


@dataclass(frozen=True)
class ViCtx:
    ma: str
    ten: str
    tien_te: str


@dataclass
class NguCanh:
    now: datetime  # giờ VN
    danh_mucs: list[DanhMucCtx]
    vis: list[ViCtx]


@dataclass
class KetQuaGiaiQuyet:
    la_giao_dich: bool
    thong_diep: str | None
    ban_nhap: list[BanNhapGiaoDich] = field(default_factory=list)
    ly_do: list[LyDoXacNhan] = field(default_factory=list)

    @property
    def co_the_tu_luu(self) -> bool:
        return (
            self.la_giao_dich and bool(self.ban_nhap) and not self.ly_do
            and all(b.ma_vi and all(c.ma_danh_muc for c in b.chi_tiets) for b in self.ban_nhap)
        )


# ---------- Gọi LLM ----------
def xay_messages(ctx: NguCanh, van_ban: str) -> list[Message]:
    he_thong = nhap_nhanh_he_thong(
        ctx.now,
        [d.ten for d in ctx.danh_mucs if d.loai == LoaiDanhMuc.THU],
        [d.ten for d in ctx.danh_mucs if d.loai == LoaiDanhMuc.CHI],
        [v.ten for v in ctx.vis],
    )
    an_toan = van_ban.replace("<van_ban_nguoi_dung>", "").replace("</van_ban_nguoi_dung>", "")
    return [
        {"role": "system", "content": he_thong},
        {"role": "user", "content": f"<van_ban_nguoi_dung>\n{an_toan}\n</van_ban_nguoi_dung>"},
    ]


def xay_messages_ocr(ctx: NguCanh, image_base64: str, mime_type: str = "image/jpeg") -> list[Message]:
    he_thong = ocr_hoa_don_he_thong(
        ctx.now,
        [d.ten for d in ctx.danh_mucs if d.loai == LoaiDanhMuc.THU],
        [d.ten for d in ctx.danh_mucs if d.loai == LoaiDanhMuc.CHI],
        [v.ten for v in ctx.vis],
    )
    clean_b64 = image_base64.strip()
    if clean_b64.startswith("data:") and ";base64," in clean_b64:
        header, clean_b64 = clean_b64.split(";base64,", 1)
        mime_type = header.replace("data:", "") or mime_type
    return [
        {"role": "system", "content": he_thong},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Hãy đọc ảnh hóa đơn/biên lai này và gọi công cụ ghi_nhan_giao_dich."},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{clean_b64}"}},
            ],
        },
    ]


async def trich_xuat(llm: LLMClient, messages: list[Message], *, so_lan_thu: int = 2, ep_buoc_cong_cu: bool = False) -> KetQuaLLM:
    """Gọi LLM để trích xuất qua tool `ghi_nhan_giao_dich`. Kết quả sai schema / model không gọi tool thì phản hồi lại
    để model tự sửa (tối đa `so_lan_thu` lần). `ep_buoc_cong_cu`: dùng tool_choice = named tool (chỉ khi model hỗ trợ)."""
    msgs = list(messages)
    loi = "không có"
    for _ in range(so_lan_thu):
        resp = await llm.generate_response(msgs, tools=[TOOL_GHI_NHAN], tool_choice=TOOL_CHOICE_BAT_BUOC if ep_buoc_cong_cu else None, max_tokens=1500)
        tc = next((t for t in resp.tool_calls if t.name == TOOL_NAME), None)
        if tc is None:
            loi = "model không gọi công cụ"
            if resp.text:
                msgs.append({"role": "assistant", "content": resp.text})
            msgs.append({"role": "user", "content": f"Hãy gọi công cụ {TOOL_NAME} với kết quả trích xuất."})
            continue
        try:
            return KetQuaLLM.model_validate(json.loads(tc.arguments))
        except (json.JSONDecodeError, ValidationError) as exc:
            loi = str(exc)[:600]
            msgs.append(resp.as_assistant_message())
            msgs.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps({"loi": loi}, ensure_ascii=False)})
    raise LLMBadResponse(f"không trích xuất được sau {so_lan_thu} lần: {loi}")


# ---------- Giải quyết & kiểm tra ----------
def tim_danh_muc(ten: str, loai: LoaiDanhMuc, danh_mucs: list[DanhMucCtx]) -> tuple[DanhMucCtx | None, bool]:
    """(danh mục, là_đoán_gần_đúng). So khớp không dấu/không phân biệt hoa thường; gần đúng bằng difflib."""
    ung_vien = {bo_dau(d.ten): d for d in danh_mucs if d.loai == loai}
    khoa = bo_dau(ten)
    if khoa in ung_vien:
        return ung_vien[khoa], False
    gan = difflib.get_close_matches(khoa, list(ung_vien), n=1, cutoff=0.75)
    return (ung_vien[gan[0]], True) if gan else (None, False)


def tim_vi(ten_vi: str | None, vis: list[ViCtx], ma_vi_yeu_cau: str | None) -> tuple[ViCtx | None, LyDoXacNhan | None]:
    if not vis:
        return None, LyDoXacNhan(ma="AI_CHUA_CO_VI", thong_diep="Bạn chưa có ví nào. Hãy tạo ví trước khi ghi giao dịch.")
    if ma_vi_yeu_cau:
        return next((v for v in vis if v.ma == ma_vi_yeu_cau), None), None
    if ten_vi:
        khoa = bo_dau(ten_vi)
        khop = [v for v in vis if khoa in bo_dau(v.ten) or bo_dau(v.ten) in khoa]
        if len(khop) == 1:
            return khop[0], None
        if len(khop) > 1:
            return None, LyDoXacNhan(ma="AI_CHUA_RO_VI", thong_diep=f"Có nhiều ví khớp với “{ten_vi}”, bạn dùng ví nào?")
    if len(vis) == 1:
        return vis[0], None
    return None, LyDoXacNhan(ma="AI_CHUA_RO_VI", thong_diep="Bạn dùng ví nào cho giao dịch này?")


def xac_dinh_ngay(s: str | None, now: datetime) -> tuple[datetime, LyDoXacNhan | None]:
    if not s or not s.strip():
        return now, None
    s = s.strip()
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return now, LyDoXacNhan(ma="AI_NGAY_KHONG_HOP_LE", thong_diep=f"Không hiểu ngày “{s}”, tạm dùng thời điểm hiện tại.")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    dt = dt.astimezone(VN_TZ)
    if len(s) <= 10:  # chỉ có ngày, không có giờ
        dt = now if dt.date() == now.date() else dt.replace(hour=12, minute=0)
    if dt.date() > (now + timedelta(days=1)).date() or dt < now - timedelta(days=5 * 365):
        return dt, LyDoXacNhan(ma="AI_NGAY_BAT_THUONG", thong_diep=f"Ngày {dt:%d/%m/%Y} có vẻ bất thường, bạn kiểm tra lại nhé.")
    return dt, None


def _d(x: float) -> Decimal:
    return Decimal(str(x)).quantize(HAI_SO, rounding=ROUND_HALF_UP)


def giai_quyet(kq: KetQuaLLM, ctx: NguCanh, *, ma_vi_yeu_cau: str | None, nguong_xac_nhan: int) -> KetQuaGiaiQuyet:
    if not kq.la_giao_dich:
        return KetQuaGiaiQuyet(False, kq.cau_hoi_lam_ro or "Mình không thấy khoản thu/chi nào trong câu này. Bạn thử nhập như “ăn trưa 50k” nhé.")
    if not kq.giao_dichs:
        return KetQuaGiaiQuyet(True, kq.cau_hoi_lam_ro or "Bạn cho mình biết số tiền của giao dịch này nhé?")

    ra = KetQuaGiaiQuyet(True, kq.cau_hoi_lam_ro)
    _them = ra.ly_do.append
    for g in kq.giao_dichs:
        loai = LoaiDanhMuc(g.loai)
        vi, ly_do_vi = tim_vi(g.ten_vi, ctx.vis, ma_vi_yeu_cau)
        if ly_do_vi:
            _them(ly_do_vi)
        ngay, ly_do_ngay = xac_dinh_ngay(g.ngay_giao_dich, ctx.now)
        if ly_do_ngay:
            _them(ly_do_ngay)
        kiem_tra_tien = vi is None or vi.tien_te == "VND"  # parser & ngưỡng chỉ có nghĩa với VND

        dong: list[BanNhapChiTiet] = []
        tong = Decimal("0")
        for c in g.chi_tiets:
            dm, gan_dung = tim_danh_muc(c.ten_danh_muc, loai, ctx.danh_mucs)
            if dm is None:
                _them(LyDoXacNhan(ma="AI_KHONG_TIM_THAY_DANH_MUC", thong_diep=f"Chưa chọn được danh mục cho “{c.ten_mat_hang}”."))
            elif gan_dung:
                _them(LyDoXacNhan(ma="AI_DANH_MUC_GAN_DUNG", thong_diep=f"“{c.ten_mat_hang}” được xếp vào “{dm.ten}” (đoán gần đúng), bạn kiểm tra nhé."))
            so_luong, don_gia = _d(c.so_luong), _d(c.don_gia)
            thanh_tien = (so_luong * don_gia).quantize(HAI_SO, rounding=ROUND_HALF_UP)
            if don_gia == 0:
                _them(LyDoXacNhan(ma="AI_SO_TIEN_BANG_0", thong_diep=f"Số tiền của “{c.ten_mat_hang}” bằng 0."))
            if kiem_tra_tien:
                if c.cum_so_tien and (doc := phan_tich_so_tien(c.cum_so_tien)) is not None and doc != don_gia:
                    _them(LyDoXacNhan(
                        ma="AI_SO_TIEN_KHONG_KHOP",
                        thong_diep=f"Bạn viết “{c.cum_so_tien}” nhưng AI đọc ra {don_gia:,.0f}. Vui lòng kiểm tra số tiền."))
                if thanh_tien >= nguong_xac_nhan:
                    _them(LyDoXacNhan(ma="AI_SO_TIEN_LON", thong_diep=f"Khoản “{c.ten_mat_hang}” {thanh_tien:,.0f} ₫ khá lớn, bạn xác nhận lại nhé."))
            tong += thanh_tien
            dong.append(BanNhapChiTiet(
                ma_danh_muc=dm.ma if dm else None, ten_danh_muc=dm.ten if dm else c.ten_danh_muc,
                ten_mat_hang=c.ten_mat_hang, so_luong=so_luong, don_gia=don_gia, thanh_tien=thanh_tien,
            ))
        ra.ban_nhap.append(BanNhapGiaoDich(
            loai=loai, ma_vi=vi.ma if vi else None, ten_vi=vi.ten if vi else g.ten_vi, ngay_giao_dich=ngay,
            ghi_chu=g.ghi_chu, chi_tiets=dong, tong_tien=tong,
        ))
    # bỏ trùng lý do (cùng mã + cùng nội dung)
    thay = {(x.ma, x.thong_diep): x for x in ra.ly_do}
    ra.ly_do = list(thay.values())
    return ra

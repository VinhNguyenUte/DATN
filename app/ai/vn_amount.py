"""Phân tích cụm số tiền tiếng Việt -> Decimal (VND), HOÀN TOÀN xác định, không dùng LLM.

Dùng để kiểm tra chéo kết quả của LLM: LLM trích `cum_so_tien` (vd "1tr2") và `don_gia` (vd 1200000);
nếu parser này đọc ra số khác -> nghi LLM sai bậc độ lớn -> bắt người dùng xác nhận thay vì tự lưu.
Trả về None khi không chắc (không đoán) -> khi đó bỏ qua bước kiểm tra chéo.

Hỗ trợ:  50k · 50.000 · 50,000đ · 1tr2 · 1,5tr · 1.5 triệu · 2 củ · 3 lít · 500 ngàn · nửa triệu
         2 triệu rưỡi · 1tỷ2 · 2k5  (chữ số sau đơn vị = phần thập phân của đơn vị: 1tr250 = 1.250.000)
"""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

_DON_VI = {
    "k": 1_000, "nghin": 1_000, "ngan": 1_000, "ng": 1_000,
    "tr": 1_000_000, "trieu": 1_000_000, "cu": 1_000_000,
    "lit": 100_000,  # tiếng lóng: 1 lít = 100 nghìn
    "ty": 1_000_000_000, "ti": 1_000_000_000,
}
_DON_VI_RE = "|".join(sorted(_DON_VI, key=len, reverse=True))
_SO = r"\d+(?:[.,]\d+)?"

_RE_THUAN = re.compile(r"^\d{1,3}(?:[.,]\d{3})+$|^\d+$")                       # 50000 · 50.000 · 1,500,000
_RE_DON_VI = re.compile(rf"^({_SO})\s*({_DON_VI_RE})(?:\s*(\d+))?$")           # 50k · 1,5tr · 1tr2 · 1tr250
_RE_RUOI = re.compile(rf"^({_SO})\s*({_DON_VI_RE})\s*ruoi$")                   # 2 triệu rưỡi
_RE_NUA = re.compile(rf"^nua\s*({_DON_VI_RE})$")                               # nửa triệu


def bo_dau(s: str) -> str:
    s = unicodedata.normalize("NFD", s.casefold().replace("đ", "d"))
    return unicodedata.normalize("NFC", "".join(c for c in s if unicodedata.category(c) != "Mn"))


def _chuan(s: str) -> str:
    s = bo_dau(s).strip()
    s = re.sub(r"(?<=[\dkrmyilutcgn])\s*(?:vnd|vn|d)$", "", s)  # đuôi tiền tệ: 50k đ · 50.000d · 50k vnd
    return re.sub(r"\s+", " ", s.replace("₫", "")).strip()


def _so(text: str) -> Decimal:
    return Decimal(text.replace(",", "."))


def phan_tich_so_tien(cum_tu: str) -> Decimal | None:
    try:
        s = _chuan(cum_tu)
        if _RE_THUAN.match(s):
            return Decimal(re.sub(r"[.,]", "", s))
        if m := _RE_RUOI.match(s):
            return (_so(m[1]) + Decimal("0.5")) * _DON_VI[m[2]]
        if m := _RE_NUA.match(s):
            return Decimal("0.5") * _DON_VI[m[1]]
        if m := _RE_DON_VI.match(s):
            co_so, don_vi, duoi = m[1], m[2], m[3]
            if duoi is not None:
                if re.search(r"[.,]", co_so):
                    return None  # "1,5tr2": mơ hồ -> không đoán
                co_so = f"{co_so}.{duoi}"
            return _so(co_so) * _DON_VI[don_vi]
    except (InvalidOperation, KeyError):
        pass
    return None

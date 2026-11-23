from datetime import date, datetime, time, timedelta, timezone

# Việt Nam không có DST nên dùng offset cố định, không cần tzdata.
VN_TZ = timezone(timedelta(hours=7), name="ICT")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def now_vn() -> datetime:
    return datetime.now(VN_TZ)


def ensure_aware(dt: datetime) -> datetime:
    """Datetime không kèm timezone được hiểu là giờ Việt Nam (UTC+7)."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=VN_TZ)


def to_utc(dt: datetime) -> datetime:
    """Chuẩn hoá về UTC trước khi ghi DB. Naive = giờ VN."""
    return ensure_aware(dt).astimezone(timezone.utc)


def to_vn(dt: datetime) -> datetime:
    """Đọc từ DB về giờ VN. Datetime naive (SQLite) được hiểu là UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(VN_TZ)


def khoang_ngay_utc(tu_ngay: date, den_ngay: date) -> tuple[datetime, datetime]:
    """[tu_ngay 00:00 VN, den_ngay+1 00:00 VN) quy ra UTC -> dùng `>= start AND < end`.
    Ranh giới ngày/tháng luôn tính theo giờ Việt Nam, không phải UTC."""
    bat_dau = datetime.combine(tu_ngay, time.min, tzinfo=VN_TZ)
    ket_thuc = datetime.combine(den_ngay + timedelta(days=1), time.min, tzinfo=VN_TZ)
    return bat_dau.astimezone(timezone.utc), ket_thuc.astimezone(timezone.utc)

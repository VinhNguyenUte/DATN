import uuid
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.timeutils import utc_now

# Đặt tên constraint/index nhất quán -> Alembic autogenerate & drop constraint ổn định.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(AsyncAttrs, DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def new_uuid() -> str:
    """Khoá chính VARCHAR(36) theo ERD -> UUID v4 dạng chuỗi."""
    return str(uuid.uuid4())


class TimestampMixin:
    """Cột NgayTao. Default phía Python (không phải now() của PostgreSQL) vì now() trả về
    thời điểm bắt đầu transaction: tin nhắn user và AI lưu cùng transaction sẽ trùng timestamp
    và không sắp xếp được thứ tự hội thoại."""

    ngay_tao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )

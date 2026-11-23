"""Tạo toàn bộ bảng (chỉ dùng cho DEV/test nhanh). Production: dùng Alembic migration (Phần 2).

    python -m scripts.init_db
"""
import asyncio

import app.models  # noqa: F401  (đăng ký toàn bộ model vào metadata)
from app.db.base import Base
from app.db.session import engine


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print("Đã tạo", len(Base.metadata.tables), "bảng.")


if __name__ == "__main__":
    asyncio.run(main())

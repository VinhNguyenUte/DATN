from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

settings = get_settings()

engine = create_async_engine(settings.DATABASE_URL, echo=settings.DB_ECHO, pool_pre_ping=True)

# expire_on_commit=False: tránh lazy-load ngầm sau commit (không hợp với async).
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency. Commit do service/endpoint chủ động gọi."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Dependency cho các endpoint streaming/AI: tự mở session NGẮN quanh từng thao tác DB,
    không giữ kết nối DB suốt lúc chờ LLM (có thể mất hàng chục giây). Test ghi đè hàm này."""
    return AsyncSessionLocal

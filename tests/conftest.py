"""Fixtures dùng chung.

Mặc định chạy trên SQLite in-memory (nhanh, không cần cài gì).
Chạy trên PostgreSQL thật:
    TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/finance_test pytest
"""
import os
import secrets

# PHẢI đặt trước khi import app.* (Settings đọc env lúc import)
os.environ["SECRET_KEY"] = "test-" + secrets.token_urlsafe(40)  # luôn ghi đè: test khép kín
os.environ["BCRYPT_ROUNDS"] = "4"  # hash nhanh cho test
TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ["DATABASE_URL"] = TEST_DB_URL

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402
from app.db.session import get_db, get_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402

LA_SQLITE = TEST_DB_URL.startswith("sqlite")
LA_POSTGRES = TEST_DB_URL.startswith("postgresql")
MAT_KHAU = "Matkhau123"


@pytest_asyncio.fixture
async def engine():
    kwargs = {} if LA_SQLITE else {"poolclass": NullPool}
    eng = create_async_engine(TEST_DB_URL, **kwargs)
    if LA_SQLITE:

        @event.listens_for(eng.sync_engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest_asyncio.fixture
async def session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture(autouse=True)
async def _reset_rate_limit():
    from app.ai.rate_limit import limiter

    limiter.reset()
    yield


@pytest_asyncio.fixture
async def app_instance(session_factory):
    app = create_app()

    async def _get_db():
        async with session_factory() as s:
            try:
                yield s
            except Exception:
                await s.rollback()
                raise

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    return app


@pytest_asyncio.fixture
async def client(app_instance):
    async with AsyncClient(transport=ASGITransport(app=app_instance), base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def llm(app_instance):
    """LLM giả đã gắn vào app. Test nạp kịch bản: llm.script.extend([...])."""
    from app.ai.llm.factory import get_llm_client
    from tests.fakes import ScriptedLLM

    fake = ScriptedLLM()
    app_instance.dependency_overrides[get_llm_client] = lambda: fake
    return fake


class Nguoi:
    """Một người dùng đã đăng nhập + các helper gọi API."""

    def __init__(self, client: AsyncClient, email: str, headers: dict, user: dict):
        self.client, self.email, self.headers, self.user = client, email, headers, user

    async def req(self, method: str, url: str, **kw):
        return await self.client.request(method, f"/api/v1{url}", headers=self.headers, **kw)

    async def get(self, url, **kw): return await self.req("GET", url, **kw)
    async def post(self, url, json=None, **kw): return await self.req("POST", url, json=json, **kw)
    async def patch(self, url, json=None, **kw): return await self.req("PATCH", url, json=json, **kw)
    async def delete(self, url, **kw): return await self.req("DELETE", url, **kw)

    async def danh_muc(self, ten: str) -> str:
        """id danh mục theo tên (trong bộ mặc định)."""
        r = await self.get("/danh-muc", params={"tu_khoa": ten})
        return next(d["ma_danh_muc"] for d in r.json() if d["ten"] == ten)

    async def tao_vi(self, ten="Ví chính", so_du="1000000", loai="NGANHANG", tien_te="VND") -> dict:
        r = await self.post("/tai-khoan", {"ten": ten, "loai": loai, "so_du": so_du, "tien_te": tien_te})
        assert r.status_code == 201, r.text
        return r.json()

    async def so_du(self, ma_vi: str) -> str:
        return (await self.get(f"/tai-khoan/{ma_vi}")).json()["so_du"]

    async def tao_gd(self, ma_vi, dong, ngay=None, ghi_chu="") -> dict:
        body = {"ma_vi": ma_vi, "ghi_chu": ghi_chu, "chi_tiets": dong}
        if ngay:
            body["ngay_giao_dich"] = ngay
        r = await self.post("/giao-dich", body)
        assert r.status_code == 201, r.text
        return r.json()


async def dang_ky(client: AsyncClient, email: str = "an@example.com", ho_ten: str = "Nguyễn An") -> Nguoi:
    r = await client.post("/api/v1/auth/dang-ky", json={"email": email, "mat_khau": MAT_KHAU, "ho_ten": ho_ten})
    assert r.status_code == 201, r.text
    r2 = await client.post("/api/v1/auth/dang-nhap", json={"email": email, "mat_khau": MAT_KHAU})
    assert r2.status_code == 200, r2.text
    return Nguoi(client, email, {"Authorization": f"Bearer {r2.json()['access_token']}"}, r.json())


@pytest_asyncio.fixture
async def an(client) -> Nguoi:
    return await dang_ky(client, "an@example.com")


@pytest_asyncio.fixture
async def binh(client) -> Nguoi:
    return await dang_ky(client, "binh@example.com", "Trần Bình")


def dong(ma_danh_muc, ten="Món", don_gia="50000", so_luong="1") -> dict:
    return {"ma_danh_muc": ma_danh_muc, "ten_mat_hang": ten, "don_gia": don_gia, "so_luong": so_luong}


@pytest_asyncio.fixture
async def admin(client, session_factory) -> Nguoi:
    from sqlalchemy import select

    from app.models import NguoiDung
    from app.models.enums import VaiTro

    u = await dang_ky(client, "admin@example.com", "Quản Trị")
    async with session_factory() as s:
        row = await s.scalar(select(NguoiDung).where(NguoiDung.email == u.email))
        row.vai_tro = VaiTro.QUANTRIVIEN
        await s.commit()
    return u

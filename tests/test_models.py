"""Smoke test cho ORM: tạo bảng, quan hệ, cascade, constraint. Chạy trên SQLite in-memory (không cần PostgreSQL)."""
import asyncio
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import configure_mappers, selectinload

from app.db.base import Base
from app.models import (
    ChiTietGiaoDich, ChiTietTietKiem, DanhMuc, GiaoDich, LichSuTuongTacAI, MucTieuTietKiem, NganSach,
    NguoiDung, PhienHoiThoai, TaiKhoanNganHang,
)
from app.models.enums import LoaiDanhMuc, LoaiTaiKhoan, NguoiGui


@asynccontextmanager
async def make_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def _fk_on(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


async def seed(session):
    user = NguoiDung(email="a@example.com", mat_khau_ma_hoa="x", ho_ten="An")
    vi = TaiKhoanNganHang(nguoi_dung=user, ten="Vietcombank", loai=LoaiTaiKhoan.NGANHANG, so_du=Decimal("1000000"))
    dm = DanhMuc(nguoi_dung=user, ten="Ăn uống", loai=LoaiDanhMuc.CHI)
    session.add_all([user, vi, dm])
    await session.flush()
    return user, vi, dm


def run(coro):
    asyncio.run(coro)


def test_12_tables_and_mappers():
    configure_mappers()
    assert len(Base.metadata.tables) == 12


def test_giao_dich_thanh_tien_va_tong_tien():
    async def main():
        async with make_session() as s:
            user, vi, dm = await seed(s)
            gd = GiaoDich(
                nguoi_dung=user, vi=vi, ghi_chu="Đi chợ",
                chi_tiets=[
                    ChiTietGiaoDich(danh_muc=dm, ten_mat_hang="Rau", so_luong=Decimal("2"), don_gia=Decimal("25000")),
                    ChiTietGiaoDich(danh_muc=dm, ten_mat_hang="Thịt", so_luong=Decimal("1.5"), don_gia=Decimal("10000.50")),
                ],
            )
            s.add(gd)
            await s.commit()

            row = (await s.execute(select(GiaoDich).options(selectinload(GiaoDich.chi_tiets)))).scalar_one()
            assert [c.thanh_tien for c in row.chi_tiets] == [Decimal("50000.00"), Decimal("15000.75")]
            assert row.tong_tien == Decimal("65000.75")
    run(main())


def test_client_khong_the_gui_sai_thanh_tien():
    async def main():
        async with make_session() as s:
            user, vi, dm = await seed(s)
            ct = ChiTietGiaoDich(danh_muc=dm, ten_mat_hang="Cà phê", so_luong=Decimal("1"),
                                 don_gia=Decimal("30000"), thanh_tien=Decimal("1"))  # cố tình sai
            s.add(GiaoDich(nguoi_dung=user, vi=vi, chi_tiets=[ct]))
            await s.commit()
            assert ct.thanh_tien == Decimal("30000.00")
    run(main())


def test_email_unique():
    async def main():
        async with make_session() as s:
            s.add_all([NguoiDung(email="a@example.com", mat_khau_ma_hoa="x", ho_ten="A"),
                       NguoiDung(email="a@example.com", mat_khau_ma_hoa="y", ho_ten="B")])
            with pytest.raises(IntegrityError):
                await s.commit()
    run(main())


def test_enum_khong_hop_le_bi_chan():
    async def main():
        async with make_session() as s:
            s.add(NguoiDung(email="b@example.com", mat_khau_ma_hoa="x", ho_ten="B", vai_tro="HACKER"))
            with pytest.raises(Exception):
                await s.commit()
    run(main())


def test_check_constraints():
    async def main():
        async with make_session() as s:
            user, vi, dm = await seed(s)
            s.add(NganSach(nguoi_dung=user, danh_muc=dm, gioi_han_ngan_sach=Decimal("1000"),
                           ngay_bat_dau=date(2026, 10, 31), ngay_ket_thuc=date(2026, 10, 1)))
            with pytest.raises(IntegrityError):
                await s.commit()
    run(main())


def test_danh_muc_trung_ten_loai_bi_chan():
    async def main():
        async with make_session() as s:
            user, _, _ = await seed(s)
            s.add(DanhMuc(nguoi_dung=user, ten="Ăn uống", loai=LoaiDanhMuc.CHI))
            with pytest.raises(IntegrityError):
                await s.commit()
    run(main())


def test_xoa_vi_con_giao_dich_bi_chan_nhung_xoa_user_cascade_het():
    async def main():
        async with make_session() as s:
            user, vi, dm = await seed(s)
            user_id = user.ma_nguoi_dung  # lưu trước: rollback() sẽ expire object, async không lazy-load được
            s.add(GiaoDich(nguoi_dung=user, vi=vi, chi_tiets=[
                ChiTietGiaoDich(danh_muc=dm, ten_mat_hang="Phở", don_gia=Decimal("50000"))]))
            muc_tieu = MucTieuTietKiem(nguoi_dung=user, tieu_de="Mua xe", so_tien_muc_tieu=Decimal("1000"),
                                       ngay_muc_tieu=date(2027, 1, 1))
            muc_tieu.chi_tiets.append(ChiTietTietKiem(vi=vi, so_tien=Decimal("100")))
            phien = PhienHoiThoai(nguoi_dung=user)
            phien.tin_nhans.append(LichSuTuongTacAI(nguoi_gui=NguoiGui.NGUOIDUNG, noi_dung="hi"))
            s.add_all([muc_tieu, phien])
            await s.commit()

            # 1) Xoá riêng ví khi còn giao dịch -> DB chặn
            await s.delete(vi)
            with pytest.raises(IntegrityError):
                await s.commit()
            await s.rollback()

            # 2) Xoá user -> DB cascade toàn bộ dữ liệu liên quan
            await s.delete(await s.get(NguoiDung, user_id))
            await s.commit()
            for model in (TaiKhoanNganHang, DanhMuc, GiaoDich, ChiTietGiaoDich, MucTieuTietKiem,
                          ChiTietTietKiem, PhienHoiThoai, LichSuTuongTacAI):
                assert (await s.execute(select(func.count()).select_from(model))).scalar_one() == 0, model
    run(main())


def test_tin_nhan_giu_dung_thu_tu():
    async def main():
        async with make_session() as s:
            user, _, _ = await seed(s)
            phien = PhienHoiThoai(nguoi_dung=user, tieu_de="Chat")
            for i in range(5):
                phien.tin_nhans.append(LichSuTuongTacAI(
                    nguoi_gui=NguoiGui.NGUOIDUNG if i % 2 == 0 else NguoiGui.TROLYTHONGMINH, noi_dung=str(i)))
            s.add(phien)
            await s.commit()
            p = (await s.execute(select(PhienHoiThoai).options(selectinload(PhienHoiThoai.tin_nhans)))).scalar_one()
            assert [m.noi_dung for m in p.tin_nhans] == ["0", "1", "2", "3", "4"]
    run(main())

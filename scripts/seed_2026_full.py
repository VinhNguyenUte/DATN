"""Script thêm dữ liệu giao dịch đầy đủ 12 tháng năm 2026 (mỗi tháng >= 30 chi tiêu, >= 1 thu nhập).

Thực thi:
    python -m scripts.seed_2026_full --email valtriek99@gmail.com
"""
import argparse
import asyncio
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.db.session import AsyncSessionLocal, engine
from app.models import (
    ChiTietGiaoDich,
    DanhMuc,
    GiaoDich,
    NganSach,
    NguoiDung,
    TaiKhoanNganHang,
)
from app.models.enums import LoaiDanhMuc, LoaiTaiKhoan
from app.models.giao_dich import tinh_thanh_tien
from app.services.danh_muc_service import tao_danh_muc_mac_dinh

EXPENSE_TEMPLATES = [
    ("Ăn sáng phở bò", "Phở bò tái chín", "Ăn uống", (40000, 65000)),
    ("Cà phê sáng", "Cà phê sữa đá", "Ăn uống", (25000, 55000)),
    ("Cơm trưa văn phòng", "Cơm tấm sườn bì chả", "Ăn uống", (45000, 75000)),
    ("Trà sữa buổi chiều", "Trà đào cam sả", "Ăn uống", (45000, 70000)),
    ("Siêu thị thực phẩm", "Thịt cá rau củ tuần", "Ăn uống", (250000, 850000)),
    ("Ăn tối cùng bạn bè", "Lẩu nướng cuối tuần", "Ăn uống", (300000, 900000)),
    ("Bún chả ăn trưa", "Bún chả Hà Nội", "Ăn uống", (45000, 65000)),
    ("Đổ xăng xe máy", "Xăng RON 95", "Di chuyển", (70000, 120000)),
    ("Đặt xe Grab đi làm", "GrabBike / GrabCar", "Di chuyển", (35000, 150000)),
    ("Gửi xe tháng", "Phí gửi xe", "Di chuyển", (100000, 150000)),
    ("Mua sắm Shopee", "Đồ dùng cá nhân", "Mua sắm", (120000, 650000)),
    ("Mua sách & văn phòng phẩm", "Sách kỹ năng", "Mua sắm", (150000, 400000)),
    ("Tiền điện sinh hoạt", "Hóa đơn điện EVN", "Hóa đơn & tiện ích", (500000, 1200000)),
    ("Tiền nước & Internet", "Cước Internet + nước", "Hóa đơn & tiện ích", (250000, 450000)),
    ("Tiền thuê nhà", "Thuê căn hộ tháng", "Nhà ở", (3500000, 4500000)),
    ("Xem phim CGV", "Vé xem phim & bắp nước", "Giải trí", (150000, 350000)),
    ("Gói Spotify / Netflix", "Dịch vụ giải trí tháng", "Giải trí", (120000, 260000)),
    ("Chi tiêu lặt vặt", "Nước uống & đồ dùng nhỏ", "Chi tiêu khác", (20000, 100000)),
]


async def seed_2026(target_email: str) -> None:
    rng = random.Random(2026)
    email = target_email.strip().lower()

    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(NguoiDung).where(NguoiDung.email == email))
        if not user:
            raise RuntimeError(f"Không tìm thấy tài khoản {email} trong database.")

        uid = user.ma_nguoi_dung

        wallets = (
            await session.scalars(
                select(TaiKhoanNganHang).where(TaiKhoanNganHang.ma_nguoi_dung == uid)
            )
        ).all()
        if not wallets:
            default_wallet = TaiKhoanNganHang(
                ma_nguoi_dung=uid,
                ten_tai_khoan="Ví chính",
                loai_tai_khoan=LoaiTaiKhoan.NGANHANG,
                so_du=Decimal("50000000"),
                don_vi_tien_te="VND",
            )
            session.add(default_wallet)
            await session.flush()
            wallets = [default_wallet]

        cats = (
            await session.scalars(select(DanhMuc).where(DanhMuc.ma_nguoi_dung == uid))
        ).all()
        if not cats:
            session.add_all(tao_danh_muc_mac_dinh(uid))
            await session.flush()
            cats = (
                await session.scalars(select(DanhMuc).where(DanhMuc.ma_nguoi_dung == uid))
            ).all()

        cat_by_name = {c.ten: c for c in cats}
        expense_cats = [c for c in cats if c.loai == LoaiDanhMuc.CHI]
        income_cats = [c for c in cats if c.loai == LoaiDanhMuc.THU]

        if not expense_cats or not income_cats:
            raise RuntimeError("Thiếu danh mục THU hoặc CHI cho tài khoản này.")

        salary_cat = cat_by_name.get("Lương") or income_cats[0]
        bonus_cat = cat_by_name.get("Thưởng") or income_cats[0]

        budget_defaults = {
            "Ăn uống": Decimal("5500000"),
            "Nhà ở": Decimal("4500000"),
            "Mua sắm": Decimal("2500000"),
            "Di chuyển": Decimal("2000000"),
            "Hóa đơn & tiện ích": Decimal("2000000"),
            "Giải trí": Decimal("1500000"),
            "Sức khỏe": Decimal("1500000"),
            "Giáo dục": Decimal("2000000"),
            "Chi tiêu khác": Decimal("1000000"),
        }

        total_budgets = 0
        total_created = 0

        for month in range(1, 13):
            ngay_bat_dau = date(2026, month, 1)
            ngay_ket_thuc = (
                date(2026, 12, 31)
                if month == 12
                else date(2026, month + 1, 1) - timedelta(days=1)
            )
            for cat in expense_cats:
                existing_budget = await session.scalar(
                    select(NganSach).where(
                        NganSach.ma_nguoi_dung == uid,
                        NganSach.ma_danh_muc == cat.ma_danh_muc,
                        NganSach.ngay_bat_dau == ngay_bat_dau,
                    )
                )
                if not existing_budget:
                    session.add(
                        NganSach(
                            ma_nguoi_dung=uid,
                            ma_danh_muc=cat.ma_danh_muc,
                            gioi_han_ngan_sach=budget_defaults.get(
                                cat.ten, Decimal("2000000")
                            ),
                            ngay_bat_dau=ngay_bat_dau,
                            ngay_ket_thuc=ngay_ket_thuc,
                        )
                    )
                    total_budgets += 1
            # 2 giao dịch thu nhập mỗi tháng (>= 1 lần thu nhập)
            income_entries = [
                (
                    datetime(2026, month, 5, 9, 0, tzinfo=timezone.utc),
                    wallets[0].ma_vi,
                    f"Lương tháng {month}/2026",
                    salary_cat.ma_danh_muc,
                    f"Lương chính thức tháng {month}/2026",
                    Decimal(str(rng.choice([25000000, 28000000, 30000000, 32000000]))),
                ),
                (
                    datetime(2026, month, 18, 14, 30, tzinfo=timezone.utc),
                    wallets[0].ma_vi,
                    f"Thu nhập phụ / Thưởng tháng {month}/2026",
                    bonus_cat.ma_danh_muc,
                    f"Thưởng dự án tháng {month}/2026",
                    Decimal(str(rng.randrange(2000000, 6500000, 500000))),
                ),
            ]

            for dt, vi_id, note, cat_id, item_name, amount in income_entries:
                gd = GiaoDich(
                    ma_nguoi_dung=uid,
                    ma_vi=vi_id,
                    ngay_giao_dich=dt,
                    ghi_chu=note,
                )
                session.add(gd)
                await session.flush()
                session.add(
                    ChiTietGiaoDich(
                        ma_giao_dich=gd.ma_giao_dich,
                        ma_danh_muc=cat_id,
                        ten_mat_hang=item_name,
                        so_luong=Decimal("1"),
                        don_gia=amount,
                        thanh_tien=tinh_thanh_tien(Decimal("1"), amount),
                    )
                )
                total_created += 1

            # 30 giao dịch chi tiêu mỗi tháng (>= 30 lần chi tiêu)
            for i in range(30):
                day = (i % 28) + 1
                hour = rng.randint(7, 21)
                minute = rng.choice([0, 15, 30, 45])
                dt = datetime(2026, month, day, hour, minute, tzinfo=timezone.utc)

                note_tpl, item_tpl, cat_name, (min_p, max_p) = EXPENSE_TEMPLATES[
                    i % len(EXPENSE_TEMPLATES)
                ]
                cat = cat_by_name.get(cat_name) or rng.choice(expense_cats)
                wallet = rng.choice(wallets)
                amount = Decimal(str(rng.randrange(min_p, max_p + 1, 5000)))

                gd = GiaoDich(
                    ma_nguoi_dung=uid,
                    ma_vi=wallet.ma_vi,
                    ngay_giao_dich=dt,
                    ghi_chu=f"{note_tpl} (T{month}/2026)",
                )
                session.add(gd)
                await session.flush()
                session.add(
                    ChiTietGiaoDich(
                        ma_giao_dich=gd.ma_giao_dich,
                        ma_danh_muc=cat.ma_danh_muc,
                        ten_mat_hang=item_tpl,
                        so_luong=Decimal("1"),
                        don_gia=amount,
                        thanh_tien=tinh_thanh_tien(Decimal("1"), amount),
                    )
                )
                total_created += 1

        await session.commit()
        print(
            f"HOAN TAT: Da them {total_created} giao dich (24 thu nhap + 360 chi tieu) "
            f"va {total_budgets} han muc ngan sach cho {email} tu thang 1 den thang 12 nam 2026."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed giao dịch năm 2026")
    parser.add_argument("--email", default="valtriek99@gmail.com", help="Email tài khoản")
    args = parser.parse_args()

    async def runner() -> None:
        await seed_2026(args.email)
        await engine.dispose()

    asyncio.run(runner())


if __name__ == "__main__":
    main()

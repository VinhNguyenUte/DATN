"""Script nạp dữ liệu mẫu (Seed Database) phong phú cho Personal Finance AI.

Thực thi:
    python -m scripts.seed_db
"""
import argparse
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, select

from app.core.security import hash_password
from app.db.session import AsyncSessionLocal, engine
from app.models import (
    AIPhanTich,
    ChiTietGiaoDich,
    ChiTietTietKiem,
    DanhMuc,
    GiaoDich,
    LichSuTuongTacAI,
    MucTieuTietKiem,
    NganSach,
    NguoiDung,
    PhienHoiThoai,
    TaiKhoanNganHang,
    ThongBao,
)
from app.models.enums import (
    LoaiDanhMuc,
    LoaiPhanTich,
    LoaiTaiKhoan,
    LoaiThongBao,
    NguoiGui,
    TrangThaiDanhMuc,
    TrangThaiMucTieu,
    TrangThaiNguoiDung,
    VaiTro,
)
from app.models.giao_dich import tinh_thanh_tien
from app.services.danh_muc_service import tao_danh_muc_mac_dinh


async def seed(target_email: str = "user@finai.vn") -> None:
    now = datetime.now(timezone.utc)
    today = now.date()

    async with AsyncSessionLocal() as session:
        print(f"--- Bắt đầu dọn dẹp và khởi tạo dữ liệu mẫu cho {target_email} ---")

        # 1. Tạo hoặc cập nhật người dùng ADMIN
        admin_email = "admin@finai.vn"
        admin = await session.scalar(select(NguoiDung).where(NguoiDung.email == admin_email))
        if not admin:
            admin = NguoiDung(
                email=admin_email,
                ho_ten="Quản Trị Viên FinAI",
                mat_khau_ma_hoa=hash_password("123456"),
                vai_tro=VaiTro.QUANTRIVIEN,
                trang_thai=TrangThaiNguoiDung.HOATDONG,
            )
            session.add(admin)
            await session.flush()
            session.add_all(tao_danh_muc_mac_dinh(admin.ma_nguoi_dung))
            print(f"-> Đã tạo Admin: {admin_email} (Mật khẩu: 123456)")
        else:
            admin.vai_tro = VaiTro.QUANTRIVIEN
            print(f"-> Đã giữ nguyên Admin: {admin_email}")

        # 2. Tìm hoặc tạo người dùng mục tiêu
        user_email = target_email.strip().lower()
        user = await session.scalar(select(NguoiDung).where(NguoiDung.email == user_email))
        if not user:
            user = NguoiDung(
                email=user_email,
                ho_ten="Nguyễn Nhật Minh" if user_email == "user@finai.vn" else user_email.split("@")[0],
                mat_khau_ma_hoa=hash_password("123456"),
                vai_tro=VaiTro.NGUOIDUNG,
                trang_thai=TrangThaiNguoiDung.HOATDONG,
            )
            session.add(user)
            await session.flush()
            session.add_all(tao_danh_muc_mac_dinh(user.ma_nguoi_dung))
            print(f"-> Đã tạo User: {user_email} (Mật khẩu: 123456)")
        else:
            # Nếu user chưa có danh mục mặc định thì bổ sung
            has_cat = await session.scalar(select(DanhMuc.ma_danh_muc).where(DanhMuc.ma_nguoi_dung == user.ma_nguoi_dung))
            if not has_cat:
                session.add_all(tao_danh_muc_mac_dinh(user.ma_nguoi_dung))
                await session.flush()
            print(f"-> Đã tìm thấy User: {user_email} ({user.ho_ten})")

        uid = user.ma_nguoi_dung

        # Xóa dữ liệu nghiệp vụ cũ của user để nạp mới đồng bộ
        await session.execute(delete(ThongBao).where(ThongBao.ma_nguoi_dung == uid))
        await session.execute(delete(AIPhanTich).where(AIPhanTich.ma_nguoi_dung == uid))
        await session.execute(delete(PhienHoiThoai).where(PhienHoiThoai.ma_nguoi_dung == uid))
        await session.execute(delete(MucTieuTietKiem).where(MucTieuTietKiem.ma_nguoi_dung == uid))
        await session.execute(delete(NganSach).where(NganSach.ma_nguoi_dung == uid))
        await session.execute(delete(GiaoDich).where(GiaoDich.ma_nguoi_dung == uid))
        await session.execute(delete(TaiKhoanNganHang).where(TaiKhoanNganHang.ma_nguoi_dung == uid))
        await session.flush()

        # 3. Tạo các Ví / Nguồn tiền
        vi_vcb = TaiKhoanNganHang(
            ma_nguoi_dung=uid,
            ten="Vietcombank Digibank",
            loai=LoaiTaiKhoan.NGANHANG,
            so_du=Decimal("52400000"),
            tien_te="VND",
        )
        vi_tcb = TaiKhoanNganHang(
            ma_nguoi_dung=uid,
            ten="Techcombank i-Bank",
            loai=LoaiTaiKhoan.NGANHANG,
            so_du=Decimal("18650000"),
            tien_te="VND",
        )
        vi_momo = TaiKhoanNganHang(
            ma_nguoi_dung=uid,
            ten="Ví MoMo",
            loai=LoaiTaiKhoan.VIDIENTU,
            so_du=Decimal("4200000"),
            tien_te="VND",
        )
        vi_the = TaiKhoanNganHang(
            ma_nguoi_dung=uid,
            ten="Thẻ Tín Dụng VPBank",
            loai=LoaiTaiKhoan.THETINDUNG,
            so_du=Decimal("15000000"),
            tien_te="VND",
        )
        vi_tienmat = TaiKhoanNganHang(
            ma_nguoi_dung=uid,
            ten="Tiền Mặt Cầm Tay",
            loai=LoaiTaiKhoan.NGANHANG,
            so_du=Decimal("1200000"),
            tien_te="VND",
        )
        session.add_all([vi_vcb, vi_tcb, vi_momo, vi_the, vi_tienmat])
        await session.flush()
        print("-> Đã tạo 5 nguồn tiền (Ví VCB, TCB, MoMo, Thẻ tín dụng, Tiền mặt).")

        # 4. Lấy danh mục của user (hoặc thêm nếu thiếu)
        existing_cats = (
            await session.scalars(select(DanhMuc).where(DanhMuc.ma_nguoi_dung == uid))
        ).all()
        cat_map = {c.ten: c for c in existing_cats}

        # Bổ sung một số danh mục chờ duyệt để kiểm thử Admin Portal
        pending_cats = [
            DanhMuc(
                ma_nguoi_dung=uid,
                ten="Đầu tư Tiền số & Crypto",
                loai=LoaiDanhMuc.CHI,
                bieu_tuong="logo-bitcoin",
                trang_thai=TrangThaiDanhMuc.CHUADUYET,
            ),
            DanhMuc(
                ma_nguoi_dung=uid,
                ten="Thu nhập Tiếp thị Liên kết (Affiliate)",
                loai=LoaiDanhMuc.THU,
                bieu_tuong="share-social-outline",
                trang_thai=TrangThaiDanhMuc.CHUADUYET,
            ),
            DanhMuc(
                ma_nguoi_dung=uid,
                ten="Chăm sóc Thú cưng (Pet Care)",
                loai=LoaiDanhMuc.CHI,
                bieu_tuong="paw-outline",
                trang_thai=TrangThaiDanhMuc.CHUADUYET,
            ),
        ]
        for pc in pending_cats:
            if pc.ten not in cat_map:
                session.add(pc)
        await session.flush()

        # Reload danh mục
        all_cats = (
            await session.scalars(select(DanhMuc).where(DanhMuc.ma_nguoi_dung == uid))
        ).all()
        cat_map = {c.ten: c for c in all_cats}
        print(f"-> Đã thiết lập {len(all_cats)} danh mục (gồm cả danh mục chờ Admin duyệt).")

        # 5. Tạo Hạn mức Ngân sách (NganSach) trong tháng này
        thang_dau = date(today.year, today.month, 1)
        if today.month == 12:
            thang_cuoi = date(today.year, 12, 31)
        else:
            thang_cuoi = date(today.year, today.month + 1, 1) - timedelta(days=1)

        budgets = [
            NganSach(
                ma_nguoi_dung=uid,
                ma_danh_muc=cat_map["Ăn uống"].ma_danh_muc,
                gioi_han_ngan_sach=Decimal("8000000"),
                ngay_bat_dau=thang_dau,
                ngay_ket_thuc=thang_cuoi,
            ),
            NganSach(
                ma_nguoi_dung=uid,
                ma_danh_muc=cat_map["Mua sắm"].ma_danh_muc,
                gioi_han_ngan_sach=Decimal("5000000"),
                ngay_bat_dau=thang_dau,
                ngay_ket_thuc=thang_cuoi,
            ),
            NganSach(
                ma_nguoi_dung=uid,
                ma_danh_muc=cat_map["Nhà ở"].ma_danh_muc,
                gioi_han_ngan_sach=Decimal("4000000"),
                ngay_bat_dau=thang_dau,
                ngay_ket_thuc=thang_cuoi,
            ),
            NganSach(
                ma_nguoi_dung=uid,
                ma_danh_muc=cat_map["Di chuyển"].ma_danh_muc,
                gioi_han_ngan_sach=Decimal("2500000"),
                ngay_bat_dau=thang_dau,
                ngay_ket_thuc=thang_cuoi,
            ),
            NganSach(
                ma_nguoi_dung=uid,
                ma_danh_muc=cat_map["Giải trí"].ma_danh_muc,
                gioi_han_ngan_sach=Decimal("2500000"),
                ngay_bat_dau=thang_dau,
                ngay_ket_thuc=thang_cuoi,
            ),
        ]
        session.add_all(budgets)
        await session.flush()
        print("-> Đã khởi tạo 5 hạn mức ngân sách tháng.")

        # 6. Tạo danh sách Giao dịch phong phú (25+ giao dịch trong 30 ngày qua)
        transactions_data = [
            # Thu nhập
            (today - timedelta(days=20), vi_vcb.ma_vi, "Lương tháng chuyển khoản", [("Lương chính ngạch công ty", Decimal("1"), Decimal("35000000"), "Lương")]),
            (today - timedelta(days=12), vi_tcb.ma_vi, "Thưởng hoàn thành quý", [("Thưởng hiệu quả KPI", Decimal("1"), Decimal("8500000"), "Thưởng")]),
            (today - timedelta(days=5), vi_vcb.ma_vi, "Cổ tức & Đầu tư sinh lời", [("Cổ tức chứng khoán FPT", Decimal("1"), Decimal("3200000"), "Đầu tư")]),

            # Chi tiêu Ăn uống & F&B
            (today - timedelta(days=22), vi_vcb.ma_vi, "Siêu thị WinMart", [("Thực phẩm tươi sống tuần", Decimal("1"), Decimal("1450000"), "Ăn uống")]),
            (today - timedelta(days=19), vi_momo.ma_vi, "Highlands Coffee", [("Cà phê Phin Sữa Đá x2", Decimal("2"), Decimal("35000"), "Ăn uống")]),
            (today - timedelta(days=17), vi_momo.ma_vi, "Cơm trưa văn phòng", [("Cơm tấm sườn bì chả", Decimal("1"), Decimal("55000"), "Ăn uống")]),
            (today - timedelta(days=15), vi_vcb.ma_vi, "Ăn tối họp mặt gia đình", [("Lẩu Haidilao Vincom", Decimal("1"), Decimal("1850000"), "Ăn uống")]),
            (today - timedelta(days=13), vi_momo.ma_vi, "Trà sữa Phúc Long", [("Trà đào cam sả", Decimal("1"), Decimal("65000"), "Ăn uống")]),
            (today - timedelta(days=9), vi_momo.ma_vi, "Bún bò Huế ăn sáng", [("Bún bò đặc biệt", Decimal("1"), Decimal("50000"), "Ăn uống")]),
            (today - timedelta(days=7), vi_vcb.ma_vi, "Siêu thị Co.opmart", [("Hàng tiêu dùng và thực phẩm", Decimal("1"), Decimal("1280000"), "Ăn uống")]),
            (today - timedelta(days=3), vi_momo.ma_vi, "Cà phê gặp đối tác", [("Bạc xỉu đá The Coffee House", Decimal("1"), Decimal("52000"), "Ăn uống")]),
            (today - timedelta(days=1), vi_momo.ma_vi, "Ăn trưa đồng nghiệp", [("Phở thìn Lò Đúc", Decimal("1"), Decimal("65000"), "Ăn uống")]),

            # Chi tiêu Nhà ở & Hóa đơn
            (today - timedelta(days=25), vi_tcb.ma_vi, "Tiền thuê căn hộ", [("Tiền thuê nhà tháng", Decimal("1"), Decimal("3800000"), "Nhà ở")]),
            (today - timedelta(days=18), vi_vcb.ma_vi, "Hóa đơn điện sinh hoạt", [("Tiền điện EVN tháng", Decimal("1"), Decimal("950000"), "Hóa đơn & tiện ích")]),
            (today - timedelta(days=18), vi_vcb.ma_vi, "Internet cáp quang Viettel", [("Gói cước Net 200Mbps", Decimal("1"), Decimal("220000"), "Hóa đơn & tiện ích")]),

            # Chi tiêu Mua sắm
            (today - timedelta(days=16), vi_the.ma_vi, "Shopee Flash Sale", [("Bàn phím cơ không dây", Decimal("1"), Decimal("1850000"), "Mua sắm")]),
            (today - timedelta(days=11), vi_the.ma_vi, "Uniqlo Vincom", [("Áo sơ mi công sở", Decimal("2"), Decimal("499000"), "Mua sắm")]),
            (today - timedelta(days=6), vi_momo.ma_vi, "Tiki Sách hay", [("Combo Sách Tài chính cá nhân", Decimal("1"), Decimal("360000"), "Mua sắm")]),

            # Chi tiêu Di chuyển
            (today - timedelta(days=21), vi_momo.ma_vi, "Đổ xăng Petrolimex", [("Xăng RON 95-V", Decimal("1"), Decimal("110000"), "Di chuyển")]),
            (today - timedelta(days=14), vi_momo.ma_vi, "GrabCar đi sân bay", [("Chuyến đi Nội Bài", Decimal("1"), Decimal("280000"), "Di chuyển")]),
            (today - timedelta(days=8), vi_momo.ma_vi, "Đổ xăng xe máy", [("Xăng xe máy", Decimal("1"), Decimal("100000"), "Di chuyển")]),
            (today - timedelta(days=2), vi_vcb.ma_vi, "Bảo dưỡng xe máy", [("Thay dầu & bảo dưỡng định kỳ", Decimal("1"), Decimal("450000"), "Di chuyển")]),

            # Chi tiêu Giải trí & Khác
            (today - timedelta(days=10), vi_the.ma_vi, "Netflix & Spotify", [("Gói xem phim & nghe nhạc", Decimal("1"), Decimal("320000"), "Giải trí")]),
            (today - timedelta(days=4), vi_momo.ma_vi, "Xem phim CGV Cinema", [("Vé xem phim IMAX x2", Decimal("2"), Decimal("160000"), "Giải trí")]),
            (today - timedelta(days=1), vi_tienmat.ma_vi, "Gửi xe tháng & Rửa xe", [("Vé giữ xe chung cư", Decimal("1"), Decimal("120000"), "Chi tiêu khác")]),
        ]

        for tx_date, vi_id, note, items in transactions_data:
            dt_aware = datetime(tx_date.year, tx_date.month, tx_date.day, 10, 30, tzinfo=timezone.utc)
            gd = GiaoDich(
                ma_nguoi_dung=uid,
                ma_vi=vi_id,
                ngay_giao_dich=dt_aware,
                ghi_chu=note,
            )
            session.add(gd)
            await session.flush()

            for item_name, qty, price, cat_name in items:
                cat = cat_map.get(cat_name, cat_map["Chi tiêu khác"])
                ct = ChiTietGiaoDich(
                    ma_giao_dich=gd.ma_giao_dich,
                    ma_danh_muc=cat.ma_danh_muc,
                    ten_mat_hang=item_name,
                    so_luong=qty,
                    don_gia=price,
                    thanh_tien=tinh_thanh_tien(qty, price),
                )
                session.add(ct)
        await session.flush()
        print(f"-> Đã tạo {len(transactions_data)} giao dịch mẫu trong 30 ngày qua.")

        # 7. Tạo Mục Tiêu Tiết Kiệm (MucTieuTietKiem)
        mt1 = MucTieuTietKiem(
            ma_nguoi_dung=uid,
            tieu_de="Quỹ Dự Phòng Khẩn Cấp 6 Tháng",
            so_tien_muc_tieu=Decimal("60000000"),
            so_tien_hien_tai=Decimal("35000000"),
            ngay_muc_tieu=today + timedelta(days=180),
            trang_thai=TrangThaiMucTieu.DANGTIENHANH,
        )
        mt2 = MucTieuTietKiem(
            ma_nguoi_dung=uid,
            tieu_de="Mua MacBook Pro M4 Cho Công Việc",
            so_tien_muc_tieu=Decimal("45000000"),
            so_tien_hien_tai=Decimal("28000000"),
            ngay_muc_tieu=today + timedelta(days=90),
            trang_thai=TrangThaiMucTieu.DANGTIENHANH,
        )
        mt3 = MucTieuTietKiem(
            ma_nguoi_dung=uid,
            tieu_de="Chuyến Du Lịch Nhật Bản Mùa Thu",
            so_tien_muc_tieu=Decimal("30000000"),
            so_tien_hien_tai=Decimal("12000000"),
            ngay_muc_tieu=today + timedelta(days=240),
            trang_thai=TrangThaiMucTieu.DANGTIENHANH,
        )
        session.add_all([mt1, mt2, mt3])
        await session.flush()

        # Thêm chi tiết nạp tiền vào quỹ
        session.add_all([
            ChiTietTietKiem(ma_muc_tieu=mt1.ma_muc_tieu, ma_vi=vi_vcb.ma_vi, so_tien=Decimal("35000000")),
            ChiTietTietKiem(ma_muc_tieu=mt2.ma_muc_tieu, ma_vi=vi_tcb.ma_vi, so_tien=Decimal("28000000")),
            ChiTietTietKiem(ma_muc_tieu=mt3.ma_muc_tieu, ma_vi=vi_vcb.ma_vi, so_tien=Decimal("12000000")),
        ])
        print("-> Đã tạo 3 mục tiêu tiết kiệm với tiến độ thực tế.")

        # 8. Tạo Thông Báo (ThongBao)
        notifs = [
            ThongBao(
                ma_nguoi_dung=uid,
                tieu_de="Cảnh báo vượt hạn mức",
                noi_dung="Danh mục Ăn uống đã chạm 78% ngân sách tháng. Hãy cân đối các bữa ăn ngoài.",
                loai=LoaiThongBao.VUOTHANMUC,
                da_xem=False,
            ),
            ThongBao(
                ma_nguoi_dung=uid,
                tieu_de="Giao dịch mới tự động",
                noi_dung="Đã lưu giao dịch 'Cơm tấm sườn bì chả (-55.000đ)' từ Natural Language AI.",
                loai=LoaiThongBao.HETHONG,
                da_xem=False,
            ),
            ThongBao(
                ma_nguoi_dung=uid,
                tieu_de="Báo cáo FinAI Copilot",
                noi_dung="Trợ lý AI đã hoàn tất phân tích sức khỏe tài chính tuần 3 của bạn. Tỷ lệ tiết kiệm đạt 47%.",
                loai=LoaiThongBao.HETHONG,
                da_xem=True,
            ),
            ThongBao(
                ma_nguoi_dung=uid,
                tieu_de="Cảnh báo số dư ví",
                noi_dung="Số dư Ví MoMo hiện còn dưới 500.000đ. Nhớ nạp thêm tiền để không gián đoạn thanh toán.",
                loai=LoaiThongBao.NGUYCOTHAMHUT,
                da_xem=True,
            ),
        ]
        session.add_all(notifs)
        print("-> Đã tạo 4 thông báo hệ thống.")

        # 9. Tạo Phiên Hội Thoại & Lịch sử Chat AI (PhienHoiThoai)
        phien = PhienHoiThoai(
            ma_nguoi_dung=uid,
            tieu_de="Tư vấn cân đối chi tiêu & Tối ưu dòng tiền",
        )
        session.add(phien)
        await session.flush()

        messages = [
            LichSuTuongTacAI(
                ma_phien=phien.ma_phien,
                nguoi_gui=NguoiGui.NGUOIDUNG,
                noi_dung="Chào FinAI, dạo này mình thấy chi tiêu ăn uống hơi nhiều, bạn xem giúp mình với!",
            ),
            LichSuTuongTacAI(
                ma_phien=phien.ma_phien,
                nguoi_gui=NguoiGui.TROLYTHONGMINH,
                noi_dung=(
                    "Chào Nhật Minh! Theo phân tích dòng tiền kỳ này, danh mục Ăn uống của bạn đang chiếm "
                    "khoảng 36.5% tổng chi tiêu (khoảng 6.8M / 8.0M ngân sách đã đặt). "
                    "Để giữ vững tỷ lệ tiết kiệm 45%, bạn có thể nấu ăn tại nhà hoặc chuẩn bị cơm trưa mang đi làm 3 ngày/tuần, "
                    "giúp tiết kiệm thêm khoảng 1.200.000đ/tháng!"
                ),
            ),
        ]
        session.add_all(messages)

        # 10. Tạo Bản phân tích AI (AIPhanTich)
        session.add(
            AIPhanTich(
                ma_nguoi_dung=uid,
                loai=LoaiPhanTich.PHANTICHHANHVI,
                noi_dung="Dòng tiền của bạn duy trì mức thặng dư dương ổn định (+16.4M/tháng). Thói quen chi tiêu tập trung vào đầu tháng.",
            )
        )

        await session.commit()
        print("--- HOÀN TẤT NẠP DỮ LIỆU SEED VÀO DATABASE THÀNH CÔNG! ---")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Nạp dữ liệu mẫu cho FinAI Backend")
    parser.add_argument("--email", default="user@finai.vn", help="Email tài khoản cần nạp dữ liệu mẫu")
    args = parser.parse_args()
    asyncio.run(seed(args.email))

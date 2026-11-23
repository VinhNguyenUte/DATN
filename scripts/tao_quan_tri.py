"""Tạo (hoặc nâng quyền) tài khoản QUẢN TRỊ VIÊN đầu tiên.

    python -m scripts.tao_quan_tri admin@congty.vn --ho-ten "Quản Trị"

Mật khẩu được hỏi qua prompt (hoặc biến môi trường ADMIN_PASSWORD cho CI) - không nhận qua tham số
dòng lệnh để không bị lộ trong lịch sử shell / danh sách tiến trình.
"""
import argparse
import asyncio
import getpass
import os
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import AsyncSessionLocal, engine
from app.models import NguoiDung
from app.models.enums import TrangThaiNguoiDung, VaiTro
from app.schemas.nguoi_dung import NguoiDungDangKy
from app.services.danh_muc_service import tao_danh_muc_mac_dinh


async def main(email: str, ho_ten: str, mat_khau: str | None) -> int:
    async with AsyncSessionLocal() as s:
        user = await s.scalar(select(NguoiDung).where(NguoiDung.email == email))
        if user:
            user.vai_tro, user.trang_thai = VaiTro.QUANTRIVIEN, TrangThaiNguoiDung.HOATDONG
            await s.commit()
            print(f"Đã nâng {email} lên QUANTRIVIEN (giữ nguyên mật khẩu cũ).")
            return 0
        if not mat_khau:
            print("Tài khoản chưa tồn tại: cần mật khẩu.", file=sys.stderr)
            return 1
        user = NguoiDung(email=email, ho_ten=ho_ten, mat_khau_ma_hoa=hash_password(mat_khau), vai_tro=VaiTro.QUANTRIVIEN)
        s.add(user)
        await s.flush()
        s.add_all(tao_danh_muc_mac_dinh(user.ma_nguoi_dung))
        await s.commit()
        print(f"Đã tạo quản trị viên {email}.")
        return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("email")
    ap.add_argument("--ho-ten", default="Quản trị viên")
    a = ap.parse_args()

    # Dùng đúng schema đăng ký để áp quy tắc email/mật khẩu như người dùng thường.
    mk = os.environ.get("ADMIN_PASSWORD")
    if mk is None and sys.stdin.isatty():
        mk = getpass.getpass("Mật khẩu (để trống nếu tài khoản đã tồn tại): ") or None
    try:
        email = NguoiDungDangKy(email=a.email, ho_ten=a.ho_ten, mat_khau=mk or "Placeholder1").email
        if mk:
            NguoiDungDangKy(email=a.email, ho_ten=a.ho_ten, mat_khau=mk)
    except ValueError as e:
        print(f"Dữ liệu không hợp lệ: {e}", file=sys.stderr)
        sys.exit(2)

    async def _run() -> int:
        try:
            return await main(email, a.ho_ten, mk)
        finally:
            await engine.dispose()

    sys.exit(asyncio.run(_run()))

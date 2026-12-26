from fastapi import APIRouter

from app.api.routes import admin, ai, auth, dashboard, danh_muc, giao_dich, ngan_sach, nguoi_dung, tai_khoan, thong_bao, tiet_kiem

api_router = APIRouter()
for r in (auth, nguoi_dung, tai_khoan, danh_muc, giao_dich, ngan_sach, dashboard, thong_bao, tiet_kiem, admin, ai):
    api_router.include_router(r.router)

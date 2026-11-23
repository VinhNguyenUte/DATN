from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.dashboard import DashboardTruyVan, TongQuanTaiChinh
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["Tổng quan tài chính"])


@router.get(
    "/tong-quan", response_model=TongQuanTaiChinh,
    summary="Tổng quan: số dư, thu/chi, theo danh mục, xu hướng ngày, so kỳ trước, ngân sách",
)
async def tong_quan(q: Annotated[DashboardTruyVan, Query()], user: CurrentUser, db: DbSession):
    return await dashboard_service.tong_quan(db, user.ma_nguoi_dung, q)

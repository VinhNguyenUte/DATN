import calendar
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import agent
from app.ai.llm.base import LLMBadResponse, LLMClient
from app.ai.prompts import YEU_CAU_PHAN_TICH, tro_ly_he_thong
from app.ai.tools import ToolContext
from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.core.timeutils import now_vn
from app.models import AIPhanTich, NguoiDung
from app.models.enums import LoaiPhanTich
from app.schemas.common import PhanTrangParams

settings = get_settings()


async def tao_phan_tich(factory: async_sessionmaker[AsyncSession], llm: LLMClient, user: NguoiDung, loai: LoaiPhanTich, thang: str | None) -> AIPhanTich:
    """Báo cáo AI một lần (không stream): dùng cùng agent + công cụ như chat, rồi lưu vào AIPhanTich."""
    h = now_vn()
    nam, th = (int(thang[:4]), int(thang[5:])) if thang else (h.year, h.month)
    ky = f"tháng {th:02d}/{nam} (từ {date(nam, th, 1):%d/%m/%Y} đến {date(nam, th, calendar.monthrange(nam, th)[1]):%d/%m/%Y})"
    messages = [
        {"role": "system", "content": tro_ly_he_thong(h, user.ho_ten, settings.TIEN_TE_MAC_DINH)},
        {"role": "user", "content": YEU_CAU_PHAN_TICH[loai.value].format(ky=ky)},
    ]
    ket_thuc = None
    async for ev in agent.chay_agent(llm, messages, ToolContext(factory, user.ma_nguoi_dung), toi_da_vong=settings.AI_MAX_TOOL_ROUNDS):
        if isinstance(ev, agent.HoanTat):
            ket_thuc = ev
    if ket_thuc is None or not ket_thuc.text.strip():
        raise LLMBadResponse("AI không trả về nội dung phân tích")
    async with factory() as s:
        pt = AIPhanTich(ma_nguoi_dung=user.ma_nguoi_dung, loai=loai, noi_dung=ket_thuc.text.strip())
        s.add(pt)
        await s.commit()
        return pt


async def lay(s: AsyncSession, ma_nguoi_dung: str, ma_phan_tich: str) -> AIPhanTich:
    pt = await s.scalar(select(AIPhanTich).where(AIPhanTich.ma_phan_tich == ma_phan_tich, AIPhanTich.ma_nguoi_dung == ma_nguoi_dung))
    if pt is None:
        raise NotFoundError("Không tìm thấy bản phân tích")
    return pt


async def danh_sach(s: AsyncSession, ma_nguoi_dung: str, loai: LoaiPhanTich | None, p: PhanTrangParams):
    cond = [AIPhanTich.ma_nguoi_dung == ma_nguoi_dung]
    if loai:
        cond.append(AIPhanTich.loai == loai)
    tong = await s.scalar(select(func.count()).select_from(AIPhanTich).where(*cond)) or 0
    rows = (await s.scalars(select(AIPhanTich).where(*cond).order_by(AIPhanTich.ngay_tao.desc()).limit(p.kich_thuoc).offset(p.offset))).all()
    return rows, tong


async def danh_dau_ap_dung(s: AsyncSession, ma_nguoi_dung: str, ma_phan_tich: str, duoc_ap_dung: bool) -> AIPhanTich:
    pt = await lay(s, ma_nguoi_dung, ma_phan_tich)
    pt.duoc_ap_dung = duoc_ap_dung
    await s.commit()
    return pt


async def xoa(s: AsyncSession, ma_nguoi_dung: str, ma_phan_tich: str) -> None:
    await s.delete(await lay(s, ma_nguoi_dung, ma_phan_tich))
    await s.commit()

"""Trợ lý tài chính: quản lý phiên hội thoại + luồng chat SSE.

Thiết kế kết nối DB: KHÔNG giữ session/connection trong lúc chờ LLM (có thể hàng chục giây). Mỗi thao tác DB
(tạo phiên, lưu tin, chạy công cụ) mở session ngắn qua factory. Nhờ vậy 100 người đang chat không chiếm 100 connection.
"""
import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass

if sys.version_info >= (3, 11):
    from asyncio import timeout as async_timeout
else:
    from async_timeout import timeout as async_timeout

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.ai import agent
from app.ai.llm.base import LLMClient, LLMError, Message
from app.ai.prompts import tro_ly_he_thong
from app.ai.streaming import HEARTBEAT, SSE_PING, sse, voi_heartbeat
from app.ai.tools import ToolContext
from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.core.timeutils import now_vn
from app.models import LichSuTuongTacAI, NguoiDung, PhienHoiThoai
from app.models.enums import NguoiGui
from app.schemas.ai import TroLyChatRequest
from app.schemas.common import PhanTrangParams

log = logging.getLogger(__name__)
settings = get_settings()
TIEU_DE_TOI_DA = 60


@dataclass
class LuotChat:
    ma_phien: str
    la_phien_moi: bool
    ma_tin_nhan_nguoi_dung: str
    messages: list[Message]  # system + lịch sử + tin mới, sẵn sàng gửi LLM


# ---------- Phiên hội thoại ----------
def _tieu_de(noi_dung: str) -> str:
    dong_dau = " ".join(noi_dung.split())
    return dong_dau if len(dong_dau) <= TIEU_DE_TOI_DA else dong_dau[: TIEU_DE_TOI_DA - 1].rstrip() + "…"


async def lay_phien(s: AsyncSession, ma_nguoi_dung: str, ma_phien: str) -> PhienHoiThoai:
    phien = await s.scalar(select(PhienHoiThoai).where(PhienHoiThoai.ma_phien == ma_phien, PhienHoiThoai.ma_nguoi_dung == ma_nguoi_dung))
    if phien is None:  # 404 (không phải 403): không lộ sự tồn tại của phiên người khác
        raise NotFoundError("Không tìm thấy phiên hội thoại")
    return phien


async def danh_sach_phien(s: AsyncSession, ma_nguoi_dung: str, p: PhanTrangParams):
    cond = PhienHoiThoai.ma_nguoi_dung == ma_nguoi_dung
    tong = await s.scalar(select(func.count()).select_from(PhienHoiThoai).where(cond)) or 0
    rows = (await s.scalars(select(PhienHoiThoai).where(cond).order_by(PhienHoiThoai.ngay_tao.desc()).limit(p.kich_thuoc).offset(p.offset))).all()
    return rows, tong


async def chi_tiet_phien(s: AsyncSession, ma_nguoi_dung: str, ma_phien: str) -> PhienHoiThoai:
    phien = await s.scalar(
        select(PhienHoiThoai).options(selectinload(PhienHoiThoai.tin_nhans))
        .where(PhienHoiThoai.ma_phien == ma_phien, PhienHoiThoai.ma_nguoi_dung == ma_nguoi_dung)
    )
    if phien is None:
        raise NotFoundError("Không tìm thấy phiên hội thoại")
    return phien


async def doi_ten_phien(s: AsyncSession, ma_nguoi_dung: str, ma_phien: str, tieu_de: str) -> PhienHoiThoai:
    phien = await lay_phien(s, ma_nguoi_dung, ma_phien)
    phien.tieu_de = tieu_de
    await s.commit()
    return phien


async def xoa_phien(s: AsyncSession, ma_nguoi_dung: str, ma_phien: str) -> None:
    await s.delete(await lay_phien(s, ma_nguoi_dung, ma_phien))  # tin nhắn xoá theo (ON DELETE CASCADE)
    await s.commit()


def _cat_lich_su(rows: list[LichSuTuongTacAI]) -> list[Message]:
    """Giữ N tin gần nhất và không quá M ký tự (xấp xỉ ngân sách token); luôn bắt đầu bằng tin của người dùng."""
    gan_day = rows[-settings.AI_HISTORY_MESSAGES:] if settings.AI_HISTORY_MESSAGES else []
    tong = 0
    giu: list[LichSuTuongTacAI] = []
    for r in reversed(gan_day):
        tong += len(r.noi_dung)
        if tong > settings.AI_HISTORY_MAX_CHARS and giu:
            break
        giu.append(r)
    giu.reverse()
    while giu and giu[0].nguoi_gui != NguoiGui.NGUOIDUNG:
        giu.pop(0)
    return [{"role": "user" if r.nguoi_gui == NguoiGui.NGUOIDUNG else "assistant", "content": r.noi_dung} for r in giu]


async def chuan_bi_luot_chat(factory: async_sessionmaker[AsyncSession], user: NguoiDung, req: TroLyChatRequest) -> LuotChat:
    """Chạy TRƯỚC khi mở stream: mọi lỗi (404 phiên, ...) vẫn là HTTP status chuẩn, không phải lỗi giữa luồng."""
    async with factory() as s:
        if req.ma_phien:
            phien, moi = await lay_phien(s, user.ma_nguoi_dung, req.ma_phien), False
            rows = (await s.scalars(select(LichSuTuongTacAI).where(LichSuTuongTacAI.ma_phien == phien.ma_phien).order_by(LichSuTuongTacAI.ngay_tao))).all()
            lich_su = _cat_lich_su(list(rows))
            if not phien.tieu_de:
                phien.tieu_de = _tieu_de(req.noi_dung)
        else:
            phien, moi, lich_su = PhienHoiThoai(ma_nguoi_dung=user.ma_nguoi_dung, tieu_de=_tieu_de(req.noi_dung)), True, []
            s.add(phien)
            await s.flush()
        tin = LichSuTuongTacAI(ma_phien=phien.ma_phien, nguoi_gui=NguoiGui.NGUOIDUNG, noi_dung=req.noi_dung)
        s.add(tin)
        await s.commit()  # lưu câu hỏi NGAY: dù lượt trả lời lỗi/bị ngắt, câu hỏi không mất
        ma_phien, ma_tin = phien.ma_phien, tin.ma_hoi_thoai
    he_thong = tro_ly_he_thong(now_vn(), user.ho_ten, settings.TIEN_TE_MAC_DINH)
    return LuotChat(ma_phien, moi, ma_tin, [{"role": "system", "content": he_thong}, *lich_su, {"role": "user", "content": req.noi_dung}])


async def _luu_tra_loi(factory: async_sessionmaker[AsyncSession], ma_phien: str, noi_dung: str) -> str | None:
    if not noi_dung.strip():
        return None
    try:
        async with factory() as s:
            tin = LichSuTuongTacAI(ma_phien=ma_phien, nguoi_gui=NguoiGui.TROLYTHONGMINH, noi_dung=noi_dung)
            s.add(tin)
            await s.commit()
            return tin.ma_hoi_thoai
    except Exception:  # noqa: BLE001
        log.exception("không lưu được câu trả lời của trợ lý (phiên %s)", ma_phien)
        return None


# ---------- Luồng SSE ----------
async def luong_chat(factory: async_sessionmaker[AsyncSession], llm: LLMClient, user: NguoiDung, luot: LuotChat) -> AsyncIterator[str]:
    """Phát các sự kiện SSE:  phien -> (trang_thai | noi_dung)* -> hoan_tat   (hoặc `loi` ở bất kỳ điểm nào).

    Câu trả lời (kể cả dở dang do lỗi/khách ngắt kết nối) luôn được lưu để lịch sử không bị lệch.
    """
    yield sse("phien", {"ma_phien": luot.ma_phien, "phien_moi": luot.la_phien_moi, "ma_tin_nhan_nguoi_dung": luot.ma_tin_nhan_nguoi_dung})
    ctx = ToolContext(factory, user.ma_nguoi_dung)
    da_gui: list[str] = []
    ket_thuc: agent.HoanTat | None = None
    da_luu = False

    async def san_xuat() -> AsyncIterator[tuple[str, dict]]:
        nonlocal ket_thuc
        async with async_timeout(settings.AI_STREAM_DEADLINE_SECONDS):  # trần thời gian cho cả lượt, gồm mọi vòng công cụ
            async for ev in agent.chay_agent(llm, luot.messages, ctx, toi_da_vong=settings.AI_MAX_TOOL_ROUNDS):
                if isinstance(ev, agent.NoiDung):
                    da_gui.append(ev.text)
                    yield "noi_dung", {"delta": ev.text}
                elif isinstance(ev, agent.DangTraCuu):
                    yield "trang_thai", {"buoc": "tra_cuu", "cong_cu": ev.cong_cu, "mo_ta": ev.mo_ta}
                else:
                    ket_thuc = ev

    try:
        async for item in voi_heartbeat(san_xuat(), settings.AI_STREAM_HEARTBEAT_SECONDS):
            yield SSE_PING if item is HEARTBEAT else sse(*item)
        ma_tin = await _luu_tra_loi(factory, luot.ma_phien, "".join(da_gui))
        da_luu = True
        yield sse("hoan_tat", {
            "ma_phien": luot.ma_phien, "ma_tin_nhan": ma_tin,
            "su_dung": {"dau_vao": ket_thuc.usage.prompt_tokens, "dau_ra": ket_thuc.usage.completion_tokens, "so_vong": ket_thuc.so_vong} if ket_thuc else None,
        })
    except LLMError as exc:
        log.warning("LLM lỗi giữa luồng chat: %s %s", exc.code, exc)
        yield sse("loi", {"code": exc.code, "thong_diep": exc.message})
    except TimeoutError:
        yield sse("loi", {"code": "AI_HET_THOI_GIAN", "thong_diep": "Trợ lý phản hồi quá lâu, vui lòng thử lại."})
    except Exception:  # noqa: BLE001
        log.exception("lỗi không mong đợi trong luồng chat")
        yield sse("loi", {"code": "AI_LOI_NOI_BO", "thong_diep": "Đã có lỗi xảy ra, vui lòng thử lại."})
    finally:
        if not da_luu and "".join(da_gui).strip():  # lỗi / khách ngắt kết nối: giữ lại phần người dùng đã thấy
            await asyncio.shield(_luu_tra_loi(factory, luot.ma_phien, "".join(da_gui)))

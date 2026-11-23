"""Vòng lặp agent: LLM <-> công cụ. Độc lập nhà cung cấp (chỉ dùng LLMClient + định dạng OpenAI)."""
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.ai import tools as cong_cu
from app.ai.llm.base import LLMClient, Message, StreamEnd, TextDelta, Usage


@dataclass(frozen=True)
class NoiDung:
    text: str


@dataclass(frozen=True)
class DangTraCuu:
    cong_cu: str
    mo_ta: str


@dataclass(frozen=True)
class HoanTat:
    text: str  # toàn bộ văn bản người dùng đã thấy (gồm cả các vòng trước khi gọi công cụ)
    usage: Usage
    so_vong: int


AgentEvent = NoiDung | DangTraCuu | HoanTat

THONG_BAO_HET_LUOT = (
    "[Hệ thống] Đã đạt giới hạn số lần tra cứu cho câu hỏi này. KHÔNG gọi thêm công cụ; "
    "hãy trả lời ngay dựa trên dữ liệu đã có, nói rõ phần nào còn thiếu."
)
LOI_HET_LUOT = "Mình chưa tra cứu đủ dữ liệu để trả lời chắc chắn. Bạn thử hỏi cụ thể hơn (ví dụ giới hạn trong một tháng) nhé."


async def chay_agent(llm: LLMClient, messages: list[Message], ctx: cong_cu.ToolContext, *, toi_da_vong: int) -> AsyncIterator[AgentEvent]:
    tools = cong_cu.dinh_nghia_cong_cu()
    msgs = list(messages)
    da_gui: list[str] = []
    tong = Usage()

    for vong in range(toi_da_vong + 1):
        vong_cuoi = vong == toi_da_vong
        if vong_cuoi:
            msgs.append({"role": "user", "content": THONG_BAO_HET_LUOT})
        if da_gui and not da_gui[-1].endswith("\n"):
            tach = "\n\n"  # tách đoạn mở đầu ("Để mình kiểm tra...") khỏi câu trả lời sau khi có dữ liệu
        else:
            tach = ""
        mo_dau = True
        ket_thuc = None
        async for ev in llm.stream_response(msgs, tools=tools):
            if isinstance(ev, TextDelta):
                chunk = (tach + ev.text) if (mo_dau and tach) else ev.text
                mo_dau = False
                da_gui.append(chunk)
                yield NoiDung(chunk)
            elif isinstance(ev, StreamEnd):
                ket_thuc = ev.response
        assert ket_thuc is not None, "LLM stream kết thúc mà không có StreamEnd"
        tong = Usage(tong.prompt_tokens + ket_thuc.usage.prompt_tokens, tong.completion_tokens + ket_thuc.usage.completion_tokens)

        if not ket_thuc.tool_calls:
            yield HoanTat("".join(da_gui), tong, vong + 1)
            return
        if vong_cuoi:  # model vẫn đòi công cụ dù đã hết lượt: không chạy, kết thúc an toàn
            if not "".join(da_gui).strip():
                da_gui.append(LOI_HET_LUOT)
                yield NoiDung(LOI_HET_LUOT)
            yield HoanTat("".join(da_gui), tong, vong + 1)
            return

        msgs.append(ket_thuc.as_assistant_message())
        for tc in ket_thuc.tool_calls:
            yield DangTraCuu(tc.name, cong_cu.nhan_ui(tc.name))
            ket_qua = await cong_cu.thuc_thi(tc.name, tc.arguments, ctx)
            msgs.append({"role": "tool", "tool_call_id": tc.id, "content": ket_qua})

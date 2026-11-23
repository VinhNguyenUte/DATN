"""Kiểm tra cấu hình LLM THẬT trước khi triển khai (cần khoá API thật; tốn vài trăm token):

    ANTHROPIC_API_KEY=sk-ant-... python -m scripts.kiem_tra_llm

Kiểm tra lần lượt: gọi thường · gọi kèm tool (đúng cách tính năng nhập nhanh dùng) · stream · tool_choice bắt buộc.
Thoát với mã khác 0 nếu một mục BẮT BUỘC thất bại. Mục "tool_choice bắt buộc" chỉ để thông tin (không bắt buộc).
"""
import asyncio
import sys
import time

if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from app.ai import giao_dich_parser as parser
from app.ai.llm.base import LLMError, StreamEnd, TextDelta
from app.ai.llm.factory import get_llm_client
from app.core.config import get_settings
from app.core.timeutils import now_vn

OK, LOI = "✅", "❌"


async def main() -> int:
    loop = asyncio.get_running_loop()
    def _ignore_ssl_err(loop, context):
        msg = str(context.get("message", ""))
        exc = str(context.get("exception", ""))
        if "Fatal" in msg or "transport" in msg or "Event loop is closed" in exc:
            return
        loop.default_exception_handler(context)
    loop.set_exception_handler(_ignore_ssl_err)

    s = get_settings()
    print(f"Model: {s.LLM_MODEL} | temperature: {s.LLM_TEMPERATURE} | forced tool: {s.LLM_TOOL_CHOICE_BAT_BUOC}")
    try:
        llm = get_llm_client()
    except LLMError as exc:
        print(f"{LOI} Chưa cấu hình: {exc}")
        return 1
    that_bai = 0

    async def buoc(ten: str, coro, bat_buoc: bool = True):
        nonlocal that_bai
        t0 = time.time()
        try:
            kq = await coro
            print(f"{OK} {ten} ({time.time() - t0:.1f}s): {kq}")
        except Exception as exc:  # noqa: BLE001
            print(f"{LOI if bat_buoc else '⚠️ '} {ten}: {type(exc).__name__}: {exc}")
            that_bai += bat_buoc

    async def goi_thuong():
        r = await llm.generate_response([{"role": "user", "content": "Trả lời đúng một từ: OK"}], max_tokens=200)
        assert r.text.strip(), "phản hồi rỗng"
        return f"{r.text.strip()!r} | token vào/ra = {r.usage.prompt_tokens}/{r.usage.completion_tokens}"

    async def goi_tool():
        ctx = parser.NguCanh(
            now=now_vn(),
            danh_mucs=[parser.DanhMucCtx("1", "Ăn uống", parser.LoaiDanhMuc.CHI), parser.DanhMucCtx("2", "Lương", parser.LoaiDanhMuc.THU)],
            vis=[parser.ViCtx("v", "Ví chính", "VND")])
        kq = await parser.trich_xuat(llm, parser.xay_messages(ctx, "hôm nay ăn trưa 50k"), ep_buoc_cong_cu=s.LLM_TOOL_CHOICE_BAT_BUOC)
        g = parser.giai_quyet(kq, ctx, ma_vi_yeu_cau=None, nguong_xac_nhan=s.AI_NGUONG_XAC_NHAN_SO_TIEN)
        assert g.co_the_tu_luu, f"không tự lưu được: {[x.ma for x in g.ly_do]}"
        c = g.ban_nhap[0].chi_tiets[0]
        return f"{c.ten_mat_hang} | {c.ten_danh_muc} | {c.don_gia:,.0f} ₫"

    async def stream():
        t0, dau, n, cuoi = time.time(), None, 0, None
        async for ev in llm.stream_response([{"role": "user", "content": "Đếm từ 1 đến 10, cách nhau bằng dấu phẩy."}], max_tokens=500):
            if isinstance(ev, TextDelta):
                n += 1
                dau = dau or time.time() - t0
            elif isinstance(ev, StreamEnd):
                cuoi = ev.response
        assert n > 1, "chỉ nhận được 1 mảnh: không phải stream thật"
        return f"{n} mảnh, chữ đầu tiên sau {dau:.2f}s, nội dung {cuoi.text.strip()!r}"

    async def ep_buoc():
        r = await llm.generate_response([{"role": "user", "content": "ăn trưa 50k"}], tools=[parser.TOOL_GHI_NHAN],
                                        tool_choice=parser.TOOL_CHOICE_BAT_BUOC, max_tokens=300)
        return f"được hỗ trợ (gọi tool: {bool(r.tool_calls)}) -> có thể đặt LLM_TOOL_CHOICE_BAT_BUOC=true"

    await buoc("Gọi thường", goi_thuong())
    await asyncio.sleep(2)
    await buoc("Tool calling (nhập nhanh)", goi_tool())
    await asyncio.sleep(2)
    await buoc("Stream", stream())
    await asyncio.sleep(2)
    await buoc("tool_choice bắt buộc (tuỳ chọn)", ep_buoc(), bat_buoc=False)
    print("\n" + ("Tất cả mục bắt buộc đều đạt." if not that_bai else f"{that_bai} mục bắt buộc THẤT BẠI."))
    # Chờ các kết nối SSL ngầm đóng xong trước khi đóng event loop trên Windows
    await asyncio.sleep(0.5)
    return 1 if that_bai else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

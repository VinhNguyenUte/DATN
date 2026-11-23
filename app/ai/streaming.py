import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any

HEARTBEAT = object()


def sse(event: str, data: dict[str, Any]) -> str:
    """Một sự kiện Server-Sent Events. ensure_ascii=False để tiếng Việt không bị escape \\uXXXX (nhẹ hơn trên mạng di động)."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


SSE_PING = ": ping\n\n"  # dòng comment: client bỏ qua, nhưng giữ kết nối sống qua proxy/load balancer


async def voi_heartbeat(nguon: AsyncIterator[Any], moi_giay: float) -> AsyncIterator[Any]:
    """Chuyển tiếp các phần tử của `nguon`; nếu `moi_giay` giây không có gì mới thì phát HEARTBEAT.
    `nguon` chạy trong task riêng; đóng/huỷ vòng ngoài sẽ huỷ luôn nguồn (và kết nối tới LLM)."""
    hang: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

    async def bom() -> None:
        try:
            async for item in nguon:
                hang.put_nowait(("item", item))
            hang.put_nowait(("done", None))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001  (chuyển lỗi sang phía tiêu thụ)
            hang.put_nowait(("error", exc))

    task = asyncio.ensure_future(bom())
    cho: asyncio.Future | None = None
    try:
        while True:
            if cho is None:
                cho = asyncio.ensure_future(hang.get())  # không huỷ khi hết giờ chờ -> không mất phần tử
            xong, _ = await asyncio.wait({cho}, timeout=moi_giay)
            if not xong:
                yield HEARTBEAT
                continue
            loai, gia_tri = cho.result()
            cho = None
            if loai == "item":
                yield gia_tri
            elif loai == "error":
                raise gia_tri
            else:
                return
    finally:
        if cho is not None and not cho.done():
            cho.cancel()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        aclose = getattr(nguon, "aclose", None)
        if aclose:
            with contextlib.suppress(Exception):
                await aclose()

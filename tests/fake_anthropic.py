"""Server giả mô phỏng giao thức Anthropic Messages API (`POST /v1/messages`, cả JSON lẫn SSE).

Mục đích: cho LiteLLM THẬT gọi vào (không cần khoá/mạng) để kiểm tra adapter của ta và cách LiteLLM dịch
định dạng OpenAI <-> Anthropic. LƯU Ý: đây là mô phỏng theo tài liệu giao thức, KHÔNG thay thế việc thử với API thật.
"""
import asyncio
import json
import threading
import time
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse


class FakeAnthropic:
    def __init__(self) -> None:
        self.script: list[dict[str, Any]] = []
        self.requests: list[dict[str, Any]] = []
        self.app = FastAPI()
        self.app.post("/v1/messages")(self._messages)
        self.port = 0

    # ---- điều khiển từ test ----
    def reset(self) -> None:
        self.script.clear()
        self.requests.clear()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    # ---- giao thức ----
    async def _messages(self, request: Request):
        body = await request.json()
        self.requests.append({"headers": {k.lower(): v for k, v in request.headers.items()}, "body": body})
        if not self.script:
            return JSONResponse({"type": "error", "error": {"type": "api_error", "message": "kịch bản đã hết"}}, status_code=500)
        item = self.script.pop(0)
        if item.get("cho"):
            await asyncio.sleep(item["cho"])
        if "loi" in item:
            status, kieu = item["loi"]
            return JSONResponse({"type": "error", "error": {"type": kieu, "message": f"giả lập {kieu}"}}, status_code=status)
        if body.get("stream"):
            return StreamingResponse(self._sse(body, item), media_type="text/event-stream")
        return JSONResponse(self._message(body, item))

    @staticmethod
    def _blocks(item: dict[str, Any]) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        if item.get("text"):
            blocks.append({"type": "text", "text": item["text"]})
        for tc in item.get("tool_calls", []):
            blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["input"]})
        return blocks

    def _message(self, body: dict, item: dict) -> dict:
        return {"id": "msg_fake", "type": "message", "role": "assistant", "model": body["model"], "content": self._blocks(item),
                "stop_reason": "tool_use" if item.get("tool_calls") else "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": item.get("in", 25), "output_tokens": item.get("out", 12)}}

    async def _sse(self, body: dict, item: dict):
        def ev(name: str, data: dict) -> str:
            return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        delay = item.get("tre", 0.0)
        yield ev("message_start", {"type": "message_start", "message": {
            "id": "msg_fake", "type": "message", "role": "assistant", "model": body["model"], "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": item.get("in", 25), "output_tokens": 1}}})
        idx = 0
        text = item.get("text", "")
        if text:
            yield ev("content_block_start", {"type": "content_block_start", "index": idx, "content_block": {"type": "text", "text": ""}})
            for i in range(0, len(text), item.get("co", 6)):
                yield ev("content_block_delta", {"type": "content_block_delta", "index": idx, "delta": {"type": "text_delta", "text": text[i:i + item.get("co", 6)]}})
                if delay:
                    await asyncio.sleep(delay)
            yield ev("content_block_stop", {"type": "content_block_stop", "index": idx})
            idx += 1
        for tc in item.get("tool_calls", []):
            yield ev("content_block_start", {"type": "content_block_start", "index": idx,
                                             "content_block": {"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": {}}})
            raw = json.dumps(tc["input"], ensure_ascii=False)
            cut = max(1, len(raw) // 3)  # arguments đến theo nhiều mảnh JSON dở dang, như API thật
            for i in range(0, len(raw), cut):
                yield ev("content_block_delta", {"type": "content_block_delta", "index": idx, "delta": {"type": "input_json_delta", "partial_json": raw[i:i + cut]}})
            yield ev("content_block_stop", {"type": "content_block_stop", "index": idx})
            idx += 1
        if item.get("dut_giua_chung"):
            yield ev("error", {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
            return
        yield ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": "tool_use" if item.get("tool_calls") else "end_turn", "stop_sequence": None},
                                   "usage": {"output_tokens": item.get("out", 12)}})
        yield ev("message_stop", {"type": "message_stop"})

    # ---- vòng đời server (thread riêng, loop riêng) ----
    def start(self) -> "FakeAnthropic":
        self._server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=0, log_level="error"))
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        t0 = time.time()
        while not self._server.started:
            if time.time() - t0 > 10:
                raise RuntimeError("fake anthropic server không khởi động được")
            time.sleep(0.02)
        self.port = self._server.servers[0].sockets[0].getsockname()[1]
        return self

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=5)

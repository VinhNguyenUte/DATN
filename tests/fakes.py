"""LLM giả có kịch bản: test AI không cần mạng, không tốn tiền, kết quả xác định."""
import asyncio
import copy
import json
from collections.abc import Callable
from typing import Any

from app.ai.llm.base import LLMClient, LLMResponse, StreamEnd, TextDelta, ToolCall, Usage


def van_ban(text: str) -> LLMResponse:
    return LLMResponse(text=text, finish_reason="stop", usage=Usage(10, 5))


def goi_tool(name: str, args: dict | str, id: str = "call_1", text: str = "") -> LLMResponse:
    arguments = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    return LLMResponse(text=text, tool_calls=[ToolCall(id, name, arguments)], finish_reason="tool_calls", usage=Usage(10, 5))


def nhieu_tool(*calls: tuple[str, dict], text: str = "") -> LLMResponse:
    return LLMResponse(text=text, finish_reason="tool_calls", tool_calls=[
        ToolCall(f"call_{i}", n, json.dumps(a, ensure_ascii=False)) for i, (n, a) in enumerate(calls, 1)])


class DutGiuaChung:
    """Kịch bản: stream được một đoạn text rồi đứt kết nối."""

    def __init__(self, text_truoc: str, loi: Exception):
        self.text_truoc, self.loi = text_truoc, loi


class ScriptedLLM(LLMClient):
    def __init__(self, *script: Any, chunk_delay: float = 0.0, chunk_size: int = 4):
        self.script: list[Any] = list(script)
        self.calls: list[dict[str, Any]] = []
        self.chunk_delay, self.chunk_size = chunk_delay, chunk_size

    def _next(self, messages, tools, tool_choice):
        self.calls.append({"messages": copy.deepcopy(messages), "tools": tools, "tool_choice": tool_choice})
        if not self.script:
            raise AssertionError(f"LLM bị gọi lần thứ {len(self.calls)} nhưng kịch bản đã hết")
        item = self.script.pop(0)
        return item(messages) if isinstance(item, Callable) and not isinstance(item, (LLMResponse, Exception)) else item

    async def generate_response(self, messages, *, tools=None, tool_choice=None, max_tokens=None, temperature=None):
        item = self._next(messages, tools, tool_choice)
        if isinstance(item, Exception):
            raise item
        return van_ban(item) if isinstance(item, str) else item

    async def stream_response(self, messages, *, tools=None, tool_choice=None, max_tokens=None, temperature=None):
        item = self._next(messages, tools, tool_choice)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, DutGiuaChung):
            for i in range(0, len(item.text_truoc), self.chunk_size):
                yield TextDelta(item.text_truoc[i:i + self.chunk_size])
            raise item.loi
        resp = van_ban(item) if isinstance(item, str) else item
        for i in range(0, len(resp.text), self.chunk_size):
            yield TextDelta(resp.text[i:i + self.chunk_size])
            if self.chunk_delay:
                await asyncio.sleep(self.chunk_delay)
        yield StreamEnd(resp)

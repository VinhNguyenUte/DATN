"""Lớp trừu tượng LLM. Toàn bộ nghiệp vụ AI chỉ biết các kiểu dữ liệu dưới đây, KHÔNG biết nhà cung cấp.

Quy ước dữ liệu = định dạng OpenAI Chat Completions (de facto standard):
  messages: [{"role": "system|user|assistant|tool", "content": "...", "tool_calls": [...], "tool_call_id": "..."}]
  tools:    [{"type": "function", "function": {"name", "description", "parameters": <JSON Schema>}}]
Đổi nhà cung cấp = viết/đổi Adapter hiện thực `LLMClient`, không đụng vào code nghiệp vụ.
"""
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

Message = dict[str, Any]
ToolSpec = dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # chuỗi JSON thô do model sinh ra (có thể sai cú pháp -> nơi dùng phải tự parse + validate)


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None  # stop | tool_calls | length | ...
    usage: Usage = field(default_factory=Usage)
    model: str | None = None

    def as_assistant_message(self) -> Message:
        """Chuyển thành message role=assistant để nối tiếp vào hội thoại (kèm tool_calls nếu có)."""
        msg: Message = {"role": "assistant", "content": self.text or None}
        if self.tool_calls:
            msg["tool_calls"] = [
                {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.arguments}}
                for tc in self.tool_calls
            ]
        return msg


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class StreamEnd:
    """Sự kiện cuối của luồng: chứa kết quả đã gom đầy đủ (text, tool_calls, usage)."""

    response: LLMResponse


StreamEvent = TextDelta | StreamEnd


class LLMError(Exception):
    """Lỗi từ tầng LLM, đã được chuẩn hoá. `message` an toàn để hiện cho người dùng (không lộ chi tiết nhà cung cấp)."""

    status_code = 503
    code = "AI_KHONG_KHA_DUNG"
    message = "Trợ lý AI tạm thời không khả dụng, vui lòng thử lại sau."

    def __init__(self, detail: str = ""):
        super().__init__(detail or self.message)  # `detail` chỉ để log


class LLMUnavailable(LLMError):
    """Nhà cung cấp lỗi 5xx / đứt kết nối / quá tải (mặc định của LLMError)."""


class LLMNotConfigured(LLMError):
    code = "AI_CHUA_CAU_HINH"
    message = "Tính năng AI chưa được cấu hình trên máy chủ."


class LLMRateLimited(LLMError):
    status_code = 429
    code = "AI_QUA_TAI"
    message = "Hệ thống AI đang quá tải, vui lòng thử lại sau ít phút."


class LLMTimeout(LLMError):
    status_code = 504
    code = "AI_HET_THOI_GIAN"
    message = "Trợ lý AI phản hồi quá lâu, vui lòng thử lại."


class LLMBadRequest(LLMError):
    status_code = 502
    code = "AI_YEU_CAU_KHONG_HOP_LE"
    message = "Không thể xử lý yêu cầu này với AI."


class LLMBadResponse(LLMError):
    status_code = 502
    code = "AI_PHAN_HOI_KHONG_HOP_LE"
    message = "AI trả về kết quả không hợp lệ, vui lòng thử lại hoặc nhập thủ công."


class LLMClient(Protocol):
    async def generate_response(
        self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
        tool_choice: str | dict[str, Any] | None = None, max_tokens: int | None = None, temperature: float | None = None,
    ) -> LLMResponse:
        """Gọi một lần, trả về kết quả đầy đủ."""

    def stream_response(
        self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
        tool_choice: str | dict[str, Any] | None = None, max_tokens: int | None = None, temperature: float | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Trả về async generator: nhiều `TextDelta` rồi đúng một `StreamEnd` cuối cùng."""

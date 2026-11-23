"""Adapter LiteLLM: một API (định dạng OpenAI) -> Anthropic / OpenAI / Gemini / ... tuỳ `LLM_MODEL`."""
import logging
import os
from collections.abc import AsyncIterator
from typing import Any

from app.ai.llm.base import (
    LLMBadRequest,
    LLMClient,
    LLMError,
    LLMNotConfigured,
    LLMRateLimited,
    LLMResponse,
    LLMTimeout,
    LLMUnavailable,
    Message,
    StreamEnd,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolSpec,
    Usage,
)

log = logging.getLogger(__name__)

_ENV_KEY_THEO_NHA_CUNG_CAP = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}

# Phân loại lỗi theo TÊN lớp (LiteLLM bọc lỗi của nhiều SDK) để không phụ thuộc cấu trúc import nội bộ.
# UnsupportedParamsError: tham số (temperature, tool_choice...) model không hỗ trợ = lỗi CẤU HÌNH của ta, không phải lỗi nhà cung cấp
_NOT_CONFIGURED = {"AuthenticationError", "PermissionDeniedError", "UnsupportedParamsError"}
_RATE_LIMITED = {"RateLimitError"}
_TIMEOUT = {"Timeout", "APITimeoutError", "TimeoutError"}
_BAD_REQUEST = {"BadRequestError", "UnprocessableEntityError", "ContextWindowExceededError", "ContentPolicyViolationError", "NotFoundError"}


def import_litellm():
    import litellm  # import nặng (~4-5s) nên chỉ nạp khi cần; main.py nạp sẵn lúc khởi động

    litellm.drop_params = False  # tham số không hợp lệ phải báo lỗi rõ ràng, không âm thầm bỏ qua
    return litellm


def map_error(exc: Exception) -> LLMError:
    name = type(exc).__name__
    if "No module named" in str(exc):  # LiteLLM bọc ImportError thành APIConnectionError: đây là lỗi triển khai, không phải lỗi nhà cung cấp
        log.error("THIẾU THƯ VIỆN cho LiteLLM: %s", str(exc).splitlines()[0][:200])
        return LLMNotConfigured(f"thiếu thư viện Python: {str(exc).splitlines()[0][:200]}")
    if name in _NOT_CONFIGURED:
        log.error("Cấu hình LLM không hợp lệ (%s): %s", name, str(exc)[:300])
        return LLMNotConfigured(f"{name}: {str(exc)[:300]}")
    if name in _RATE_LIMITED:
        return LLMRateLimited(name)
    if name in _TIMEOUT:
        return LLMTimeout(name)
    if name in _BAD_REQUEST:
        return LLMBadRequest(f"{name}: {str(exc)[:300]}")
    return LLMUnavailable(f"{name}: {str(exc)[:300]}")


class LiteLLMClient:
    def __init__(
        self, model: str, *, api_key: str | None = None, api_base: str | None = None, max_tokens: int = 2048,
        temperature: float | None = None, timeout: float = 60, num_retries: int = 2,
    ):
        self.model, self.api_key, self.api_base = model, api_key, api_base
        self.max_tokens, self.temperature, self.timeout, self.num_retries = max_tokens, temperature, timeout, num_retries

    def kiem_tra_cau_hinh(self) -> None:
        """Báo lỗi sớm, rõ ràng (503 AI_CHUA_CAU_HINH) thay vì để lỗi xác thực của nhà cung cấp lộ ra giữa chừng."""
        if self.api_key or self.api_base:
            return
        nha_cung_cap = self.model.split("/", 1)[0] if "/" in self.model else "openai"
        env = _ENV_KEY_THEO_NHA_CUNG_CAP.get(nha_cung_cap)
        if env and not os.environ.get(env):
            raise LLMNotConfigured(f"thiếu LLM_API_KEY hoặc biến môi trường {env}")

    def _kwargs(self, messages, tools, tool_choice, max_tokens, temperature, stream: bool) -> dict[str, Any]:
        kw: dict[str, Any] = {
            "model": self.model, "messages": messages, "max_tokens": max_tokens or self.max_tokens,
            "timeout": self.timeout, "num_retries": self.num_retries, "stream": stream,
        }
        if (t := temperature if temperature is not None else self.temperature) is not None:
            kw["temperature"] = t
        if tools:
            kw["tools"] = tools
            if tool_choice:
                kw["tool_choice"] = tool_choice
        if self.api_key:
            kw["api_key"] = self.api_key
        if self.api_base:
            kw["api_base"] = self.api_base
        if stream:
            kw["stream_options"] = {"include_usage": True}
        return kw

    async def generate_response(self, messages, *, tools=None, tool_choice=None, max_tokens=None, temperature=None) -> LLMResponse:
        self.kiem_tra_cau_hinh()
        litellm = import_litellm()
        try:
            resp = await litellm.acompletion(**self._kwargs(messages, tools, tool_choice, max_tokens, temperature, False))
        except Exception as exc:
            raise map_error(exc) from exc
        choice = resp.choices[0]
        msg = choice.message
        return LLMResponse(
            text=msg.content or "",
            tool_calls=[ToolCall(tc.id or f"call_{i}", tc.function.name, tc.function.arguments or "{}") for i, tc in enumerate(msg.tool_calls or [])],
            finish_reason=choice.finish_reason,
            usage=_usage(getattr(resp, "usage", None)),
            model=getattr(resp, "model", None),
        )

    async def stream_response(self, messages, *, tools=None, tool_choice=None, max_tokens=None, temperature=None) -> AsyncIterator[StreamEvent]:
        self.kiem_tra_cau_hinh()
        litellm = import_litellm()
        text: list[str] = []
        calls: dict[int, dict[str, str]] = {}  # index -> {id, name, arguments} (tool_call đến theo từng mảnh)
        finish, usage, model = None, Usage(), None
        try:
            stream = await litellm.acompletion(**self._kwargs(messages, tools, tool_choice, max_tokens, temperature, True))
            async for chunk in stream:
                model = getattr(chunk, "model", None) or model
                if getattr(chunk, "usage", None):
                    usage = _usage(chunk.usage)
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                delta = choice.delta
                if delta is not None and delta.content:
                    text.append(delta.content)
                    yield TextDelta(delta.content)
                for tc in (getattr(delta, "tool_calls", None) or []):
                    slot = calls.setdefault(tc.index or 0, {"id": "", "name": "", "arguments": ""})
                    if tc.id:
                        slot["id"] = tc.id
                    if tc.function is not None:
                        if tc.function.name:
                            slot["name"] = tc.function.name
                        if tc.function.arguments:
                            slot["arguments"] += tc.function.arguments
                if choice.finish_reason:
                    finish = choice.finish_reason
        except LLMError:
            raise
        except Exception as exc:  # cả lỗi giữa luồng (đứt kết nối, 529 overloaded...)
            raise map_error(exc) from exc
        yield StreamEnd(LLMResponse(
            text="".join(text),
            tool_calls=[ToolCall(c["id"] or f"call_{i}", c["name"], c["arguments"] or "{}") for i, (_, c) in enumerate(sorted(calls.items())) if c["name"]],
            finish_reason=finish, usage=usage, model=model,
        ))


def _usage(u: Any) -> Usage:
    if u is None:
        return Usage()
    return Usage(int(getattr(u, "prompt_tokens", 0) or 0), int(getattr(u, "completion_tokens", 0) or 0))


_: type[LLMClient] = LiteLLMClient  # kiểm tra tĩnh: adapter thoả Protocol


def kiem_tra_phu_thuoc() -> list[str]:
    """Chạy lúc khởi động server: nạp LiteLLM (nặng ~5s, làm ấm để request đầu tiên không bị chậm) và
    phát hiện sớm phụ thuộc thiếu. Trả về danh sách vấn đề (rỗng = ổn)."""
    van_de: list[str] = []
    try:
        import_litellm()
    except Exception as exc:  # noqa: BLE001
        return [f"không nạp được litellm: {exc}"]
    try:  # LiteLLM nạp bộ xử lý MCP mỗi khi truyền `tools`, và gói `mcp` không nằm trong phụ thuộc bắt buộc của nó
        import mcp  # noqa: F401
    except ImportError:
        van_de.append("thiếu gói `mcp` (LiteLLM cần khi gọi với tools): pip install mcp")
    return van_de

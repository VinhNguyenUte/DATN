from functools import lru_cache

from app.ai.llm.base import LLMClient
from app.ai.llm.litellm_client import LiteLLMClient
from app.core.config import get_settings


@lru_cache
def _build() -> LiteLLMClient:
    s = get_settings()
    return LiteLLMClient(
        s.LLM_MODEL, api_key=s.LLM_API_KEY, api_base=s.LLM_API_BASE, max_tokens=s.LLM_MAX_TOKENS,
        temperature=s.LLM_TEMPERATURE, timeout=s.LLM_TIMEOUT_SECONDS, num_retries=s.LLM_NUM_RETRIES,
    )


def get_llm_client() -> LLMClient:
    """FastAPI dependency (test ghi đè bằng LLM giả). Đổi nhà cung cấp: sửa LLM_MODEL/khoá API trong env."""
    client = _build()
    client.kiem_tra_cau_hinh()
    return client

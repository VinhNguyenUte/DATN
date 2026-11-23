from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Personal Finance AI Backend"
    DEBUG: bool = False
    API_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = []  # ví dụ: ["https://admin.example.com"]; app mobile native không cần CORS

    # PostgreSQL (asyncpg). Ví dụ: postgresql+asyncpg://user:pass@host:5432/dbname
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/finance_db"
    DB_ECHO: bool = False

    # --- Bảo mật ---
    # BẮT BUỘC cấu hình, không có giá trị mặc định (tránh deploy nhầm với key công khai).
    # Sinh key: python -c "import secrets; print(secrets.token_urlsafe(48))"
    SECRET_KEY: str = Field(min_length=32)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    BCRYPT_ROUNDS: int = Field(12, ge=4, le=16)

    # --- AI / LLM (qua LiteLLM: đổi nhà cung cấp chỉ cần đổi LLM_MODEL + khoá API tương ứng) ---
    # Ví dụ: anthropic/claude-sonnet-5-5 · openai/gpt-4o · gemini/gemini-2.5-pro
    LLM_MODEL: str = "anthropic/claude-sonnet-5-5"
    LLM_API_KEY: str | None = None  # bỏ trống = LiteLLM tự đọc ANTHROPIC_API_KEY / OPENAI_API_KEY ...
    LLM_API_BASE: str | None = None
    LLM_MAX_TOKENS: int = Field(2048, ge=64, le=32000)
    # None = KHÔNG gửi (khuyến nghị). Theo LiteLLM, claude-sonnet-5-5 chỉ chấp nhận temperature=1: đặt giá trị khác sẽ báo lỗi cấu hình.
    LLM_TEMPERATURE: float | None = Field(None, ge=0, le=2)
    LLM_TIMEOUT_SECONDS: float = Field(60, gt=0)
    LLM_NUM_RETRIES: int = Field(2, ge=0, le=5)
    # Ép model BẮT BUỘC gọi tool trích xuất (tool_choice = named tool). Mặc định TẮT vì một số model (theo dữ liệu của
    # LiteLLM: claude-sonnet-5-5) không hỗ trợ; khi tắt ta dùng tool_choice=auto + prompt chặt + vòng tự sửa.
    # Bật (true) cho nhà cung cấp có hỗ trợ (vd openai/gpt-4o) để tăng độ tin cậy.
    LLM_TOOL_CHOICE_BAT_BUOC: bool = False

    AI_MAX_TOOL_ROUNDS: int = Field(6, ge=1, le=12)          # số vòng gọi công cụ tối đa mỗi câu hỏi
    AI_HISTORY_MESSAGES: int = Field(20, ge=0, le=100)       # số tin nhắn cũ đưa vào ngữ cảnh
    AI_HISTORY_MAX_CHARS: int = Field(12000, ge=1000)
    AI_STREAM_HEARTBEAT_SECONDS: float = Field(15, gt=0)     # ping giữ kết nối SSE qua proxy/LB
    AI_STREAM_DEADLINE_SECONDS: float = Field(120, gt=0)     # tổng thời gian tối đa 1 lượt chat
    AI_GIOI_HAN_MOI_PHUT: int = Field(10, ge=1)              # số lệnh AI / người dùng / phút (theo process)
    AI_GIOI_HAN_MOI_GIO: int = Field(100, ge=1)
    AI_NGUONG_XAC_NHAN_SO_TIEN: int = Field(20_000_000, ge=0)  # >= ngưỡng này (VND) luôn hỏi lại, không tự lưu

    # Tiền tệ dùng cho thống kê/ngân sách khi không chỉ định (ngân sách không có cột tiền tệ).
    TIEN_TE_MAC_DINH: str = "VND"


@lru_cache
def get_settings() -> Settings:
    return Settings()

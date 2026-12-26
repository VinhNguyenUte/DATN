from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Personal Finance AI Backend"
    DEBUG: bool = False
    API_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = []  # ví dụ: ["https://admin.example.com"]; app mobile native không cần CORS
    GOOGLE_CLIENT_IDS: list[str] = []  # tùy chọn: danh sách Google OAuth Client ID hợp lệ

    # PostgreSQL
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

    # --- Email / SMTP (gửi OTP quên mật khẩu) ---
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str | None = None
    SMTP_FROM_NAME: str = "FinAI Copilot"

    # --- AI / LLM 
    LLM_MODEL: str = "anthropic/claude-sonnet-5-5"
    LLM_API_KEY: str | None = None
    LLM_API_BASE: str | None = None
    LLM_MAX_TOKENS: int = Field(2048, ge=64, le=32000)
    LLM_TEMPERATURE: float | None = Field(None, ge=0, le=2)
    LLM_TIMEOUT_SECONDS: float = Field(60, gt=0)
    LLM_NUM_RETRIES: int = Field(2, ge=0, le=5)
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

"""Lỗi nghiệp vụ. Service ném AppError, main.py chuyển thành JSON {"detail": ..., "code": ...}."""


class AppError(Exception):
    status_code = 400
    code = "LOI"

    def __init__(self, message: str, *, code: str | None = None, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.headers = headers


class BusinessRuleError(AppError):
    status_code = 400
    code = "VI_PHAM_QUY_TAC"


class UnauthorizedError(AppError):
    status_code = 401
    code = "CHUA_XAC_THUC"

    def __init__(self, message: str = "Chưa xác thực", *, code: str | None = None):
        super().__init__(message, code=code, headers={"WWW-Authenticate": "Bearer"})


class ForbiddenError(AppError):
    status_code = 403
    code = "KHONG_CO_QUYEN"


class NotFoundError(AppError):
    status_code = 404
    code = "KHONG_TIM_THAY"


class ConflictError(AppError):
    status_code = 409
    code = "XUNG_DOT"


class RateLimitedError(AppError):
    status_code = 429
    code = "QUA_NHIEU_YEU_CAU"

    def __init__(self, message: str, retry_after: int):
        super().__init__(message, headers={"Retry-After": str(max(1, retry_after))})

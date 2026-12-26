import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger("app.email")


def _send_sync(to_email: str, subject: str, body: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    sender_email = s.SMTP_FROM_EMAIL or s.SMTP_USER
    msg["From"] = f"{s.SMTP_FROM_NAME} <{sender_email}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(s.SMTP_HOST, s.SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(s.SMTP_USER or "", s.SMTP_PASSWORD or "")
        server.send_message(msg)


async def gui_email_otp(to_email: str, ho_ten: str, otp: str) -> bool:
    """Gửi email OTP nếu đã cấu hình SMTP_USER & SMTP_PASSWORD. Trả về True nếu đã gửi thật."""
    s = get_settings()
    if not (s.SMTP_USER and s.SMTP_PASSWORD):
        return False

    subject = f"[FinAI] Mã OTP đặt lại mật khẩu: {otp}"
    body = (
        f"Xin chào {ho_ten},\n\n"
        f"Mã xác thực OTP để đặt lại mật khẩu tài khoản FinAI của bạn là: {otp}\n"
        f"Mã có hiệu lực trong 10 phút. Tuyệt đối không chia sẻ mã này cho bất kỳ ai.\n\n"
        f"Trân trọng,\nĐội ngũ FinAI Copilot"
    )
    try:
        await asyncio.to_thread(_send_sync, to_email, subject, body)
        return True
    except Exception as exc:
        logger.warning("Không gửi được email OTP tới %s: %s", to_email, exc)
        return False

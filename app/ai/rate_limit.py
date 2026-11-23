"""Giới hạn tần suất gọi AI theo người dùng (cửa sổ trượt, TRONG BỘ NHỚ của process).

Lưu ý triển khai: chạy nhiều worker/instance thì mỗi process đếm riêng -> giới hạn thực tế = N x cấu hình.
Cần chính xác toàn cụm: dùng Redis hoặc đặt rate limit ở API gateway. Đây là lớp chặn chi phí cơ bản."""
import time
from collections import defaultdict, deque

from app.core.exceptions import RateLimitedError


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._hits.clear()

    def check(self, key: str, *, moi_phut: int, moi_gio: int, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if len(self._hits) > 10_000:  # dọn khoá của người dùng đã im > 1 giờ
            for k in [k for k, q in self._hits.items() if not q or now - q[-1] > 3600]:
                del self._hits[k]
        q = self._hits[key]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= moi_gio:
            raise RateLimitedError("Bạn đã dùng hết lượt AI trong giờ này, vui lòng thử lại sau.", int(3600 - (now - q[0])) + 1)
        trong_phut = [t for t in q if now - t <= 60]
        if len(trong_phut) >= moi_phut:
            raise RateLimitedError("Bạn gửi quá nhanh, vui lòng thử lại sau ít giây.", int(60 - (now - trong_phut[0])) + 1)
        q.append(now)


limiter = SlidingWindowLimiter()

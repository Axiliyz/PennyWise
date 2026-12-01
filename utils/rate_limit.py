import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject


class RateLimitMiddleware(BaseMiddleware):
    """Throttle requests per user to prevent abuse and Denial-of-Wallet attacks."""

    def __init__(self, rate: int = 8, window: int = 10):
        self.rate = rate
        self.window = window
        self.user_requests: dict[int, list[float]] = defaultdict(list)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        if user:
            now = time.time()
            reqs = [t for t in self.user_requests[user.id] if now - t < self.window]
            if len(reqs) >= self.rate:
                return  # silently drop
            reqs.append(now)
            self.user_requests[user.id] = reqs
        return await handler(event, data)

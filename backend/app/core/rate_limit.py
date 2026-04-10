from fastapi import Depends, HTTPException, Request, status

from app.core.dependencies import get_redis


class RateLimiter:
    def __init__(self, prefix: str, max_requests: int, window_seconds: int = 60, key_func: str = "ip"):
        self.prefix = prefix
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.key_func = key_func

    async def __call__(self, request: Request, redis=Depends(get_redis)):
        if self.key_func == "ip":
            identifier = request.client.host if request.client else "unknown"
        elif self.key_func == "user":
            identifier = getattr(request.state, "user_id", "unknown")
        else:
            identifier = "unknown"

        key = f"{self.prefix}:{identifier}"
        current = await redis.incr(key)
        if current == 1:
            await redis.expire(key, self.window_seconds)

        if current > self.max_requests:
            ttl = await redis.ttl(key)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded",
                headers={"Retry-After": str(max(ttl, 1))},
            )


auth_rate_limit = RateLimiter(prefix="ratelimit:stingy:auth", max_requests=10, key_func="ip")
catalog_rate_limit = RateLimiter(prefix="ratelimit:stingy:catalog", max_requests=60, key_func="user")
advisor_rate_limit = RateLimiter(prefix="ratelimit:stingy:advisor", max_requests=20, key_func="user")

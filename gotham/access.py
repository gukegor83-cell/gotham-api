import base64
import hashlib
import os
from collections import defaultdict, deque
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

import bcrypt
from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.routing import compile_path

from .db import connect, one
from .errors import ApiError


ROLES = ("USER", "OPERATOR", "ADMIN")
STAFF = ("OPERATOR", "ADMIN")
ADMIN = ("ADMIN",)


def access(*roles, guest_only=False):
    def decorate(endpoint):
        endpoint.access_policy = roles, guest_only
        return endpoint
    return decorate


def password_bytes(password):
    raw = password.encode()
    if len(raw) > 72:
        return b"\x00" + base64.b64encode(hashlib.sha384(raw).digest())
    return raw


def encode_password(password):
    return bcrypt.hashpw(password_bytes(password), bcrypt.gensalt()).decode()


def check_password(password, current):
    return bcrypt.checkpw(password_bytes(password), current.encode())


def identify(header):
    try:
        user_id = UUID(header)
    except ValueError:
        raise ApiError("UNAUTHORIZED") from None
    with connect() as db:
        user = one(db, "SELECT id, role, is_logged_in, is_blocked FROM accounts WHERE id=%s", user_id)
    if user and user["is_blocked"]:
        raise ApiError("UNAUTHORIZED")
    if not user or not user["is_logged_in"]:
        raise ApiError("UNAUTHORIZED")
    return user


def get_actor(request: Request):
    return request.state.actor


Actor = Annotated[dict, Depends(get_actor)]


def route_policies(routers, prefix):
    return {
        f"{method} {prefix}{route.path}": route.endpoint.access_policy
        for router in routers
        for route in router.routes
        for method in route.methods
    }


def access_middleware(policies):
    patterns = [
        (method, compile_path(path)[0], policy)
        for key, policy in policies.items()
        for method, path in [key.split(" ", 1)]
    ]

    async def dispatch(request, next_handler):
        policy = next(
            (policy for method, pattern, policy in patterns
             if request.method == method and pattern.fullmatch(request.url.path)),
            None,
        )
        return await access_guard(request, next_handler, policy)

    return dispatch


async def access_guard(request, next_handler, policy):
    if policy is None:
        return await next_handler(request)
    if request.headers.get("content-length", "0") != "0" or "transfer-encoding" in request.headers:
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            error = ApiError("UNSUPPORTED_MEDIA_TYPE")
            return JSONResponse(status_code=415, content={"error": error.detail})
    roles, guest_only = policy
    header = request.headers.get("X-User-Id")
    actor = None
    try:
        if header is not None:
            actor = await run_in_threadpool(identify, header)
        if guest_only and actor:
            raise ApiError("ALREADY_AUTHENTICATED")
        if roles and actor is None:
            raise ApiError("UNAUTHORIZED")
        if roles and actor["role"] not in roles:
            raise ApiError("FORBIDDEN")
    except ApiError as exc:
        return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})
    request.state.actor = actor
    return await next_handler(request)


class RateLimiter:
    def __init__(self):
        self.limit = max(1, int(os.getenv("RATE_LIMIT", "120")))
        self.window = 60
        self.entries = defaultdict(deque)
        self.lock = Lock()
        self.last_cleanup = 0.0

    async def dispatch(self, request, next_handler):
        if request.url.path.startswith("/api/v1/"):
            client = request.client.host if request.client else "unknown"
            retry = self.check(client)
            if retry:
                error = ApiError("RATE_LIMITED")
                return JSONResponse(
                    status_code=429, content={"error": error.detail},
                    headers={"Retry-After": str(retry)}
                )
        return await next_handler(request)

    def check(self, client):
        now = monotonic()
        cutoff = now - self.window
        with self.lock:
            if now - self.last_cleanup >= self.window:
                for key in list(self.entries):
                    if self.entries[key][-1] <= cutoff:
                        del self.entries[key]
                self.last_cleanup = now
            history = self.entries[client]
            while history and history[0] <= cutoff:
                history.popleft()
            if len(history) >= self.limit:
                return max(1, int(history[0] + self.window - now) + 1)
            history.append(now)
        return None

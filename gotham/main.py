from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import accounts, heroes, incidents, matrix
from .access import RateLimiter, access_middleware, route_policies
from .db import DB, one
from .errors import ApiError
from .openapi import install_openapi


PREFIX = "/api/v1"


def create_app():
    app = FastAPI(title="Готэм: база происшествий и героев", version="1.0.0")
    routers = (accounts.router, heroes.router, incidents.router)
    for router in (*routers, matrix.router):
        app.include_router(router, prefix=PREFIX)
    policies = route_policies(routers, PREFIX)
    app.middleware("http")(access_middleware(policies))
    app.middleware("http")(RateLimiter().dispatch)
    app.add_exception_handler(ApiError, api_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    install_openapi(app, policies)

    @app.get("/health", tags=["Служебное"])
    def health(db: DB):
        one(db, "SELECT 1 FROM gotham.incident_statuses LIMIT 1")
        return {"status": "ok"}

    return app


async def api_error(request: Request, exc: ApiError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail}, headers=exc.headers)


async def validation_error(request: Request, exc: RequestValidationError):
    details = [
        {"field": ".".join(map(str, error["loc"])), "message": error["msg"]}
        for error in exc.errors()
    ]
    return await api_error(request, ApiError("VALIDATION_ERROR", details))


app = create_app()

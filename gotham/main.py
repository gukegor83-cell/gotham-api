from starlette.exceptions import HTTPException
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import accounts, products, orders, invoices, matrix
from .access import RateLimiter, access_middleware, route_policies
from .db import DB, one
from .errors import ApiError
from .openapi import install_openapi


PREFIX = "/api/v1"


def create_app():
    app = FastAPI(title="Магазин компьютерных комплектующих", version="1.0.0")
    routers = (accounts.router, products.router, orders.router, invoices.router)
    for router in (*routers, matrix.router):
        app.include_router(router, prefix=PREFIX)
    policies = route_policies(routers, PREFIX)
    app.middleware("http")(access_middleware(policies))
    app.middleware("http")(RateLimiter().dispatch)
    app.add_exception_handler(ApiError, api_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(Exception, internal_error)
    install_openapi(app, policies)

    @app.get("/", include_in_schema=False)
    def index():
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/docs")

    @app.get("/health", tags=["Служебное"])
    def health(db: DB):
        one(db, "SELECT 1 FROM shop.products LIMIT 1")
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


async def http_error(request, exc):
    code = "METHOD_NOT_ALLOWED" if exc.status_code == 405 else "ROUTE_NOT_FOUND"
    return await api_error(request, ApiError(code, headers=exc.headers))


async def internal_error(request, exc):
    return await api_error(request, ApiError("INTERNAL_ERROR"))


app = create_app()

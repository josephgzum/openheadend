#!/usr/bin/env python3
"""OpenHeadend ASGI entry point with optional native HTTPS/TLS support."""

import logging

import uvicorn

from app.config import settings
from app.services.tls_manager import resolve_uvicorn_ssl_kwargs

logger = logging.getLogger("openheadend.runner")


def main() -> None:
    ssl_kwargs = resolve_uvicorn_ssl_kwargs()
    if ssl_kwargs:
        logger.info("Iniciando OpenHeadend con HTTPS/TLS nativo (%s)", ssl_kwargs["ssl_certfile"])
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level="debug" if settings.DEBUG else "info",
        ws_ping_interval=20,
        ws_ping_timeout=20,
        **ssl_kwargs,
    )


if __name__ == "__main__":
    main()

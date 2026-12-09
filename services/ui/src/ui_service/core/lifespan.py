"""Application lifecycle management."""

from __future__ import annotations

from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import aiosqlite
import httpx
from service_auth import AgentFactory
from service_commons.maintenance_lock import MaintenanceLockMode, hold_maintenance_lock

from ui_service.config import get_settings, resolve_recovery_path
from ui_service.core.state import init_app_state
from ui_service.logging import get_logger, setup_logging
from ui_service.services.agents import ReputationQualityReader
from ui_service.services.service_health import HealthTarget, ServiceHealthMonitor

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI
    from service_auth import UserAgent


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage application lifecycle."""
    settings = get_settings()
    lock_path = resolve_recovery_path(settings.recovery.maintenance_lock_path)

    with hold_maintenance_lock(
        lock_path,
        mode=MaintenanceLockMode.SHARED,
        blocking=False,
    ):
        setup_logging(settings.logging.level, settings.service.name, settings.logging.directory)
        logger = get_logger(__name__)
        state = init_app_state()

        async def close_user_agent(user_agent: UserAgent) -> None:
            await user_agent.close()
            logger.info("UserAgent closed")

        async def close_database(db: aiosqlite.Connection) -> None:
            await db.close()
            logger.info("Database connection closed")

        # Every resource is registered as soon as it exists, so a failed startup
        # and a failing close both still release everything acquired so far.
        async with AsyncExitStack() as resources:
            resources.callback(
                lambda: logger.info(
                    "Service shutting down", extra={"uptime_seconds": state.uptime_seconds}
                )
            )
            quality_client = await resources.enter_async_context(httpx.AsyncClient())
            # Health checks go straight to the configured addresses, never through an
            # environment proxy, and never follow an upstream elsewhere.
            health_client = await resources.enter_async_context(
                httpx.AsyncClient(
                    timeout=settings.service_health.timeout_seconds,
                    follow_redirects=False,
                    trust_env=False,
                )
            )
            state.service_health = ServiceHealthMonitor(
                client=health_client,
                targets=[
                    HealthTarget(id=service.id, name=service.name, health_url=service.health_url)
                    for service in settings.service_health.services
                ],
                timeout_seconds=settings.service_health.timeout_seconds,
                poll_interval_seconds=settings.service_health.poll_interval_seconds,
            )
            config_path = Path(settings.user_agent.agent_config_path)
            if not config_path.is_absolute():
                config_path = Path.cwd() / config_path
            factory = AgentFactory(config_path=config_path.resolve())
            user_agent = factory.user_agent(settings.user_agent.handle)
            resources.push_async_callback(close_user_agent, user_agent)
            state.task_board_reader = user_agent
            state.quality_reader = ReputationQualityReader(user_agent, quality_client)

            db_uri = f"file:{settings.database.path}?mode=ro"
            try:
                db = await aiosqlite.connect(db_uri, uri=True)
                resources.push_async_callback(close_database, db)
                db.row_factory = aiosqlite.Row
                state.db = db
                logger.info("Database connection opened", extra={"path": settings.database.path})
            except (OSError, aiosqlite.Error) as exc:
                logger.error(
                    "Database not available at startup",
                    extra={"path": settings.database.path, "error": str(exc)},
                )

            try:
                await user_agent.register()
                state.user_agent = user_agent
                logger.info(
                    "UserAgent initialized",
                    extra={"agent_id": user_agent.agent_id, "agent_name": user_agent.name},
                )
            except Exception as exc:
                logger.error(
                    "UserAgent initialization failed — proxy endpoints will be unavailable",
                    extra={"error": str(exc)},
                )

            logger.info(
                "Service starting",
                extra={
                    "service": settings.service.name,
                    "version": settings.service.version,
                    "port": settings.server.port,
                    "web_root": settings.frontend.web_root,
                },
            )

            yield

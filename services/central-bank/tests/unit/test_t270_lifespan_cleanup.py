"""Bank clients are owned from construction through shutdown."""

from contextlib import nullcontext
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI

from central_bank_service.core import lifespan as lifecycle


@pytest.mark.unit
@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["registration", "running", "none"])
async def test_clients_closed_after_lifespan(monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    platform = AsyncMock()
    ledger = AsyncMock()
    identity = AsyncMock()
    factory = MagicMock()
    factory.platform_agent.return_value = platform
    monkeypatch.setattr(lifecycle, "AgentFactory", MagicMock(return_value=factory))
    monkeypatch.setattr(lifecycle, "GatewayRequestSigner", MagicMock())
    monkeypatch.setattr(lifecycle, "setup_logging", MagicMock())
    monkeypatch.setattr(lifecycle, "LedgerDbClient", MagicMock(return_value=ledger))
    monkeypatch.setattr(lifecycle, "IdentityClient", MagicMock(return_value=identity))
    if failure == "registration":
        platform.register.side_effect = RuntimeError(failure)
    with nullcontext() if failure == "none" else pytest.raises(RuntimeError, match=failure):
        async with lifecycle.lifespan(FastAPI()):
            if failure == "running":
                raise RuntimeError(failure)
    for client in (platform, identity, ledger):
        client.close.assert_awaited_once_with()

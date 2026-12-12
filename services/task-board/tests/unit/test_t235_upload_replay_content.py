"""T-235: upload replay is bound to the originally accepted content."""

from __future__ import annotations

import asyncio
import hashlib
from typing import TYPE_CHECKING

import pytest
from service_commons.exceptions import ServiceError

from task_board_service.services.streaming_upload import ParsedAssetUpload
from tests.unit import test_mp09_governed_artifacts as governed

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any

pytestmark = pytest.mark.unit


class _BodyRequest:
    def __init__(self, body: bytes) -> None:
        self.headers = {"content-type": "multipart/form-data"}
        self.body = body


@pytest.fixture
def stream_body(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    current: dict[str, Any] = {"body": b"", "filename": "answer.txt"}

    async def parsed_upload(
        _request: object,
        _limits: object,
        _content_length: int | None,
        write_chunk: Any,
    ) -> ParsedAssetUpload:
        body = current["body"]
        await write_chunk(body)
        return ParsedAssetUpload(
            filename=current["filename"],
            content_type="text/plain",
            size_bytes=len(body),
            content_hash=hashlib.sha256(body).hexdigest(),
        )

    monkeypatch.setattr(
        "task_board_service.services.asset_manager.stream_asset_upload",
        parsed_upload,
    )
    return current


@pytest.mark.parametrize(
    ("body", "filename"),
    [
        (b"different bytes\n", "answer.txt"),
        (b"original bytes\n", "renamed.txt"),
    ],
)
async def test_worker_ready_replay_rejects_changed_request(
    tmp_path: Path,
    stream_body: dict[str, Any],
    body: bytes,
    filename: str,
) -> None:
    gateway = governed.FakeGateway()
    manager = governed._manager(gateway, tmp_path / "assets")
    first = await governed._upload(
        manager,
        stream_body,
        b"original bytes\n",
        "answer.txt",
        key="worker-key",
    )

    with pytest.raises(ServiceError) as raised:
        await governed._upload(
            manager,
            stream_body,
            body,
            filename,
            key="worker-key",
        )

    assert (raised.value.status_code, raised.value.error) == (
        409,
        "upload_operation_conflict",
    )
    assert len(gateway.uploads) == 1
    stored = await manager.download_asset(governed._TASK_ID, first["asset_id"])
    assert stored[0] == b"original bytes\n"
    assert governed._files(tmp_path / "assets", ".staging") == []


async def test_input_ready_replay_rejects_changed_bytes(
    tmp_path: Path,
    stream_body: dict[str, Any],
) -> None:
    gateway = governed.FakeGateway()
    manager = governed._manager(gateway, tmp_path / "assets")
    first = await governed._upload_input(
        manager,
        stream_body,
        b"# original\n",
        key="input-key",
    )

    with pytest.raises(ServiceError) as raised:
        await governed._upload_input(
            manager,
            stream_body,
            b"# changed\n",
            key="input-key",
        )

    assert (raised.value.status_code, raised.value.error) == (
        409,
        "upload_operation_conflict",
    )
    assert len(gateway.uploads) == 1
    stored = await manager.download_asset(
        governed._TASK_ID,
        f"asset-{first['artifact_id']}",
    )
    assert stored[0] == b"# original\n"
    assert governed._files(tmp_path / "assets", ".staging") == []


async def test_concurrent_changed_uploads_have_one_winner_and_one_conflict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def parsed_upload(
        request: _BodyRequest,
        _limits: object,
        _content_length: int | None,
        write_chunk: Any,
    ) -> ParsedAssetUpload:
        await write_chunk(request.body)
        await asyncio.sleep(0)
        return ParsedAssetUpload(
            filename="answer.txt",
            content_type="text/plain",
            size_bytes=len(request.body),
            content_hash=hashlib.sha256(request.body).hexdigest(),
        )

    monkeypatch.setattr(
        "task_board_service.services.asset_manager.stream_asset_upload",
        parsed_upload,
    )
    gateway = governed.FakeGateway()
    root = tmp_path / "assets"
    manager = governed._manager(gateway, root)

    async def upload(body: bytes) -> dict[str, Any]:
        return await manager.upload_streaming_asset(
            task_id=governed._TASK_ID,
            token="token",
            request=_BodyRequest(body),  # type: ignore[arg-type]
            limits=governed._LIMITS,
            quota=governed._QUOTA,
            idempotency_key="shared-key",
        )

    outcomes = await asyncio.gather(
        upload(b"first bytes\n"),
        upload(b"second bytes\n"),
        return_exceptions=True,
    )

    successes = [outcome for outcome in outcomes if isinstance(outcome, dict)]
    conflicts = [outcome for outcome in outcomes if isinstance(outcome, ServiceError)]
    assert len(successes) == 1
    assert len(conflicts) == 1
    assert conflicts[0].status_code == 409
    assert conflicts[0].error in {"upload_operation_conflict", "upload_pending"}
    assert len(gateway.uploads) == 1
    assert len(governed._files(root, "live")) == 1
    assert governed._files(root, ".staging") == []

    stored = await manager.download_asset(governed._TASK_ID, successes[0]["asset_id"])
    assert stored[0] in {b"first bytes\n", b"second bytes\n"}

"""Lost-response and interrupted-upload recovery for input task postings."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
import test_u_input_posting_browser as input_browser
from mp05_posting_fixtures import POSTING_TERMS
from playwright.sync_api import expect
from test_u_input_posting_browser import (
    PAGE_HTML,
    PAGE_URL,
    PUBLICATION_ID,
    TASK_ID,
    TASK_POSTING_JS_PATH,
    _envelope,
    _record,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from playwright.sync_api import Page, Route

pytestmark = pytest.mark.unit
browser = input_browser.browser
page = input_browser.page


def _fill_posting(page: Page, files: list[Path]) -> None:
    for selector, key in (
        ("#f-title", "title"),
        ("#f-spec", "spec"),
        ("#f-reward", "reward"),
        ("#f-bid-dl", "bidding_deadline_seconds"),
        ("#f-accept-window", "acceptance_window_seconds"),
        ("#f-exec-dl", "execution_deadline_seconds"),
        ("#f-rev-dl", "review_deadline_seconds"),
    ):
        page.locator(selector).fill(str(POSTING_TERMS[key]))
    page.locator("#f-inputs").set_input_files([str(path) for path in files])


def _serve_page(route: Route) -> bool:
    if route.request.url.endswith("/api/proxy/browser-config"):
        route.fulfill(
            status=200,
            json={"csrf_header_name": "X-ATE-CSRF", "csrf_header_value": "local-operator"},
        )
        return True
    if route.request.url.endswith("/assets/task-posting.js"):
        route.fulfill(
            status=200,
            content_type="application/javascript",
            body=TASK_POSTING_JS_PATH.read_text(),
        )
        return True
    if route.request.url == PAGE_URL:
        route.fulfill(status=200, content_type="text/html", body=PAGE_HTML)
        return True
    return False


def _interrupted_upload_router(
    record: dict[str, object],
    calls: list[tuple[str, str | None]],
    state: dict[str, bool],
) -> Callable[[Route], None]:
    def route_request(route: Route) -> None:
        if _serve_page(route):
            return
        url = route.request.url
        if url.endswith("/api/proxy/task-publications/prepare"):
            calls.append(("prepare", None))
            route.fulfill(status=200, json=record)
        elif url.endswith(f"/{PUBLICATION_ID}/admit"):
            calls.append(("admit", None))
            route.fulfill(status=202, json=_envelope(record, "awaiting_inputs"))
        elif url.endswith(f"/{PUBLICATION_ID}/inputs"):
            key = route.request.headers.get("idempotency-key")
            calls.append(("inputs", key))
            if key == f"{PUBLICATION_ID}:input:1" and state["second_upload_fails"]:
                state["second_upload_fails"] = False
                route.abort("connectionreset")
            else:
                route.fulfill(status=201, json={"artifact_id": "x", "role": "input"})
        elif url.endswith(f"/{PUBLICATION_ID}/publish"):
            calls.append(("publish", None))
            route.fulfill(status=201, json=_envelope(record, "published"))
        else:
            route.abort()

    return route_request


def test_lost_publish_reply_reuses_saved_publication(page: Page, tmp_path: Path) -> None:
    record = _record(1)
    calls: list[str] = []
    publish_attempts = 0

    def route_request(route: Route) -> None:
        nonlocal publish_attempts
        if _serve_page(route):
            return
        url = route.request.url
        if url.endswith("/api/proxy/task-publications/prepare"):
            calls.append("prepare")
            route.fulfill(status=200, json=record)
        elif url.endswith(f"/{PUBLICATION_ID}/admit"):
            calls.append("admit")
            state = "published" if publish_attempts > 0 else "awaiting_inputs"
            route.fulfill(status=202, json=_envelope(record, state))
        elif url.endswith(f"/{PUBLICATION_ID}/inputs"):
            calls.append("inputs")
            route.fulfill(status=201, json={"artifact_id": "x", "role": "input"})
        elif url.endswith(f"/{PUBLICATION_ID}/publish"):
            calls.append("publish")
            publish_attempts += 1
            route.abort("connectionreset")
        else:
            route.abort()

    source = tmp_path / "input.txt"
    source.write_text("3 7 11\n")
    page.route("http://localhost/**", route_request)
    page.goto(PAGE_URL)
    page.wait_for_function("() => window.__postingReady === true")
    _fill_posting(page, [source])
    page.locator("#btn-post-task").click()
    expect(
        page.locator("#post-error").get_by_text("Resume saved posting", exact=True)
    ).to_be_visible()

    page.reload()
    page.wait_for_function("() => window.__postingReady === true")
    expect(page.locator("#btn-post-task")).to_have_text("Resume saved posting")
    expect(page.get_by_text("Post as a new task", exact=True)).to_be_visible()
    page.evaluate(
        "() => { document.getElementById('btn-post-task').click(); "
        "document.getElementById('btn-post-task').click(); }"
    )

    link = page.locator(f'[data-task-posting-link="{TASK_ID}"]')
    expect(link).to_be_visible()
    assert calls == ["prepare", "admit", "inputs", "publish", "admit"]
    assert (
        page.evaluate(
            "() => Array.from({length: localStorage.length}, (_, i) => localStorage.key(i))"
            ".filter(key => key.startsWith('ate.task-posting:v2:')).length"
        )
        == 1
    )


def test_lost_admit_reply_reuses_journaled_files(page: Page, tmp_path: Path) -> None:
    record = _record(1)
    calls: list[str] = []
    admit_attempts = 0

    def route_request(route: Route) -> None:
        nonlocal admit_attempts
        if _serve_page(route):
            return
        url = route.request.url
        if url.endswith("/api/proxy/task-publications/prepare"):
            calls.append("prepare")
            route.fulfill(status=200, json=record)
        elif url.endswith(f"/{PUBLICATION_ID}/admit"):
            calls.append("admit")
            admit_attempts += 1
            if admit_attempts == 1:
                route.abort("connectionreset")
            else:
                route.fulfill(status=202, json=_envelope(record, "awaiting_inputs"))
        elif url.endswith(f"/{PUBLICATION_ID}/inputs"):
            calls.append("inputs")
            route.fulfill(status=201, json={"artifact_id": "x", "role": "input"})
        elif url.endswith(f"/{PUBLICATION_ID}/publish"):
            calls.append("publish")
            route.fulfill(status=201, json=_envelope(record, "published"))
        else:
            route.abort()

    source = tmp_path / "input.txt"
    source.write_text("3 7 11\n")
    page.route("http://localhost/**", route_request)
    page.goto(PAGE_URL)
    page.wait_for_function("() => window.__postingReady === true")
    _fill_posting(page, [source])
    page.locator("#btn-post-task").click()
    expect(
        page.locator("#post-error").get_by_text("Resume saved posting", exact=True)
    ).to_be_visible()
    assert (
        page.evaluate(f"() => localStorage.getItem('ate.task-posting-files:v2:{PUBLICATION_ID}')")
        is not None
    )

    page.reload()
    page.wait_for_function("() => window.__postingReady === true")
    page.locator("#f-inputs").set_input_files(str(source))
    page.locator("#btn-post-task").click()

    expect(page.locator(f'[data-task-posting-link="{TASK_ID}"]')).to_be_visible()
    assert calls == ["prepare", "admit", "admit", "inputs", "publish"]


def test_completion_from_another_tab_cannot_start_a_new_posting(page: Page) -> None:
    record = _record(1)
    unexpected_calls: list[str] = []

    def route_request(route: Route) -> None:
        if _serve_page(route):
            return
        unexpected_calls.append(route.request.url)
        route.abort()

    page.route("http://localhost/**", route_request)
    page.goto(PAGE_URL)
    page.wait_for_function("() => window.__postingReady === true")
    page.evaluate(
        "record => localStorage.setItem('ate.task-posting:v2:' + "
        "record.intent.publication_operation_id, JSON.stringify(record))",
        record,
    )
    page.reload()
    page.wait_for_function("() => window.__postingReady === true")
    expect(page.locator("#btn-post-task")).to_have_text("Resume saved posting")

    page.evaluate(
        "record => localStorage.setItem('ate.task-posting-completion:v2:' + "
        "record.intent.publication_operation_id, JSON.stringify({"
        "task_id: record.intent.task_id, request_sha256: record.request_sha256}))",
        record,
    )
    page.locator("#btn-post-task").click()

    expect(page.locator(f'[data-task-posting-link="{TASK_ID}"]')).to_be_visible()
    assert unexpected_calls == []


def test_reload_requires_matching_files_then_resumes_same_slots(page: Page, tmp_path: Path) -> None:
    record = _record(2)
    calls: list[tuple[str, str | None]] = []
    route_request = _interrupted_upload_router(record, calls, {"second_upload_fails": True})

    first = tmp_path / "input.txt"
    first.write_text("3 7 11\n")
    second = tmp_path / "data.csv"
    second.write_text("a,b\n1,2\n")
    changed = tmp_path / "changed.csv"
    changed.write_text("a,b\n9,9\n")
    page.route("http://localhost/**", route_request)
    page.goto(PAGE_URL)
    page.wait_for_function("() => window.__postingReady === true")
    _fill_posting(page, [first, second])
    page.locator("#btn-post-task").click()
    expect(page.locator("#post-error")).to_contain_text("Failed to fetch")

    metadata_raw = page.evaluate(
        f"() => localStorage.getItem('ate.task-posting-files:v2:{PUBLICATION_ID}')"
    )
    metadata = json.loads(metadata_raw)
    assert [slot["name"] for slot in metadata["slots"]] == ["input.txt", "data.csv"]
    assert all(len(slot["sha256"]) == 64 for slot in metadata["slots"])

    page.reload()
    page.wait_for_function("() => window.__postingReady === true")
    page.locator("#f-inputs").set_input_files([str(first), str(changed)])
    upload_count = [name for name, _ in calls].count("inputs")
    page.locator("#btn-post-task").click()
    expect(page.locator("#post-error")).to_contain_text("does not match")
    assert [name for name, _ in calls].count("prepare") == 1
    assert [name for name, _ in calls].count("inputs") == upload_count

    page.locator("#f-inputs").set_input_files([str(first), str(second)])
    page.locator("#btn-post-task").click()
    expect(page.locator(f'[data-task-posting-link="{TASK_ID}"]')).to_be_visible()

    assert [name for name, _ in calls].count("prepare") == 1
    assert [key for name, key in calls if name == "inputs"] == [
        f"{PUBLICATION_ID}:input:0",
        f"{PUBLICATION_ID}:input:1",
        f"{PUBLICATION_ID}:input:0",
        f"{PUBLICATION_ID}:input:1",
    ]

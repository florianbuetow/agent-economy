"""A lost upload reply followed by a lost publish reply still locks funds once."""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING

import pytest
import test_mp05_live_posting_conservation as live
from mp05_live_posting_conservation import operator_balance
from playwright.sync_api import expect

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import BrowserContext

pytestmark = [pytest.mark.integration, pytest.mark.e2e, pytest.mark.slow]
live_runtime = live.live_runtime


def test_repeated_loss_conserves_one_input_publication(
    e2e_context: BrowserContext, live_runtime: live.IsolatedRuntime, tmp_path: Path
) -> None:
    base = live_runtime.service_url("ui")
    db = live_runtime.run_dir / "data" / "economy.db"
    page = e2e_context.new_page()
    # Let Chromium stream the original multipart body. Drop only the response
    # after the real service commits, retaining the failure schedule on reload.
    page.add_init_script("""
        const send = window.fetch.bind(window);
        window.fetch = async (url, opts) => {
            const response = await send(url, opts);
            const lost = JSON.parse(sessionStorage.getItem('lost') || '[]');
            const step = ['admit', 'inputs', 'publish'][lost.length];
            if (response.ok && String(url).includes('/task-publications/') &&
                String(url).endsWith('/' + step)) {
                lost.push(String(url));
                sessionStorage.setItem('lost', JSON.stringify(lost));
                throw new TypeError('Simulated lost ' + step + ' response');
            }
            return response;
        };
    """)
    page.goto(f"{base}/task.html")
    operator = page.request.get(f"{base}/api/proxy/identity").json()["agent_id"]
    before = operator_balance(db, operator)
    source = tmp_path / "input.txt"
    source.write_text("Add 4 and 5.")
    live._fill_form(page)
    page.locator("#f-inputs").set_input_files(source)
    post = page.locator("#btn-post-task")
    post.click()
    error = page.locator("#post-error")
    expect(error).to_contain_text("Simulated lost admit response", timeout=15000)
    for step in ("inputs", "publish"):
        page.reload()
        expect(post).to_have_text("Resume saved posting")
        page.locator("#f-inputs").set_input_files(source)
        post.click()
        expect(error).to_contain_text(f"Simulated lost {step} response", timeout=15000)
    lost = page.evaluate("JSON.parse(sessionStorage.getItem('lost'))")
    assert len(lost) == 3
    assert len({url.rsplit("/", 1)[0] for url in lost}) == 1
    page.reload()
    expect(post).to_have_text("Resume saved posting")
    post.click()
    link = page.locator("[data-task-posting-link]")
    expect(link).to_be_visible()
    task_id = link.get_attribute("data-task-posting-link")
    with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
        assert conn.execute("SELECT task_id FROM board_tasks").fetchall() == [(task_id,)]
        assert conn.execute("SELECT task_id FROM bank_escrow").fetchall() == [(task_id,)]
        assert conn.execute(
            "SELECT reference FROM bank_transactions WHERE type='escrow_lock'"
        ).fetchall() == [(task_id,)]
        uploads = conn.execute("SELECT state, content_sha256 FROM board_artifact_uploads")
        assert uploads.fetchall() == [("ready", hashlib.sha256(source.read_bytes()).hexdigest())]
    assert operator_balance(db, operator) == before - live._REWARD

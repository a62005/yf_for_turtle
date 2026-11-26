import json
import time
from unittest.mock import MagicMock, patch

import pytest

from src import web_login_bridge
from src.web_login_bridge import (
    RemoteLoginWorker,
    shutdown_all_login_workers,
    save_auth_failure_snapshot,
)
from src.web_agent_fetcher import WebAgentFetcher, LeagueWebAuthError


def _build_mock_playwright():
    mock_playwright = MagicMock()
    mock_browser = MagicMock()
    mock_context = MagicMock()
    mock_page = MagicMock()
    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context
    mock_context.new_page.return_value = mock_page
    mock_context.pages = [mock_page]
    return mock_playwright, mock_browser, mock_context, mock_page


def test_shutdown_all_login_workers_closes_browser_and_joins_thread(tmp_path):
    mock_playwright, mock_browser, _, _ = _build_mock_playwright()

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_login_bridge.sync_playwright") as mock_pw_ctx:
        mock_pw_ctx.return_value.__enter__.return_value = mock_playwright

        worker = RemoteLoginWorker(league_id="nba.l.12345", chat_id="chat_test")
        with web_login_bridge._WORKERS_LOCK:
            web_login_bridge._ACTIVE_WORKERS["chat_test:nba.l.12345"] = worker

        # 等待執行緒進入命令迴圈
        deadline = time.time() + 3
        while not mock_playwright.chromium.launch.called and time.time() < deadline:
            time.sleep(0.05)
        assert worker.thread.is_alive()

        closed_count = shutdown_all_login_workers(timeout=5.0)

    assert closed_count == 1
    assert not worker.thread.is_alive()
    mock_browser.close.assert_called_once()
    assert web_login_bridge._ACTIVE_WORKERS == {}


def test_shutdown_all_login_workers_noop_when_empty():
    with web_login_bridge._WORKERS_LOCK:
        web_login_bridge._ACTIVE_WORKERS.clear()
    assert shutdown_all_login_workers(timeout=0.1) == 0


def test_save_auth_failure_snapshot_writes_info_without_cookie_values(tmp_path):
    page = MagicMock()
    page.url = "https://login.yahoo.com/?.done=xxx"
    page.title.return_value = "Yahoo 登入"
    page.context.cookies.return_value = [
        {"domain": ".yahoo.com", "name": "T", "value": "SECRET_VALUE"},
        {"domain": ".google.com", "name": "NID", "value": "OTHER"},
    ]

    with patch("src.utils.path_utils.LOGS_DIR", str(tmp_path)):
        png_path = save_auth_failure_snapshot(page, "nba.l.12345", "尚在 Yahoo 登入頁面", source="scrape")

    snap_dir = tmp_path / "auth_failures"
    json_files = list(snap_dir.glob("*.json"))
    assert len(json_files) == 1
    content = json_files[0].read_text(encoding="utf-8")
    info = json.loads(content)
    assert info["url"] == "https://login.yahoo.com/?.done=xxx"
    assert info["title"] == "Yahoo 登入"
    assert info["reason"] == "尚在 Yahoo 登入頁面"
    assert info["cookie_names"] == [".yahoo.com:T"]
    assert "SECRET_VALUE" not in content
    assert png_path.endswith(".png")
    page.screenshot.assert_called_once_with(path=png_path, full_page=True)


def test_save_auth_failure_snapshot_prunes_old_files(tmp_path):
    snap_dir = tmp_path / "auth_failures"
    snap_dir.mkdir()
    for i in range(5):
        (snap_dir / f"20260101_00000{i}_scrape_x.json").write_text("{}", encoding="utf-8")
        (snap_dir / f"20260101_00000{i}_scrape_x.png").write_bytes(b"")

    page = MagicMock()
    page.url = "https://login.yahoo.com"
    page.title.return_value = ""
    page.context.cookies.return_value = []

    with patch("src.utils.path_utils.LOGS_DIR", str(tmp_path)):
        save_auth_failure_snapshot(page, "nba.l.12345", "r", source="scrape", keep=3)

    remaining = sorted(p.name for p in snap_dir.glob("*.json"))
    assert len(remaining) == 3
    assert "20260101_000000_scrape_x.json" not in remaining
    assert not (snap_dir / "20260101_000000_scrape_x.png").exists()


def test_scrape_league_pages_saves_snapshot_on_auth_failure(tmp_path):
    fetcher = WebAgentFetcher(league_id="nba.l.12345", api_key="dummy")
    mock_playwright, mock_browser, _, mock_page = _build_mock_playwright()
    state_file = tmp_path / "league" / "nba" / "12345" / "yahoo_web_state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text('{"cookies": []}', encoding="utf-8")

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.sync_playwright") as mock_pw_ctx, \
         patch("src.web_agent_fetcher.is_page_authorized_for_league", return_value=(False, "尚在 Yahoo 登入頁面")), \
         patch("src.web_agent_fetcher.save_auth_failure_snapshot") as mock_snapshot:
        mock_pw_ctx.return_value.__enter__.return_value = mock_playwright

        with pytest.raises(LeagueWebAuthError):
            fetcher._scrape_league_pages("nba.l.12345", "2026-11-25")

    mock_snapshot.assert_called_once_with(mock_page, "nba.l.12345", "尚在 Yahoo 登入頁面", source="scrape")
    mock_browser.close.assert_called_once()

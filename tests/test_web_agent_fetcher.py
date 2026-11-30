import os
import json
import pytest
from unittest.mock import MagicMock, patch
from src.web_agent_fetcher import (
    WebAgentFetcher,
    LeagueWebAuthError,
    build_league_url,
    clean_old_images,
    run_web_agent_push,
)
from src.handlers.set_league_id_handler import SetLeagueIdHandler
from src.web_login_bridge import bind_web_login_to_set_league_handler
from src.config import current_chat_id


def test_build_league_url_nba_and_mlb():
    sport, raw_id, url = build_league_url("nba.l.49432")
    assert sport == "nba"
    assert raw_id == "49432"
    assert url == "https://basketball.fantasysports.yahoo.com/nba/49432"

    sport_m, raw_id_m, url_m = build_league_url("mlb.l.62358")
    assert sport_m == "mlb"
    assert raw_id_m == "62358"
    assert url_m == "https://baseball.fantasysports.yahoo.com/b1/62358"


def test_normalize_team_list_maps_names_and_strips_participation_and_normalizes_pct():
    fetcher = WebAgentFetcher(
        team_mapping={"1": "自訂隊名A"},
        league_id="nba.l.49432",
        api_key="dummy_key"
    )
    raw_list = [
        {
            "team_id": "1",
            "name": "Original A",
            "stats": {
                "FGM/FGA": "40/80",
                "FG%": "50.0%",
                "FTM/FTA": "15/20",
                "FT%": 75.0,
                "3PTM": 10,
                "PTS": 105,
                "REB": 42,
                "AST": 25,
                "STL": 8,
                "BLK": 4,
                "TO": 12,
                "Today Player": 5,
                "GP_PLAYED": 20,
                "GP_TOTAL": 40
            }
        }
    ]
    normalized = fetcher._normalize_team_list(raw_list, is_daily=True)
    assert len(normalized) == 1
    team = normalized[0]
    assert team["name"] == "自訂隊名A"
    assert team["stats"]["FGM/A"] == "40/80"
    assert team["stats"]["FTM/A"] == "15/20"
    assert team["stats"]["3PT"] == 10
    assert team["stats"]["ST"] == 8
    assert team["stats"]["FG%"] == pytest.approx(0.50)
    assert team["stats"]["FT%"] == pytest.approx(0.75)
    assert team["stats"]["Today Player"] == 5
    assert "Game Player" not in team["stats"]
    assert "GP_PLAYED" not in team["stats"]

    # 驗證 is_daily=False (當週戰績) 僅包含 Game Player，不包含 Today Player
    weekly_raw = [
        {
            "team_id": "1",
            "name": "Original A",
            "stats": {
                "PTS": 500,
                "Today Player": 5,
                "Game Player": "20 / 40"
            }
        }
    ]
    weekly_normalized = fetcher._normalize_team_list(weekly_raw, is_daily=False)
    w_team = weekly_normalized[0]
    assert "Today Player" not in w_team["stats"]
    assert w_team["stats"]["Game Player"] == "20 / 40"


def test_clean_old_images_preserves_local_images(tmp_path):
    old_png = tmp_path / "2026-10-19_combined.png"
    old_png.write_bytes(b"fake_png")
    other_file = tmp_path / "keep.txt"
    other_file.write_text("keep")

    clean_old_images(str(tmp_path))

    # 遵循與 API 模式相同之原則，保留本地端歷史圖片不予清除
    assert old_png.exists()
    assert other_file.exists()


@patch("src.web_agent_fetcher.capture_html_to_png")
@patch("src.web_agent_fetcher.render_stats_html", return_value="<html></html>")
@patch("src.web_agent_fetcher.process_stats_for_visual", return_value=[{"label": "PTS", "rows": []}])
@patch("src.web_agent_fetcher.WebAgentFetcher.fetch_daily_and_weekly_stats")
@patch("linebot.v3.messaging.ApiClient")
@patch("linebot.v3.messaging.MessagingApi")
def test_run_web_agent_push_no_json_saved_and_pushes_image(
    mock_messaging_api,
    mock_api_client,
    mock_fetch,
    mock_process,
    mock_render,
    mock_capture,
    tmp_path
):
    mock_fetch.return_value = (
        {"team_stats": [{"team_id": "1", "name": "Team 1", "stats": {"PTS": 100}}]},
        {"team_stats": [{"team_id": "1", "name": "Team 1", "stats": {"PTS": 500}}]}
    )
    img_dir = tmp_path / "league" / "nba" / "12345" / "image"
    img_dir.mkdir(parents=True)
    stale_img = img_dir / "2026-10-01_combined.png"
    stale_img.write_bytes(b"old")

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.load_config", return_value={
             "LEAGUE_ID": "nba.l.12345",
             "LINE_CHANNEL_ACCESS_TOKEN": "token_123",
             "SERVER_URL": "https://example.ngrok.app",
             "LLM_API_KEY": "key_123",
             "LLM_MODEL": "gemini-2.5-flash"
         }):
        run_web_agent_push(league_id="nba.l.12345", reply_to="C_group_1", target_date="2026-10-20", send_push=True)

    assert stale_img.exists()
    mock_capture.assert_called_once()
    captured_path = mock_capture.call_args[0][1]
    assert captured_path.endswith("2026-10-20_combined.png")
    assert not (tmp_path / "league" / "nba" / "12345" / "daily").exists()
    assert not (tmp_path / "league" / "nba" / "12345" / "weekly").exists()

    mock_messaging_api.return_value.push_message.assert_called_once()
    push_req = mock_messaging_api.return_value.push_message.call_args[0][0]
    assert push_req.to == "C_group_1"
    assert push_req.messages[0].original_content_url == "https://example.ngrok.app/images/nba/12345/2026-10-20_combined.png"


@patch("src.web_agent_fetcher.capture_html_to_png")
@patch("src.web_agent_fetcher.WebAgentFetcher.fetch_daily_and_weekly_stats")
@patch("linebot.v3.messaging.ApiClient")
@patch("linebot.v3.messaging.MessagingApi")
def test_run_web_agent_fetch_only_does_not_push_message(
    mock_messaging_api,
    mock_api_client,
    mock_fetch,
    mock_capture,
    tmp_path
):
    mock_fetch.return_value = (
        {"team_stats": [{"team_id": "1", "name": "Team 1", "stats": {"PTS": 100}}]},
        {"team_stats": [{"team_id": "1", "name": "Team 1", "stats": {"PTS": 500}}]}
    )
    img_dir = tmp_path / "league" / "nba" / "12345" / "image"
    img_dir.mkdir(parents=True)

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.load_config", return_value={
             "LEAGUE_ID": "nba.l.12345",
             "LINE_CHANNEL_ACCESS_TOKEN": "token_123",
             "SERVER_URL": "https://example.ngrok.app",
             "LLM_API_KEY": "key_123",
             "LLM_MODEL": "gemini-2.5-flash"
         }):
        # 預設 send_push=False
        run_web_agent_push(league_id="nba.l.12345", reply_to="C_group_1", target_date="2026-10-20")

    mock_capture.assert_called_once()
    # 驗證關閉主動推播：不呼叫 push_message
    mock_messaging_api.return_value.push_message.assert_not_called()


@patch("src.web_agent_fetcher.capture_html_to_png")
@patch("src.web_agent_fetcher.WebAgentFetcher.fetch_daily_and_weekly_stats")
@patch("linebot.v3.messaging.ApiClient")
@patch("linebot.v3.messaging.MessagingApi")
def test_run_web_agent_push_unauthenticated_sends_login_url_without_fake_image(
    mock_messaging_api,
    mock_api_client,
    mock_fetch,
    mock_capture,
    tmp_path
):
    mock_fetch.side_effect = LeagueWebAuthError("尚未登入或無檢視權限")

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.load_config", return_value={
             "LEAGUE_ID": "nba.l.49432",
             "LINE_CHANNEL_ACCESS_TOKEN": "token_123",
             "SERVER_URL": "https://example.ngrok.app",
             "LLM_API_KEY": "key_123"
         }), \
         patch("src.web_login_bridge.load_config", return_value={
             "SERVER_URL": "https://example.ngrok.app"
         }):
        run_web_agent_push(league_id="nba.l.49432", reply_to="C_group_49432", target_date="2026-10-20")

    # 絕不生成假圖片
    mock_capture.assert_not_called()
    # 群組不推播登入失效通知
    mock_messaging_api.return_value.push_message.assert_not_called()


@patch("src.web_agent_fetcher.capture_html_to_png")
@patch("src.web_agent_fetcher.WebAgentFetcher.fetch_daily_and_weekly_stats")
@patch("linebot.v3.messaging.ApiClient")
@patch("linebot.v3.messaging.MessagingApi")
def test_run_web_agent_push_unauthenticated_sends_login_url_to_personal_chat(
    mock_messaging_api,
    mock_api_client,
    mock_fetch,
    mock_capture,
    tmp_path
):
    mock_fetch.side_effect = LeagueWebAuthError("尚未登入或無檢視權限")

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.load_config", return_value={
             "LEAGUE_ID": "nba.l.49432",
             "LINE_CHANNEL_ACCESS_TOKEN": "token_123",
             "SERVER_URL": "https://example.ngrok.app",
             "LLM_API_KEY": "key_123"
         }), \
         patch("src.web_login_bridge.load_config", return_value={
             "SERVER_URL": "https://example.ngrok.app"
         }):
        run_web_agent_push(league_id="nba.l.49432", reply_to="U_user_49432", target_date="2026-10-20")

    mock_capture.assert_not_called()
    mock_messaging_api.return_value.push_message.assert_called_once()
    push_req = mock_messaging_api.return_value.push_message.call_args[0][0]
    assert push_req.to == "U_user_49432"
    assert "https://example.ngrok.app/yahoo/web-login?league_id=nba.l.49432&chat_id=U_user_49432" in push_req.messages[0].text


def test_is_group_chat():
    from src.utils.line_target import is_group_chat
    assert is_group_chat("C123")
    assert is_group_chat("R123")
    assert not is_group_chat("U123")
    assert not is_group_chat("")
    assert not is_group_chat(None)


def test_remote_login_worker_skips_success_push_for_group():
    from src.web_login_bridge import RemoteLoginWorker
    worker = RemoteLoginWorker.__new__(RemoteLoginWorker)
    worker.chat_id = "C_group"
    worker.league_id = "nba.l.49432"
    with patch("src.web_login_bridge.MessagingApi") as mock_api:
        worker._notify_line_success()
    mock_api.assert_not_called()


def test_set_league_id_handler_with_web_login_provides_login_url_when_not_logged_in(tmp_path):
    handler = bind_web_login_to_set_league_handler(SetLeagueIdHandler())
    handler.reply_text = MagicMock()

    event = MagicMock()
    event.message.text = "#設置聯盟ID 49432"
    event.source.user_id = "U_manager_1"
    config = MagicMock()

    token = current_chat_id.set("C_group_test")
    try:
        with patch("src.web_login_bridge.DATA_DIR", str(tmp_path)), \
             patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
             patch("src.web_login_bridge.verify_league_web_access", return_value=(False, {})), \
             patch("src.web_login_bridge.load_config", return_value={"SERVER_URL": "https://my-bot.ngrok.app"}), \
             patch("src.utils.security.security_manager._load_json", return_value={}), \
             patch("src.utils.security.security_manager.set_league_owner"), \
             patch("src.utils.security.security_manager.set_league_authorized"):
            handler.execute(event, config)

        handler.reply_text.assert_called_once()
        reply_msg = handler.reply_text.call_args[0][2]
        assert "nba.l.49432" in reply_msg
        assert "https://my-bot.ngrok.app/yahoo/web-login?league_id=nba.l.49432&chat_id=C_group_test" in reply_msg
    finally:
        current_chat_id.reset(token)


def test_set_league_id_handler_with_web_login_binds_immediately_when_already_logged_in(tmp_path):
    handler = bind_web_login_to_set_league_handler(SetLeagueIdHandler())
    handler.reply_text = MagicMock()

    event = MagicMock()
    event.message.text = "#設置聯盟ID 49432"
    event.source.user_id = "U_manager_1"
    config = MagicMock()

    token = current_chat_id.set("C_group_test")
    try:
        with patch("src.web_login_bridge.DATA_DIR", str(tmp_path)), \
             patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
             patch("src.web_login_bridge.verify_league_web_access", return_value=(True, {"1": "Team Alpha", "2": "Team Beta"})), \
             patch("src.utils.security.security_manager._load_json", return_value={}), \
             patch("src.utils.security.security_manager.set_league_owner"), \
             patch("src.utils.security.security_manager.set_league_authorized") as mock_auth:
            handler.execute(event, config)

        mock_auth.assert_called_with("nba.l.49432", True)
        handler.reply_text.assert_called_once_with(
            event, config, "✅ 成功將此聊天室綁定至聯賽 ID：nba.l.49432"
        )
    finally:
        current_chat_id.reset(token)


def test_web_login_blueprint_routes():
    import bot
    client = bot.app.test_client()

    with patch("src.web_login_bridge.get_or_create_login_worker") as mock_get_worker:
        mock_worker = MagicMock()
        mock_worker.execute_action.return_value = {
            "authorized": False,
            "url": "https://login.yahoo.com",
            "status": "尚在 Yahoo 登入頁面",
            "image_b64": "ZmFrZQ=="
        }
        mock_get_worker.return_value = mock_worker

        resp = client.get("/yahoo/web-login?league_id=nba.l.49432&chat_id=C_group_1")
        assert resp.status_code == 200
        assert "nba.l.49432" in resp.get_data(as_text=True)

        act_resp = client.post(
            "/yahoo/web-login/action",
            json={"league_id": "nba.l.49432", "chat_id": "C_group_1", "action": "snapshot"}
        )
        assert act_resp.status_code == 200
        assert act_resp.get_json()["authorized"] is False


def test_inspect_yahoo_login_stage_detects_username_password_and_otp():
    from playwright.sync_api import sync_playwright
    from src.web_login_bridge import inspect_yahoo_login_stage

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()

            # 1. Username step
            page.set_content('<html><body><input id="login-username" type="text" style="width:200px;height:40px;" /></body></html>')
            s1 = inspect_yahoo_login_stage(page)
            assert s1["stage"] == "username"

            # 2. Password step (even when hidden username input still exists in DOM)
            page.set_content(
                '<html><body>'
                '<input id="login-username" type="text" style="display:none;" />'
                '<input id="login-passwd" type="password" style="width:200px;height:40px;" />'
                '</body></html>'
            )
            s2 = inspect_yahoo_login_stage(page)
            assert s2["stage"] == "password"
            assert s2["input_type"] == "password"

            # 3. OTP step
            page.set_content(
                '<html><body>'
                '<div class="challenge-desc" style="width:200px;height:30px;">已傳送驗證碼至 0912***</div>'
                '<input id="verification-code-field" type="text" style="width:200px;height:40px;" />'
                '</body></html>'
            )
            s3 = inspect_yahoo_login_stage(page)
            assert s3["stage"] == "otp"
        finally:
            browser.close()


def test_default_agent_model_is_gemini_3_5_flash():
    from src.web_agent_fetcher import DEFAULT_AGENT_MODEL
    fetcher = WebAgentFetcher(league_id="nba.l.49432", api_key="dummy")
    assert DEFAULT_AGENT_MODEL == "gemini-3.5-flash"
    assert fetcher.model_name == "gemini-3.5-flash"


def test_already_set_league_id_skips_relogin_when_state_and_mapping_exist(tmp_path):
    league_dir = tmp_path / "league" / "nba" / "49432"
    league_dir.mkdir(parents=True)
    (league_dir / "yahoo_web_state.json").write_text('{"cookies": []}', encoding="utf-8")
    (league_dir / "team_mapping.json").write_text(
        json.dumps({"1": "隊伍一", "2": "隊伍二"}, ensure_ascii=False),
        encoding="utf-8"
    )

    handler = bind_web_login_to_set_league_handler(SetLeagueIdHandler())
    handler.reply_text = MagicMock()

    event = MagicMock()
    event.message.text = "#設置聯盟ID 49432"
    event.source.user_id = "U_manager_1"
    config = MagicMock()

    token = current_chat_id.set("C_group_test")
    try:
        with patch("src.web_login_bridge.DATA_DIR", str(tmp_path)), \
             patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
             patch("src.web_login_bridge.verify_league_web_access") as mock_verify, \
             patch("src.utils.security.security_manager._load_json", return_value={}), \
             patch("src.utils.security.security_manager.set_league_owner"), \
             patch("src.utils.security.security_manager.set_league_authorized"):
            handler.execute(event, config)

        # 已設置過且已有 yahoo_web_state.json 與 team_mapping.json，不需再次觸發瀏覽器登入驗證
        mock_verify.assert_not_called()
        handler.reply_text.assert_called_once_with(
            event, config, "✅ 成功將此聊天室綁定至聯賽 ID：nba.l.49432"
        )
    finally:
        current_chat_id.reset(token)


def test_set_league_id_without_mapping_uses_agent_to_populate_team_mapping(tmp_path):
    from src.web_login_bridge import save_discovered_team_mapping

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.WebAgentFetcher.fetch_team_mapping_via_agent", return_value={"1": "AI擷取隊伍A", "2": "AI擷取隊伍B"}):
        result = save_discovered_team_mapping("nba.l.49432")

    assert result == {"1": "AI擷取隊伍A", "2": "AI擷取隊伍B"}
    mapping_file = tmp_path / "league" / "nba" / "49432" / "team_mapping.json"
    assert mapping_file.exists()
    saved = json.loads(mapping_file.read_text(encoding="utf-8"))
    assert saved["1"] == "AI擷取隊伍A"


def test_set_league_id_when_login_expired_prompts_user_to_relogin(tmp_path):
    league_dir = tmp_path / "league" / "nba" / "49432"
    league_dir.mkdir(parents=True)
    # 有舊的登入檔，但沒有 team_mapping 且登入已失效
    (league_dir / "yahoo_web_state.json").write_text('{"cookies": []}', encoding="utf-8")

    handler = bind_web_login_to_set_league_handler(SetLeagueIdHandler())
    handler.reply_text = MagicMock()

    event = MagicMock()
    event.message.text = "#設置聯盟ID 49432"
    event.source.user_id = "U_manager_1"
    config = MagicMock()

    token = current_chat_id.set("C_group_test")
    try:
        with patch("src.web_login_bridge.DATA_DIR", str(tmp_path)), \
             patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
             patch("src.web_login_bridge.verify_league_web_access", return_value=(False, {})), \
             patch("src.web_login_bridge.load_config", return_value={"SERVER_URL": "https://my-bot.ngrok.app"}), \
             patch("src.utils.security.security_manager._load_json", return_value={}), \
             patch("src.utils.security.security_manager.set_league_owner"), \
             patch("src.utils.security.security_manager.set_league_authorized"):
            handler.execute(event, config)

        handler.reply_text.assert_called_once()
        reply_msg = handler.reply_text.call_args[0][2]
        assert "登入狀態已失效" in reply_msg
        assert "重新登入" in reply_msg
        assert "https://my-bot.ngrok.app/yahoo/web-login?league_id=nba.l.49432&chat_id=C_group_test" in reply_msg
    finally:
        current_chat_id.reset(token)


def test_save_and_sync_league_storage_state_syncs_to_same_manager(tmp_path):
    from src.web_login_bridge import save_and_sync_league_storage_state

    mock_context = MagicMock()
    def fake_storage_state(path=None):
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"cookies": [{"name": "T", "value": "refreshed_val"}]}')
    mock_context.storage_state.side_effect = fake_storage_state

    fake_roles = {
        "nba.l.49432": {"manager": "U_mgr_1"},
        "nba.l.49434": {"manager": "U_mgr_1"},
        "nba.l.99999": {"manager": "U_other_user"}
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.utils.security.security_manager._load_json", return_value=fake_roles):
        saved_path = save_and_sync_league_storage_state(mock_context, "nba.l.49432")

    assert os.path.exists(saved_path)
    sync_target = tmp_path / "league" / "nba" / "49434" / "yahoo_web_state.json"
    assert sync_target.exists()
    assert "refreshed_val" in sync_target.read_text(encoding="utf-8")

    other_target = tmp_path / "league" / "nba" / "99999" / "yahoo_web_state.json"
    assert not other_target.exists()


def test_scrape_league_pages_calls_save_and_sync(tmp_path):
    fetcher = WebAgentFetcher(league_id="nba.l.49432", api_key="dummy")
    state_file = tmp_path / "league" / "nba" / "49432" / "yahoo_web_state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text('{"cookies": []}', encoding="utf-8")

    mock_playwright = MagicMock()
    mock_browser = MagicMock()
    mock_context = MagicMock()
    mock_page = MagicMock()

    mock_playwright.chromium.launch.return_value = mock_browser
    mock_browser.new_context.return_value = mock_context
    mock_context.pages = [mock_page]

    mock_page.evaluate.side_effect = [
        {"currWeek": 1, "dates": ["2026-11-04"], "prevWeek": 1, "nextWeek": 2},
        {"discovered_teams": [{"team_id": "1", "name": "Team A"}], "matchup_urls": [], "daily_pages": []}
    ]

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.sync_playwright") as mock_pw_ctx, \
         patch("src.web_agent_fetcher.is_page_authorized_for_league", return_value=(True, "OK")), \
         patch("src.web_agent_fetcher.save_and_sync_league_storage_state") as mock_save_sync:
        mock_pw_ctx.return_value.__enter__.return_value = mock_playwright

        scraped = fetcher._scrape_league_pages("nba.l.49432", "2026-11-04")
        assert scraped is not None
        mock_save_sync.assert_called_once_with(mock_context, "nba.l.49432")


def test_has_ongoing_games_and_run_web_agent_push_postpones_on_live_game(tmp_path):
    from src.web_agent_fetcher import has_ongoing_games_in_scraped_data, GamesInProgressError
    from src.scheduler import get_daily_schedule_state, clear_daily_schedule_state

    scraped_live = {
        "daily_pages": [
            {
                "team_id": "1",
                "tables": ["PG | Stephen Curry | @ LAL | Q4 02:15 | 28 | 5 | 7"]
            }
        ]
    }
    scraped_finished = {
        "daily_pages": [
            {
                "team_id": "1",
                "tables": ["PG | Stephen Curry | @ LAL | W 118-112 | 32 | 6 | 8"]
            }
        ]
    }
    assert has_ongoing_games_in_scraped_data(scraped_live, "nba") is True
    assert has_ongoing_games_in_scraped_data(scraped_finished, "nba") is False

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.scheduler.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.load_config", return_value={"LEAGUE_ID": "nba.l.49432", "LLM_API_KEY": "dummy"}), \
         patch("src.web_agent_fetcher.WebAgentFetcher.fetch_daily_and_weekly_stats", side_effect=GamesInProgressError("進行中")), \
         patch("src.web_agent_fetcher.capture_html_to_png") as mock_capture:
        clear_daily_schedule_state()
        run_web_agent_push(league_id="nba.l.49432", target_date="2026-11-05")
        mock_capture.assert_not_called()
        st = get_daily_schedule_state("2026-11-05")
        assert st is not None
        assert st["games_in_progress"] is True
        clear_daily_schedule_state()


def test_fetch_daily_and_weekly_stats_authoritative_override_for_today_and_game_player(tmp_path):
    fetcher = WebAgentFetcher(league_id="nba.l.49434", api_key="dummy")
    fake_scraped = {
        "discovered_teams": [{"team_id": "3", "name": "Serjinler"}, {"team_id": "6", "name": "胡哲"}],
        "daily_pages": [
            {"team_id": "3", "today_active_players": 10, "tables": []},
            {"team_id": "6", "today_active_players": 10, "tables": []}
        ],
        "weekly_pages": [
            {"games_played_map": {"3": "20/40", "6": "20/36"}, "tables": []}
        ]
    }
    # 模擬 AI 誤算板凳球員 (11人) 與被截斷的週人次 ("0/43")
    fake_parsed = {
        "games_in_progress": False,
        "daily_stats": {
            "team_stats": [
                {"team_id": "3", "name": "Serjinler", "stats": {"Today Player": 10, "PTS": 142}},
                {"team_id": "6", "name": "胡哲", "stats": {"Today Player": 11, "PTS": 173}}
            ]
        },
        "weekly_stats": {
            "team_stats": [
                {"team_id": "3", "name": "Serjinler", "stats": {"Game Player": "0/43", "PTS": 272}},
                {"team_id": "6", "name": "胡哲", "stats": {"Game Player": "0/36", "PTS": 342}}
            ]
        }
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch.object(fetcher, "_scrape_league_pages", return_value=fake_scraped), \
         patch.object(fetcher, "_parse_with_gemini", return_value=fake_parsed):
        d_stats, w_stats = fetcher.fetch_daily_and_weekly_stats("nba.l.49434", "2026-11-04")

    d_map = {t["team_id"]: t["stats"]["Today Player"] for t in d_stats["team_stats"]}
    w_map = {t["team_id"]: t["stats"]["Game Player"] for t in w_stats["team_stats"]}

    assert d_map["6"] == 10
    assert w_map["3"] == "20/40"
    assert w_map["6"] == "20/36"
    assert w_stats["matchups"] == [{"team1_id": "3", "team2_id": "6"}]
    assert d_stats["team_stats"][0]["official_name"] == "Serjinler"
    assert w_stats["team_stats"][0]["official_name"] == "Serjinler"


def test_sanitize_stat_categories_strips_hallucinated_at_in_9cat_and_keeps_in_11cat(tmp_path):
    fetcher = WebAgentFetcher(league_id="nba.l.49432", api_key="dummy")

    # 1. 9-CAT 聯盟 (表格標題不含 A/T，AI 卻在 weekly 腦補算出 A/T)
    scraped_9cat = {
        "discovered_teams": [{"team_id": "1", "name": "小謝"}],
        "daily_pages": [{"team_id": "1", "today_active_players": 6, "tables": ["Pos | Player | PTS | AST | TO"]}],
        "weekly_pages": [{"games_played_map": {"1": "6/40"}, "tables": ["Team | PTS | AST | TO | Score"]}]
    }
    parsed_9cat = {
        "games_in_progress": False,
        "daily_stats": {"team_stats": [{"team_id": "1", "name": "小謝", "stats": {"PTS": 108, "AST": 31, "TO": 12}}]},
        "weekly_stats": {"team_stats": [{"team_id": "1", "name": "小謝", "stats": {"PTS": 108, "AST": 31, "TO": 12, "A/T": 2.58}}]}
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch.object(fetcher, "_scrape_league_pages", return_value=scraped_9cat), \
         patch.object(fetcher, "_parse_with_gemini", return_value=parsed_9cat):
        d_9, w_9 = fetcher.fetch_daily_and_weekly_stats("nba.l.49432", "2026-11-09")

    assert "A/T" not in d_9["team_stats"][0]["stats"]
    assert "A/T" not in w_9["team_stats"][0]["stats"]

    # 2. 11-CAT 聯盟 (表格標題確實包含 DD 與 A/T)
    scraped_11cat = {
        "discovered_teams": [{"team_id": "1", "name": "肥儒"}],
        "daily_pages": [{"team_id": "1", "today_active_players": 8, "tables": ["Pos | Player | PTS | AST | TO | DD | A/T"]}],
        "weekly_pages": [{"games_played_map": {"1": "8/40"}, "tables": ["Team | PTS | AST | TO | DD | A/T | Score"]}]
    }
    parsed_11cat = {
        "games_in_progress": False,
        "daily_stats": {"team_stats": [{"team_id": "1", "name": "肥儒", "stats": {"PTS": 120, "AST": 30, "TO": 10, "DD": 2, "A/T": 3.0}}]},
        "weekly_stats": {"team_stats": [{"team_id": "1", "name": "肥儒", "stats": {"PTS": 120, "AST": 30, "TO": 10, "DD": 2, "A/T": 3.0}}]}
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch.object(fetcher, "_scrape_league_pages", return_value=scraped_11cat), \
         patch.object(fetcher, "_parse_with_gemini", return_value=parsed_11cat):
        d_11, w_11 = fetcher.fetch_daily_and_weekly_stats("nba.l.16645", "2026-11-09")

    assert d_11["team_stats"][0]["stats"]["DD"] == 2
    assert d_11["team_stats"][0]["stats"]["A/T"] == 3.0
    assert w_11["team_stats"][0]["stats"]["DD"] == 2
    assert w_11["team_stats"][0]["stats"]["A/T"] == 3.0


def test_deterministic_dom_table_extraction_bypasses_gemini_and_parses_exact_stats(tmp_path):
    fetcher = WebAgentFetcher(
        team_mapping={"6": "Andy", "10": "小謝"},
        league_id="nba.l.49432",
        api_key="dummy"
    )
    scraped_dom = {
        "week": 5,
        "discovered_teams": [
            {"team_id": "6", "name": "來囉來囉"},
            {"team_id": "10", "name": "姆主席萬歲"}
        ],
        "matchup_urls": ["https://basketball.fantasysports.yahoo.com/nba/49432/matchup?week=5&mid1=6&mid2=10"],
        "daily_pages": [
            {
                "team_id": "6",
                "team_name": "來囉來囉",
                "today_active_players": 4,
                "tables": [
                    "Pos | Players | Opp | Pre-Season | % Start | % Ros | MIN* | FGM/A* | FG% | FTM/A* | FT% | 3PTM | PTS | REB | AST | ST | BLK | TO |\n"
                    " | Starting Lineup Totals |  |  |  |  |  | 20/36 | .556 | 9/13 | .692 | 2 | 51 | 30 | 21 | 7 | 3 | 5 |"
                ]
            },
            {
                "team_id": "10",
                "team_name": "姆主席萬歲",
                "today_active_players": 3,
                "tables": [
                    "Pos | Players | Opp | Pre-Season | % Start | % Ros | MIN* | FGM/A* | FG% | FTM/A* | FT% | 3PTM | PTS | REB | AST | ST | BLK | TO |\n"
                    " | Starting Lineup Totals |  |  |  |  |  | 15/27 | .556 | 0/0 |  | 3 | 33 | 6 | 8 | 2 | 3 | 2 |"
                ]
            }
        ],
        "weekly_pages": [
            {
                "url": "https://basketball.fantasysports.yahoo.com/nba/49432/matchup?week=5&mid1=6&mid2=10",
                "matched_team_ids": ["10", "6"],
                "games_played_map": {"10": "7/32", "6": "10/32"},
                "tables": [
                    "Team | FGM/A* | FG% | FTM/A* | FT% | 3PTM | PTS | REB | AST | ST | BLK | TO | \n"
                    "姆主席萬歲 (team_id: 10) | 45/84 | .536 | 9/12 | .750 | 10 | 109 | 28 | 29 | 10 | 4 | 3 | 3\n"
                    "來囉來囉 (team_id: 6) | 59/121 | .488 | 38/45 | .844 | 11 | 167 | 68 | 52 | 11 | 5 | 19 | 6"
                ]
            }
        ]
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch.object(fetcher, "_scrape_league_pages", return_value=scraped_dom), \
         patch.object(fetcher, "_parse_with_gemini") as mock_gemini:
        d_stats, w_stats = fetcher.fetch_daily_and_weekly_stats("nba.l.49432", "2026-11-17")

    # 驗證 100% 由 DOM 確定性解析完成，完全不需呼叫 Gemini 猜測數字
    mock_gemini.assert_not_called()

    w_by_id = {t["team_id"]: t for t in w_stats["team_stats"]}
    assert w_by_id["6"]["name"] == "Andy"
    assert w_by_id["6"]["stats"]["Game Player"] == "10/32"
    assert w_by_id["6"]["stats"]["PTS"] == 167
    assert w_by_id["6"]["stats"]["FGM/A"] == "59/121"
    assert w_by_id["10"]["name"] == "小謝"
    assert w_by_id["10"]["stats"]["Game Player"] == "7/32"
    assert w_by_id["10"]["stats"]["PTS"] == 109


def test_validate_stats_integrity_rejects_zero_matchup_and_retries_successfully(tmp_path):
    from src.web_agent_fetcher import StatsDataValidationError

    fetcher = WebAgentFetcher(league_id="nba.l.49432", api_key="dummy")

    # 第一次抓取：漏掉第二組對戰 (6 vs 10)，且 AI 將第 6 隊填為 0 分 (小於當日 51 分)
    bad_scraped = {
        "week": 5,
        "discovered_teams": [{"team_id": "1", "name": "A"}, {"team_id": "6", "name": "Andy"}],
        "matchup_urls": ["url_1", "url_2"],
        "daily_pages": [
            {"team_id": "1", "today_active_players": 3, "tables": []},
            {"team_id": "6", "today_active_players": 4, "tables": []}
        ],
        "weekly_pages": [
            {"url": "url_1", "matched_team_ids": ["1", "3"], "games_played_map": {"1": "11/41"}, "tables": []}
        ]
    }
    good_scraped = {
        "week": 5,
        "discovered_teams": [{"team_id": "1", "name": "A"}, {"team_id": "6", "name": "Andy"}],
        "matchup_urls": ["url_1", "url_2"],
        "daily_pages": [
            {"team_id": "1", "today_active_players": 3, "tables": []},
            {"team_id": "6", "today_active_players": 4, "tables": []}
        ],
        "weekly_pages": [
            {"url": "url_1", "matched_team_ids": ["1", "3"], "games_played_map": {"1": "11/41"}, "tables": []},
            {"url": "url_2", "matched_team_ids": ["6", "10"], "games_played_map": {"6": "10/32"}, "tables": []}
        ]
    }

    bad_parsed = {
        "games_in_progress": False,
        "daily_stats": {"team_stats": [
            {"team_id": "1", "name": "A", "stats": {"PTS": 53}},
            {"team_id": "6", "name": "Andy", "stats": {"PTS": 51}}
        ]},
        "weekly_stats": {"team_stats": [
            {"team_id": "1", "name": "A", "stats": {"PTS": 154}},
            {"team_id": "6", "name": "Andy", "stats": {"PTS": 0}}
        ]}
    }
    good_parsed = {
        "games_in_progress": False,
        "daily_stats": {"team_stats": [
            {"team_id": "1", "name": "A", "stats": {"PTS": 53}},
            {"team_id": "6", "name": "Andy", "stats": {"PTS": 51}}
        ]},
        "weekly_stats": {"team_stats": [
            {"team_id": "1", "name": "A", "stats": {"PTS": 154}},
            {"team_id": "6", "name": "Andy", "stats": {"PTS": 167}}
        ]}
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.time.sleep"), \
         patch.object(fetcher, "_scrape_league_pages", side_effect=[bad_scraped, good_scraped]) as mock_scrape, \
         patch.object(fetcher, "_parse_with_gemini", side_effect=[bad_parsed, good_parsed]):
        d_stats, w_stats = fetcher.fetch_daily_and_weekly_stats("nba.l.49432", "2026-11-17")

    assert mock_scrape.call_count == 2
    w_by_id = {t["team_id"]: t for t in w_stats["team_stats"]}
    assert w_by_id["6"]["stats"]["PTS"] == 167

    # 若連續 3 次皆為錯誤數據 (daily PTS=51 > weekly PTS=0)，則拋出 StatsDataValidationError 且絕不寫入錯誤 JSON
    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.time.sleep"), \
         patch.object(fetcher, "_scrape_league_pages", return_value=good_scraped), \
         patch.object(fetcher, "_parse_with_gemini", return_value=bad_parsed):
        with pytest.raises(StatsDataValidationError):
            fetcher.fetch_daily_and_weekly_stats("nba.l.49432", "2026-11-18")


def test_fetch_daily_and_weekly_stats_blocks_no_game_day_and_all_zero_daily(tmp_path):
    from src.web_agent_fetcher import NoGamesScheduledError

    fetcher = WebAgentFetcher(league_id="nba.l.49432", api_key="dummy")

    # 1. 前置 ESPN 檢測無比賽 (has_games_on_yahoo_date=False) -> 不啟動瀏覽器直接拋出 NoGamesScheduledError
    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.has_games_on_yahoo_date", return_value=False), \
         patch.object(fetcher, "_scrape_league_pages") as mock_scrape:
        with pytest.raises(NoGamesScheduledError):
            fetcher.fetch_daily_and_weekly_stats("nba.l.49432", "2026-11-26")
        mock_scrape.assert_not_called()

    # 2. ESPN 無法判斷 (None)，但爬回來發現全聯盟 Today Player=0 且當日計數統計皆為 0 -> 守門員拋出 NoGamesScheduledError 且不寫入 JSON
    zero_scraped = {
        "week": 6,
        "discovered_teams": [{"team_id": "1", "name": "A"}, {"team_id": "2", "name": "B"}],
        "matchup_urls": ["url_1"],
        "daily_pages": [
            {"team_id": "1", "today_active_players": 0, "tables": []},
            {"team_id": "2", "today_active_players": 0, "tables": []},
        ],
        "weekly_pages": [
            {"url": "url_1", "matched_team_ids": ["1", "2"], "games_played_map": {"1": "15/40", "2": "14/40"}, "tables": []}
        ],
    }
    zero_parsed = {
        "games_in_progress": False,
        "daily_stats": {"team_stats": [
            {"team_id": "1", "name": "A", "stats": {"Today Player": 0, "PTS": 0, "REB": 0, "AST": 0}},
            {"team_id": "2", "name": "B", "stats": {"Today Player": 0, "PTS": 0, "REB": 0, "AST": 0}},
        ]},
        "weekly_stats": {"team_stats": [
            {"team_id": "1", "name": "A", "stats": {"Game Player": "15/40", "PTS": 310, "REB": 120, "AST": 80}},
            {"team_id": "2", "name": "B", "stats": {"Game Player": "14/40", "PTS": 290, "REB": 115, "AST": 75}},
        ]},
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.has_games_on_yahoo_date", return_value=None), \
         patch.object(fetcher, "_scrape_league_pages", return_value=zero_scraped), \
         patch.object(fetcher, "_parse_with_gemini", return_value=zero_parsed):
        with pytest.raises(NoGamesScheduledError):
            fetcher.fetch_daily_and_weekly_stats("nba.l.49432", "2026-11-26")

    assert not (tmp_path / "league" / "nba" / "49432" / "daily" / "date_2026-11-26.json").exists()


@patch("src.web_agent_fetcher.capture_html_to_png")
@patch("src.web_agent_fetcher.render_stats_html", return_value="<html></html>")
@patch("src.web_agent_fetcher.process_stats_for_visual", return_value=[{"label": "PTS", "rows": []}])
def test_run_web_agent_push_falls_back_to_last_active_game_date_on_no_game_day(
    mock_process, mock_render, mock_capture, tmp_path
):
    from src.web_agent_fetcher import NoGamesScheduledError

    # 模擬當天 2026-11-27 (美西 2026-11-26 感恩節) 無比賽，最後一天比賽為台灣 2026-11-26 (美西 2026-11-25)
    def fake_fetch_stats(lid, yahoo_date):
        if yahoo_date == "2026-11-26":
            raise NoGamesScheduledError("無比賽")
        return (
            {"team_stats": [{"team_id": "1", "name": "Team 1", "stats": {"PTS": 115}}]},
            {"team_stats": [{"team_id": "1", "name": "Team 1", "stats": {"PTS": 520}}]},
        )

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.load_config", return_value={"LEAGUE_ID": "nba.l.49432", "LLM_API_KEY": "dummy"}), \
         patch("src.web_agent_fetcher.resolve_latest_active_tw_date", return_value="2026-11-26"), \
         patch("src.web_agent_fetcher.WebAgentFetcher.fetch_daily_and_weekly_stats", side_effect=fake_fetch_stats):
        run_web_agent_push(league_id="nba.l.49432", target_date="2026-11-27", send_push=False)

    mock_capture.assert_called_once()
    captured_path = mock_capture.call_args[0][1]
    assert captured_path.endswith("2026-11-26_combined.png")


def test_get_league_standings_dir_and_format_gb_and_rank_compute(tmp_path):
    from src.utils import path_utils
    from src.services.fantasy_stat_toolkit import FantasyStatComparator

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)):
        s_dir = path_utils.get_league_standings_dir("nba.l.49432")
        assert s_dir == os.path.join(str(tmp_path), "league", "nba", "49432", "standings")

    comp = FantasyStatComparator()
    assert comp.format_gb(0) == "-"
    assert comp.format_gb(0.0) == "-"
    assert comp.format_gb(-1.0) == "-"
    assert comp.format_gb(2.0) == "2"
    assert comp.format_gb(3.5) == "3.5"

    records = [
        {"team_id": "2", "name": "陳威", "official_name": "Team 2", "wins": 25, "losses": 18, "ties": 2, "base_rank": 3},
        {"team_id": "11", "name": "林宗", "official_name": "這遊戲好light", "wins": 29, "losses": 14, "ties": 2, "base_rank": 1},
        {"team_id": "1", "name": "韋哥", "official_name": "Team 1", "wins": 26, "losses": 18, "ties": 1, "base_rank": 2},
    ]
    ranked = comp.rank_and_compute_gb(records)
    assert [r["team_id"] for r in ranked] == ["11", "1", "2"]
    assert ranked[0]["rank"] == 1
    assert ranked[0]["wlt"] == "29-14-2"
    assert ranked[0]["pct"] == 0.667
    assert ranked[0]["gb"] == "-"

    assert ranked[1]["rank"] == 2
    assert ranked[1]["wlt"] == "26-18-1"
    assert ranked[1]["pct"] == 0.589
    assert ranked[1]["gb"] == "3.5"

    assert ranked[2]["rank"] == 3
    assert ranked[2]["wlt"] == "25-18-2"
    assert ranked[2]["pct"] == 0.578
    assert ranked[2]["gb"] == "4"


def test_extract_standings_from_home_tables_and_archive_on_fetch(tmp_path):
    fetcher = WebAgentFetcher(
        team_mapping={"11": "林宗", "1": "韋哥"},
        league_id="nba.l.49432",
        api_key="dummy",
    )
    # 1. 9-Cat 聯盟 (W+L+T = 45 -> completed_week = 45 / 9 = 5)
    scraped_9cat = {
        "week": 6,
        "discovered_teams": [
            {"team_id": "11", "name": "這遊戲好light"},
            {"team_id": "1", "name": "豆腐鴨血"},
        ],
        "home_tables": [
            "Rank | Team | W-L-T | Pct | GB | Current Week | Last Week | Waiver | Moves\n"
            "1 | 這遊戲好light (team_id: 11) | 29-14-2 | .667 | - | 0-0-0 | 6-3-0 | 5 | 12\n"
            "*2 | 豆腐鴨血 (team_id: 1) | 26-18-1 | .589 | 3.5 | 0-0-0 | 5-4-0 | 8 | 9"
        ],
        "matchup_urls": ["https://basketball.fantasysports.yahoo.com/nba/49432/matchup?week=6&mid1=1&mid2=11"],
        "daily_pages": [
            {
                "team_id": "11",
                "team_name": "這遊戲好light",
                "today_active_players": 4,
                "tables": [
                    "Pos | Players | Opp | MIN* | FGM/A* | FG% | FTM/A* | FT% | 3PTM | PTS | REB | AST | ST | BLK | TO |\n"
                    " | Starting Lineup Totals |  |  | 20/36 | .556 | 9/13 | .692 | 2 | 51 | 30 | 21 | 7 | 3 | 5 |"
                ],
            },
            {
                "team_id": "1",
                "team_name": "豆腐鴨血",
                "today_active_players": 3,
                "tables": [
                    "Pos | Players | Opp | MIN* | FGM/A* | FG% | FTM/A* | FT% | 3PTM | PTS | REB | AST | ST | BLK | TO |\n"
                    " | Starting Lineup Totals |  |  | 15/27 | .556 | 4/5 | .800 | 3 | 37 | 16 | 12 | 2 | 3 | 2 |"
                ],
            },
        ],
        "weekly_pages": [
            {
                "url": "https://basketball.fantasysports.yahoo.com/nba/49432/matchup?week=6&mid1=1&mid2=11",
                "matched_team_ids": ["11", "1"],
                "games_played_map": {"11": "4/40", "1": "3/40"},
                "tables": [
                    "Team | FGM/A* | FG% | FTM/A* | FT% | 3PTM | PTS | REB | AST | ST | BLK | TO |\n"
                    "這遊戲好light (team_id: 11) | 20/36 | .556 | 9/13 | .692 | 2 | 51 | 30 | 21 | 7 | 3 | 5\n"
                    "豆腐鴨血 (team_id: 1) | 15/27 | .556 | 4/5 | .800 | 3 | 37 | 16 | 12 | 2 | 3 | 2"
                ],
            }
        ],
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)), \
         patch("src.web_agent_fetcher.has_games_on_yahoo_date", return_value=True), \
         patch.object(fetcher, "_scrape_league_pages", return_value=scraped_9cat):
        fetcher.fetch_daily_and_weekly_stats("nba.l.49432", "2026-11-23")

    standings_dir = tmp_path / "league" / "nba" / "49432" / "standings"
    w5_file = standings_dir / "week_5_standings.json"
    latest_file = standings_dir / "latest_standings.json"
    assert w5_file.exists()
    assert latest_file.exists()

    w5_data = json.loads(w5_file.read_text(encoding="utf-8"))
    assert w5_data["league_id"] == "nba.l.49432"
    assert w5_data["completed_week"] == 5
    assert w5_data["scraped_date"] == "2026-11-23"
    assert w5_data["source"] == "yahoo_web_official"
    assert len(w5_data["standings"]) == 2
    assert w5_data["standings"][0] == {
        "rank": 1,
        "team_id": "11",
        "name": "林宗",
        "official_name": "這遊戲好light",
        "wins": 29,
        "losses": 14,
        "ties": 2,
        "wlt": "29-14-2",
        "pct": 0.667,
        "gb": "-",
    }
    assert w5_data["standings"][1] == {
        "rank": 2,
        "team_id": "1",
        "name": "韋哥",
        "official_name": "豆腐鴨血",
        "wins": 26,
        "losses": 18,
        "ties": 1,
        "wlt": "26-18-1",
        "pct": 0.589,
        "gb": "3.5",
    }

    # 2. 11-Cat 聯盟 (W+L+T = 44, weekly_list 含 DD 與 A/T -> N=11 -> completed_week = 44 / 11 = 4)
    scraped_11cat = {
        "home_tables": [
            "* | Team | W-L-T | Pct | GB\n"
            "1 | 李珠珢附屬籃球隊 (team_id: 9) | 28-14-2 | .659 | 0.0\n"
            "2 | 我真的頂不住了 (team_id: 1) | 26-16-2 | .614 | 2.0"
        ]
    }
    weekly_11cat = [
        {
            "team_id": "9",
            "stats": {
                "Game Player": "45/45",
                "FGM/A": "286/578",
                "FGM/FGA": "286/578",
                "FG%": 0.495,
                "FTM/A": "99/125",
                "FTM/FTA": "99/125",
                "FT%": 0.792,
                "3PTM": 96,
                "3PT": 96,
                "PTS": 769,
                "REB": 230,
                "AST": 170,
                "ST": 48,
                "BLK": 15,
                "TO": 83,
                "A/T": 2.048,
                "DD": 7,
            },
        }
    ]
    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)):
        res_11 = WebAgentFetcher._extract_standings_from_home_tables(
            scraped_11cat,
            league_id="nba.l.49434",
            team_mapping={"9": "林宗", "1": "韋哥"},
            weekly_list=weekly_11cat,
        )
    assert res_11 is not None
    assert res_11["completed_week"] == 4
    assert res_11["standings"][0]["gb"] == "-"
    assert res_11["standings"][1]["gb"] == "2"


def test_repository_get_settled_standings_and_backfill_historical_standings(tmp_path):
    from datetime import datetime
    import pytz
    from src.repositories.local_league_data_repository import LocalLeagueDataRepository

    repo = LocalLeagueDataRepository()
    league_id = "nba.l.49432"
    league_dir = tmp_path / "league" / "nba" / "49432"
    weekly_dir = league_dir / "weekly"
    weekly_dir.mkdir(parents=True)

    team_mapping = {
        "1": "韋哥",
        "2": "陳威",
        "3": "Jerry",
        "4": "Jason",
    }
    (league_dir / "team_mapping.json").write_text(
        json.dumps(team_mapping, ensure_ascii=False), encoding="utf-8"
    )

    # Week 1: Team 1 vs Team 2 (Team 1 wins 7-1-1), Team 3 vs Team 4 (Team 3 wins 5-4-0)
    w1_payload = {
        "league_id": league_id,
        "date": "2026-10-25",
        "week": 1,
        "team_stats": [
            {
                "team_id": "1",
                "name": "韋哥",
                "official_name": "Team 1 Official",
                "stats": {
                    "FG%": 0.500, "FT%": 0.800, "3PTM": 50, "PTS": 500,
                    "REB": 200, "AST": 120, "ST": 40, "BLK": 20, "TO": 50,
                },
            },
            {
                "team_id": "2",
                "name": "陳威",
                "official_name": "Team 2 Official",
                "stats": {
                    "FG%": 0.450, "FT%": 0.800, "3PTM": 40, "PTS": 480,
                    "REB": 210, "AST": 110, "ST": 35, "BLK": 25, "TO": 60,
                },
            },
            {
                "team_id": "3",
                "name": "Jerry",
                "official_name": "Team 3 Official",
                "stats": {
                    "FG%": 0.480, "FT%": 0.780, "3PTM": 45, "PTS": 490,
                    "REB": 190, "AST": 100, "ST": 30, "BLK": 15, "TO": 55,
                },
            },
            {
                "team_id": "4",
                "name": "Jason",
                "official_name": "Team 4 Official",
                "stats": {
                    "FG%": 0.460, "FT%": 0.750, "3PTM": 42, "PTS": 470,
                    "REB": 205, "AST": 115, "ST": 38, "BLK": 18, "TO": 52,
                },
            },
        ],
        "matchups": [
            {"team1_id": "1", "team2_id": "2"},
            {"team1_id": "3", "team2_id": "4"},
        ],
    }
    (weekly_dir / "date_2026-10-25_weekly.json").write_text(
        json.dumps(w1_payload, ensure_ascii=False), encoding="utf-8"
    )

    # Week 2: Team 1 vs Team 3 (Team 1 wins 7-2-0), Team 2 vs Team 4 (Team 4 wins 5-4-0)
    w2_payload = {
        "league_id": league_id,
        "date": "2026-11-01",
        "week": 2,
        "team_stats": [
            {
                "team_id": "1",
                "name": "韋哥",
                "official_name": "Team 1 Official",
                "stats": {
                    "FG%": 0.510, "FT%": 0.820, "3PTM": 55, "PTS": 520,
                    "REB": 210, "AST": 130, "ST": 42, "BLK": 15, "TO": 65,
                },
            },
            {
                "team_id": "3",
                "name": "Jerry",
                "official_name": "Team 3 Official",
                "stats": {
                    "FG%": 0.470, "FT%": 0.790, "3PTM": 48, "PTS": 495,
                    "REB": 195, "AST": 115, "ST": 33, "BLK": 22, "TO": 58,
                },
            },
            {
                "team_id": "2",
                "name": "陳威",
                "official_name": "Team 2 Official",
                "stats": {
                    "FG%": 0.490, "FT%": 0.710, "3PTM": 46, "PTS": 485,
                    "REB": 180, "AST": 105, "ST": 28, "BLK": 14, "TO": 62,
                },
            },
            {
                "team_id": "4",
                "name": "Jason",
                "official_name": "Team 4 Official",
                "stats": {
                    "FG%": 0.465, "FT%": 0.770, "3PTM": 44, "PTS": 475,
                    "REB": 215, "AST": 125, "ST": 39, "BLK": 19, "TO": 54,
                },
            },
        ],
        "matchups": [
            {"team1_id": "1", "team2_id": "3"},
            {"team1_id": "2", "team2_id": "4"},
        ],
    }
    (weekly_dir / "date_2026-11-01_weekly.json").write_text(
        json.dumps(w2_payload, ensure_ascii=False), encoding="utf-8"
    )

    now_tw = datetime(2026, 11, 5, 15, 0, tzinfo=pytz.timezone("Asia/Taipei"))
    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)):
        w2_settled = repo.get_settled_standings_for_week(
            league_id=league_id,
            target_week=2,
            team_mapping=team_mapping,
            config={},
            now_tw=now_tw,
        )
        assert w2_settled is not None
        assert w2_settled["completed_week"] == 2
        st = w2_settled["standings"]
        # Team 1: W1 (6-2-1) + W2 (7-2-0) = 13-4-1 (13.5 pts) -> Rank 1, GB "-"
        # Team 4: W1 (5-4-0) + W2 (6-3-0) = 11-7-0 (11.0 pts) -> Rank 2, GB "2.5"
        # Team 3: W1 (4-5-0) + W2 (2-7-0) = 6-12-0 (6.0 pts) -> Rank 3, GB "7.5"
        # Team 2: W1 (2-6-1) + W2 (3-6-0) = 5-12-1 (5.5 pts) -> Rank 4, GB "8"
        assert [r["team_id"] for r in st] == ["1", "4", "3", "2"]
        assert st[0]["wlt"] == "13-4-1"
        assert st[0]["gb"] == "-"
        assert st[1]["wlt"] == "11-7-0"
        assert st[1]["gb"] == "2.5"
        assert st[2]["wlt"] == "6-12-0"
        assert st[2]["gb"] == "7.5"
        assert st[3]["wlt"] == "5-12-1"
        assert st[3]["gb"] == "8"

        # Test backfill_historical_standings writes week_1_standings.json, week_2_standings.json, latest_standings.json
        backfilled = repo.backfill_historical_standings(
            league_id=league_id,
            max_completed_week=2,
            team_mapping=team_mapping,
            config={},
            now_tw=now_tw,
        )
        assert set(backfilled.keys()) == {1, 2}
        s_dir = league_dir / "standings"
        assert (s_dir / "week_1_standings.json").exists()
        assert (s_dir / "week_2_standings.json").exists()
        assert (s_dir / "latest_standings.json").exists()

        # Calling get_settled_standings_for_week when snapshot exists refreshes nickname from team_mapping
        updated_mapping = dict(team_mapping, **{"1": "新暱稱韋哥"})
        w2_reloaded = repo.get_settled_standings_for_week(
            league_id=league_id,
            target_week=2,
            team_mapping=updated_mapping,
            config={},
            now_tw=now_tw,
        )
        assert w2_reloaded["standings"][0]["name"] == "新暱稱韋哥"


def test_sync_league_metadata_from_web_schedule_and_multi_week_resolution(tmp_path):
    from datetime import datetime
    import pytz
    from src.repositories.local_league_data_repository import LocalLeagueDataRepository
    from src.services.command_temporal_parser import TemporalSpec

    league_id = "nba.l.49432"
    league_dir = tmp_path / "league" / "nba" / "49432"
    league_dir.mkdir(parents=True)

    # 另一個同運動項目 (NBA) 的聯盟 nba.l.49434，驗證只需抓取一次即可跨聯盟自動共用週次表
    other_league_id = "nba.l.49434"
    other_league_dir = tmp_path / "league" / "nba" / "49434"
    other_league_dir.mkdir(parents=True)
    (other_league_dir / "metadata.json").write_text(
        json.dumps({"league_id": other_league_id, "name": "Other NBA League", "stat_categories": [{"stat_id": "27", "display_name": "DD", "sort_order": 1}]}),
        encoding="utf-8",
    )

    # 先寫入一份過期的 2025 舊賽季 metadata.json (當時 W7 僅 7 天)
    stale_meta = {
        "league_id": league_id,
        "name": "Stinky Turtle League",
        "season": "2025",
        "start_date": "2025-10-21",
        "end_date": "2026-04-05",
        "end_week": 23,
        "week_dates": {"6": "2025-11-30", "7": "2025-12-07"},
        "date_to_week": {"2025-12-01": 7, "2025-12-08": 8},
        "stat_categories": [{"stat_id": "12", "display_name": "PTS", "sort_order": 1}],
    }
    (league_dir / "metadata.json").write_text(json.dumps(stale_meta, ensure_ascii=False), encoding="utf-8")

    # 模擬從 Yahoo Matchup 網頁擷取到 2026-27 當季賽程（其中 Week 7 為 2026-11-30 ~ 2026-12-13 共 14 天兩週比賽）
    w6_dates = [f"2026-11-{d:02d}" for d in range(23, 30)]
    w7_dates = ["2026-11-30"] + [f"2026-12-{d:02d}" for d in range(1, 14)]
    w8_dates = [f"2026-12-{d:02d}" for d in range(14, 21)]
    smart_week_info = {
        "currWeek": 7,
        "dates": w7_dates,
        "prevWeek": 6,
        "nextWeek": 8,
        "week_schedule": {
            "1": ["2026-10-20", "2026-10-21", "2026-10-22", "2026-10-23", "2026-10-24", "2026-10-25"],
            "6": w6_dates,
            "7": w7_dates,
            "8": w8_dates,
        },
    }

    with patch("src.utils.path_utils.DATA_DIR", str(tmp_path)):
        synced_meta = WebAgentFetcher._sync_league_metadata_from_web_schedule(
            league_id=league_id,
            smart_week_info=smart_week_info,
            target_date="2026-11-30",
        )

        assert synced_meta["season"] == "2026"
        assert synced_meta["start_date"] == "2026-10-20"
        assert synced_meta["week_dates"]["6"] == "2026-11-29"
        assert synced_meta["week_dates"]["7"] == "2026-12-13"
        assert synced_meta["week_dates"]["8"] == "2026-12-20"
        # 保留原有的 stat_categories
        assert synced_meta["stat_categories"] == [{"stat_id": "12", "display_name": "PTS", "sort_order": 1}]

        # 驗證週次皆正確
        for d_str in w7_dates:
            assert synced_meta["date_to_week"][d_str] == 7
        for d_str in w8_dates:
            assert synced_meta["date_to_week"][d_str] == 8

        # 驗證同運動項目 (NBA) 的另一個聯盟 nba.l.49434 不需再次抓取，直接自動同步並共用同一份當季週次表，且保留其原有的 stat_categories
        from src.utils.cache_utils import load_league_metadata
        other_meta = load_league_metadata(other_league_id)
        assert other_meta["season"] == "2026"
        assert other_meta["start_date"] == "2026-10-20"
        assert other_meta["week_dates"]["7"] == "2026-12-13"
        assert other_meta["date_to_week"]["2026-12-09"] == 7
        assert other_meta["stat_categories"] == [{"stat_id": "27", "display_name": "DD", "sort_order": 1}]
        assert (tmp_path / "league" / "nba" / "season_schedule.json").exists()

        repo = LocalLeagueDataRepository()
        tw_tz = pytz.timezone("Asia/Taipei")
        # 模擬台灣時間 2026-12-10 15:00 (對應美西 2026-12-09，處於兩週比賽 Week 7 的第二週)
        now_tw_w7_part2 = datetime(2026, 12, 10, 15, 0, tzinfo=tw_tz)

        start_y, end_y, end_w, is_stale = repo.get_current_season_bounds(
            league_id, {}, synced_meta, now_tw_w7_part2
        )
        assert is_stale is False
        assert start_y == "2026-10-20"

        # 即使 payload=None，在台灣 12/10 (美西 12/09) 查詢時，也必須正確判定為 Week 7 而非被 // 7 誤判成 Week 8
        resolved_w = repo.resolve_week_for_yahoo_date(
            yahoo_date_str="2026-12-09",
            payload=None,
            season_start_yahoo=start_y,
            end_week=end_w,
            meta=synced_meta,
            is_stale_meta=is_stale,
            league_id=league_id,
        )
        assert resolved_w == 7

        # 模擬在台灣 12/10 (Week 7 第二週) 查詢「#上週對戰」或「#上週戰績」，上週必須是 Week 6 (而非 Week 7)
        weekly_dir = league_dir / "weekly"
        weekly_dir.mkdir(parents=True)
        w6_payload = {
            "league_id": league_id,
            "date": "2026-11-29",
            "week": 6,
            "team_stats": [{"team_id": "1", "name": "韋哥", "stats": {"PTS": 500}}],
        }
        w7_payload = {
            "league_id": league_id,
            "date": "2026-12-08",
            "week": 7,
            "team_stats": [{"team_id": "1", "name": "韋哥", "stats": {"PTS": 800}}],
        }
        (weekly_dir / "date_2026-11-29_weekly.json").write_text(json.dumps(w6_payload), encoding="utf-8")
        (weekly_dir / "date_2026-12-08_weekly.json").write_text(json.dumps(w7_payload), encoding="utf-8")

        q_data, q_week, q_miss = repo.load_weekly_data_for_query(
            league_id=league_id,
            config={},
            now_tw=now_tw_w7_part2,
            week_mode="last_week",
            meta=synced_meta,
        )
        assert q_miss is False
        assert q_week == 6
        assert q_data["date"] == "2026-11-29"

        # 驗證當 metadata 缺失時，resolve_week_for_yahoo_date(payload=None) 也能直接從本地 date_2026-12-08_weekly.json 讀出 week=7
        fallback_w = repo.resolve_week_for_yahoo_date(
            yahoo_date_str="2026-12-08",
            payload=None,
            season_start_yahoo="2026-10-19",
            end_week=23,
            meta={},
            is_stale_meta=True,
            league_id=league_id,
        )
        assert fallback_w == 7










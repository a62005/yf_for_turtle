import json
from datetime import datetime
import pytz
import pytest
from unittest.mock import MagicMock
from linebot.v3.webhooks import MessageEvent
from linebot.v3.messaging import Configuration

from src.handlers.local_user_stats_handler import LocalUserStatsHandler


@pytest.fixture
def mock_event():
    event = MagicMock(spec=MessageEvent)
    event.message = MagicMock()
    event.reply_token = "dummy_reply_token"
    return event


@pytest.fixture
def mock_config():
    return MagicMock(spec=Configuration)


def test_local_user_stats_can_handle(mocker, tmp_path):
    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_user_stats_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch.object(LocalUserStatsHandler, "_load_team_mapping", return_value={"1": "韋哥", "2": "Jerry", "3": "W2"})

    handler = LocalUserStatsHandler()
    assert handler.can_handle("#玩家") is True
    assert handler.can_handle("#玩家 ") is True
    assert handler.can_handle("#玩家 韋哥") is True
    assert handler.can_handle("#玩家 Jerry") is True
    assert handler.can_handle("#玩家 jerry") is True

    # 日維度歷史查詢與自由語序
    assert handler.can_handle("#玩家 Jerry 20260404") is True
    assert handler.can_handle("#20260404玩家 Jerry") is True
    assert handler.can_handle("#昨天玩家 韋哥") is True
    assert handler.can_handle("#玩家 韋哥 昨天") is True
    assert handler.can_handle("#前兩天玩家 韋哥") is True
    assert handler.can_handle("#玩家 韋哥 11/20") is True
    assert handler.can_handle("#11月20日玩家 韋哥") is True

    # 週維度歷史查詢與自由語序
    assert handler.can_handle("#上週玩家 韋哥") is True
    assert handler.can_handle("#玩家 韋哥 上週") is True
    assert handler.can_handle("#前兩週玩家 韋哥") is True
    assert handler.can_handle("#第二週玩家 韋哥") is True
    assert handler.can_handle("#玩家 W2 韋哥") is True
    assert handler.can_handle("#玩家 韋哥 week 2") is True

    # 完整玩家暱稱優先防呆：玩家叫 "W2"，輸入 "#玩家 W2" 視為查詢玩家 "W2" 的當前數據
    assert handler.can_handle("#玩家 W2") is True

    # 違規靜默：帶有時間詞卻未指定有效玩家名稱，或多重時間衝突，或未知玩家
    assert handler.can_handle("#昨天玩家") is False
    assert handler.can_handle("#玩家 昨天") is False
    assert handler.can_handle("#上週玩家") is False
    assert handler.can_handle("#玩家 W5") is False
    assert handler.can_handle("#第二週玩家") is False
    assert handler.can_handle("#今天玩家") is False
    assert handler.can_handle("#本週玩家") is False
    assert handler.can_handle("#玩家 韋哥 昨天 上週") is False
    assert handler.can_handle("#玩家 詹姆斯") is False


def test_local_user_stats_historical_day_and_week_queries_and_silence(mocker, tmp_path, mock_event, mock_config):
    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_user_stats_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch(
        "src.handlers.local_user_stats_handler.load_league_metadata",
        return_value={"start_date": "2026-10-19", "end_date": "2027-04-11", "end_week": 24},
    )
    mocker.patch.object(
        LocalUserStatsHandler,
        "_load_team_mapping",
        return_value={"1": "小謝", "2": "韋哥", "3": "W2"},
    )

    # 設定當前台灣時間為 2026-11-11 15:00 (台灣 11/11 -> 美西 11/10 -> Week 4)
    # 基準規則日為 2026-11-11：
    # - 昨天/前一天 (-1 day): 台灣 2026-11-10 (美西 2026-11-09, Week 4)
    # - 前天/前兩天 (-2 days): 台灣 2026-11-09 (美西 2026-11-08, Week 3 結算日)
    # - 上週 (-1 week): Week 3 -> 該週最後一天台灣 2026-11-09 (美西 2026-11-08)
    # - 前兩週 (-2 weeks) / 第二週 / W2 / week 2: Week 2 -> 該週最後一天台灣 2026-11-02 (美西 2026-11-01)
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_user_stats_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 11, 11, 15, 0, 0)),
    )

    daily_dir = tmp_path / "league" / "nba" / "123" / "daily"
    weekly_dir = tmp_path / "league" / "nba" / "123" / "weekly"
    daily_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir.mkdir(parents=True, exist_ok=True)

    # 1. W2 結算日: 美西 2026-11-01 (台灣 2026-11-02)
    d_w2_final = {
        "league_id": "nba.l.123",
        "date": "2026-11-01",
        "week": 2,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 42, "REB": 15}},
            {"team_id": "3", "name": "W2", "official_name": "W2 Official", "stats": {"PTS": 30, "REB": 10}},
        ],
    }
    w_w2_final = {
        "league_id": "nba.l.123",
        "date": "2026-11-01",
        "week": 2,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 310, "REB": 110}},
            {"team_id": "3", "name": "W2", "official_name": "W2 Official", "stats": {"PTS": 280, "REB": 95}},
        ],
    }
    (daily_dir / "date_2026-11-01.json").write_text(json.dumps(d_w2_final), encoding="utf-8")
    (weekly_dir / "date_2026-11-01_weekly.json").write_text(json.dumps(w_w2_final), encoding="utf-8")

    # 2. W3 中間日: 美西 2026-11-05 (台灣 2026-11-06) & W3 結算日: 美西 2026-11-08 (台灣 2026-11-09)
    d_w3_mid = {
        "league_id": "nba.l.123",
        "date": "2026-11-05",
        "week": 3,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 38, "REB": 12}},
        ],
    }
    w_w3_mid = {
        "league_id": "nba.l.123",
        "date": "2026-11-05",
        "week": 3,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 190, "REB": 60}},
        ],
    }
    d_w3_final = {
        "league_id": "nba.l.123",
        "date": "2026-11-08",
        "week": 3,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 55, "REB": 20}},
        ],
    }
    w_w3_final = {
        "league_id": "nba.l.123",
        "date": "2026-11-08",
        "week": 3,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 450, "REB": 145}},
        ],
    }
    (daily_dir / "date_2026-11-05.json").write_text(json.dumps(d_w3_mid), encoding="utf-8")
    (weekly_dir / "date_2026-11-05_weekly.json").write_text(json.dumps(w_w3_mid), encoding="utf-8")
    (daily_dir / "date_2026-11-08.json").write_text(json.dumps(d_w3_final), encoding="utf-8")
    (weekly_dir / "date_2026-11-08_weekly.json").write_text(json.dumps(w_w3_final), encoding="utf-8")

    # 3. W4 昨天: 美西 2026-11-09 (台灣 2026-11-10) & W4 今天: 美西 2026-11-10 (台灣 2026-11-11)
    d_w4_yest = {
        "league_id": "nba.l.123",
        "date": "2026-11-09",
        "week": 4,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 49, "REB": 18}},
        ],
    }
    w_w4_yest = {
        "league_id": "nba.l.123",
        "date": "2026-11-09",
        "week": 4,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 49, "REB": 18}},
        ],
    }
    d_w4_today = {
        "league_id": "nba.l.123",
        "date": "2026-11-10",
        "week": 4,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 66, "REB": 22}},
            {"team_id": "3", "name": "W2", "official_name": "W2 Official", "stats": {"PTS": 77, "REB": 25}},
        ],
    }
    w_w4_today = {
        "league_id": "nba.l.123",
        "date": "2026-11-10",
        "week": 4,
        "team_stats": [
            {"team_id": "1", "name": "小謝", "official_name": "Hsieh Team", "stats": {"PTS": 115, "REB": 40}},
            {"team_id": "3", "name": "W2", "official_name": "W2 Official", "stats": {"PTS": 130, "REB": 48}},
        ],
    }
    (daily_dir / "date_2026-11-09.json").write_text(json.dumps(d_w4_yest), encoding="utf-8")
    (weekly_dir / "date_2026-11-09_weekly.json").write_text(json.dumps(w_w4_yest), encoding="utf-8")
    (daily_dir / "date_2026-11-10.json").write_text(json.dumps(d_w4_today), encoding="utf-8")
    (weekly_dir / "date_2026-11-10_weekly.json").write_text(json.dumps(w_w4_today), encoding="utf-8")

    handler = LocalUserStatsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")
    mock_reply_text = mocker.patch.object(handler, "reply_text")

    # A. 日維度查詢：#昨天玩家 小謝 / #玩家 小謝 昨天 / #前一天玩家 小謝 -> 2026-11-10 (W4)
    for cmd in ("#昨天玩家 小謝", "#玩家 小謝 昨天", "#前一天玩家 小謝"):
        mock_reply_flex.reset_mock()
        mock_event.message.text = cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_called_once()
        bubble = mock_reply_flex.call_args[0][3]
        assert bubble["body"]["contents"][1]["contents"][0]["text"] == "2026-11-10"
        assert bubble["body"]["contents"][3]["contents"][0]["text"] == "W4"
        assert "49" in json.dumps(bubble, ensure_ascii=False)

    # B. 日維度查詢：指定日期 #玩家 小謝 20261106 / #11/06玩家 小謝 / #11月6日玩家 小謝 -> 2026-11-06 (W3 中間日)
    for cmd in ("#玩家 小謝 20261106", "#11/06玩家 小謝", "#11月6日玩家 小謝"):
        mock_reply_flex.reset_mock()
        mock_event.message.text = cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_called_once()
        bubble = mock_reply_flex.call_args[0][3]
        assert bubble["body"]["contents"][1]["contents"][0]["text"] == "2026-11-06"
        assert bubble["body"]["contents"][3]["contents"][0]["text"] == "W3"
        b_str = json.dumps(bubble, ensure_ascii=False)
        assert "38" in b_str and "190" in b_str

    # C. 週維度查詢：#上週玩家 小謝 / #玩家 小謝 上週 -> W3 結算日 2026-11-09 (Daily PTS=55, Weekly PTS=450)
    for cmd in ("#上週玩家 小謝", "#玩家 小謝 上週", "#前一週玩家 小謝"):
        mock_reply_flex.reset_mock()
        mock_event.message.text = cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_called_once()
        bubble = mock_reply_flex.call_args[0][3]
        assert bubble["body"]["contents"][1]["contents"][0]["text"] == "2026-11-09"
        assert bubble["body"]["contents"][3]["contents"][0]["text"] == "W3"
        b_str = json.dumps(bubble, ensure_ascii=False)
        assert "55" in b_str and "450" in b_str

    # D. 週維度查詢：#前兩週玩家 小謝 / #第二週玩家 小謝 / #玩家 W2 小謝 / #玩家 小謝 week 2 -> W2 結算日 2026-11-02
    for cmd in ("#前兩週玩家 小謝", "#第二週玩家 小謝", "#玩家 W2 小謝", "#玩家 小謝 week 2"):
        mock_reply_flex.reset_mock()
        mock_event.message.text = cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_called_once()
        bubble = mock_reply_flex.call_args[0][3]
        assert bubble["body"]["contents"][1]["contents"][0]["text"] == "2026-11-02"
        assert bubble["body"]["contents"][3]["contents"][0]["text"] == "W2"
        b_str = json.dumps(bubble, ensure_ascii=False)
        assert "42" in b_str and "310" in b_str

    # E. 完整玩家暱稱優先防呆：玩家叫 "W2"，輸入 "#玩家 W2" 應查詢玩家 "W2" 的當前最新數據 (2026-11-11, W4, PTS=77/130)
    mock_reply_flex.reset_mock()
    mock_event.message.text = "#玩家 W2"
    handler.execute(mock_event, mock_config)
    mock_reply_flex.assert_called_once()
    bubble_w2_player = mock_reply_flex.call_args[0][3]
    assert bubble_w2_player["body"]["contents"][0]["contents"][0]["text"] == "W2"
    assert bubble_w2_player["body"]["contents"][1]["contents"][0]["text"] == "2026-11-11"
    assert bubble_w2_player["body"]["contents"][3]["contents"][0]["text"] == "W4"

    # F. 查無歷史檔案、超出當季或未帶玩家名稱 -> 一律靜默忽略
    for silent_cmd in (
        "#昨天玩家",
        "#上週玩家",
        "#玩家 W5",
        "#玩家 小謝 W99",
        "#前十週玩家 小謝",
        "#玩家 小謝 20260101",
        "#玩家 小謝 20990101",
        "#玩家 小謝 20261107",
    ):
        mock_reply_flex.reset_mock()
        mock_reply_text.reset_mock()
        mock_event.message.text = silent_cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_not_called()
        mock_reply_text.assert_not_called()


def test_local_user_stats_no_nickname_shows_player_list(mocker, mock_event, mock_config):
    handler = LocalUserStatsHandler()
    mock_event.message.text = "#玩家"
    mock_reply_list = mocker.patch.object(handler, "reply_player_list")

    handler.execute(mock_event, mock_config)
    mock_reply_list.assert_called_once_with(mock_event, mock_config, is_matchup=False)


def test_local_user_stats_default_date_and_fallback_to_latest(mocker, tmp_path, mock_event, mock_config):
    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_user_stats_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch(
        "src.handlers.local_user_stats_handler.load_league_metadata",
        return_value={"start_date": "2025-10-20", "end_date": "2026-04-15"},
    )
    mocker.patch.object(LocalUserStatsHandler, "_load_team_mapping", return_value={"1": "韋哥", "2": "Jerry"})

    # 模擬台灣時間為 2026-04-06 15:00，但本地最新檔案為 2026-04-04
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_user_stats_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 4, 6, 15, 0, 0)),
    )

    daily_dir = tmp_path / "league" / "nba" / "123" / "daily"
    weekly_dir = tmp_path / "league" / "nba" / "123" / "weekly"
    daily_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir.mkdir(parents=True, exist_ok=True)

    daily_payload = {
        "league_id": "nba.l.123",
        "date": "2026-04-04",
        "week": 23,
        "team_stats": [
            {
                "team_id": "1",
                "name": "韋哥",
                "official_name": "Vigo's Superteam",
                "stats": {
                    "FGM/A": "14/24",
                    "FG%": 0.583,
                    "FTM/A": "3/4",
                    "FT%": 0.750,
                    "3PT": 4,
                    "PTS": 35,
                    "REB": 9,
                    "AST": 12,
                    "ST": 2,
                    "BLK": 1,
                    "TO": 3,
                },
            }
        ],
    }
    weekly_payload = {
        "league_id": "nba.l.123",
        "date": "2026-04-04",
        "week": 23,
        "team_stats": [
            {
                "team_id": "1",
                "name": "韋哥",
                "official_name": "Vigo's Superteam",
                "stats": {
                    "FGM/A": "80/150",
                    "FG%": 0.533,
                    "FTM/A": "20/25",
                    "FT%": 0.800,
                    "3PT": 18,
                    "PTS": 210,
                    "REB": 55,
                    "AST": 62,
                    "ST": 12,
                    "BLK": 8,
                    "TO": 15,
                },
            }
        ],
    }
    (daily_dir / "date_2026-04-04.json").write_text(
        json.dumps(daily_payload, ensure_ascii=False), encoding="utf-8"
    )
    (weekly_dir / "date_2026-04-04_weekly.json").write_text(
        json.dumps(weekly_payload, ensure_ascii=False), encoding="utf-8"
    )

    handler = LocalUserStatsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")
    mock_event.message.text = "#玩家 韋哥"

    handler.execute(mock_event, mock_config)

    mock_reply_flex.assert_called_once()
    args = mock_reply_flex.call_args[0]
    assert args[2] == "玩家 韋哥 數據統計"
    bubble = args[3]
    assert bubble["type"] == "bubble"
    body_contents = bubble["body"]["contents"]
    assert body_contents[0]["contents"][0]["text"] == "韋哥"
    assert body_contents[0]["contents"][1]["text"] == "Vigo's Superteam"
    assert body_contents[1]["contents"][0]["text"] == "2026-04-05"
    assert body_contents[3]["contents"][0]["text"] == "W23"


def test_local_user_stats_missing_local_data_replies_not_found(mocker, tmp_path, mock_event, mock_config):
    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_user_stats_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch(
        "src.handlers.local_user_stats_handler.load_league_metadata",
        return_value={"start_date": "2025-10-20", "end_date": "2026-04-15"},
    )
    mocker.patch.object(LocalUserStatsHandler, "_load_team_mapping", return_value={"1": "韋哥"})

    handler = LocalUserStatsHandler()
    mock_reply_text = mocker.patch.object(handler, "reply_text")

    mock_event.message.text = "#玩家 韋哥"
    handler.execute(mock_event, mock_config)
    mock_reply_text.assert_called_once_with(mock_event, mock_config, "查無當天數據")


def test_local_user_stats_skips_all_zero_no_game_day_and_returns_last_active_day(mocker, tmp_path, mock_event, mock_config):
    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_user_stats_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_user_stats_handler.load_league_metadata", return_value=None)
    mocker.patch.object(LocalUserStatsHandler, "_load_team_mapping", return_value={"1": "韋哥"})

    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_user_stats_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 11, 27, 15, 0, 0)),
    )

    daily_dir = tmp_path / "league" / "nba" / "123" / "daily"
    weekly_dir = tmp_path / "league" / "nba" / "123" / "weekly"
    daily_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir.mkdir(parents=True, exist_ok=True)

    # 2026-11-26 (對應台灣 11/27) 為無比賽日全 0 殘留檔，應自動跳過並退回 2026-11-25 (對應台灣 11/26)
    zero_daily = {
        "league_id": "nba.l.123",
        "date": "2026-11-26",
        "week": 6,
        "team_stats": [{"team_id": "1", "name": "韋哥", "stats": {"Today Player": 0, "PTS": 0, "REB": 0}}],
    }
    valid_daily = {
        "league_id": "nba.l.123",
        "date": "2026-11-25",
        "week": 6,
        "team_stats": [{"team_id": "1", "name": "韋哥", "stats": {"Today Player": 6, "PTS": 88, "REB": 32}}],
    }
    valid_weekly = {
        "league_id": "nba.l.123",
        "date": "2026-11-25",
        "week": 6,
        "team_stats": [{"team_id": "1", "name": "韋哥", "stats": {"Game Player": "18/40", "PTS": 320, "REB": 110}}],
    }
    (daily_dir / "date_2026-11-26.json").write_text(json.dumps(zero_daily), encoding="utf-8")
    (daily_dir / "date_2026-11-25.json").write_text(json.dumps(valid_daily), encoding="utf-8")
    (weekly_dir / "date_2026-11-25_weekly.json").write_text(json.dumps(valid_weekly), encoding="utf-8")

    handler = LocalUserStatsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")
    mock_event.message.text = "#玩家 韋哥"

    handler.execute(mock_event, mock_config)

    mock_reply_flex.assert_called_once()
    bubble = mock_reply_flex.call_args[0][3]
    # 確認卡片顯示的是最後一天有比賽的台灣日期 2026-11-26，而非全 0 的 2026-11-27
    assert bubble["body"]["contents"][1]["contents"][0]["text"] == "2026-11-26"



def test_intent_router_semantic_mention_triggers_local_user_stats_and_matchup(mocker, tmp_path, mock_event, mock_config):
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.handlers.local_matchup_handler import LocalMatchupHandler

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_user_stats_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_matchup_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_user_stats_handler.load_league_metadata", return_value=None)
    mocker.patch("src.handlers.local_matchup_handler.load_league_metadata", return_value=None)
    mocker.patch.object(LocalUserStatsHandler, "_load_team_mapping", return_value={"1": "肥儒", "2": "Jerry"})
    mocker.patch.object(LocalMatchupHandler, "_load_team_mapping", return_value={"1": "肥儒", "2": "Jerry"})

    dispatcher = CommandDispatcher()
    user_handler = LocalUserStatsHandler()
    matchup_handler = LocalMatchupHandler()
    dispatcher.register(user_handler)
    dispatcher.register(matchup_handler)

    router = IntentRouter(dispatcher)
    mock_user_exec = mocker.patch.object(user_handler, "execute")
    mock_matchup_exec = mocker.patch.object(matchup_handler, "execute")

    mock_event.source = MagicMock()
    mock_event.source.type = "group"
    mock_event.source.user_id = "U_test"

    # 1. @BOT 肥儒 -> LLM 解析為 #玩家 肥儒 -> 觸發 LocalUserStatsHandler
    mocker.patch.object(
        router.llm_agent,
        "analyze_intent",
        return_value={"is_command": True, "command_text": "#玩家 肥儒", "reply_text": None},
    )
    mock_event.message.text = "@bot 肥儒"
    router.route(mock_event, mock_config)
    mock_user_exec.assert_called_once()
    assert mock_event.message.text == "#玩家 肥儒"

    # 2. @BOT 肥儒這週打得怎樣 -> LLM 解析為 #對戰 肥儒 -> 觸發 LocalMatchupHandler
    mocker.patch.object(
        router.llm_agent,
        "analyze_intent",
        return_value={"is_command": True, "command_text": "#對戰 肥儒", "reply_text": None},
    )
    mock_event.message.text = "@bot 肥儒這週打得怎樣"
    router.route(mock_event, mock_config)
    mock_matchup_exec.assert_called_once()
    assert mock_event.message.text == "#對戰 肥儒"


def test_user_stats_flex_renderer_nba_and_mlb_split():
    from src.visualizer.user_stats_flex_renderer import UserStatsFlexRenderer

    renderer = UserStatsFlexRenderer()
    player_info = {"manager_name": "韋哥", "official_name": "Vigo Super"}
    daily_stats = {"FGM/A": "14/24", "FG%": 0.583, "PTS": 35, "A/T": 3.0}
    weekly_stats = {"FGM/A": "80/150", "FG%": 0.533, "PTS": 210, "A/T": 2.45}

    rows = renderer.build_stat_rows(daily_stats)
    row_dict = dict(rows)
    assert row_dict["FGM/A"] == "14/24"
    assert row_dict["FG%"] == "58.3%"
    assert row_dict["PTS"] == "35"
    assert row_dict["A/T"] == "3"

    nba_card = renderer.render_user_stats_card(player_info, daily_stats, weekly_stats, "2026-04-05", "23")
    assert nba_card["type"] == "bubble"
    assert nba_card["body"]["contents"][1]["contents"][0]["text"] == "2026-04-05"
    assert nba_card["body"]["contents"][3]["contents"][0]["text"] == "W23"

    mlb_cats = [
        {"stat_id": "7", "display_name": "R"},
        {"stat_id": "3", "display_name": "AVG"},
        {"stat_id": "28", "display_name": "W"},
        {"stat_id": "26", "display_name": "ERA"},
    ]
    mlb_daily = {"R": 5, "AVG": 0.312, "W": 1, "ERA": 2.5}
    mlb_weekly = {"R": 25, "AVG": 0.285, "W": 4, "ERA": 3.15}
    mlb_card = renderer.render_user_stats_card(
        player_info, mlb_daily, mlb_weekly, "2026-04-05", "2", stat_categories=mlb_cats
    )
    mlb_str = json.dumps(mlb_card, ensure_ascii=False)
    assert "2026-04-05 (Hitter)" in mlb_str
    assert "2026-04-05 (Pitcher)" in mlb_str
    assert "W2 (Hitter)" in mlb_str
    assert "W2 (Pitcher)" in mlb_str
    assert ".312" in mlb_str
    assert "2.50" in mlb_str



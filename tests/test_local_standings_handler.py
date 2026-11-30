import json
from datetime import datetime
import pytz
import pytest
from unittest.mock import MagicMock
from linebot.v3.webhooks import MessageEvent
from linebot.v3.messaging import Configuration

from src.visualizer.flex_builder import build_standings_card
from src.visualizer.matchup_flex_renderer import MatchupFlexRenderer


@pytest.fixture
def mock_event():
    event = MagicMock(spec=MessageEvent)
    event.message = MagicMock()
    event.source = MagicMock()
    event.source.user_id = "test_user"
    event.reply_token = "dummy_reply_token"
    return event


@pytest.fixture
def mock_config():
    return MagicMock(spec=Configuration)


def test_build_and_render_standings_card_live_and_settled_v2_spec():
    rows = [
        {"rank": 1, "team_id": "11", "name": "林宗", "official_name": "這遊戲好light", "wins": 29, "losses": 14, "ties": 2, "wlt": "29-14-2", "gb": "-"},
        {"rank": 2, "team_id": "5", "name": "Joseph", "official_name": "中和賈奈特", "wins": 27, "losses": 16, "ties": 2, "wlt": "27-16-2", "gb": "2"},
        {"rank": 3, "team_id": "10", "name": "小謝", "official_name": "姆主席萬歲", "wins": 25, "losses": 17, "ties": 3, "wlt": "25-17-3", "gb": "3.5"},
        {"rank": 6, "team_id": "6", "name": "Andy", "official_name": "來囉來囉", "wins": 22, "losses": 22, "ties": 1, "wlt": "22-22-1", "gb": "7.5"},
        {"rank": 7, "team_id": "7", "name": "Covi", "official_name": "艾七俱樂部", "wins": 21, "losses": 23, "ties": 1, "wlt": "21-23-1", "gb": "8.5"},
    ]

    renderer = MatchupFlexRenderer()
    live_card = renderer.render_standings_card(week_str=6, rows=rows, is_live=True, as_of_date="2026-11-24")
    assert live_card["type"] == "bubble"
    body_contents = live_card["body"]["contents"]

    # Top tag
    assert body_contents[0]["text"] == "WEEK 6 LIVE STANDINGS"
    assert body_contents[0]["size"] == "xxs"
    assert body_contents[0]["weight"] == "bold"
    assert body_contents[0]["color"] == "#cccccc"
    assert body_contents[0]["align"] == "center"

    # Header box
    header_box = body_contents[1]
    assert header_box["contents"][0]["text"] == "🏆 聯盟積分排名"
    assert header_box["contents"][0]["size"] == "xl"
    assert header_box["contents"][0]["weight"] == "bold"
    assert header_box["contents"][0]["color"] == "#111111"
    assert header_box["contents"][1]["text"] == "含 W6 即時對戰動態 (2026-11-24)"
    assert header_box["contents"][1]["size"] == "xs"
    assert header_box["contents"][1]["color"] == "#888888"

    # Separator -> Table Header -> Separator -> Data rows box
    assert body_contents[2]["type"] == "separator"
    table_header = body_contents[3]
    assert [c["text"] for c in table_header["contents"]] == ["RK", "玩家", "W-L-T", "GB"]
    assert [c["flex"] for c in table_header["contents"]] == [2, 5, 4, 3]
    assert [c["align"] for c in table_header["contents"]] == ["start", "start", "center", "end"]
    assert body_contents[4]["type"] == "separator"

    data_box = body_contents[5]
    assert len(data_box["contents"]) == 5
    for idx, row_box in enumerate(data_box["contents"]):
        assert row_box["type"] == "box"
        assert row_box["layout"] == "horizontal"
        cols = row_box["contents"]
        assert len(cols) == 4
        assert [c["flex"] for c in cols] == [2, 5, 4, 3]
        assert [c["align"] for c in cols] == ["start", "start", "center", "end"]
        for c in cols:
            assert c["size"] == "sm"
            assert c["weight"] == "regular"
            assert c["color"] == "#333333"

    # Check values and ensure official_name and Pct are not shown
    live_str = json.dumps(live_card, ensure_ascii=False)
    assert "這遊戲好light" not in live_str
    assert "姆主席萬歲" not in live_str
    assert "Pct" not in live_str

    # Settled card
    settled_card = renderer.render_standings_card(week_str=5, rows=rows, is_live=False)
    s_contents = settled_card["body"]["contents"]
    assert s_contents[0]["text"] == "WEEK 5 STANDINGS"
    assert s_contents[1]["contents"][1]["text"] == "截至 W5 官方結算"


def test_local_standings_handler_can_handle_and_parse_command_variants():
    from src.handlers.local_standings_handler import LocalStandingsHandler

    handler = LocalStandingsHandler()
    assert handler.can_handle("#積分") is True
    assert handler.can_handle("  #積分  ") is True
    assert handler.can_handle("#本週積分") is True
    assert handler.can_handle("#這週積分") is True
    assert handler.can_handle("#上週積分") is True
    assert handler.can_handle("#積分上週") is True
    assert handler.can_handle("#積分 上週") is True
    assert handler.can_handle("#前一週積分") is True
    assert handler.can_handle("#上禮拜積分") is True
    assert handler.can_handle("#前兩週積分") is True
    assert handler.can_handle("#積分前兩週") is True
    assert handler.can_handle("#上上週積分") is True
    assert handler.can_handle("#兩週前積分") is True
    assert handler.can_handle("#積分 W5") is True
    assert handler.can_handle("#積分W5") is True
    assert handler.can_handle("#積分 w3") is True
    assert handler.can_handle("#W4積分") is True
    assert handler.can_handle("#w4積分") is True
    assert handler.can_handle("#W4 積分") is True
    assert handler.can_handle("#積分 week 5") is True
    assert handler.can_handle("#week5積分") is True
    assert handler.can_handle("#WK5積分") is True
    assert handler.can_handle("#第五週積分") is True
    assert handler.can_handle("#積分第五週") is True

    assert handler.can_handle("#積分 亂碼") is False
    assert handler.can_handle("#昨天積分") is False
    assert handler.can_handle("#積分昨天") is False
    assert handler.can_handle("#積分 20261120") is False
    assert handler.can_handle("#上週積分 W5") is False
    assert handler.can_handle("#積分 W0") is False
    assert handler.can_handle("#戰績") is False
    assert handler.can_handle("#比分") is False
    assert handler.can_handle("#對戰") is False
    assert handler.can_handle("積分") is False


def test_local_standings_missing_data_replies_not_found(mocker, tmp_path, mock_event, mock_config):
    from src.handlers.local_standings_handler import LocalStandingsHandler

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_standings_handler.load_league_metadata", return_value=None)
    mocker.patch.object(LocalStandingsHandler, "_load_team_mapping", return_value={"1": "小謝"})

    handler = LocalStandingsHandler()
    mock_reply_text = mocker.patch.object(handler, "reply_text")
    mock_event.message.text = "#積分"

    handler.execute(mock_event, mock_config)

    mock_reply_text.assert_called_once_with(mock_event, mock_config, "查無當季積分排名數據")


def test_local_standings_live_dynamic_overlay_and_explicit_current_week(
    mocker, tmp_path, mock_event, mock_config
):
    from src.handlers.local_standings_handler import LocalStandingsHandler

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_standings_handler.load_league_metadata", return_value=None)
    mocker.patch.object(
        LocalStandingsHandler,
        "_load_team_mapping",
        return_value={"11": "林宗", "5": "Joseph", "10": "小謝", "6": "Andy"},
    )
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_standings_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 11, 24, 15, 0, 0)),
    )

    standings_dir = tmp_path / "league" / "nba" / "123" / "standings"
    standings_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir = tmp_path / "league" / "nba" / "123" / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)

    # W5 官方已結算積分
    w5_standings = {
        "league_id": "nba.l.123",
        "completed_week": 5,
        "scraped_date": "2026-11-23",
        "source": "yahoo_web_official",
        "standings": [
            {"rank": 1, "team_id": "11", "name": "林宗", "official_name": "這遊戲好light", "wins": 29, "losses": 14, "ties": 2, "wlt": "29-14-2", "pct": 0.667, "gb": "-"},
            {"rank": 2, "team_id": "5", "name": "Joseph", "official_name": "中和賈奈特", "wins": 27, "losses": 16, "ties": 2, "wlt": "27-16-2", "pct": 0.622, "gb": "2"},
            {"rank": 3, "team_id": "10", "name": "小謝", "official_name": "姆主席萬歲", "wins": 25, "losses": 18, "ties": 2, "wlt": "25-18-2", "pct": 0.578, "gb": "4"},
            {"rank": 4, "team_id": "6", "name": "Andy", "official_name": "來囉來囉", "wins": 22, "losses": 21, "ties": 2, "wlt": "22-21-2", "pct": 0.511, "gb": "7"},
        ],
    }
    (standings_dir / "week_5_standings.json").write_text(
        json.dumps(w5_standings, ensure_ascii=False), encoding="utf-8"
    )
    (standings_dir / "latest_standings.json").write_text(
        json.dumps(w5_standings, ensure_ascii=False), encoding="utf-8"
    )

    # W6 最新已完賽週數據 (date=2026-11-23 -> TW date 2026-11-24)
    # Matchup 1: Joseph (5) vs 林宗 (11) -> Joseph 贏 7-2-0 (Joseph 變 34-18-2, 林宗 變 31-21-2 -> Joseph 反超升第 1!)
    # Matchup 2: 小謝 (10) vs Andy (6) -> 小謝 贏 5-3-1 (小謝 變 30-21-3, Andy 變 25-26-3)
    w6_live = {
        "league_id": "nba.l.123",
        "date": "2026-11-23",
        "week": 6,
        "matchups": [
            {"team1_id": "5", "team2_id": "11"},
            {"team1_id": "10", "team2_id": "6"},
        ],
        "team_stats": [
            {
                "team_id": "5",
                "name": "Joseph",
                "official_name": "中和賈奈特",
                "stats": {
                    "FG%": 0.520, "FT%": 0.850, "3PTM": 20, "PTS": 180,
                    "REB": 70, "AST": 45, "ST": 12, "BLK": 5, "TO": 25,
                },
            },
            {
                "team_id": "11",
                "name": "林宗",
                "official_name": "這遊戲好light",
                "stats": {
                    "FG%": 0.460, "FT%": 0.780, "3PTM": 15, "PTS": 150,
                    "REB": 60, "AST": 40, "ST": 10, "BLK": 8, "TO": 18,
                },
            },
            {
                "team_id": "10",
                "name": "小謝",
                "official_name": "姆主席萬歲",
                "stats": {
                    "FG%": 0.490, "FT%": 0.800, "3PTM": 18, "PTS": 160,
                    "REB": 55, "AST": 35, "ST": 8, "BLK": 4, "TO": 15,
                },
            },
            {
                "team_id": "6",
                "name": "Andy",
                "official_name": "來囉來囉",
                "stats": {
                    "FG%": 0.470, "FT%": 0.750, "3PTM": 12, "PTS": 140,
                    "REB": 65, "AST": 50, "ST": 14, "BLK": 4, "TO": 22,
                },
            },
        ],
    }
    (weekly_dir / "date_2026-11-23_weekly.json").write_text(
        json.dumps(w6_live, ensure_ascii=False), encoding="utf-8"
    )

    handler = LocalStandingsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")

    for cmd in ("#積分", "#積分 W6", "#積分W6", "#W6積分"):
        mock_reply_flex.reset_mock()
        mock_event.message.text = cmd
        handler.execute(mock_event, mock_config)

        mock_reply_flex.assert_called_once()
        bubble = mock_reply_flex.call_args[0][3]
        b_contents = bubble["body"]["contents"]
        assert b_contents[0]["text"] == "WEEK 6 LIVE STANDINGS"
        assert b_contents[1]["contents"][1]["text"] == "含 W6 即時對戰動態 (2026-11-24)"

        data_rows = b_contents[5]["contents"]
        assert len(data_rows) == 4
        # Rank 1: Joseph (34-18-2, GB -)
        assert [c["text"] for c in data_rows[0]["contents"]] == ["1", "Joseph", "34-18-2", "-"]
        # Rank 2: 林宗 (31-21-2, GB 3)
        assert [c["text"] for c in data_rows[1]["contents"]] == ["2", "林宗", "31-21-2", "3"]
        # Rank 3: 小謝 (30-21-3, GB 3.5)
        assert [c["text"] for c in data_rows[2]["contents"]] == ["3", "小謝", "30-21-3", "3.5"]
        # Rank 4: Andy (25-26-3, GB 8.5)
        assert [c["text"] for c in data_rows[3]["contents"]] == ["4", "Andy", "25-26-3", "8.5"]


def test_local_standings_monday_yahoo_official_lag_protection_and_no_double_counting(
    mocker, tmp_path, mock_event, mock_config
):
    """
    驗證台灣時間週一下午跨週交界防漏算與防重算：
    1. 當週為 W6，Yahoo 官方 Standings 尚未把剛打完的 W5 結算進去（僅有 week_4_standings.json），
       系統自動補加本地 W5 結算日對戰比分，再疊加 W6 當週動態比分（或查詢 #上週積分 / #積分 W5 得到補齊後的 W5 結算）。
    2. 當 Yahoo 官方完成結算產生 week_5_standings.json (completed_week=5) 後，
       系統直接採用官方 W5 數據作為基底，絕不重複加總 W5 兩次。
    """
    from src.handlers.local_standings_handler import LocalStandingsHandler

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_standings_handler.load_league_metadata", return_value=None)
    mocker.patch.object(
        LocalStandingsHandler,
        "_load_team_mapping",
        return_value={"11": "林宗", "5": "Joseph"},
    )
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_standings_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 11, 24, 15, 0, 0)),
    )

    standings_dir = tmp_path / "league" / "nba" / "123" / "standings"
    standings_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir = tmp_path / "league" / "nba" / "123" / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)

    # 情境一：Yahoo 官方僅結算至 W4 (林宗 23-11-2, Joseph 21-13-2)
    w4_standings = {
        "league_id": "nba.l.123",
        "completed_week": 4,
        "scraped_date": "2026-11-16",
        "source": "yahoo_web_official",
        "standings": [
            {"rank": 1, "team_id": "11", "name": "林宗", "official_name": "這遊戲好light", "wins": 23, "losses": 11, "ties": 2, "wlt": "23-11-2", "pct": 0.667, "gb": "-"},
            {"rank": 2, "team_id": "5", "name": "Joseph", "official_name": "中和賈奈特", "wins": 21, "losses": 13, "ties": 2, "wlt": "21-13-2", "pct": 0.611, "gb": "2"},
        ],
    }
    (standings_dir / "week_4_standings.json").write_text(
        json.dumps(w4_standings, ensure_ascii=False), encoding="utf-8"
    )
    (standings_dir / "latest_standings.json").write_text(
        json.dumps(w4_standings, ensure_ascii=False), encoding="utf-8"
    )

    # W5 歷史週結算數據 (date=2026-11-22, week=5): 林宗 vs Joseph 6-3-0 -> 補齊後 W5 應為 林宗 29-14-2, Joseph 24-19-2
    w5_final = {
        "league_id": "nba.l.123",
        "date": "2026-11-22",
        "week": 5,
        "matchups": [{"team1_id": "11", "team2_id": "5"}],
        "team_stats": [
            {
                "team_id": "11",
                "name": "林宗",
                "stats": {
                    "FG%": 0.500, "FT%": 0.800, "3PTM": 60, "PTS": 600,
                    "REB": 200, "AST": 150, "ST": 30, "BLK": 15, "TO": 70,
                },
            },
            {
                "team_id": "5",
                "name": "Joseph",
                "stats": {
                    "FG%": 0.450, "FT%": 0.750, "3PTM": 50, "PTS": 550,
                    "REB": 180, "AST": 140, "ST": 40, "BLK": 25, "TO": 60,
                },
            },
        ],
    }
    (weekly_dir / "date_2026-11-22_weekly.json").write_text(
        json.dumps(w5_final, ensure_ascii=False), encoding="utf-8"
    )

    # W6 當週進行中數據 (date=2026-11-23, week=6): Joseph vs 林宗 7-2-0 -> 疊加後 W6 LIVE 應為 林宗 31-21-2, Joseph 31-21-2 (同分 GB -)
    w6_live = {
        "league_id": "nba.l.123",
        "date": "2026-11-23",
        "week": 6,
        "matchups": [{"team1_id": "5", "team2_id": "11"}],
        "team_stats": [
            {
                "team_id": "5",
                "name": "Joseph",
                "stats": {
                    "FG%": 0.520, "FT%": 0.850, "3PTM": 20, "PTS": 180,
                    "REB": 70, "AST": 45, "ST": 12, "BLK": 5, "TO": 25,
                },
            },
            {
                "team_id": "11",
                "name": "林宗",
                "stats": {
                    "FG%": 0.460, "FT%": 0.780, "3PTM": 15, "PTS": 150,
                    "REB": 60, "AST": 40, "ST": 10, "BLK": 8, "TO": 18,
                },
            },
        ],
    }
    (weekly_dir / "date_2026-11-23_weekly.json").write_text(
        json.dumps(w6_live, ensure_ascii=False), encoding="utf-8"
    )

    handler = LocalStandingsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")

    # 1. 查詢 #上週積分 (W5) -> 自動從 W4 補加 W5 結算日比數 (29-14-2 與 24-19-2)
    mock_event.message.text = "#上週積分"
    handler.execute(mock_event, mock_config)
    mock_reply_flex.assert_called_once()
    w5_card = mock_reply_flex.call_args[0][3]
    assert w5_card["body"]["contents"][0]["text"] == "WEEK 5 STANDINGS"
    assert w5_card["body"]["contents"][1]["contents"][1]["text"] == "截至 W5 官方結算"
    w5_rows = w5_card["body"]["contents"][5]["contents"]
    assert [c["text"] for c in w5_rows[0]["contents"]] == ["1", "林宗", "29-14-2", "-"]
    assert [c["text"] for c in w5_rows[1]["contents"]] == ["2", "Joseph", "24-19-2", "5"]

    # 2. 查詢 #積分 (W6 LIVE) -> W4 + W5 + W6 LIVE = 31-21-2 與 31-21-2
    mock_reply_flex.reset_mock()
    mock_event.message.text = "#積分"
    handler.execute(mock_event, mock_config)
    mock_reply_flex.assert_called_once()
    w6_card = mock_reply_flex.call_args[0][3]
    assert w6_card["body"]["contents"][0]["text"] == "WEEK 6 LIVE STANDINGS"
    w6_rows = w6_card["body"]["contents"][5]["contents"]
    assert [c["text"] for c in w6_rows[0]["contents"]] == ["1", "林宗", "31-21-2", "-"]
    assert [c["text"] for c in w6_rows[1]["contents"]] == ["2", "Joseph", "31-21-2", "-"]

    # 情境二：Yahoo 官方隨後正式更新並寫入 week_5_standings.json (completed_week=5)
    # 再次查詢 #積分 與 #上週積分，結果必須完全一致，絕不能把 W5 重複加總第二次！
    w5_official = {
        "league_id": "nba.l.123",
        "completed_week": 5,
        "scraped_date": "2026-11-24",
        "source": "yahoo_web_official",
        "standings": [
            {"rank": 1, "team_id": "11", "name": "林宗", "official_name": "這遊戲好light", "wins": 29, "losses": 14, "ties": 2, "wlt": "29-14-2", "pct": 0.667, "gb": "-"},
            {"rank": 2, "team_id": "5", "name": "Joseph", "official_name": "中和賈奈特", "wins": 24, "losses": 19, "ties": 2, "wlt": "24-19-2", "pct": 0.556, "gb": "5"},
        ],
    }
    (standings_dir / "week_5_standings.json").write_text(
        json.dumps(w5_official, ensure_ascii=False), encoding="utf-8"
    )
    (standings_dir / "latest_standings.json").write_text(
        json.dumps(w5_official, ensure_ascii=False), encoding="utf-8"
    )

    mock_reply_flex.reset_mock()
    mock_event.message.text = "#積分"
    handler.execute(mock_event, mock_config)
    mock_reply_flex.assert_called_once()
    w6_after_card = mock_reply_flex.call_args[0][3]
    w6_after_rows = w6_after_card["body"]["contents"][5]["contents"]
    assert [c["text"] for c in w6_after_rows[0]["contents"]] == ["1", "林宗", "31-21-2", "-"]
    assert [c["text"] for c in w6_after_rows[1]["contents"]] == ["2", "Joseph", "31-21-2", "-"]


def test_local_standings_historical_queries_and_invalid_future_weeks_silent_ignore(
    mocker, tmp_path, mock_event, mock_config
):
    from src.handlers.local_standings_handler import LocalStandingsHandler

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch(
        "src.handlers.local_standings_handler.load_league_metadata",
        return_value={"start_date": "2026-10-20", "end_date": "2027-04-04", "end_week": 23},
    )
    mocker.patch.object(
        LocalStandingsHandler,
        "_load_team_mapping",
        return_value={"11": "林宗", "5": "Joseph"},
    )
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_standings_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 11, 24, 15, 0, 0)),
    )

    standings_dir = tmp_path / "league" / "nba" / "123" / "standings"
    standings_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir = tmp_path / "league" / "nba" / "123" / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)

    for w in (3, 5):
        snap = {
            "league_id": "nba.l.123",
            "completed_week": w,
            "scraped_date": f"2026-11-{w * 4:02d}",
            "source": "yahoo_web_official",
            "standings": [
                {"rank": 1, "team_id": "11", "name": "OldName", "official_name": "這遊戲好light", "wins": w * 6, "losses": w * 3, "ties": 0, "wlt": f"{w*6}-{w*3}-0", "pct": 0.667, "gb": "-"},
                {"rank": 2, "team_id": "5", "name": "Joseph", "official_name": "中和賈奈特", "wins": w * 5, "losses": w * 4, "ties": 0, "wlt": f"{w*5}-{w*4}-0", "pct": 0.556, "gb": str(w)},
            ],
        }
        (standings_dir / f"week_{w}_standings.json").write_text(
            json.dumps(snap, ensure_ascii=False), encoding="utf-8"
        )

    w6_live = {
        "league_id": "nba.l.123",
        "date": "2026-11-23",
        "week": 6,
        "matchups": [{"team1_id": "11", "team2_id": "5"}],
        "team_stats": [
            {"team_id": "11", "name": "林宗", "stats": {"PTS": 100}},
            {"team_id": "5", "name": "Joseph", "stats": {"PTS": 90}},
        ],
    }
    (weekly_dir / "date_2026-11-23_weekly.json").write_text(
        json.dumps(w6_live, ensure_ascii=False), encoding="utf-8"
    )

    handler = LocalStandingsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")
    mock_reply_text = mocker.patch.object(handler, "reply_text")

    # 1. #積分W3 -> 回傳 W3 官方結算，並套用最新 team_mapping 暱稱 ("林宗")
    mock_event.message.text = "#積分W3"
    handler.execute(mock_event, mock_config)
    mock_reply_flex.assert_called_once()
    w3_card = mock_reply_flex.call_args[0][3]
    assert w3_card["body"]["contents"][0]["text"] == "WEEK 3 STANDINGS"
    assert w3_card["body"]["contents"][1]["contents"][1]["text"] == "截至 W3 官方結算"
    w3_rows = w3_card["body"]["contents"][5]["contents"]
    assert [c["text"] for c in w3_rows[0]["contents"]] == ["1", "林宗", "18-9-0", "-"]
    assert [c["text"] for c in w3_rows[1]["contents"]] == ["2", "Joseph", "15-12-0", "3"]

    # 2. #積分上週 / #積分 上週 / #積分 W5 / #第五週積分 / #積分 week 5 -> 回傳 W5 官方結算
    for cmd in ("#積分上週", "#積分 上週", "#積分 W5", "#第五週積分", "#積分 week 5"):
        mock_reply_flex.reset_mock()
        mock_event.message.text = cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_called_once()
        w5_card = mock_reply_flex.call_args[0][3]
        assert w5_card["body"]["contents"][0]["text"] == "WEEK 5 STANDINGS"
        assert w5_card["body"]["contents"][1]["contents"][1]["text"] == "截至 W5 官方結算"

    # 2b. 相對週數偏移 (#前三週積分 / #積分前三週 -> current_week 6 - 3 = W3) -> 回傳 W3 官方結算
    for cmd in ("#前三週積分", "#積分前三週", "#上上上週積分", "#3週前積分"):
        mock_reply_flex.reset_mock()
        mock_event.message.text = cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_called_once()
        w3_rel_card = mock_reply_flex.call_args[0][3]
        assert w3_rel_card["body"]["contents"][0]["text"] == "WEEK 3 STANDINGS"
        assert w3_rel_card["body"]["contents"][1]["contents"][1]["text"] == "截至 W3 官方結算"

    # 3. 無效週次、未來週次、或本地無快照也無法推算的歷史週次 (W0, W2, W7, W99, W15484, 前四週=W2, 前十週) -> 靜默忽略不回應
    for invalid_cmd in ("#積分 W0", "#積分 W2", "#積分 W7", "#積分 W99", "#積分 W15484", "#前四週積分", "#前十週積分"):
        mock_reply_flex.reset_mock()
        mock_reply_text.reset_mock()
        mock_event.message.text = invalid_cmd
        handler.execute(mock_event, mock_config)
        mock_reply_flex.assert_not_called()
        mock_reply_text.assert_not_called()


def test_local_standings_11_cat_league_and_week_1_live(
    mocker, tmp_path, mock_event, mock_config
):
    from src.handlers.local_standings_handler import LocalStandingsHandler

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.49434"})
    # 11-Cat metadata (9 standard + A/T + DD, plus 2 auxiliary FGM/A, FTM/A)
    mocker.patch(
        "src.handlers.local_standings_handler.load_league_metadata",
        return_value={
            "stat_categories": [
                {"stat_id": "9004003", "display_name": "FGM/A", "sort_order": 1},
                {"stat_id": "5", "display_name": "FG%", "sort_order": 1},
                {"stat_id": "9007006", "display_name": "FTM/A", "sort_order": 1},
                {"stat_id": "8", "display_name": "FT%", "sort_order": 1},
                {"stat_id": "10", "display_name": "3PTM", "sort_order": 1},
                {"stat_id": "12", "display_name": "PTS", "sort_order": 1},
                {"stat_id": "15", "display_name": "REB", "sort_order": 1},
                {"stat_id": "16", "display_name": "AST", "sort_order": 1},
                {"stat_id": "17", "display_name": "ST", "sort_order": 1},
                {"stat_id": "18", "display_name": "BLK", "sort_order": 1},
                {"stat_id": "19", "display_name": "TO", "sort_order": 0},
                {"stat_id": "20", "display_name": "A/T", "sort_order": 1},
                {"stat_id": "27", "display_name": "DD", "sort_order": 1},
            ]
        },
    )
    mocker.patch.object(
        LocalStandingsHandler,
        "_load_team_mapping",
        return_value={"1": "小謝", "2": "Covi"},
    )
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_standings_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 10, 23, 15, 0, 0)),
    )

    weekly_dir = tmp_path / "league" / "nba" / "49434" / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)
    w1_live = {
        "league_id": "nba.l.49434",
        "date": "2026-10-22",
        "week": 1,
        "matchups": [{"team1_id": "1", "team2_id": "2"}],
        "team_stats": [
            {
                "team_id": "1",
                "name": "小謝",
                "stats": {
                    "FGM/A": "100/200", "FG%": 0.500, "FTM/A": "50/60", "FT%": 0.833,
                    "3PTM": 30, "PTS": 300, "REB": 120, "AST": 80, "ST": 20, "BLK": 15,
                    "TO": 40, "A/T": 2.00, "DD": 4,
                },
            },
            {
                "team_id": "2",
                "name": "Covi",
                "stats": {
                    "FGM/A": "90/200", "FG%": 0.450, "FTM/A": "45/60", "FT%": 0.750,
                    "3PTM": 25, "PTS": 280, "REB": 110, "AST": 70, "ST": 25, "BLK": 10,
                    "TO": 35, "A/T": 2.00, "DD": 2,
                },
            },
        ],
    }
    (weekly_dir / "date_2026-10-22_weekly.json").write_text(
        json.dumps(w1_live, ensure_ascii=False), encoding="utf-8"
    )

    handler = LocalStandingsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")
    mock_reply_text = mocker.patch.object(handler, "reply_text")

    # W1 進行中查詢 #積分 -> 11-Cat 比數為 8-2-1 (小謝贏 FG%, FT%, 3PTM, PTS, REB, AST, BLK, DD 共 8 項; Covi 贏 ST, TO 共 2 項; A/T 平手 1 項)
    mock_event.message.text = "#積分"
    handler.execute(mock_event, mock_config)
    mock_reply_flex.assert_called_once()
    w1_card = mock_reply_flex.call_args[0][3]
    assert w1_card["body"]["contents"][0]["text"] == "WEEK 1 LIVE STANDINGS"
    w1_rows = w1_card["body"]["contents"][5]["contents"]
    assert [c["text"] for c in w1_rows[0]["contents"]] == ["1", "小謝", "8-2-1", "-"]
    assert [c["text"] for c in w1_rows[1]["contents"]] == ["2", "Covi", "2-8-1", "6"]

    # W1 進行中查詢 #上週積分 (target_week = 0 < 1) -> 靜默忽略
    mock_reply_flex.reset_mock()
    mock_event.message.text = "#上週積分"
    handler.execute(mock_event, mock_config)
    mock_reply_flex.assert_not_called()
    mock_reply_text.assert_not_called()


def test_help_menu_displays_local_standings_button_and_note(mocker, mock_event, mock_config):
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.stats_handler import StatsHandler
    from src.handlers.local_standings_handler import LocalStandingsHandler
    from src.handlers.misc_handler import MiscHandler

    mocker.patch("src.handlers.misc_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.misc_handler.security_manager.is_whitelisted", return_value=False)

    # 1. 同時註冊 StatsHandler (#戰績) 與 LocalStandingsHandler (#積分)
    dispatcher = CommandDispatcher()
    dispatcher.register(StatsHandler())
    dispatcher.register(LocalStandingsHandler())
    misc_handler = MiscHandler(dispatcher=dispatcher)
    dispatcher.register(misc_handler)

    mock_reply_flex = mocker.patch.object(misc_handler, "reply_flex")
    mock_event.message.text = "#幫助"

    misc_handler.execute(mock_event, mock_config)

    mock_reply_flex.assert_called_once()
    flex_dict = mock_reply_flex.call_args[0][3]
    stats_card_str = json.dumps(flex_dict["contents"][0], ensure_ascii=False)
    assert "聯賽積分" in stats_card_str
    assert '"text": "#積分"' in stats_card_str
    assert "支援輸入 #戰績W3、#積分W3 或特定日期" in stats_card_str

    # 2. 僅註冊 StatsHandler (#戰績)，未註冊 LocalStandingsHandler (#積分) -> 自動隱藏聯賽積分按鈕與 #積分W3 說明
    dispatcher_no_standings = CommandDispatcher()
    dispatcher_no_standings.register(StatsHandler())
    misc_no_standings = MiscHandler(dispatcher=dispatcher_no_standings)
    dispatcher_no_standings.register(misc_no_standings)

    mock_reply_flex_no = mocker.patch.object(misc_no_standings, "reply_flex")
    misc_no_standings.execute(mock_event, mock_config)
    mock_reply_flex_no.assert_called_once()
    no_standings_str = json.dumps(mock_reply_flex_no.call_args[0][3]["contents"][0], ensure_ascii=False)
    assert "聯賽積分" not in no_standings_str
    assert "#積分" not in no_standings_str
    assert "支援輸入 #戰績W3 或特定日期" in no_standings_str


def test_intent_router_semantic_mention_triggers_local_standings_and_prompt_includes_rules(
    mocker, tmp_path, mock_event, mock_config
):
    from src.handlers.dispatcher import CommandDispatcher
    from src.handlers.intent_router import IntentRouter
    from src.handlers.local_standings_handler import LocalStandingsHandler
    from src.llm.prompts.intent_router_prompt import SYSTEM_PROMPT, CLASSIFIER_PROMPT

    assert "#積分" in SYSTEM_PROMPT
    assert "#上週積分" in SYSTEM_PROMPT
    assert "#積分 W" in SYSTEM_PROMPT or "#積分W" in SYSTEM_PROMPT
    assert "積分" in CLASSIFIER_PROMPT

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.intent_router.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch.object(LocalStandingsHandler, "_load_team_mapping", return_value={"10": "小謝", "11": "林宗"})

    dispatcher = CommandDispatcher()
    standings_handler = LocalStandingsHandler()
    dispatcher.register(standings_handler)

    router = IntentRouter(dispatcher)
    mock_standings_exec = mocker.patch.object(standings_handler, "execute")

    mock_event.source = MagicMock()
    mock_event.source.type = "group"
    mock_event.source.user_id = "U_test"

    # 1. @bot 目前聯盟積分排名 -> LLM 解析為 #積分 -> 觸發 LocalStandingsHandler
    mocker.patch.object(
        router.llm_agent,
        "analyze_intent",
        return_value={"is_command": True, "command_text": "#積分", "reply_text": None},
    )
    mock_event.message.text = "@bot 目前聯盟積分排名"
    router.route(mock_event, mock_config)

    mock_standings_exec.assert_called_once()
    assert mock_event.message.text == "#積分"

    # 2. @bot 上週積分榜 -> LLM 解析為 #上週積分 -> 觸發 LocalStandingsHandler
    mock_standings_exec.reset_mock()
    mocker.patch.object(
        router.llm_agent,
        "analyze_intent",
        return_value={"is_command": True, "command_text": "#上週積分", "reply_text": None},
    )
    mock_event.message.text = "@bot 上週積分榜"
    router.route(mock_event, mock_config)

    mock_standings_exec.assert_called_once()
    assert mock_event.message.text == "#上週積分"

    # 3. @bot W4積分排名 -> LLM 解析為 #積分 W4 -> 觸發 LocalStandingsHandler
    mock_standings_exec.reset_mock()
    mocker.patch.object(
        router.llm_agent,
        "analyze_intent",
        return_value={"is_command": True, "command_text": "#積分 W4", "reply_text": None},
    )
    mock_event.message.text = "@bot W4積分排名"
    router.route(mock_event, mock_config)

    mock_standings_exec.assert_called_once()
    assert mock_event.message.text == "#積分 W4"


def test_season_end_last_week_standings_and_render_standings_card_week_num_kwarg(
    mocker, tmp_path, mock_event, mock_config
):
    from src.handlers.local_standings_handler import LocalStandingsHandler

    renderer = MatchupFlexRenderer()
    rows = [
        {"rank": 1, "team_id": "11", "name": "林宗", "official_name": "這遊戲好light", "wins": 130, "losses": 70, "ties": 7, "wlt": "130-70-7", "gb": "-"},
    ]
    card_by_week_num = renderer.render_standings_card(week_num=23, rows=rows, is_live=False)
    assert card_by_week_num["body"]["contents"][0]["text"] == "WEEK 23 STANDINGS"
    assert card_by_week_num["body"]["contents"][1]["contents"][1]["text"] == "截至 W23 官方結算"

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch(
        "src.handlers.local_standings_handler.load_league_metadata",
        return_value={"start_date": "2026-10-20", "end_date": "2027-04-04", "end_week": 23},
    )
    mocker.patch.object(
        LocalStandingsHandler,
        "_load_team_mapping",
        return_value={"11": "林宗", "5": "Joseph"},
    )
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_standings_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2027, 4, 10, 15, 0, 0)),
    )

    standings_dir = tmp_path / "league" / "nba" / "123" / "standings"
    standings_dir.mkdir(parents=True, exist_ok=True)
    w23_final_standings = {
        "league_id": "nba.l.123",
        "completed_week": 23,
        "scraped_date": "2027-04-04",
        "source": "yahoo_web_official",
        "standings": [
            {"rank": 1, "team_id": "11", "name": "林宗", "official_name": "這遊戲好light", "wins": 130, "losses": 70, "ties": 7, "wlt": "130-70-7", "pct": 0.645, "gb": "-"},
            {"rank": 2, "team_id": "5", "name": "Joseph", "official_name": "中和賈奈特", "wins": 120, "losses": 80, "ties": 7, "wlt": "120-80-7", "pct": 0.597, "gb": "10"},
        ],
    }
    (standings_dir / "week_23_standings.json").write_text(
        json.dumps(w23_final_standings, ensure_ascii=False), encoding="utf-8"
    )
    (standings_dir / "latest_standings.json").write_text(
        json.dumps(w23_final_standings, ensure_ascii=False), encoding="utf-8"
    )

    handler = LocalStandingsHandler()
    mock_reply_flex = mocker.patch.object(handler, "reply_flex")

    mock_event.message.text = "#上週積分"
    handler.execute(mock_event, mock_config)

    mock_reply_flex.assert_called_once()
    bubble = mock_reply_flex.call_args[0][3]
    assert bubble["body"]["contents"][0]["text"] == "WEEK 23 STANDINGS"
    assert bubble["body"]["contents"][1]["contents"][1]["text"] == "截至 W23 官方結算"


def test_build_and_render_personal_matchup_history_card_spec():
    from src.visualizer.flex_builder import build_personal_matchup_history_card

    renderer = MatchupFlexRenderer()
    player_info = {
        "my_nickname": "小謝",
        "my_official": "Hsieh's Team",
        "date_str": "2026-11-30",
        "wlt": "32-19-4",
        "rank": 1,
    }
    rows = [
        {"week": 1, "opp_nickname": "肥儒", "wins": 6, "losses": 5, "ties": 0, "result": "Win", "score": "6:5", "is_live": False},
        {"week": 2, "opp_nickname": "陳威", "wins": 3, "losses": 4, "ties": 4, "result": "Loss", "score": "3:4:4", "is_live": False},
        {"week": 3, "opp_nickname": "阿明", "wins": 5, "losses": 5, "ties": 1, "result": "Tie", "score": "5:5:1", "is_live": False},
        {"week": 4, "opp_nickname": "老王", "wins": 10, "losses": 1, "ties": 0, "result": "Win", "score": "10:1", "is_live": False},
        {"week": 5, "opp_nickname": "大頭", "wins": 8, "losses": 3, "ties": 0, "result": "Win", "score": "8:3", "is_live": True},
    ]

    card = renderer.render_personal_matchup_history_card(player_info=player_info, rows=rows)
    assert card["type"] == "bubble"
    body_contents = card["body"]["contents"]

    # Top tag
    assert body_contents[0]["text"] == "SEASON MATCHUP HISTORY"

    # Header box
    header_box = body_contents[1]
    assert header_box["contents"][0]["contents"][0]["text"] == "小謝"
    assert header_box["contents"][0]["contents"][1]["text"] == "2026-11-30"
    assert header_box["contents"][1]["text"] == "Hsieh's Team"
    assert header_box["contents"][2]["text"] == "🏆 累積 32-19-4 ｜ 目前排名 #1"

    # Table header: WK | VS | RESULT | SCORE
    table_header = body_contents[3]
    assert [c["text"] for c in table_header["contents"]] == ["WK", "VS", "RESULT", "SCORE"]
    assert [c["flex"] for c in table_header["contents"]] == [3, 4, 3, 3]
    assert [c["align"] for c in table_header["contents"]] == ["start", "start", "center", "end"]

    # Data rows
    data_box = body_contents[5]
    assert len(data_box["contents"]) == 5

    # Row 1: Win 6:5
    r1 = data_box["contents"][0]["contents"]
    assert r1[0]["text"] == "1"
    assert r1[1]["text"] == "肥儒"
    assert r1[2]["text"] == "Win"
    assert r1[2]["color"] == "#27AE60"
    assert r1[3]["text"] == "6:5"
    assert r1[3]["color"] == "#27AE60"

    # Row 2: Loss 3:4:4
    r2 = data_box["contents"][1]["contents"]
    assert r2[0]["text"] == "2"
    assert r2[1]["text"] == "陳威"
    assert r2[2]["text"] == "Loss"
    assert r2[2]["color"] == "#C0392B"
    assert r2[3]["text"] == "3:4:4"
    assert r2[3]["color"] == "#C0392B"

    # Row 3: Tie 5:5:1
    r3 = data_box["contents"][2]["contents"]
    assert r3[0]["text"] == "3"
    assert r3[1]["text"] == "阿明"
    assert r3[2]["text"] == "Tie"
    assert r3[2]["color"] == "#7F8C8D"
    assert r3[3]["text"] == "5:5:1"
    assert r3[3]["color"] == "#7F8C8D"

    # Row 5 (LIVE): week box contains "5" and "LIVE" badge
    r5 = data_box["contents"][4]["contents"]
    assert r5[0]["type"] == "box"
    assert r5[0]["contents"][0]["text"] == "5"
    assert r5[0]["contents"][1]["contents"][0]["text"] == "LIVE"
    assert r5[1]["text"] == "大頭"
    assert r5[1]["weight"] == "bold"
    assert r5[2]["text"] == "Win"
    assert r5[3]["text"] == "8:3"


def test_local_standings_personal_matchup_history_query_and_temporal_rejection(
    mocker, tmp_path, mock_event, mock_config
):
    from src.handlers.local_standings_handler import LocalStandingsHandler

    mocker.patch("src.utils.path_utils.DATA_DIR", str(tmp_path))
    mocker.patch("src.handlers.local_standings_handler.load_config", return_value={"LEAGUE_ID": "nba.l.123"})
    mocker.patch("src.handlers.local_standings_handler.load_league_metadata", return_value=None)
    mocker.patch.object(
        LocalStandingsHandler,
        "_load_team_mapping",
        return_value={"1": "小謝", "2": "肥儒", "3": "陳威", "4": "阿明"},
    )
    tw_tz = pytz.timezone("Asia/Taipei")
    mocker.patch(
        "src.handlers.local_standings_handler._get_now_tw",
        return_value=tw_tz.localize(datetime(2026, 11, 10, 15, 0, 0)),
    )

    weekly_dir = tmp_path / "league" / "nba" / "123" / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)

    # Week 1: 小謝(1) vs 肥儒(2) -> 6:3 (Win)
    w1_data = {
        "league_id": "nba.l.123",
        "date": "2026-10-25",
        "week": 1,
        "matchups": [
            {"team1_id": "1", "team2_id": "2"},
            {"team1_id": "3", "team2_id": "4"},
        ],
        "team_stats": [
            {
                "team_id": "1",
                "name": "小謝",
                "official_name": "Hsieh Team",
                "stats": {
                    "FG%": 0.500, "FT%": 0.800, "3PTM": 50, "PTS": 500,
                    "REB": 200, "AST": 150, "ST": 30, "BLK": 15, "TO": 70,
                },
            },
            {
                "team_id": "2",
                "name": "肥儒",
                "official_name": "FatRu Team",
                "stats": {
                    "FG%": 0.450, "FT%": 0.750, "3PTM": 40, "PTS": 450,
                    "REB": 180, "AST": 140, "ST": 40, "BLK": 25, "TO": 60,
                },
            },
            {
                "team_id": "3",
                "name": "陳威",
                "official_name": "Chen Team",
                "stats": {
                    "FG%": 0.480, "FT%": 0.780, "3PTM": 45, "PTS": 480,
                    "REB": 190, "AST": 130, "ST": 35, "BLK": 20, "TO": 65,
                },
            },
            {
                "team_id": "4",
                "name": "阿明",
                "official_name": "Ming Team",
                "stats": {
                    "FG%": 0.460, "FT%": 0.760, "3PTM": 42, "PTS": 460,
                    "REB": 185, "AST": 125, "ST": 32, "BLK": 18, "TO": 68,
                },
            },
        ],
    }
    (weekly_dir / "date_2026-10-25_weekly.json").write_text(
        json.dumps(w1_data, ensure_ascii=False), encoding="utf-8"
    )

    # Week 2 (LIVE): 小謝(1) vs 陳威(3) -> 3:4:2 (Loss with ties)
    w2_data = {
        "league_id": "nba.l.123",
        "date": "2026-11-09",
        "week": 2,
        "matchups": [
            {"team1_id": "1", "team2_id": "3"},
            {"team1_id": "2", "team2_id": "4"},
        ],
        "team_stats": [
            {
                "team_id": "1",
                "name": "小謝",
                "official_name": "Hsieh Team",
                "stats": {
                    "FG%": 0.480, "FT%": 0.800, "3PTM": 40, "PTS": 400,
                    "REB": 180, "AST": 120, "ST": 25, "BLK": 15, "TO": 50,
                },
            },
            {
                "team_id": "3",
                "name": "陳威",
                "official_name": "Chen Team",
                "stats": {
                    "FG%": 0.490, "FT%": 0.820, "3PTM": 45, "PTS": 420,
                    "REB": 180, "AST": 120, "ST": 20, "BLK": 10, "TO": 60,
                },
            },
            {
                "team_id": "2",
                "name": "肥儒",
                "official_name": "FatRu Team",
                "stats": {"PTS": 300},
            },
            {
                "team_id": "4",
                "name": "阿明",
                "official_name": "Ming Team",
                "stats": {"PTS": 290},
            },
        ],
    }
    (weekly_dir / "date_2026-11-09_weekly.json").write_text(
        json.dumps(w2_data, ensure_ascii=False), encoding="utf-8"
    )

    handler = LocalStandingsHandler()

    # 驗證指令解析：支援 #積分 <玩家>，且明確拒絕 #積分 <玩家> W2 或 #上週積分 <玩家>
    assert handler.can_handle("#積分 小謝") is True
    assert handler.can_handle("#積分小謝") is True
    assert handler.can_handle("#積分 肥儒") is True
    assert handler.can_handle("#積分 路人甲") is False
    assert handler.can_handle("#積分 小謝 W2") is False
    assert handler.can_handle("#上週積分 小謝") is False
    assert handler.can_handle("#積分上週 小謝") is False

    mock_reply_flex = mocker.patch.object(handler, "reply_flex")
    mock_event.message.text = "#積分 小謝"
    handler.execute(mock_event, mock_config)

    mock_reply_flex.assert_called_once()
    alt_text = mock_reply_flex.call_args[0][2]
    bubble = mock_reply_flex.call_args[0][3]
    assert alt_text == "SEASON MATCHUP HISTORY - 小謝"
    b_contents = bubble["body"]["contents"]
    assert b_contents[0]["text"] == "SEASON MATCHUP HISTORY"
    assert b_contents[1]["contents"][0]["contents"][0]["text"] == "小謝"
    assert b_contents[1]["contents"][0]["contents"][1]["text"] == "2026-11-10"
    assert b_contents[1]["contents"][1]["text"] == "Hsieh Team"
    assert "累積 9-7-2" in b_contents[1]["contents"][2]["text"]

    rows_box = b_contents[5]["contents"]
    assert len(rows_box) == 2
    # W1: 1 | 肥儒 | Win | 6:3
    r1_cols = rows_box[0]["contents"]
    assert r1_cols[0]["text"] == "1"
    assert r1_cols[1]["text"] == "肥儒"
    assert r1_cols[2]["text"] == "Win"
    assert r1_cols[3]["text"] == "6:3"
    # W2 (LIVE): 2 [LIVE] | 陳威 | Loss | 3:4:2
    r2_cols = rows_box[1]["contents"]
    assert r2_cols[0]["type"] == "box"
    assert r2_cols[0]["contents"][0]["text"] == "2"
    assert r2_cols[0]["contents"][1]["contents"][0]["text"] == "LIVE"
    assert r2_cols[1]["text"] == "陳威"
    assert r2_cols[2]["text"] == "Loss"
    assert r2_cols[3]["text"] == "3:4:2"








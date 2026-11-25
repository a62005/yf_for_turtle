import pytest
from unittest.mock import MagicMock, patch
from src.llm.prompts.player_fuzzy_search import parse_player_nickname

@patch('src.llm.gemini.GeminiProvider.generate_json')
def test_parse_player_nickname_success(mock_generate_json):
    mock_generate_json.return_value = {
        "is_known_player": True,
        "english_name": "LeBron James",
        "chinese_name": "勒布朗·詹姆斯",
        "team": "Los Angeles Lakers",
        "jersey_number": "23"
    }
    
    res = parse_player_nickname("喇叭", api_key="dummy_key", model_name="gemini-2.5-flash")
    assert res["is_known_player"] is True
    assert res["english_name"] == "LeBron James"
    assert res["jersey_number"] == "23"

@patch('src.llm.gemini.GeminiProvider.generate_json')
def test_parse_player_nickname_unknown(mock_generate_json, mocker):
    mock_generate_json.return_value = {
        "is_known_player": False,
        "english_name": None,
        "chinese_name": None,
        "team": None,
        "jersey_number": None
    }
    mock_search = mocker.patch("src.llm.prompts.player_fuzzy_search._search_duckduckgo", return_value=["NBA 測試結果"])
    
    res = parse_player_nickname("哈囉", api_key="dummy_key", model_name="gemini-2.5-flash")
    assert res["is_known_player"] is False
    assert mock_search.call_count == 1
    assert mock_generate_json.call_count == 2

@patch('requests.post')
def test_parse_player_nickname_agnes_success(mock_post, mocker):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": '{"is_known_player": true, "english_name": "Stephen Curry", "chinese_name": "史蒂芬·柯瑞", "team": "Golden State Warriors", "jersey_number": "30"}'
                }
            }
        ]
    }
    mock_post.return_value = mock_response
    mock_search = mocker.patch("src.llm.prompts.player_fuzzy_search._search_duckduckgo")

    res = parse_player_nickname("咖哩", api_key="agnes_key", model_name="agnes-2.0-flash")
    
    assert res["is_known_player"] is True
    assert res["english_name"] == "Stephen Curry"
    mock_search.assert_not_called()
    mock_post.assert_called_once()


def test_retired_player_skips_web_search_and_temporal_draft_query_uses_search(mocker):
    from src.llm.llm_agent import LLMAgent
    from src.llm.prompts.player_fuzzy_search import (
        build_english_draft_search_query,
        is_temporal_or_draft_player_query,
    )

    assert is_temporal_or_draft_player_query("2026年NBA選秀第1順位狀元") is True
    assert is_temporal_or_draft_player_query("今年第10順位") is True
    assert is_temporal_or_draft_player_query("20年狀元") is True
    assert is_temporal_or_draft_player_query("老詹") is False

    assert (
        build_english_draft_search_query("2026年NBA選秀第1順位狀元", sport_name="NBA", current_year=2026)
        == "2026 NBA draft 1st overall pick #1 player"
    )
    assert (
        build_english_draft_search_query("今年第10順位", sport_name="NBA", current_year=2026)
        == "2026 NBA draft pick #10 overall player"
    )
    assert (
        build_english_draft_search_query("20年狀元", sport_name="NBA", current_year=2026)
        == "2020 NBA draft 1st overall pick #1 player"
    )

    with patch.dict("os.environ", {"LLM_API_KEY": "fake_key", "LLM_MODEL": "gemini-3.5-flash-lite"}, clear=True):
        agent = LLMAgent()

        # 1. Retired player (e.g., Wilt Chamberlain / 張伯倫): LLM returns is_retired=True on first pass
        # -> must NOT call google_search or a second generate_json
        mock_gen = mocker.patch.object(
            agent.provider,
            "generate_json",
            return_value={
                "is_known_player": False,
                "is_retired": True,
                "english_name": "Wilt Chamberlain",
                "chinese_name": "威爾特·張伯倫",
            },
        )
        mock_ddg = mocker.patch.object(agent, "google_search")

        res_retired = agent.player_fuzzy_search("Wilt Chamberlain", sport="nba")
        assert res_retired["is_known_player"] is False
        assert res_retired["is_retired"] is True
        mock_gen.assert_called_once()
        mock_ddg.assert_not_called()

        # 2. Temporal draft query ("2026年NBA選秀第1順位狀元"): uses Google Search Grounding directly
        mock_gen.reset_mock()
        mock_grounded = mocker.patch.object(
            agent.provider,
            "generate_json_with_search",
            return_value={
                "is_known_player": True,
                "is_retired": False,
                "english_name": "AJ Dybantsa",
                "chinese_name": "AJ·迪班薩",
                "team": "Utah Jazz",
                "jersey_number": "3",
            },
        )
        # Note: since mocker.patch.object creates a MagicMock, let's wrap a real function so callable check passes
        called_prompts = []

        def fake_grounded_search(prompt, sys_inst=None):
            called_prompts.append(prompt)
            return {
                "is_known_player": True,
                "is_retired": False,
                "english_name": "AJ Dybantsa",
                "chinese_name": "AJ·迪班薩",
                "team": "Utah Jazz",
                "jersey_number": "3",
            }

        mocker.patch.object(agent.provider, "generate_json_with_search", side_effect=fake_grounded_search)
        agent.provider.generate_json_with_search = fake_grounded_search

        res_draft = agent.player_fuzzy_search("2026年NBA選秀第1順位狀元", sport="nba")
        assert res_draft["is_known_player"] is True
        assert res_draft["english_name"] == "AJ Dybantsa"
        assert len(called_prompts) == 1
        assert "2026 NBA draft 1st overall pick #1 player" in called_prompts[0]
        mock_gen.assert_not_called()


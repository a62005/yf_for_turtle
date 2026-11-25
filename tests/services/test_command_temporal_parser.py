import pytest
from datetime import datetime
import pytz
from src.services.command_temporal_parser import (
    CommandTemporalParser,
    TemporalSpec,
    ParsedCommandQuery,
)


def test_parse_chinese_number():
    parser = CommandTemporalParser()
    assert parser.parse_chinese_or_arabic_int("1") == 1
    assert parser.parse_chinese_or_arabic_int("23") == 23
    assert parser.parse_chinese_or_arabic_int("一") == 1
    assert parser.parse_chinese_or_arabic_int("二") == 2
    assert parser.parse_chinese_or_arabic_int("兩") == 2
    assert parser.parse_chinese_or_arabic_int("三") == 3
    assert parser.parse_chinese_or_arabic_int("十") == 10
    assert parser.parse_chinese_or_arabic_int("十一") == 11
    assert parser.parse_chinese_or_arabic_int("十五") == 15
    assert parser.parse_chinese_or_arabic_int("二十") == 20
    assert parser.parse_chinese_or_arabic_int("二十三") == 23
    assert parser.parse_chinese_or_arabic_int("廿四") == 24
    assert parser.parse_chinese_or_arabic_int("九十九") == 99


def test_parser_stats_default_and_relative_weeks():
    parser = CommandTemporalParser()

    q_default = parser.parse("#戰績")
    assert q_default == ParsedCommandQuery(
        is_valid=True,
        command="戰績",
        target_name=None,
        temporal=TemporalSpec(dimension="default", mode="default"),
    )

    # 相對週次 - 前置與後置、有無空白、中英文數字、疊字
    for text, expected_offset in [
        ("#上週戰績", -1),
        ("#戰績上週", -1),
        ("#戰績 上週", -1),
        ("#前一週戰績", -1),
        ("#戰績前一週", -1),
        ("#上一週戰績", -1),
        ("#上禮拜戰績", -1),
        ("#上星期戰績", -1),
        ("#1週前戰績", -1),
        ("#一週前戰績", -1),
        ("#前兩週戰績", -2),
        ("#戰績前兩週", -2),
        ("#戰績 前兩週", -2),
        ("#前二週戰績", -2),
        ("#前2週戰績", -2),
        ("#上上週戰績", -2),
        ("#戰績上上週", -2),
        ("#兩週前戰績", -2),
        ("#2週前戰績", -2),
        ("#上上禮拜戰績", -2),
        ("#前三週戰績", -3),
        ("#上上上週戰績", -3),
        ("#3週前戰績", -3),
        ("#前十週戰績", -10),
        ("#本週戰績", 0),
        ("#這週戰績", 0),
        ("#這禮拜戰績", 0),
    ]:
        res = parser.parse(text)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == "戰績"
        assert res.target_name is None
        assert res.temporal.dimension == "week"
        assert res.temporal.mode == "week_offset"
        assert res.temporal.week_offset == expected_offset, f"Failed offset on {text}"


def test_parser_stats_specific_weeks():
    parser = CommandTemporalParser()
    for text, expected_week in [
        ("#戰績W2", 2),
        ("#戰績 W2", 2),
        ("#戰績w23", 23),
        ("#W2戰績", 2),
        ("#w2 戰績", 2),
        ("#戰績 week2", 2),
        ("#戰績 week 2", 2),
        ("#week2戰績", 2),
        ("#week 2 戰績", 2),
        ("#WK5戰績", 5),
        ("#戰績WK5", 5),
        ("#第2週戰績", 2),
        ("#第二週戰績", 2),
        ("#戰績第二週", 2),
        ("#戰績 第二週", 2),
        ("#第十五週戰績", 15),
        ("#第二十三禮拜戰績", 23),
    ]:
        res = parser.parse(text)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == "戰績"
        assert res.target_name is None
        assert res.temporal.dimension == "week"
        assert res.temporal.mode == "specific_week"
        assert res.temporal.specific_week == expected_week, f"Failed week on {text}"


def test_parser_stats_relative_days_and_specific_dates():
    parser = CommandTemporalParser()
    for text, expected_offset in [
        ("#昨天戰績", -1),
        ("#戰績昨天", -1),
        ("#戰績 昨天", -1),
        ("#昨日戰績", -1),
        ("#昨晚戰績", -1),
        ("#前一天戰績", -1),
        ("#戰績前一天", -1),
        ("#前一日戰績", -1),
        ("#1天前戰績", -1),
        ("#一天前戰績", -1),
        ("#前天戰績", -2),
        ("#戰績前天", -2),
        ("#前日戰績", -2),
        ("#前兩天戰績", -2),
        ("#戰績前兩天", -2),
        ("#前二天戰績", -2),
        ("#前2天戰績", -2),
        ("#兩天前戰績", -2),
        ("#2天前戰績", -2),
        ("#大前天戰績", -3),
        ("#前三天戰績", -3),
        ("#前3天戰績", -3),
        ("#三天前戰績", -3),
        ("#今天戰績", 0),
        ("#今日戰績", 0),
        ("#今晚戰績", 0),
    ]:
        res = parser.parse(text)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == "戰績"
        assert res.temporal.dimension == "day"
        assert res.temporal.mode == "day_offset"
        assert res.temporal.day_offset == expected_offset, f"Failed offset on {text}"

    for text, expected_date in [
        ("#戰績20261120", "2026-11-20"),
        ("#戰績 20261120", "2026-11-20"),
        ("#20261120戰績", "2026-11-20"),
        ("#戰績 2026-11-20", "2026-11-20"),
        ("#2026-11-20戰績", "2026-11-20"),
        ("#戰績 2026/11/20", "2026-11-20"),
        ("#11/20戰績", "11-20"),
        ("#戰績 11/20", "11-20"),
        ("#11-20戰績", "11-20"),
        ("#11月20日戰績", "11-20"),
        ("#戰績11月20號", "11-20"),
    ]:
        res = parser.parse(text)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == "戰績"
        assert res.temporal.dimension == "day"
        assert res.temporal.mode == "specific_date"
        assert res.temporal.specific_date == expected_date


def test_parser_conflicts_and_invalid_boundaries():
    parser = CommandTemporalParser()
    invalid_cases = [
        "#戰績20260101 w2",
        "#戰績 20260101 w2",
        "#上週昨天戰績",
        "#上週戰績 W2",
        "#昨天戰績 20261120",
        "#戰績 20261399",
        "#戰績 02/30",
        "#戰績 13月40日",
        "#戰績 路人甲",
        "#當天戰績",
        "戰績",
    ]
    for text in invalid_cases:
        res = parser.parse(text)
        assert res.is_valid is False, f"Expected invalid for {text}, got {res}"


def test_parser_matchup_score_user_stats_and_nickname_priority():
    parser = CommandTemporalParser()
    valid_names = {"小謝", "韋哥", "Covi", "W2", "星期五"}
    validator = lambda name: name.lower() in {n.lower() for n in valid_names}

    # 1. 純指令 -> 允許 target_name=None (觸發選單)
    for cmd in ("#對戰", "#比分", "#玩家"):
        res = parser.parse(cmd, nickname_validator=validator)
        assert res.is_valid is True
        assert res.target_name is None
        assert res.temporal.dimension == "default"

    # 2. 帶時間詞但無玩家名稱 -> 一律靜默拒絕 (is_valid=False)
    for invalid_menu_cmd in (
        "#上週對戰",
        "#對戰 上週",
        "#對戰 W3",
        "#本週對戰",
        "#上週比分",
        "#比分 W3",
        "#昨天玩家",
        "#玩家 昨天",
        "#上週玩家",
        "#玩家 W2",  # 注意: W2 是合法玩家暱稱，所以 #玩家 W2 會命中完整暱稱優先！測試非暱稱的 W3
        "#玩家 W3",
        "#今天玩家",
    ):
        if invalid_menu_cmd == "#玩家 W2":
            continue
        res = parser.parse(invalid_menu_cmd, nickname_validator=validator)
        assert res.is_valid is False, f"Expected False for {invalid_menu_cmd}"

    # 3. 完整玩家暱稱優先防呆 (#玩家 W2, #對戰 W2, #玩家 星期五)
    res_w2 = parser.parse("#玩家 W2", nickname_validator=validator)
    assert res_w2.is_valid is True
    assert res_w2.target_name == "W2"
    assert res_w2.temporal.dimension == "default"

    res_m_w2 = parser.parse("#對戰 W2", nickname_validator=validator)
    assert res_m_w2.is_valid is True
    assert res_m_w2.target_name == "W2"
    assert res_m_w2.temporal.dimension == "default"

    # 4. #對戰 / #比分 自由語序週維度查詢
    for text, cmd, target, mode, val in [
        ("#上週對戰 小謝", "對戰", "小謝", "week_offset", -1),
        ("#對戰 上週 小謝", "對戰", "小謝", "week_offset", -1),
        ("#對戰 小謝 上週", "對戰", "小謝", "week_offset", -1),
        ("#對戰小謝上週", "對戰", "小謝", "week_offset", -1),
        ("#前兩週對戰 小謝", "對戰", "小謝", "week_offset", -2),
        ("#第二週對戰 小謝", "對戰", "小謝", "specific_week", 2),
        ("#對戰 小謝 week 2", "對戰", "小謝", "specific_week", 2),
        ("#對戰 小謝 week2", "對戰", "小謝", "specific_week", 2),
        ("#對戰 W2 小謝", "對戰", "小謝", "specific_week", 2),
        ("#上週比分 小謝", "比分", "小謝", "week_offset", -1),
        ("#比分 小謝 前兩週", "比分", "小謝", "week_offset", -2),
        ("#第二週比分 小謝", "比分", "小謝", "specific_week", 2),
        ("#比分 小謝 week 2", "比分", "小謝", "specific_week", 2),
    ]:
        res = parser.parse(text, nickname_validator=validator)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == cmd
        assert res.target_name == target
        assert res.temporal.dimension == "week"
        assert res.temporal.mode == mode
        if mode == "week_offset":
            assert res.temporal.week_offset == val
        else:
            assert res.temporal.specific_week == val

    # 5. #對戰 / #比分 拒絕日維度
    for day_cmd in (
        "#昨天對戰 小謝",
        "#對戰 小謝 昨天",
        "#對戰 小謝 20261120",
        "#前一天比分 小謝",
        "#比分 小謝 11/20",
    ):
        res = parser.parse(day_cmd, nickname_validator=validator)
        assert res.is_valid is False, f"Expected False for {day_cmd}"

    # 6. #玩家 支援日維度與週維度自由語序
    for text, target, dim, mode, val in [
        ("#昨天玩家 小謝", "小謝", "day", "day_offset", -1),
        ("#玩家 小謝 昨天", "小謝", "day", "day_offset", -1),
        ("#玩家 昨天 小謝", "小謝", "day", "day_offset", -1),
        ("#前兩天玩家 小謝", "小謝", "day", "day_offset", -2),
        ("#玩家 小謝 20261120", "小謝", "day", "specific_date", "2026-11-20"),
        ("#20261120玩家 小謝", "小謝", "day", "specific_date", "2026-11-20"),
        ("#11/20玩家 小謝", "小謝", "day", "specific_date", "11-20"),
        ("#上週玩家 小謝", "小謝", "week", "week_offset", -1),
        ("#玩家 小謝 上週", "小謝", "week", "week_offset", -1),
        ("#前兩週玩家 小謝", "小謝", "week", "week_offset", -2),
        ("#第二週玩家 小謝", "小謝", "week", "specific_week", 2),
        ("#玩家 W2 小謝", "小謝", "week", "specific_week", 2),
        ("#玩家 小謝 week 2", "小謝", "week", "specific_week", 2),
    ]:
        res = parser.parse(text, nickname_validator=validator)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == "玩家"
        assert res.target_name == target
        assert res.temporal.dimension == dim
        assert res.temporal.mode == mode


def test_parser_nickname_containing_command_keyword():
    parser = CommandTemporalParser()
    valid_names = {"對戰王", "比分神", "超級玩家", "戰績哥"}
    validator = lambda name: name.lower() in {n.lower() for n in valid_names}

    for text, expected_cmd, expected_target, expected_mode, expected_val in [
        ("#對戰 對戰王", "對戰", "對戰王", "default", None),
        ("#上週對戰 對戰王", "對戰", "對戰王", "week_offset", -1),
        ("#對戰 對戰王 上週", "對戰", "對戰王", "week_offset", -1),
        ("#比分 比分神", "比分", "比分神", "default", None),
        ("#第二週比分 比分神", "比分", "比分神", "specific_week", 2),
        ("#玩家 超級玩家", "玩家", "超級玩家", "default", None),
        ("#昨天玩家 超級玩家", "玩家", "超級玩家", "day_offset", -1),
        ("#玩家 戰績哥 昨天", "玩家", "戰績哥", "day_offset", -1),
    ]:
        res = parser.parse(text, nickname_validator=validator)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == expected_cmd
        assert res.target_name == expected_target
        assert res.temporal.mode == expected_mode
        if expected_mode == "week_offset":
            assert res.temporal.week_offset == expected_val
        elif expected_mode == "specific_week":
            assert res.temporal.specific_week == expected_val
        elif expected_mode == "day_offset":
            assert res.temporal.day_offset == expected_val


def test_parser_standings_default_and_week_dimensions_and_rejects_day_or_extra_tokens():
    parser = CommandTemporalParser()

    assert parser.parse("#積分") == ParsedCommandQuery(
        is_valid=True,
        command="積分",
        target_name=None,
        temporal=TemporalSpec(dimension="default", mode="default"),
    )

    for text, expected_mode, expected_val in [
        ("#上週積分", "week_offset", -1),
        ("#積分上週", "week_offset", -1),
        ("#積分 上週", "week_offset", -1),
        ("#前一週積分", "week_offset", -1),
        ("#上禮拜積分", "week_offset", -1),
        ("#前兩週積分", "week_offset", -2),
        ("#積分前兩週", "week_offset", -2),
        ("#積分 前兩週", "week_offset", -2),
        ("#上上週積分", "week_offset", -2),
        ("#兩週前積分", "week_offset", -2),
        ("#本週積分", "week_offset", 0),
        ("#這週積分", "week_offset", 0),
        ("#積分W5", "specific_week", 5),
        ("#積分 W5", "specific_week", 5),
        ("#W5積分", "specific_week", 5),
        ("#w5 積分", "specific_week", 5),
        ("#積分 week 5", "specific_week", 5),
        ("#week5積分", "specific_week", 5),
        ("#WK5積分", "specific_week", 5),
        ("#第5週積分", "specific_week", 5),
        ("#第五週積分", "specific_week", 5),
        ("#積分第五週", "specific_week", 5),
    ]:
        res = parser.parse(text)
        assert res.is_valid is True, f"Failed on {text}"
        assert res.command == "積分"
        assert res.target_name is None
        assert res.temporal.dimension == "week"
        assert res.temporal.mode == expected_mode
        if expected_mode == "week_offset":
            assert res.temporal.week_offset == expected_val
        else:
            assert res.temporal.specific_week == expected_val

    # #積分 拒絕日維度、拒絕多重時間條件、拒絕帶玩家名稱或雜訊
    for invalid_text in [
        "#昨天積分",
        "#積分昨天",
        "#積分 20261120",
        "#11/20積分",
        "#上週積分 W5",
        "#積分 小謝",
        "#積分 小謝 W5",
    ]:
        res = parser.parse(invalid_text)
        assert res.is_valid is False, f"Expected False for {invalid_text}, got {res}"


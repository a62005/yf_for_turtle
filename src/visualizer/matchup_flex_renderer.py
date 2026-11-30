from src.services.fantasy_stat_toolkit import FantasyStatToolkit
from src.visualizer.flex_builder import (
    build_all_play_score_card,
    build_matchup_comparison_card,
    build_personal_matchup_history_card,
    build_standings_card,
)
from src.visualizer.processor import is_mlb_pitcher_stat


class MatchupFlexRenderer:
    """
    獨立的 LINE Flex Message 對戰與全聯盟模擬比分卡片渲染器（遵循 ADR-0002）。
    專職負責將 #對戰 (Scheduled Matchup) 與 #比分 (All-Play Score Simulation) 的計算結果組裝為 Flex Bubble。
    """

    DISPLAY_ALIASES = {"FGM/FGA": "FGM/A", "FTM/FTA": "FTM/A"}

    def __init__(self, toolkit: FantasyStatToolkit | None = None) -> None:
        self.toolkit = toolkit or FantasyStatToolkit()

    def render_matchup_card(
        self,
        player_info: dict,
        comp_res: dict,
        week_str: str,
        stat_categories: list | None = None,
        is_mlb: bool = False,
    ) -> dict:
        details = comp_res["details"]
        wins = comp_res["wins"]
        losses = comp_res["losses"]

        subtitle_dict = {
            "my_nickname": player_info["my_nickname"],
            "my_official": player_info["my_official"],
            "opp_nickname": player_info["opp_nickname"],
            "opp_official": player_info["opp_official"],
            "wins": wins,
            "losses": losses,
        }

        if stat_categories:
            comparison_rows = []
            for cat in stat_categories:
                disp = cat["display_name"]
                label = self.DISPLAY_ALIASES.get(disp, disp)

                my_val = details[disp]["my_val"]
                opp_val = details[disp]["opp_val"]
                status = details[disp].get("status")

                stat_id = str(cat.get("stat_id", ""))
                is_aux = self.toolkit.is_auxiliary_category(cat)
                is_pitcher = is_mlb_pitcher_stat(stat_id, disp)
                comparison_rows.append((label, my_val, opp_val, status, is_aux, is_pitcher))
        else:
            comparison_rows = [
                ("FGM/A", details["FGM/A"]["my_val"], details["FGM/A"]["opp_val"], None, True, False),
                ("FG%", details["FG%"]["my_val"], details["FG%"]["opp_val"], details["FG%"]["status"], False, False),
                ("FTM/A", details["FTM/A"]["my_val"], details["FTM/A"]["opp_val"], None, True, False),
                ("FT%", details["FT%"]["my_val"], details["FT%"]["opp_val"], details["FT%"]["status"], False, False),
                ("3PTM", details["3PTM"]["my_val"], details["3PTM"]["opp_val"], details["3PTM"]["status"], False, False),
                ("PTS", details["PTS"]["my_val"], details["PTS"]["opp_val"], details["PTS"]["status"], False, False),
                ("REB", details["REB"]["my_val"], details["REB"]["opp_val"], details["REB"]["status"], False, False),
                ("AST", details["AST"]["my_val"], details["AST"]["opp_val"], details["AST"]["status"], False, False),
                ("ST", details["ST"]["my_val"], details["ST"]["opp_val"], details["ST"]["status"], False, False),
                ("BLK", details["BLK"]["my_val"], details["BLK"]["opp_val"], details["BLK"]["status"], False, False),
                ("TO", details["TO"]["my_val"], details["TO"]["opp_val"], details["TO"]["status"], False, False),
            ]
            standard_row_keys = {"FGM/A", "FG%", "FTM/A", "FT%", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"}
            for k, v in details.items():
                if k not in standard_row_keys:
                    comparison_rows.append((k, v["my_val"], v["opp_val"], v.get("status"), "status" not in v, False))

        return build_matchup_comparison_card(
            title=f"WEEK {week_str} MATCHUP",
            subtitle=subtitle_dict,
            comparison_rows=comparison_rows,
            is_mlb=is_mlb,
        )

    def render_all_play_score_card(
        self,
        week_str: str | int,
        player_info: dict,
        win_rows: list[dict],
        tie_rows: list[dict],
        loss_rows: list[dict],
        date_str: str | None = None,
    ) -> dict:
        return build_all_play_score_card(
            title=f"WEEK {week_str} ALL-PLAY",
            player_info=player_info,
            win_rows=win_rows,
            tie_rows=tie_rows,
            loss_rows=loss_rows,
            date_str=date_str,
        )

    def render_standings_card(
        self,
        week_str: str | int | None = None,
        rows: list[dict] | None = None,
        is_live: bool = True,
        as_of_date: str | None = None,
        week_num: int | str | None = None,
    ) -> dict:
        resolved_week = week_num if week_num is not None else week_str
        rows = rows or []
        if is_live:
            top_tag = f"WEEK {resolved_week} LIVE STANDINGS"
            subtitle = (
                f"含 W{resolved_week} 即時對戰動態 ({as_of_date})"
                if as_of_date
                else f"含 W{resolved_week} 即時對戰動態"
            )
        else:
            top_tag = f"WEEK {resolved_week} STANDINGS"
            subtitle = f"截至 W{resolved_week} 官方結算"

        return build_standings_card(
            top_tag=top_tag,
            title="🏆 聯盟積分排名",
            subtitle=subtitle,
            rows=rows,
        )

    def render_personal_matchup_history_card(
        self,
        player_info: dict,
        rows: list[dict] | None = None,
        date_str: str | None = None,
    ) -> dict:
        return build_personal_matchup_history_card(
            top_tag="SEASON MATCHUP HISTORY",
            player_info=player_info,
            rows=rows or [],
            date_str=date_str,
        )


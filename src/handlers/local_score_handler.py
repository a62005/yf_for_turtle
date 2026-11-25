import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
import pytz
from linebot.v3.webhooks import MessageEvent
from linebot.v3.messaging import Configuration

from .base_handler import BaseHandler
from src.config import load_config
from src.repositories.local_league_data_repository import LocalLeagueDataRepository, WeeklyFileEntry
from src.services.command_temporal_parser import CommandTemporalParser, TemporalSpec
from src.services.fantasy_stat_toolkit import FantasyStatComparator
from src.utils.cache_utils import load_league_metadata
from src.utils.path_utils import get_league_weekly_dir
from src.utils.time_utils import get_stats_rule_date, tw_date_to_yahoo_date
from src.visualizer.flex_builder import build_all_play_score_card, build_button_menu_card
from src.visualizer.matchup_flex_renderer import MatchupFlexRenderer


@dataclass(frozen=True)
class ParsedScoreCommand:
    is_valid: bool
    nickname: str | None = None
    week_mode: str | None = None
    week_num: int | None = None
    week_offset: int | None = None
    temporal: TemporalSpec = TemporalSpec()


def _get_now_tw() -> datetime:
    return datetime.now(pytz.timezone("Asia/Taipei"))


class LocalScoreHandler(BaseHandler):
    """
    本地端全聯盟模擬比分查詢處理器：
    負責處理 '#比分'、'#比分 <玩家名稱>' 與指定週次（如 'W<週數>'、'上週'、'前N週'、'第二週'）指令，
    從本地端 weekly JSON 檔案讀取當週即時週數據或歷史週結算數據，
    將單一玩家與聯盟內所有其他玩家逐一進行比項對決，並組裝成 LINE Flex Message 卡片。
    """

    def __init__(
        self,
        repository: LocalLeagueDataRepository | None = None,
        comparator: FantasyStatComparator | None = None,
        renderer: MatchupFlexRenderer | None = None,
        temporal_parser: CommandTemporalParser | None = None,
    ) -> None:
        super().__init__()
        self.repository = repository or LocalLeagueDataRepository()
        self.comparator = comparator or FantasyStatComparator()
        self.renderer = renderer or MatchupFlexRenderer()
        self.temporal_parser = temporal_parser or CommandTemporalParser()

    @property
    def instruction_desc(self) -> str:
        return """
- #比分：顯示全聯盟模擬比分查詢的玩家選單。
- #比分 <玩家名稱>：查詢特定玩家本週對上全聯盟所有人的模擬比分。
- #比分 <玩家名稱> W<週數> / #第二週比分 <玩家名稱>：查詢特定玩家在指定週次對上全聯盟所有人的模擬比分（例如：#比分 小謝 W5、#比分 小謝 week 2）。
- #比分 <玩家名稱> 上週 / #上週比分 <玩家名稱>：查詢特定玩家在上週（或前N週）對上全聯盟所有人的模擬比分。
        """

    def parse_command(self, user_text: str) -> ParsedScoreCommand:
        """
        透過統一的 CommandTemporalParser 解析 #比分 指令。
        - week_mode: None (當週預設) | "last_week" (上週) | "week_offset" (前N週) | "specific_week" (W<n>)
        """
        parsed = self.temporal_parser.parse(
            user_text,
            expected_command="比分",
            nickname_validator=self._is_valid_nickname,
        )
        if not parsed.is_valid or parsed.command != "比分":
            return ParsedScoreCommand(is_valid=False)

        temporal = parsed.temporal
        week_mode, week_num, week_offset = temporal.to_weekly_query_params()

        return ParsedScoreCommand(
            is_valid=True,
            nickname=parsed.target_name,
            week_mode=week_mode,
            week_num=week_num,
            week_offset=week_offset,
            temporal=temporal,
        )

    def _is_valid_nickname(self, nickname: str) -> bool:
        if not nickname:
            return False
        n_lower = nickname.lower()
        mapping = self._load_team_mapping()
        if any(str(v).lower() == n_lower for v in mapping.values()):
            return True

        config = load_config()
        league_id = config.get("LEAGUE_ID")
        if not league_id:
            return False

        return self.repository.is_team_nickname_in_weekly_data(
            league_id,
            nickname,
            now_tw=_get_now_tw(),
        )

    def can_handle(self, user_text: str) -> bool:
        return self.parse_command(user_text).is_valid

    def reply_score_player_list(
        self,
        event: MessageEvent,
        configuration: Configuration,
        week_suffix: str | None = None,
    ) -> None:
        mapping = self._load_team_mapping()
        if not mapping:
            logging.warning("No team mapping found when trying to reply score player list.")
            return

        nicknames = []
        for name in mapping.values():
            if name not in nicknames:
                nicknames.append(name)

        title = "📊 全聯盟比分查詢"
        subtitle = "請點擊下方玩家，將自動搜尋該數據"
        suffix_str = f" {week_suffix}" if week_suffix else ""
        buttons = [(name, f"#比分 {name}{suffix_str}") for name in nicknames]
        flex_dict = build_button_menu_card(title, subtitle, buttons)
        self.reply_flex(event, configuration, f"{title}選單", flex_dict)

    def _load_weekly_data_for_query(
        self,
        league_id: str,
        config: dict,
        now_tw: datetime,
        week_mode: str | None = None,
        week_num: int | None = None,
        temporal: TemporalSpec | None = None,
    ) -> tuple[dict | None, int | None, bool]:
        """
        根據查詢模式或 TemporalSpec 載入對應週次的 weekly JSON 數據。
        回傳: (weekly_data, resolved_week, is_historical_silent_miss)
        """
        return self.repository.load_weekly_data_for_query(
            league_id=league_id,
            config=config,
            now_tw=now_tw,
            week_mode=week_mode,
            week_num=week_num,
            meta=load_league_metadata(league_id) or {},
            temporal=temporal,
        )

    def _enrich_teams_and_actual_opponent(
        self,
        weekly_data: dict,
        team_mapping: dict,
        target_nickname: str,
    ) -> tuple[dict | None, list[dict], str | None]:
        raw_teams = weekly_data.get("team_stats", []) or []
        enriched_teams = []
        target_team = None

        for idx, t in enumerate(raw_teams, 1):
            tid = str(t.get("team_id") or idx)
            raw_name = t.get("name") or f"Team {tid}"
            official_name = t.get("official_name") or raw_name
            display_name = team_mapping.get(tid, raw_name)
            team_obj = {
                "team_id": tid,
                "name": display_name,
                "raw_name": raw_name,
                "official_name": official_name,
                "stats": dict(t.get("stats") or {}),
                "order_index": idx,
            }
            enriched_teams.append(team_obj)
            t_names = {
                str(display_name or "").lower(),
                str(raw_name or "").lower(),
                str(official_name or "").lower(),
            }
            if target_team is None and target_nickname.lower() in t_names:
                target_team = team_obj

        if not target_team:
            return None, [], None

        actual_opp_id = None
        matchups = self.repository.build_matchups_from_weekly_data(weekly_data, team_mapping)
        my_tid = target_team["team_id"]
        for m in matchups:
            t1 = m.get("team1", {})
            t2 = m.get("team2", {})
            if str(t1.get("team_id", "")) == my_tid:
                actual_opp_id = str(t2.get("team_id", ""))
                break
            if str(t2.get("team_id", "")) == my_tid:
                actual_opp_id = str(t1.get("team_id", ""))
                break

        opponents = [t for t in enriched_teams if t["team_id"] != my_tid]
        return target_team, opponents, actual_opp_id

    def build_all_play_comparison(
        self,
        my_team: dict,
        opponents: list[dict],
        actual_opp_id: str | None,
        stat_categories: list | None = None,
    ) -> tuple[list[dict], list[dict], list[dict]]:
        return self.comparator.build_all_play_comparison(
            my_team=my_team,
            opponents=opponents,
            actual_opp_id=actual_opp_id,
            stat_categories=stat_categories,
        )

    @staticmethod
    def _resolve_display_date(weekly_data: dict) -> str:
        raw_date = str((weekly_data or {}).get("date") or "").strip()
        if not raw_date:
            return ""
        try:
            dt = datetime.strptime(raw_date, "%Y-%m-%d")
            return (dt + timedelta(days=1)).strftime("%Y-%m-%d")
        except Exception:
            return raw_date

    def execute(self, event: MessageEvent, configuration: Configuration) -> None:
        try:
            user_text = event.message.text.strip()
            parsed = self.parse_command(user_text)
            if not parsed.is_valid:
                return

            nickname = parsed.nickname
            week_mode = parsed.week_mode
            week_num = parsed.week_num

            if not nickname:
                self.reply_score_player_list(event, configuration)
                return

            config = load_config()
            league_id = config.get("LEAGUE_ID")
            if not league_id:
                logging.error("LEAGUE_ID is not configured in environment variables.")
                return

            team_mapping = self._load_team_mapping()
            now_tw = _get_now_tw()

            weekly_data, week, is_silent_miss = self._load_weekly_data_for_query(
                league_id=league_id,
                config=config,
                now_tw=now_tw,
                week_mode=week_mode,
                week_num=week_num,
                temporal=parsed.temporal,
            )
            if is_silent_miss:
                logging.info(f"[LocalScore] 本地找不到指定歷史週次 ({week_mode}={week_num}) 數據，靜默忽略。")
                return
            if not weekly_data:
                logging.warning(f"[LocalScore] 找不到聯盟 {league_id} 的本地 weekly 數據。")
                self.reply_text(event, configuration, "查無當週對戰數據")
                return

            my_team, opponents, actual_opp_id = self._enrich_teams_and_actual_opponent(
                weekly_data,
                team_mapping,
                nickname,
            )
            if not my_team:
                logging.error(f"[LocalScore] No team found for nickname: {nickname}")
                return

            meta = load_league_metadata(league_id) or {}
            stat_categories = meta.get("stat_categories")

            win_rows, tie_rows, loss_rows = self.build_all_play_comparison(
                my_team=my_team,
                opponents=opponents,
                actual_opp_id=actual_opp_id,
                stat_categories=stat_categories,
            )

            display_date = self._resolve_display_date(weekly_data)
            player_info = {
                "my_nickname": my_team["name"],
                "my_official": my_team["official_name"],
                "date_str": display_date,
            }
            flex_dict = self.renderer.render_all_play_score_card(
                week_str=week,
                player_info=player_info,
                win_rows=win_rows,
                tie_rows=tie_rows,
                loss_rows=loss_rows,
                date_str=display_date,
            )
            alt_text = f"WEEK {week} ALL-PLAY - {my_team['name']}"
            self.reply_flex(event, configuration, alt_text, flex_dict)
        except Exception as e:
            logging.error(f"Failed to execute LocalScoreHandler: {e}", exc_info=True)
            return

import logging
import re
from dataclasses import dataclass
from datetime import datetime
import pytz
from linebot.v3.webhooks import MessageEvent
from linebot.v3.messaging import Configuration

from .base_handler import BaseHandler
from src.config import load_config
from src.repositories.local_league_data_repository import LocalLeagueDataRepository
from src.services.command_temporal_parser import CommandTemporalParser, TemporalSpec
from src.services.fantasy_stat_toolkit import FantasyStatComparator
from src.utils.cache_utils import load_league_metadata
from src.visualizer.matchup_flex_renderer import MatchupFlexRenderer


@dataclass(frozen=True)
class ParsedStandingsCommand:
    is_valid: bool
    nickname: str | None = None
    week_mode: str | None = None
    week_num: int | None = None
    week_offset: int | None = None
    temporal: TemporalSpec = TemporalSpec()


def _get_now_tw() -> datetime:
    return datetime.now(pytz.timezone("Asia/Taipei"))


class LocalStandingsHandler(BaseHandler):
    """
    本地端聯賽積分排名與個人逐週對戰成績查詢處理器：
    負責處理：
    - '#積分'（LIVE 動態全聯盟積分排名）
    - '#積分 <玩家名稱>'（指定玩家當季 W1~目前最新週次之個人逐週對戰成績：WK | VS | RESULT | SCORE，當週標註 LIVE）
    - '#上週積分' / '#積分上週' / '#前N週積分'（歷史已結算全聯盟積分排名）
    - '#積分 W<週數>' / '#積分W<週數>' / '#W<週數>積分' / '#第二週積分'（指定週次全聯盟積分排名）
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
- #積分：查詢包含本週最新已完賽日即時對戰比分在內的 LIVE 動態聯賽積分排名 (League Standings)。
- #積分 <玩家名稱>：查詢特定玩家當季從第 1 週至本週的個人逐週對戰成績（WK | VS | RESULT | SCORE，當週標註 LIVE）。
- #上週積分 / #積分上週 / #前兩週積分：查詢截至上週（或前N週）已完賽的官方結算聯賽積分排名。
- #積分 W<週數> / #第二週積分：查詢當季特定週次結束時的聯賽積分排名（例如：#積分 W5、#積分 week2）。
        """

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

    def parse_command(self, user_text: str) -> ParsedStandingsCommand:
        """
        透過統一的 CommandTemporalParser 解析 #積分 指令。
        - nickname: 若指定合法玩家暱稱（僅限不帶時間詞之 '#積分 <玩家名稱>'），查詢該玩家逐週對戰成績。
        - week_mode: None (當週預設 LIVE) | "last_week" (上週) | "week_offset" (前N週) | "specific_week" (W<n>)
        """
        if not isinstance(user_text, str):
            return ParsedStandingsCommand(is_valid=False)

        text = user_text.strip()
        if not text:
            return ParsedStandingsCommand(is_valid=False)

        # Explicitly reject W0 / week0 as invalid command at parse stage
        if re.search(r"(?<![A-Za-z0-9])(?:week\s*0+|wk\s*0+|w0+)(?![A-Za-z0-9])", text, re.IGNORECASE):
            return ParsedStandingsCommand(is_valid=False)

        parsed = self.temporal_parser.parse(
            text,
            expected_command="積分",
            nickname_validator=self._is_valid_nickname,
        )
        if not parsed.is_valid or parsed.command != "積分":
            return ParsedStandingsCommand(is_valid=False)

        temporal = parsed.temporal
        week_mode, week_num, week_offset = temporal.to_weekly_query_params()

        return ParsedStandingsCommand(
            is_valid=True,
            nickname=parsed.target_name,
            week_mode=week_mode,
            week_num=week_num,
            week_offset=week_offset,
            temporal=temporal,
        )

    def can_handle(self, user_text: str) -> bool:
        return self.parse_command(user_text).is_valid

    def execute(self, event: MessageEvent, configuration: Configuration) -> None:
        try:
            user_text = event.message.text.strip()
            parsed = self.parse_command(user_text)
            if not parsed.is_valid:
                return

            config = load_config()
            league_id = config.get("LEAGUE_ID")
            if not league_id:
                logging.error("LEAGUE_ID is not configured in environment variables.")
                return

            team_mapping = self._load_team_mapping()
            now_tw = _get_now_tw()
            meta = load_league_metadata(league_id) or {}

            if parsed.nickname:
                history_data = self.repository.load_personal_matchup_history_for_query(
                    league_id=league_id,
                    target_nickname=parsed.nickname,
                    config=config,
                    now_tw=now_tw,
                    team_mapping=team_mapping,
                    meta=meta,
                    comparator=self.comparator,
                )
                if not history_data or not history_data.get("rows"):
                    logging.warning(
                        f"[LocalStandings] 找不到玩家 {parsed.nickname} 在聯盟 {league_id} 的當季逐週對戰紀錄。"
                    )
                    self.reply_text(event, configuration, "查無當季個人對戰數據")
                    return

                player_info = history_data["player_info"]
                history_rows = history_data["rows"]
                flex_dict = self.renderer.render_personal_matchup_history_card(
                    player_info=player_info,
                    rows=history_rows,
                    date_str=player_info.get("date_str"),
                )
                alt_text = f"SEASON MATCHUP HISTORY - {player_info['my_nickname']}"
                self.reply_flex(event, configuration, alt_text, flex_dict)
                return

            rows, week, is_live, as_of_date, is_silent_miss = self.repository.load_standings_for_query(
                league_id=league_id,
                config=config,
                now_tw=now_tw,
                week_mode=parsed.week_mode,
                week_num=parsed.week_num,
                team_mapping=team_mapping,
                meta=meta,
                comparator=self.comparator,
                temporal=parsed.temporal,
            )
            if is_silent_miss:
                logging.info(
                    f"[LocalStandings] 本地找不到指定週次 ({parsed.week_mode}={parsed.week_num}) 積分數據，靜默忽略。"
                )
                return
            if not rows or week is None:
                logging.warning(f"[LocalStandings] 找不到聯盟 {league_id} 的本地當季積分排名數據。")
                self.reply_text(event, configuration, "查無當季積分排名數據")
                return

            flex_dict = self.renderer.render_standings_card(
                week_str=week,
                rows=rows,
                is_live=is_live,
                as_of_date=as_of_date,
            )
            alt_text = (
                f"WEEK {week} LIVE STANDINGS"
                if is_live
                else f"WEEK {week} STANDINGS"
            )
            self.reply_flex(event, configuration, alt_text, flex_dict)
        except Exception as e:
            logging.error(f"Failed to execute LocalStandingsHandler: {e}", exc_info=True)
            return


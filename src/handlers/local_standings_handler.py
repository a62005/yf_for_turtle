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
from src.services.fantasy_stat_toolkit import FantasyStatComparator
from src.utils.cache_utils import load_league_metadata
from src.visualizer.matchup_flex_renderer import MatchupFlexRenderer


@dataclass(frozen=True)
class ParsedStandingsCommand:
    is_valid: bool
    week_mode: str | None = None
    week_num: int | None = None


def _get_now_tw() -> datetime:
    return datetime.now(pytz.timezone("Asia/Taipei"))


class LocalStandingsHandler(BaseHandler):
    """
    本地端聯賽積分排名查詢處理器：
    負責處理 '#積分'（LIVE 動態）、'#上週積分' / '#積分上週'（上週已結算）
    以及 '#積分 W<週數>' / '#積分W<週數>' / '#W<週數>積分'（指定週次）指令，
    並組裝為極簡白底 LINE Flex Message 卡片（RK | 玩家 | W-L-T | GB）。
    """

    def __init__(
        self,
        repository: LocalLeagueDataRepository | None = None,
        comparator: FantasyStatComparator | None = None,
        renderer: MatchupFlexRenderer | None = None,
    ) -> None:
        super().__init__()
        self.repository = repository or LocalLeagueDataRepository()
        self.comparator = comparator or FantasyStatComparator()
        self.renderer = renderer or MatchupFlexRenderer()

    @property
    def instruction_desc(self) -> str:
        return """
- #積分：查詢包含本週最新已完賽日即時對戰比分在內的 LIVE 動態聯賽積分排名 (League Standings)。
- #上週積分 / #積分上週：查詢截至上一週已完賽的官方結算聯賽積分排名。
- #積分 W<週數>：查詢當季特定週次結束時的聯賽積分排名（例如：#積分 W5）。
        """

    def parse_command(self, user_text: str) -> ParsedStandingsCommand:
        text = user_text.strip()
        if not text:
            return ParsedStandingsCommand(is_valid=False)

        if text == "#積分":
            return ParsedStandingsCommand(is_valid=True, week_mode=None, week_num=None)

        if re.match(r"^(?:#上週積分|#積分\s*上週)$", text):
            return ParsedStandingsCommand(is_valid=True, week_mode="last_week", week_num=None)

        m_w = re.match(r"^(?:#積分\s*[wW](\d+)|#[wW](\d+)\s*積分)$", text)
        if m_w:
            w_str = m_w.group(1) or m_w.group(2)
            return ParsedStandingsCommand(
                is_valid=True,
                week_mode="specific_week",
                week_num=int(w_str),
            )

        return ParsedStandingsCommand(is_valid=False)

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

            rows, week, is_live, as_of_date, is_silent_miss = self.repository.load_standings_for_query(
                league_id=league_id,
                config=config,
                now_tw=now_tw,
                week_mode=parsed.week_mode,
                week_num=parsed.week_num,
                team_mapping=team_mapping,
                meta=meta,
                comparator=self.comparator,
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


import re
import logging
from datetime import datetime
import pytz
from linebot.v3.webhooks import MessageEvent
from linebot.v3.messaging import Configuration
from .base_handler import BaseHandler

from src.config import load_config
from src.fetcher import YahooFantasyFetcher
import yahoofantasy
from src.services.live_team_injury_service import LiveTeamInjuryService
from src.visualizer.flex_builder import build_status_badge_list_card, get_status_color


def _get_now_tw() -> datetime:
    return datetime.now(pytz.timezone("Asia/Taipei"))


class InjuryHandler(BaseHandler):
    def __init__(self, injury_service: LiveTeamInjuryService | None = None):
        super().__init__()
        self.pattern = re.compile(r"^#傷兵\s*(.+)?$")
        self.injury_service = injury_service or LiveTeamInjuryService()

    @property
    def instruction_desc(self) -> str:
        return """
- #傷兵 <玩家名稱>：查詢我們聯盟中特定玩家隊伍目前的傷兵名單（例如：#傷兵 韋哥）。
        """

    def can_handle(self, user_text: str) -> bool:
        return bool(self.pattern.match(user_text))

    def _fetch_injuries_via_legacy_api(self, config: dict, league_id: str, target_team_id: str) -> tuple[str, list[dict]]:
        """相容舊版 YahooFantasyFetcher API（作為無網頁登入狀態或舊版測試 Mock 時的備援）。"""
        fetcher = YahooFantasyFetcher(
            client_id=config.get("YAHOO_CLIENT_ID"),
            client_secret=config.get("YAHOO_CLIENT_SECRET"),
            league_id=league_id,
        )
        norm_league_id = fetcher._normalize_league_id(league_id)
        league = yahoofantasy.League(fetcher.ctx, norm_league_id)

        target_team = None
        for team in league.teams():
            if str(getattr(team, "team_id", "")) == str(target_team_id):
                target_team = team
                break

        if not target_team:
            raise LookupError(f"無法在 Yahoo API 獲取對應的 Team ID: {target_team_id}")

        official_name = getattr(target_team, "name", "Unknown Team")
        injured_players: list[dict] = []
        for player in target_team.roster().players:
            status = getattr(player, "status", None)
            if status and str(status).strip():
                player_name_obj = getattr(player, "name", None)
                full_name = getattr(player_name_obj, "full", "Unknown Player") if player_name_obj else "Unknown Player"
                injury_note = getattr(player, "injury_note", "Injured")
                selected_pos_obj = getattr(player, "selected_position", None)
                roster_slot = (
                    str(getattr(selected_pos_obj, "position", "") or "").strip()
                    if selected_pos_obj is not None
                    else ""
                )
                return_date = str(getattr(player, "return_date", "") or "").strip()
                injured_players.append(
                    {
                        "full_name": full_name,
                        "status": str(status).strip(),
                        "injury_note": injury_note,
                        "roster_slot": roster_slot,
                        "return_date": return_date,
                    }
                )
        return official_name, injured_players

    def execute(self, event: MessageEvent, configuration: Configuration) -> None:
        user_text = event.message.text.strip()
        match = self.pattern.match(user_text)
        if not match:
            return

        param = match.group(1)
        if not param:
            logging.info("[InjuryHandler] 空參數指令，直接略過")
            return

        param = param.strip()
        mapping = self._load_team_mapping()

        target_team_id = None
        target_manager_name = None
        for tid, nickname in mapping.items():
            if param.lower() == str(nickname).lower():
                target_team_id = tid
                target_manager_name = str(nickname)
                break

        if not target_team_id:
            for tid, nickname in mapping.items():
                if param.lower() in str(nickname).lower() or str(nickname).lower() in param.lower():
                    target_team_id = tid
                    target_manager_name = str(nickname)
                    break

        if not target_team_id:
            logging.info(f"[InjuryHandler] 未匹配到聯賽玩家: '{param}'，直接略過")
            return

        logging.info(f"[InjuryHandler] 開始查詢玩家 '{target_manager_name}' (ID: {target_team_id}) 的傷兵...")

        try:
            config = load_config()
            league_id = config["LEAGUE_ID"]
            try:
                live_data = self.injury_service.fetch_team_injuries(
                    league_id=league_id,
                    team_id=str(target_team_id),
                    fallback_official_name=target_manager_name,
                )
                official_name = live_data.get("official_name") or target_manager_name
                injured_players = live_data.get("injured_players") or []
            except Exception as web_err:
                logging.info(f"[InjuryHandler] 即時網頁傷兵擷取未成功 ({web_err})，嘗試舊版 API 備援...")
                try:
                    official_name, injured_players = self._fetch_injuries_via_legacy_api(
                        config=config,
                        league_id=league_id,
                        target_team_id=str(target_team_id),
                    )
                except LookupError as le:
                    logging.error(f"[InjuryHandler] {le}")
                    return
        except Exception as e:
            logging.error(f"[InjuryHandler] 獲取傷兵名單時發生錯誤: {e}", exc_info=True)
            self.reply_text(event, configuration, "獲取傷兵名單失敗，請稍後再試")
            return

        items = []
        for p in injured_players:
            full_name = p.get("full_name") or "Unknown Player"
            abbrev_name = self._abbreviate_player_name(full_name)
            status = p.get("status") or "INJ"
            injury_note = p.get("injury_note") or "Injured"
            status_color = get_status_color(status)
            roster_slot = str(p.get("roster_slot") or "").strip()
            return_date = str(p.get("return_date") or "").strip()
            items.append((abbrev_name, injury_note, status, status_color, roster_slot, return_date))

        query_date = _get_now_tw().strftime("%Y-%m-%d")
        flex_dict = build_status_badge_list_card(
            target_manager_name,
            official_name,
            items,
            top_tag="INJURY REPORT",
            date_str=query_date,
        )

        self.reply_flex(event, configuration, f"🏥 {target_manager_name} 的傷兵名單", flex_dict)

    def _abbreviate_player_name(self, full_name: str) -> str:
        parts = str(full_name).strip().split()
        if len(parts) >= 2:
            first_initial = parts[0][0]
            last_name = " ".join(parts[1:])
            return f"{first_initial}. {last_name}"
        return full_name

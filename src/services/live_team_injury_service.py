import html as html_lib
import json
import logging
import os
import re
import unicodedata
from cachetools import TTLCache
import requests

from src.utils.path_utils import parse_league_id
from src.web_login_bridge import build_league_web_url, get_league_storage_state_path


class LiveTeamInjuryService:
    """
    零 Token 即時隊伍傷兵擷取服務：
    1. 直接載入聯盟已授權的 yahoo_web_state.json Cookie，透過輕量 HTTP 請求即時抓取該隊當前最新 Yahoo Fantasy 頁面 HTML。
    2. 透過確定性 DOM / Regex 解析該隊目前陣容中帶有傷病狀態標籤 (ysf-player-status，如 O, INJ, Q, D, GTD, DTD, IL, SSP) 的球員與官方隊名。
    3. 串接免金鑰 ESPN 官方傷兵 API (含 5 分鐘短快取) 對照補充球員的具體受傷部位 (如 Ankle, Knee, Back)。
    全程 0 LLM Token 消耗，且 100% 即時反映玩家最新的加減人異動。
    """

    ESPN_INJURIES_URLS = {
        "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries",
        "mlb": "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/injuries",
    }

    _espn_injury_cache: TTLCache = TTLCache(maxsize=8, ttl=300)

    def __init__(self, timeout: int = 12) -> None:
        self.timeout = timeout

    @staticmethod
    def normalize_player_key(name: str) -> str:
        """將球員英文姓名標準化（移除重音符號、句點、Jr./Sr./II/III/IV 後綴與多餘空白），方便跨平台精準對照。"""
        if not name:
            return ""
        text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
        text = text.lower().strip()
        text = re.sub(r"['’`.\-]", " ", text)
        text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    @staticmethod
    def format_return_estimate(return_date: str | None = None, fantasy_status: str | None = None) -> str:
        """將 ESPN 傷兵預估回歸日與狀態格式化為可顯示字串；OFS 顯示為 Out for Season (OFS)。"""
        status_upper = str(fantasy_status or "").strip().upper()
        if status_upper == "OFS":
            return "Out for Season (OFS)"
        ret_str = str(return_date or "").strip()
        return ret_str

    @classmethod
    def fetch_espn_injury_map(cls, sport: str = "nba", timeout: int = 10) -> dict[str, dict[str, str]]:
        """
        從 ESPN 官方傷兵端點獲取全聯盟傷兵對照表：
        {normalized_player_name: {"injury_note": str, "return_date": str, "fantasy_status": str}}。
        內建 5 分鐘記憶體快取避免短時間重複請求。
        """
        sport_key = str(sport or "nba").lower().strip()
        if sport_key in cls._espn_injury_cache:
            return dict(cls._espn_injury_cache[sport_key])

        url = cls.ESPN_INJURIES_URLS.get(sport_key, cls.ESPN_INJURIES_URLS["nba"])
        injury_map: dict[str, dict[str, str]] = {}
        try:
            resp = requests.get(url, timeout=timeout)
            if resp.status_code != 200:
                logging.warning(f"[LiveTeamInjuryService] ESPN Injuries API HTTP {resp.status_code}")
                return injury_map
            data = resp.json()
        except Exception as e:
            logging.warning(f"[LiveTeamInjuryService] 獲取 ESPN 傷兵列表失敗: {e}")
            return injury_map

        for team_entry in data.get("injuries") or []:
            if not isinstance(team_entry, dict):
                continue
            for inj in team_entry.get("injuries") or []:
                if not isinstance(inj, dict):
                    continue
                athlete = inj.get("athlete") or {}
                display_name = str(athlete.get("displayName") or athlete.get("fullName") or "").strip()
                if not display_name:
                    continue

                details = inj.get("details") or {}
                inj_type = str(details.get("type") or "").strip()
                if not inj_type:
                    # 嘗試從 shortComment 括號提取，例如 "Murray (ankle) is out..."
                    short_comment = str(inj.get("shortComment") or "")
                    m_paren = re.search(r"\(([^)]+)\)", short_comment)
                    if m_paren:
                        inj_type = m_paren.group(1).strip().title()

                raw_return_date = str(details.get("returnDate") or "").strip()
                fantasy_status_obj = details.get("fantasyStatus") or {}
                fantasy_status = (
                    str(fantasy_status_obj.get("abbreviation") or "").strip()
                    if isinstance(fantasy_status_obj, dict)
                    else ""
                )
                return_date = cls.format_return_estimate(raw_return_date, fantasy_status)

                if inj_type or return_date:
                    entry = {
                        "injury_note": inj_type,
                        "return_date": return_date,
                        "fantasy_status": fantasy_status,
                    }
                    norm_key = cls.normalize_player_key(display_name)
                    if norm_key:
                        injury_map[norm_key] = entry
                    raw_lower = display_name.lower().strip()
                    injury_map[raw_lower] = entry

        if injury_map:
            cls._espn_injury_cache[sport_key] = dict(injury_map)
        return injury_map

    @staticmethod
    def _extract_roster_slot(row_html: str) -> str:
        """從單一球員 <tr> HTML 中擷取玩家放置的陣容格位（例如 PG、C、Util、BN、IL、IL+）。"""
        if not row_html:
            return ""
        pos_span_m = re.search(
            r'<span[^>]*class="[^"]*\bpos-label\b[^"]*"[^>]*>(.*?)</span>',
            row_html,
            re.S | re.I,
        )
        if pos_span_m:
            raw_text = re.sub(r"<[^>]+>", "", pos_span_m.group(1))
            slot = html_lib.unescape(re.sub(r"\s+", " ", raw_text).strip())
            if slot:
                return slot
            data_pos_m = re.search(r'data-pos="([^"]+)"', pos_span_m.group(0), re.I)
            if data_pos_m:
                return html_lib.unescape(data_pos_m.group(1).strip())

        pos_td_m = re.search(
            r'<td[^>]*class="[^"]*\bpos\b[^"]*"[^>]*>(.*?)</td>',
            row_html,
            re.S | re.I,
        )
        if pos_td_m:
            raw_text = re.sub(r"<[^>]+>", "", pos_td_m.group(1))
            slot = html_lib.unescape(re.sub(r"\s+", " ", raw_text).strip())
            if slot:
                return slot
        return ""

    @classmethod
    def parse_yahoo_team_html(
        cls,
        html_text: str,
        espn_injury_map: dict[str, str | dict[str, str]] | None = None,
        fallback_official_name: str = "Unknown Team",
    ) -> dict:
        """
        從 Yahoo Fantasy 單一隊伍頁面 HTML 解析出：
        - official_name: 該隊在 Yahoo 上的官方隊名
        - injured_players: [{"full_name": str, "status": str, "injury_note": str, "roster_slot": str, "return_date": str}, ...]
        若頁面為未登入或無權限頁面則拋出 RuntimeError。
        """
        if not html_text or not str(html_text).strip():
            raise RuntimeError("Yahoo 隊伍頁面內容為空")

        if (
            "You are not allowed to view this page" in html_text
            or "you are not in this league" in html_text
            or "Error #152" in html_text
        ):
            raise RuntimeError("無此聯盟檢視權限或 Yahoo 網頁登入狀態已失效 (Error #152)")

        espn_map = espn_injury_map or {}

        # 1. 解析官方隊名（優先從 <title> "League Name - Team Name | Fantasy Basketball | Yahoo! Sports" 提取）
        official_name = fallback_official_name
        title_m = re.search(r"<title>(.*?)</title>", html_text, re.S | re.I)
        if title_m:
            raw_title = html_lib.unescape(re.sub(r"\s+", " ", title_m.group(1)).strip())
            main_part = raw_title.split("|")[0].strip()
            if " - " in main_part:
                extracted_team = main_part.split(" - ", 1)[1].strip()
                if extracted_team:
                    official_name = extracted_team

        # 2. 優先以 <tr> 為單位擷取「玩家放置格位 + 球員欄位」，無 <tr> 時退回直接掃 <td class="...player...">
        row_entries: list[tuple[str, str]] = []
        for tr_html in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html_text, re.S | re.I):
            td_m = re.search(
                r'<td[^>]*class="[^"]*\bplayer\b[^"]*"[^>]*>(.*?)</td>',
                tr_html,
                re.S | re.I,
            )
            if not td_m:
                continue
            roster_slot = cls._extract_roster_slot(tr_html)
            row_entries.append((roster_slot, td_m.group(1)))

        if not row_entries:
            player_tds = re.findall(
                r'<td[^>]*class="[^"]*\bplayer\b[^"]*"[^>]*>(.*?)</td>',
                html_text,
                re.S | re.I,
            )
            row_entries = [("", td_html) for td_html in player_tds]

        injured_players: list[dict] = []
        seen_names: set[str] = set()

        for roster_slot, td_html in row_entries:
            # 找出球員名稱連結 <a class="...name..." ...>Player Name</a>
            name_m = re.search(
                r'<a[^>]*class="[^"]*\bname\b[^"]*"[^>]*>(.*?)</a>',
                td_html,
                re.S | re.I,
            )
            if not name_m:
                continue

            raw_name = re.sub(r"<[^>]+>", "", name_m.group(1))
            full_name = html_lib.unescape(re.sub(r"\s+", " ", raw_name).strip())
            if not full_name or full_name.lower() == "(empty)":
                continue

            # 找出傷病狀態標籤 <span class="...ysf-player-status...">...</span>
            status_block_m = re.search(
                r'<span[^>]*class="[^"]*\bysf-player-status\b[^"]*"[^>]*>(.*?)</span>\s*</span>',
                td_html,
                re.S | re.I,
            )
            if not status_block_m:
                status_block_m = re.search(
                    r'<span[^>]*class="[^"]*\bysf-player-status\b[^"]*"[^>]*>(.*?)</span>',
                    td_html,
                    re.S | re.I,
                )
            if not status_block_m:
                continue

            block_inner = status_block_m.group(1)
            title_attr_m = re.search(r'title="([^"]+)"', block_inner, re.I)
            status_title = html_lib.unescape(title_attr_m.group(1).strip()) if title_attr_m else ""

            status_code = html_lib.unescape(re.sub(r"<[^>]+>", "", block_inner).strip())
            if not status_code:
                continue

            dedup_key = full_name.lower()
            if dedup_key in seen_names:
                continue
            seen_names.add(dedup_key)

            # 對照 ESPN 傷兵部位與預計回歸日（相容舊版 str 值與新版 dict 值）
            norm_key = cls.normalize_player_key(full_name)
            espn_entry = espn_map.get(norm_key) or espn_map.get(dedup_key)
            espn_note = ""
            return_date = ""
            if isinstance(espn_entry, dict):
                espn_note = str(espn_entry.get("injury_note") or "").strip()
                return_date = cls.format_return_estimate(
                    espn_entry.get("return_date"),
                    espn_entry.get("fantasy_status"),
                )
            elif isinstance(espn_entry, str):
                espn_note = espn_entry.strip()

            injury_note = espn_note or status_title or "Injured"

            injured_players.append(
                {
                    "full_name": full_name,
                    "status": status_code,
                    "injury_note": injury_note,
                    "roster_slot": roster_slot,
                    "return_date": return_date,
                }
            )

        return {
            "official_name": official_name,
            "injured_players": injured_players,
        }

    def fetch_team_injuries(self, league_id: str, team_id: str, fallback_official_name: str = "Unknown Team") -> dict:
        """
        即時抓取指定聯盟與隊伍 ID 的當下最新傷兵名單：
        回傳 {"official_name": str, "injured_players": [{"full_name": str, "status": str, "injury_note": str}, ...]}。
        """
        sport, _, base_url = build_league_web_url(league_id)
        team_url = f"{base_url}/{team_id}"
        state_path = get_league_storage_state_path(league_id)

        if not os.path.exists(state_path):
            raise RuntimeError(f"聯盟 {league_id} 尚未有網頁登入狀態檔 (yahoo_web_state.json)")

        with open(state_path, "r", encoding="utf-8") as f:
            state_data = json.load(f)

        session = requests.Session()
        for cookie in state_data.get("cookies") or []:
            if isinstance(cookie, dict) and cookie.get("name") and cookie.get("value") is not None:
                session.cookies.set(
                    cookie["name"],
                    cookie["value"],
                    domain=cookie.get("domain", ""),
                )

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

        resp = session.get(team_url, headers=headers, timeout=self.timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"Yahoo 隊伍頁面請求失敗 (HTTP {resp.status_code})")

        if "login.yahoo.com" in (resp.url or ""):
            raise RuntimeError("Yahoo 網頁登入 Session 已過期，被重導向至登入頁")

        espn_map = self.fetch_espn_injury_map(sport=sport, timeout=min(self.timeout, 8))
        return self.parse_yahoo_team_html(
            html_text=resp.text,
            espn_injury_map=espn_map,
            fallback_official_name=fallback_official_name,
        )

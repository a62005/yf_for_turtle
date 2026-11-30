import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
import pytz

from src.utils.cache_utils import load_league_metadata
from src.utils.path_utils import (
    get_league_daily_dir,
    get_league_dir,
    get_league_image_dir,
    get_league_standings_dir,
    get_league_team_mapping_path,
    get_league_weekly_dir,
    parse_league_id,
)
from src.utils.time_utils import (
    get_fantasy_week,
    get_pacific_datetime,
    get_stats_rule_date,
    resolve_latest_active_tw_date,
    tw_date_to_yahoo_date,
)


def _get_now_tw() -> datetime:
    return datetime.now(pytz.timezone("Asia/Taipei"))


def _yahoo_date_to_tw_date(yahoo_date_str: str) -> str:
    dt = datetime.strptime(yahoo_date_str, "%Y-%m-%d")
    return (dt + timedelta(days=1)).strftime("%Y-%m-%d")


@dataclass(frozen=True)
class WeeklyFileEntry:
    yahoo_date: str
    week: int
    payload: dict


class LocalLeagueDataRepository:
    """
    本地聯賽資料倉儲：
    統一封裝本地 daily 與 weekly JSON 讀取（涵蓋當週即時週數據與歷史週結算數據）、
    當季開季與結束邊界判定、跨季過期 metadata 識別、無比賽日全 0 殘留檔過濾、
    日期所屬週次推算與當週對戰組合配對。
    """

    def get_current_season_bounds(
        self,
        league_id: str,
        config: dict,
        meta: dict | None,
        now_tw: datetime,
    ) -> tuple[str | None, str | None, int | None, bool]:
        """
        計算「當季」的美西開季日期 (season_start_yahoo)、美西結束日期 (season_end_yahoo)、
        總週數 (end_week)，以及 metadata.json 是否為過期的上一季資料 (is_stale_meta)。
        """
        meta = meta or {}
        meta_start = meta.get("start_date")
        meta_end = meta.get("end_date")
        meta_end_week = meta.get("end_week")

        next_season_raw = (
            config.get("NEXT_SEASON_START_DATE")
            or config.get(" next_season_start_date")
            or meta.get("next_season_start_date")
        )
        if not next_season_raw:
            settings_path = os.path.join(get_league_dir(league_id), "settings.json")
            if os.path.exists(settings_path):
                try:
                    with open(settings_path, "r", encoding="utf-8") as f:
                        s_data = json.load(f)
                    next_season_raw = s_data.get("NEXT_SEASON_START_DATE") or s_data.get("next_season_start_date")
                except Exception:
                    pass

        next_season_tw = str(next_season_raw).strip()[:10] if next_season_raw else None
        today_tw_str = now_tw.strftime("%Y-%m-%d")
        today_yahoo_str = tw_date_to_yahoo_date(today_tw_str)

        local_yahoo_dates = set()
        daily_dir = get_league_daily_dir(league_id)
        if os.path.exists(daily_dir):
            for fn in os.listdir(daily_dir):
                m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})\.json$", fn)
                if m:
                    local_yahoo_dates.add(m.group(1))
        weekly_dir = get_league_weekly_dir(league_id)
        if os.path.exists(weekly_dir):
            for fn in os.listdir(weekly_dir):
                m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})_weekly\.json$", fn)
                if m:
                    local_yahoo_dates.add(m.group(1))
        standings_dir = get_league_standings_dir(league_id)
        if os.path.exists(standings_dir):
            for fn in os.listdir(standings_dir):
                if not fn.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(standings_dir, fn), "r", encoding="utf-8") as f:
                        s_payload = json.load(f)
                    if isinstance(s_payload, dict) and s_payload.get("scraped_date"):
                        local_yahoo_dates.add(str(s_payload["scraped_date"])[:10])
                except Exception:
                    pass
        image_dir = get_league_image_dir(league_id)
        if os.path.exists(image_dir):
            for fn in os.listdir(image_dir):
                m = re.match(r"^(\d{4}-\d{2}-\d{2})_combined(?:_hitter|_pitcher)?\.png$", fn)
                if m:
                    try:
                        local_yahoo_dates.add(tw_date_to_yahoo_date(m.group(1)))
                    except Exception:
                        pass

        is_stale_meta = False
        if meta_end:
            has_newer_local = any(d > meta_end for d in local_yahoo_dates)
            has_newer_next = bool(next_season_tw and next_season_tw > meta_end and today_tw_str >= next_season_tw)
            if has_newer_local or has_newer_next or today_yahoo_str > meta_end:
                try:
                    days_past = (
                        datetime.strptime(today_yahoo_str, "%Y-%m-%d")
                        - datetime.strptime(meta_end, "%Y-%m-%d")
                    ).days
                except Exception:
                    days_past = 0
                if has_newer_local or has_newer_next or days_past > 60:
                    is_stale_meta = True

        if is_stale_meta:
            newer_local = sorted(d for d in local_yahoo_dates if d > meta_end)
            if next_season_tw and next_season_tw > meta_end:
                try:
                    ns_yahoo = tw_date_to_yahoo_date(next_season_tw)
                except Exception:
                    ns_yahoo = next_season_tw
                if newer_local:
                    season_start_yahoo = min(ns_yahoo, newer_local[0])
                else:
                    season_start_yahoo = ns_yahoo
            elif newer_local:
                season_start_yahoo = newer_local[0]
            else:
                season_start_yahoo = f"{now_tw.year}-10-01"
            return season_start_yahoo, None, None, True

        season_start_yahoo = meta_start or config.get("SEASON_START_DATE")
        if not season_start_yahoo and next_season_tw:
            try:
                season_start_yahoo = tw_date_to_yahoo_date(next_season_tw)
            except Exception:
                season_start_yahoo = next_season_tw
        if not season_start_yahoo and local_yahoo_dates:
            season_start_yahoo = min(local_yahoo_dates)

        end_week_val = None
        if meta_end_week is not None:
            try:
                end_week_val = int(meta_end_week)
            except (ValueError, TypeError):
                end_week_val = None

        return season_start_yahoo, meta_end, end_week_val, False

    def is_tw_date_in_current_season(
        self,
        tw_date_str: str,
        now_tw: datetime,
        season_start_yahoo: str | None,
        season_end_yahoo: str | None,
    ) -> bool:
        """檢查台灣日期 (YYYY-MM-DD) 是否在當季有效範圍內且不超過今天。"""
        today_tw_str = now_tw.strftime("%Y-%m-%d")
        if tw_date_str > today_tw_str:
            return False

        try:
            yahoo_date_str = tw_date_to_yahoo_date(tw_date_str)
        except Exception:
            return False

        if season_start_yahoo:
            if yahoo_date_str < season_start_yahoo and tw_date_str < season_start_yahoo:
                return False

        if season_end_yahoo:
            try:
                end_tw_str = _yahoo_date_to_tw_date(season_end_yahoo)
            except Exception:
                end_tw_str = season_end_yahoo
            if yahoo_date_str > season_end_yahoo and tw_date_str > end_tw_str:
                return False

        return True

    @staticmethod
    def _lookup_week_from_meta(yahoo_date_str: str, meta: dict | None, is_stale_meta: bool = False) -> int | None:
        if is_stale_meta or not isinstance(meta, dict) or not yahoo_date_str:
            return None

        date_to_week = meta.get("date_to_week") or {}
        if yahoo_date_str in date_to_week:
            try:
                return int(date_to_week[yahoo_date_str])
            except (ValueError, TypeError):
                pass
        try:
            tw_d = _yahoo_date_to_tw_date(yahoo_date_str)
            if tw_d in date_to_week:
                return int(date_to_week[tw_d])
        except Exception:
            pass

        week_dates = meta.get("week_dates") or {}
        if isinstance(week_dates, dict) and week_dates:
            start_d = str(meta.get("start_date") or "")
            if not start_d or yahoo_date_str >= start_d:
                sorted_weeks = sorted(
                    ((int(k), str(v)) for k, v in week_dates.items() if str(k).isdigit() and v),
                    key=lambda x: x[0],
                )
                for w_num, w_end_str in sorted_weeks:
                    if yahoo_date_str <= w_end_str:
                        return w_num
        return None

    @staticmethod
    def _lookup_week_from_local_files(league_id: str | None, yahoo_date_str: str) -> int | None:
        if not league_id or not yahoo_date_str:
            return None
        try:
            weekly_dir = get_league_weekly_dir(league_id)
            daily_dir = get_league_daily_dir(league_id)
            candidates = [
                os.path.join(weekly_dir, f"date_{yahoo_date_str}_weekly.json"),
                os.path.join(weekly_dir, f"{yahoo_date_str}_weekly.json"),
                os.path.join(daily_dir, f"date_{yahoo_date_str}.json"),
                os.path.join(daily_dir, f"{yahoo_date_str}.json"),
            ]
            for fpath in candidates:
                if os.path.exists(fpath):
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        if isinstance(data, dict) and data.get("week") is not None:
                            return int(data["week"])
                    except Exception:
                        continue
        except Exception:
            pass
        return None

    def resolve_week_for_yahoo_date(
        self,
        yahoo_date_str: str,
        payload: dict | None,
        season_start_yahoo: str | None,
        end_week: int | None,
        meta: dict | None,
        is_stale_meta: bool,
        league_id: str | None = None,
    ) -> int | None:
        if isinstance(payload, dict) and payload.get("week") is not None:
            try:
                return int(payload["week"])
            except (ValueError, TypeError):
                pass

        meta_week = self._lookup_week_from_meta(yahoo_date_str, meta, is_stale_meta=is_stale_meta)
        if meta_week is not None:
            return meta_week

        lid = league_id or (payload.get("league_id") if isinstance(payload, dict) else None) or (
            meta.get("league_id") if isinstance(meta, dict) else None
        )
        local_file_week = self._lookup_week_from_local_files(lid, yahoo_date_str)
        if local_file_week is not None:
            return local_file_week

        if lid and yahoo_date_str:
            try:
                from src.utils.cache_utils import load_shared_sport_season_schedule
                shared_sched = load_shared_sport_season_schedule(lid)
                if shared_sched:
                    shared_w = self._lookup_week_from_meta(yahoo_date_str, shared_sched, is_stale_meta=False)
                    if shared_w is not None:
                        return shared_w
            except Exception:
                pass

        if season_start_yahoo and yahoo_date_str:
            try:
                target_dt = pytz.timezone("US/Pacific").localize(
                    datetime.strptime(yahoo_date_str, "%Y-%m-%d")
                )
                w = get_fantasy_week(season_start_yahoo, target_dt)
                if end_week and w > end_week:
                    w = end_week
                return max(1, int(w))
            except Exception:
                pass
        return None

    def collect_current_season_entries(
        self,
        league_id: str,
        sport: str,
        now_tw: datetime,
        season_start_yahoo: str | None,
        season_end_yahoo: str | None,
        end_week: int | None,
        meta: dict | None,
        is_stale_meta: bool,
    ) -> list[dict]:
        """
        掃描本地現有的 image / daily / weekly 資料，回傳所有屬於「當季」的可用台灣日期清單（由舊到新排序）。
        每個元素為: {"tw_date": str, "yahoo_date": str, "week": int | None}
        """
        is_mlb = sport == "mlb"
        image_dir = get_league_image_dir(league_id)
        daily_dir = get_league_daily_dir(league_id)
        weekly_dir = get_league_weekly_dir(league_id)

        candidate_tw_dates: set[str] = set()
        payload_by_yahoo_date: dict[str, dict] = {}

        if os.path.exists(image_dir):
            files = set(os.listdir(image_dir))
            for fn in files:
                if is_mlb:
                    m = re.match(r"^(\d{4}-\d{2}-\d{2})_combined_hitter\.png$", fn)
                    if m and f"{m.group(1)}_combined_pitcher.png" in files:
                        candidate_tw_dates.add(m.group(1))
                else:
                    m = re.match(r"^(\d{4}-\d{2}-\d{2})_combined\.png$", fn)
                    if m:
                        candidate_tw_dates.add(m.group(1))

        if os.path.exists(daily_dir):
            for fn in os.listdir(daily_dir):
                m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})\.json$", fn)
                if not m:
                    continue
                y_date = m.group(1)
                fpath = os.path.join(daily_dir, fn)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict) and data.get("team_stats"):
                        payload_by_yahoo_date.setdefault(y_date, data)
                        candidate_tw_dates.add(_yahoo_date_to_tw_date(y_date))
                except Exception:
                    continue

        if os.path.exists(weekly_dir):
            for fn in os.listdir(weekly_dir):
                m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})_weekly\.json$", fn)
                if not m:
                    continue
                y_date = m.group(1)
                fpath = os.path.join(weekly_dir, fn)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict) and data.get("team_stats"):
                        payload_by_yahoo_date.setdefault(y_date, data)
                        candidate_tw_dates.add(_yahoo_date_to_tw_date(y_date))
                except Exception:
                    continue

        entries = []
        for tw_d in sorted(candidate_tw_dates):
            if not self.is_tw_date_in_current_season(tw_d, now_tw, season_start_yahoo, season_end_yahoo):
                continue
            y_d = tw_date_to_yahoo_date(tw_d)
            payload = payload_by_yahoo_date.get(y_d) or payload_by_yahoo_date.get(tw_d)
            w = self.resolve_week_for_yahoo_date(
                yahoo_date_str=y_d,
                payload=payload,
                season_start_yahoo=season_start_yahoo,
                end_week=end_week,
                meta=meta,
                is_stale_meta=is_stale_meta,
                league_id=league_id,
            )
            entries.append({
                "tw_date": tw_d,
                "yahoo_date": y_d,
                "week": w,
            })

        return entries

    def load_local_weekly_data(
        self,
        league_id: str,
        preferred_tw_date: str | None = None,
        now_tw: datetime | None = None,
    ) -> dict | None:
        """
        讀取本地端 weekly 資料夾中的當週戰績數據：
        優先依據 #戰績 時間規則尋找對應美西日期的 date_<YYYY-MM-DD>_weekly.json，
        若該日檔案尚未產生，則自動退回讀取本地最新一天的 weekly JSON 檔案。
        """
        weekly_dir = get_league_weekly_dir(league_id)
        if not os.path.exists(weekly_dir):
            return None

        now_tw = now_tw or _get_now_tw()
        sport, _ = parse_league_id(league_id)
        base_tw_date = preferred_tw_date or get_stats_rule_date(now_tw)
        tw_rule_date = resolve_latest_active_tw_date(
            sport,
            base_tw_date,
            league_id=league_id,
            prefer_existing_local=True,
        )
        yahoo_date = tw_date_to_yahoo_date(tw_rule_date)

        candidate_names = [
            f"date_{yahoo_date}_weekly.json",
            f"date_{tw_rule_date}_weekly.json",
            f"{yahoo_date}_weekly.json",
            f"{tw_rule_date}_weekly.json",
        ]
        for fname in candidate_names:
            fpath = os.path.join(weekly_dir, fname)
            if os.path.exists(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict) and data.get("team_stats"):
                        return data
                except Exception as e:
                    logging.warning(f"[LocalLeagueDataRepository] 讀取 {fpath} 失敗: {e}")

        dated_files = []
        week_files = []
        for fname in os.listdir(weekly_dir):
            if not fname.endswith(".json"):
                continue
            m = re.match(r"^date_(\d{4}-\d{2}-\d{2})_weekly\.json$", fname)
            if m:
                dated_files.append((m.group(1), os.path.join(weekly_dir, fname)))
                continue
            m_w = re.match(r"^week_(\d+)\.json$", fname)
            if m_w:
                week_files.append((int(m_w.group(1)), os.path.join(weekly_dir, fname)))

        dated_files.sort(key=lambda x: x[0], reverse=True)
        for _, fpath in dated_files:
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("team_stats"):
                    return data
            except Exception:
                continue

        week_files.sort(key=lambda x: x[0], reverse=True)
        for w_num, fpath in week_files:
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("team_stats"):
                    data.setdefault("week", w_num)
                    return data
            except Exception:
                continue

        return None

    def resolve_week_number(
        self,
        league_id: str,
        weekly_data: dict,
        config: dict,
        meta: dict | None = None,
    ) -> int:
        if isinstance(weekly_data, dict) and weekly_data.get("week") is not None:
            try:
                return int(weekly_data["week"])
            except (ValueError, TypeError):
                pass

        if meta is None:
            meta = load_league_metadata(league_id) or {}
        else:
            meta = meta or {}

        data_date = (weekly_data or {}).get("date")
        if data_date:
            meta_w = self._lookup_week_from_meta(data_date, meta, is_stale_meta=False)
            if meta_w is not None:
                return meta_w
            local_w = self._lookup_week_from_local_files(league_id, data_date)
            if local_w is not None:
                return local_w

        start_date = meta.get("start_date") or config.get("SEASON_START_DATE")
        end_date = meta.get("end_date")
        end_week = meta.get("end_week") or 24

        current_dt = get_pacific_datetime()
        if data_date:
            try:
                current_dt = pytz.timezone("US/Pacific").localize(datetime.strptime(data_date, "%Y-%m-%d"))
            except Exception:
                pass

        current_date_str = current_dt.strftime("%Y-%m-%d")

        next_season_raw = config.get("NEXT_SEASON_START_DATE") or meta.get("next_season_start_date")
        next_season_date = str(next_season_raw).strip()[:10] if next_season_raw else None
        if end_date and current_date_str > end_date:
            if next_season_date and next_season_date > end_date and current_date_str >= next_season_date:
                start_date = next_season_date
                end_date = None
                end_week = None
            else:
                try:
                    days_past_end = (
                        datetime.strptime(current_date_str, "%Y-%m-%d") - datetime.strptime(end_date, "%Y-%m-%d")
                    ).days
                except Exception:
                    days_past_end = 0
                if days_past_end > 90:
                    weekly_dir = get_league_weekly_dir(league_id)
                    season_dates = []
                    if os.path.exists(weekly_dir):
                        for fn in os.listdir(weekly_dir):
                            m = re.match(r"^date_(\d{4}-\d{2}-\d{2})_weekly\.json$", fn)
                            if m and m.group(1) > end_date:
                                season_dates.append(m.group(1))
                    if season_dates:
                        start_date = min(season_dates)
                        end_date = None
                        end_week = None
                    else:
                        return int(end_week)
                else:
                    return int(end_week)
        elif not start_date and next_season_date and current_date_str >= next_season_date:
            start_date = next_season_date

        if start_date:
            try:
                week = get_fantasy_week(start_date, current_dt)
                if end_week and week > int(end_week):
                    week = int(end_week)
                return max(1, week)
            except Exception:
                pass

        return 1

    def build_matchups_from_weekly_data(self, weekly_data: dict, team_mapping: dict) -> list[dict]:
        raw_teams = weekly_data.get("team_stats", []) or []
        enriched_teams = []
        team_by_id = {}

        for idx, t in enumerate(raw_teams, 1):
            tid = str(t.get("team_id") or idx)
            raw_name = t.get("name") or f"Team {tid}"
            official_name = t.get("official_name") or raw_name
            display_name = team_mapping.get(tid, raw_name)
            team_obj = {
                "team_id": tid,
                "name": display_name,
                "official_name": official_name,
                "stats": dict(t.get("stats") or {}),
            }
            enriched_teams.append(team_obj)
            team_by_id[tid] = team_obj

        matchups = []
        explicit_matchups = weekly_data.get("matchups")
        if isinstance(explicit_matchups, list) and explicit_matchups:
            for m in explicit_matchups:
                if not isinstance(m, dict):
                    continue
                if "team1" in m and "team2" in m and isinstance(m["team1"], dict) and isinstance(m["team2"], dict):
                    t1_raw, t2_raw = m["team1"], m["team2"]
                    t1_id = str(t1_raw.get("team_id", ""))
                    t2_id = str(t2_raw.get("team_id", ""))
                    t1 = team_by_id.get(t1_id) or {
                        "team_id": t1_id,
                        "name": team_mapping.get(t1_id, t1_raw.get("name", "Unknown")),
                        "official_name": t1_raw.get("official_name") or t1_raw.get("name", "Unknown"),
                        "stats": dict(t1_raw.get("stats") or {}),
                    }
                    t2 = team_by_id.get(t2_id) or {
                        "team_id": t2_id,
                        "name": team_mapping.get(t2_id, t2_raw.get("name", "Unknown")),
                        "official_name": t2_raw.get("official_name") or t2_raw.get("name", "Unknown"),
                        "stats": dict(t2_raw.get("stats") or {}),
                    }
                    matchups.append({"team1": t1, "team2": t2})
                else:
                    t1_id = str(m.get("team1_id", ""))
                    t2_id = str(m.get("team2_id", ""))
                    if t1_id in team_by_id and t2_id in team_by_id:
                        matchups.append({"team1": team_by_id[t1_id], "team2": team_by_id[t2_id]})

        if matchups:
            return matchups

        for i in range(0, len(enriched_teams) - 1, 2):
            matchups.append({
                "team1": enriched_teams[i],
                "team2": enriched_teams[i + 1],
            })
        return matchups

    def load_weekly_data_for_query(
        self,
        league_id: str,
        config: dict,
        now_tw: datetime,
        week_mode: str | None = None,
        week_num: int | None = None,
        meta: dict | None = None,
        temporal=None,
    ) -> tuple[dict | None, int | None, bool]:
        """
        根據查詢模式或 TemporalSpec 載入對應週次的 weekly JSON 數據。
        回傳: (weekly_data, resolved_week, is_historical_silent_miss)
        """
        preferred_tw_date = get_stats_rule_date(now_tw)

        if temporal is not None:
            if temporal.dimension == "default" or (
                temporal.mode == "week_offset" and (temporal.week_offset or 0) == 0
            ):
                week_mode = None
                week_num = None
            elif temporal.mode == "week_offset":
                week_mode = "week_offset"
                week_num = int(temporal.week_offset)
            elif temporal.mode == "specific_week":
                week_mode = "specific_week"
                week_num = int(temporal.specific_week)

        if week_mode is None or (week_mode == "week_offset" and (week_num or 0) == 0):
            weekly_data = self.load_local_weekly_data(
                league_id,
                preferred_tw_date=preferred_tw_date,
                now_tw=now_tw,
            )
            if not weekly_data:
                return None, None, False
            week = self.resolve_week_number(league_id, weekly_data, config, meta=meta)
            return weekly_data, week, False

        if meta is None:
            meta = load_league_metadata(league_id) or {}
        else:
            meta = meta or {}

        season_start_yahoo, season_end_yahoo, end_week, is_stale_meta = self.get_current_season_bounds(
            league_id=league_id,
            config=config,
            meta=meta,
            now_tw=now_tw,
        )

        weekly_dir = get_league_weekly_dir(league_id)
        if not os.path.exists(weekly_dir):
            return None, None, True

        weekly_entries: list[WeeklyFileEntry] = []
        for fn in sorted(os.listdir(weekly_dir)):
            if not fn.endswith(".json"):
                continue
            m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})_weekly\.json$", fn)
            if not m:
                continue
            y_date = m.group(1)
            fpath = os.path.join(weekly_dir, fn)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or not data.get("team_stats"):
                    continue
            except Exception:
                continue

            if season_start_yahoo and y_date < season_start_yahoo:
                continue
            if season_end_yahoo and y_date > season_end_yahoo:
                continue

            w = self.resolve_week_for_yahoo_date(
                yahoo_date_str=y_date,
                payload=data,
                season_start_yahoo=season_start_yahoo,
                end_week=end_week,
                meta=meta,
                is_stale_meta=is_stale_meta,
                league_id=league_id,
            )
            if w is not None:
                weekly_entries.append(WeeklyFileEntry(yahoo_date=y_date, week=int(w), payload=data))

        if not weekly_entries:
            return None, None, True

        base_yahoo_date = tw_date_to_yahoo_date(preferred_tw_date)
        current_week = self.resolve_week_for_yahoo_date(
            yahoo_date_str=base_yahoo_date,
            payload=None,
            season_start_yahoo=season_start_yahoo,
            end_week=end_week,
            meta=meta,
            is_stale_meta=is_stale_meta,
            league_id=league_id,
        )
        if current_week is None:
            current_week = max(e.week for e in weekly_entries)

        if week_mode == "last_week":
            target_week = current_week - 1
        elif week_mode == "week_offset":
            target_week = current_week + int(week_num or -1)
        else:
            target_week = int(week_num)

        if target_week < 1 or (end_week and target_week > end_week):
            return None, None, True

        if target_week == current_week:
            live_data = self.load_local_weekly_data(
                league_id,
                preferred_tw_date=preferred_tw_date,
                now_tw=now_tw,
            )
            if live_data:
                live_w = self.resolve_week_number(league_id, live_data, config, meta=meta)
                if live_w == target_week:
                    return live_data, target_week, False

        matching = [e for e in weekly_entries if e.week == target_week]
        if not matching:
            return None, None, True

        matching.sort(key=lambda x: x.yahoo_date, reverse=True)
        return matching[0].payload, target_week, False

    def resolve_month_day_to_tw_date(
        self,
        date_or_md_str: str,
        now_tw: datetime,
        season_start_yahoo: str | None = None,
        season_end_yahoo: str | None = None,
    ) -> str | None:
        """
        將完整日期 YYYY-MM-DD 或省略年份之 MM-DD 結合當季範圍與當前台灣時間推算為 YYYY-MM-DD。
        若為無效日期（例如平年 02-29）則回傳 None。
        """
        s = (date_or_md_str or "").strip()
        if not s:
            return None
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            try:
                datetime.strptime(s, "%Y-%m-%d")
                return s
            except ValueError:
                return None

        m = re.match(r"^(\d{2})-(\d{2})$", s)
        if not m:
            return None
        month, day = int(m.group(1)), int(m.group(2))

        candidate_years = []
        if season_start_yahoo:
            try:
                sy = int(season_start_yahoo[:4])
                candidate_years.extend([sy, sy + 1])
            except Exception:
                pass
        if season_end_yahoo:
            try:
                ey = int(season_end_yahoo[:4])
                if ey not in candidate_years:
                    candidate_years.append(ey)
            except Exception:
                pass
        for y_near in (now_tw.year, now_tw.year - 1, now_tw.year + 1):
            if y_near not in candidate_years:
                candidate_years.append(y_near)

        valid_candidates = []
        for y in candidate_years:
            try:
                dt = datetime(y, month, day)
                cand_str = dt.strftime("%Y-%m-%d")
                valid_candidates.append(cand_str)
                if self.is_tw_date_in_current_season(
                    cand_str,
                    now_tw,
                    season_start_yahoo,
                    season_end_yahoo,
                ):
                    return cand_str
            except ValueError:
                continue

        if valid_candidates:
            # 若皆不在當季有效範圍內，仍回傳最接近當前年份之合法 YYYY-MM-DD 讓後續當季檢查靜默攔截
            return valid_candidates[0]
        return None

    def resolve_historical_target_tw_date_and_week(
        self,
        league_id: str,
        sport: str,
        temporal,
        now_tw: datetime,
        config: dict | None = None,
        meta: dict | None = None,
    ) -> tuple[str | None, int | None]:
        """
        根據 TemporalSpec 解析歷史查詢對應的目標台灣日期 (target_tw_date) 與所屬週次 (target_week)。
        - 日維度 (day_offset / specific_date)：計算或補齊年份為 YYYY-MM-DD，並確認在當季範圍內。
        - 週維度 (week_offset / specific_week)：找出當季本地有效資料中屬於目標週次的最後一天（最新日期）。
        若超出當季或本地無對應週次數據，回傳 (None, None)。
        """
        config = config or {}
        if meta is None:
            meta = load_league_metadata(league_id) or {}
        else:
            meta = meta or {}

        season_start_yahoo, season_end_yahoo, end_week, is_stale_meta = self.get_current_season_bounds(
            league_id=league_id,
            config=config,
            meta=meta,
            now_tw=now_tw,
        )

        if temporal.dimension == "day":
            if temporal.mode == "specific_date":
                target_date = self.resolve_month_day_to_tw_date(
                    temporal.specific_date or "",
                    now_tw=now_tw,
                    season_start_yahoo=season_start_yahoo,
                    season_end_yahoo=season_end_yahoo,
                )
                if not target_date:
                    return None, None
            elif temporal.mode == "day_offset":
                base_rule_date = get_stats_rule_date(now_tw)
                base_dt = datetime.strptime(base_rule_date, "%Y-%m-%d").date()
                offset = int(temporal.day_offset or 0)
                target_date = (base_dt + timedelta(days=offset)).strftime("%Y-%m-%d")
            else:
                return None, None

            if not self.is_tw_date_in_current_season(
                target_date,
                now_tw,
                season_start_yahoo,
                season_end_yahoo,
            ):
                return None, None

            yahoo_d = tw_date_to_yahoo_date(target_date)
            w = self.resolve_week_for_yahoo_date(
                yahoo_date_str=yahoo_d,
                payload=None,
                season_start_yahoo=season_start_yahoo,
                end_week=end_week,
                meta=meta,
                is_stale_meta=is_stale_meta,
                league_id=league_id,
            )
            return target_date, w

        if temporal.dimension == "week":
            entries = self.collect_current_season_entries(
                league_id=league_id,
                sport=sport,
                now_tw=now_tw,
                season_start_yahoo=season_start_yahoo,
                season_end_yahoo=season_end_yahoo,
                end_week=end_week,
                meta=meta,
                is_stale_meta=is_stale_meta,
            )
            if not entries:
                return None, None

            if temporal.mode == "specific_week":
                target_week = int(temporal.specific_week or 0)
            else:
                base_rule_date = get_stats_rule_date(now_tw)
                base_yahoo_date = tw_date_to_yahoo_date(base_rule_date)
                current_week = self.resolve_week_for_yahoo_date(
                    yahoo_date_str=base_yahoo_date,
                    payload=None,
                    season_start_yahoo=season_start_yahoo,
                    end_week=end_week,
                    meta=meta,
                    is_stale_meta=is_stale_meta,
                    league_id=league_id,
                )
                if current_week is None:
                    weeks_avail = [e["week"] for e in entries if e.get("week") is not None]
                    current_week = max(weeks_avail) if weeks_avail else 1
                target_week = current_week + int(temporal.week_offset or 0)

            if target_week < 1 or (end_week and target_week > end_week):
                return None, None

            matching_dates = [e["tw_date"] for e in entries if e.get("week") == target_week]
            if not matching_dates:
                return None, None

            return max(matching_dates), target_week

        return None, None

    def load_historical_stats_pair_for_temporal(
        self,
        league_id: str,
        temporal,
        now_tw: datetime,
        config: dict | None = None,
        meta: dict | None = None,
    ) -> tuple[dict | None, dict | None, str | None, int | None, bool]:
        """
        根據 TemporalSpec 載入歷史日或歷史週的 (daily_data, weekly_data, display_tw_date, resolved_week, is_silent_miss)。
        供 LocalUserStatsHandler 或其他需要配對讀取歷史 daily + weekly JSON 的服務使用。
        """
        config = config or {}
        if meta is None:
            meta = load_league_metadata(league_id) or {}
        else:
            meta = meta or {}

        sport, _ = parse_league_id(league_id)
        season_start_yahoo, season_end_yahoo, end_week, is_stale_meta = self.get_current_season_bounds(
            league_id=league_id,
            config=config,
            meta=meta,
            now_tw=now_tw,
        )

        target_tw_date, target_week = self.resolve_historical_target_tw_date_and_week(
            league_id=league_id,
            sport=sport,
            temporal=temporal,
            now_tw=now_tw,
            config=config,
            meta=meta,
        )
        if not target_tw_date:
            return None, None, None, None, True

        daily_stats, weekly_stats = self.load_local_stats_pair(
            league_id=league_id,
            tw_date_str=target_tw_date,
            season_start_yahoo=season_start_yahoo,
            end_week=end_week,
            meta=meta,
            is_stale_meta=is_stale_meta,
        )
        if not daily_stats:
            return None, None, None, None, True

        file_date = daily_stats.get("date") or tw_date_to_yahoo_date(target_tw_date)
        resolved_week = target_week or self.resolve_week_for_date(
            league_id=league_id,
            date_str=file_date,
            daily_data=daily_stats,
            config=config,
            meta=meta,
        )

        if not weekly_stats:
            weekly_stats = self.load_matching_weekly_data(
                league_id=league_id,
                daily_date=file_date,
                target_week=resolved_week,
                config=config,
                meta=meta,
            )

        if weekly_stats and weekly_stats.get("week") is not None:
            try:
                resolved_week = int(weekly_stats["week"])
            except (ValueError, TypeError):
                pass

        return daily_stats, weekly_stats, target_tw_date, resolved_week, False

    @staticmethod
    def is_daily_payload_all_zero(data: dict) -> bool:
        """檢查一份 daily JSON 數據是否全聯盟當日出賽人數與計數數據皆為 0（無比賽日殘留檔）。"""
        if not isinstance(data, dict):
            return True
        teams = data.get("team_stats")
        if not isinstance(teams, list) or not teams:
            return True
        counting_keys = (
            "PTS", "REB", "AST", "ST", "STL", "BLK", "TO", "3PTM", "3PT", "3PM", "DD", "TD",
            "R", "H", "HR", "RBI", "SB", "BB", "W", "K", "QS",
        )
        for t in teams:
            st = (t.get("stats") or {}) if isinstance(t, dict) else {}
            try:
                if int(st.get("Today Player") or 0) > 0:
                    return False
            except (ValueError, TypeError):
                pass
            for ck in counting_keys:
                if ck in st:
                    try:
                        if float(st.get(ck) or 0) > 0:
                            return False
                    except (ValueError, TypeError):
                        pass
        return True

    def load_default_local_daily_data(
        self,
        league_id: str,
        now_tw: datetime | None = None,
    ) -> tuple[dict | None, str | None]:
        """
        讀取預設當日的本地 daily 數據（依據 #戰績 14:00 切日規則與無比賽日回退至最後一天比賽數據，若無則退回最新一天非全 0 檔案）。
        回傳 (daily_data, display_tw_date_str)，顯示日期與 #戰績 完全同步。
        """
        daily_dir = get_league_daily_dir(league_id)
        if not os.path.exists(daily_dir):
            return None, None

        sport, _ = parse_league_id(league_id)
        now_tw = now_tw or _get_now_tw()
        tw_rule_date = resolve_latest_active_tw_date(
            sport,
            get_stats_rule_date(now_tw),
            league_id=league_id,
            prefer_existing_local=True,
        )
        yahoo_date = tw_date_to_yahoo_date(tw_rule_date)

        candidates = [
            (tw_rule_date, f"date_{yahoo_date}.json"),
            (tw_rule_date, f"{yahoo_date}.json"),
            (tw_rule_date, f"date_{tw_rule_date}.json"),
            (tw_rule_date, f"{tw_rule_date}.json"),
        ]
        for display_label, fname in candidates:
            fpath = os.path.join(daily_dir, fname)
            if os.path.exists(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict) and data.get("team_stats") and not self.is_daily_payload_all_zero(data):
                        return data, display_label
                except Exception as e:
                    logging.warning(f"[LocalLeagueDataRepository] 讀取 {fpath} 失敗: {e}")

        dated_files = []
        for fname in os.listdir(daily_dir):
            if not fname.endswith(".json"):
                continue
            m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})\.json$", fname)
            if m:
                dated_files.append((m.group(1), os.path.join(daily_dir, fname)))

        dated_files.sort(key=lambda x: x[0], reverse=True)
        for d_str, fpath in dated_files:
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("team_stats") and not self.is_daily_payload_all_zero(data):
                    raw_d = data.get("date") or d_str
                    try:
                        tw_d = (datetime.strptime(raw_d, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
                    except Exception:
                        tw_d = raw_d
                    return data, tw_d
            except Exception:
                continue

        return None, None

    def resolve_week_for_date(
        self,
        league_id: str,
        date_str: str,
        daily_data: dict,
        config: dict,
        meta: dict | None = None,
    ) -> int:
        if isinstance(daily_data, dict) and daily_data.get("week") is not None:
            try:
                return int(daily_data["week"])
            except (ValueError, TypeError):
                pass

        if meta is None:
            meta = load_league_metadata(league_id) or {}
        else:
            meta = meta or {}

        if date_str:
            meta_w = self._lookup_week_from_meta(date_str, meta, is_stale_meta=False)
            if meta_w is not None:
                return meta_w
            local_w = self._lookup_week_from_local_files(league_id, date_str)
            if local_w is not None:
                return local_w

        start_date = meta.get("start_date") or config.get("SEASON_START_DATE")
        end_date = meta.get("end_date")
        end_week = meta.get("end_week")

        next_season_raw = config.get("NEXT_SEASON_START_DATE") or meta.get("next_season_start_date")
        next_season_date = str(next_season_raw).strip()[:10] if next_season_raw else None
        if date_str and end_date and date_str > end_date:
            if next_season_date and next_season_date > end_date and date_str >= next_season_date:
                start_date = next_season_date
                end_week = None
            else:
                try:
                    days_past_end = (
                        datetime.strptime(date_str, "%Y-%m-%d") - datetime.strptime(end_date, "%Y-%m-%d")
                    ).days
                except Exception:
                    days_past_end = 0
                if days_past_end > 90:
                    daily_dir = get_league_daily_dir(league_id)
                    season_dates = []
                    if os.path.exists(daily_dir):
                        for fn in os.listdir(daily_dir):
                            m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})\.json$", fn)
                            if m and m.group(1) > end_date:
                                season_dates.append(m.group(1))
                    if season_dates:
                        start_date = min(season_dates)
                        end_week = None
        elif not start_date and next_season_date and date_str and date_str >= next_season_date:
            start_date = next_season_date

        target_week = 1
        if start_date and date_str:
            try:
                target_dt = pytz.timezone("US/Pacific").localize(datetime.strptime(date_str, "%Y-%m-%d"))
                target_week = get_fantasy_week(start_date, target_dt)
            except Exception:
                try:
                    target_week = get_fantasy_week(start_date)
                except Exception:
                    target_week = 1

        if end_week and target_week > int(end_week):
            target_week = int(end_week)
        return max(1, int(target_week))

    def load_matching_weekly_data(
        self,
        league_id: str,
        daily_date: str,
        target_week: int,
        config: dict,
        meta: dict | None = None,
    ) -> dict | None:
        weekly_dir = get_league_weekly_dir(league_id)
        if not os.path.exists(weekly_dir):
            return None

        direct_candidates = []
        if daily_date:
            yahoo_equiv = tw_date_to_yahoo_date(daily_date)
            direct_candidates.extend([
                f"date_{daily_date}_weekly.json",
                f"{daily_date}_weekly.json",
                f"date_{yahoo_equiv}_weekly.json",
                f"{yahoo_equiv}_weekly.json",
            ])
        if target_week:
            direct_candidates.append(f"week_{target_week}.json")

        for fname in direct_candidates:
            fpath = os.path.join(weekly_dir, fname)
            if os.path.exists(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict) and data.get("team_stats"):
                        return data
                except Exception:
                    continue

        dated_files = []
        for fname in os.listdir(weekly_dir):
            if not fname.endswith(".json"):
                continue
            m = re.match(r"^date_(\d{4}-\d{2}-\d{2})_weekly\.json$", fname)
            if m:
                dated_files.append((m.group(1), os.path.join(weekly_dir, fname)))

        dated_files.sort(key=lambda x: x[0], reverse=True)
        latest_valid = None
        for d_str, fpath in dated_files:
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or not data.get("team_stats"):
                    continue
                if latest_valid is None:
                    latest_valid = data
                file_week = self.resolve_week_for_date(league_id, d_str, data, config, meta=meta)
                if target_week and file_week == target_week:
                    return data
            except Exception:
                continue

        return latest_valid

    @staticmethod
    def find_team_entry(data: dict | None, team_id: str | None, nickname: str, mapping: dict) -> dict | None:
        if not isinstance(data, dict):
            return None
        teams = data.get("team_stats") or []
        if team_id:
            for t in teams:
                if str(t.get("team_id", "")) == str(team_id):
                    return t
        n_lower = (nickname or "").lower()
        for t in teams:
            t_id = str(t.get("team_id", ""))
            mapped_name = mapping.get(t_id)
            cand_names = {
                str(mapped_name or "").lower(),
                str(t.get("name") or "").lower(),
                str(t.get("official_name") or "").lower(),
            }
            if n_lower and n_lower in cand_names:
                return t
        return None

    def is_team_nickname_in_weekly_data(
        self,
        league_id: str,
        nickname: str,
        now_tw: datetime | None = None,
    ) -> bool:
        """
        檢查指定 nickname 是否存在於本地 weekly 資料夾（當週或任一歷史週 JSON）的 team_stats 中。
        """
        if not league_id or not nickname:
            return False
        n_lower = nickname.lower()

        weekly_data = self.load_local_weekly_data(league_id, now_tw=now_tw)
        if weekly_data:
            for t in weekly_data.get("team_stats", []):
                if (
                    str(t.get("name") or "").lower() == n_lower
                    or str(t.get("official_name") or "").lower() == n_lower
                ):
                    return True

        weekly_dir = get_league_weekly_dir(league_id)
        if os.path.exists(weekly_dir):
            for fn in sorted(os.listdir(weekly_dir), reverse=True):
                if not fn.endswith(".json"):
                    continue
                fpath = os.path.join(weekly_dir, fn)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    for t in (data or {}).get("team_stats", []):
                        if (
                            str(t.get("name") or "").lower() == n_lower
                            or str(t.get("official_name") or "").lower() == n_lower
                        ):
                            return True
                except Exception:
                    continue
        return False

    def is_team_nickname_in_local_data(
        self,
        league_id: str,
        nickname: str,
        now_tw: datetime | None = None,
    ) -> bool:
        """
        檢查指定 nickname 是否存在於本地 weekly 資料夾或預設當日 daily 資料中。
        """
        if not league_id or not nickname:
            return False
        if self.is_team_nickname_in_weekly_data(league_id, nickname, now_tw=now_tw):
            return True

        n_lower = nickname.lower()
        daily_data, _ = self.load_default_local_daily_data(league_id, now_tw=now_tw)
        if daily_data:
            for t in daily_data.get("team_stats", []):
                if (
                    str(t.get("name") or "").lower() == n_lower
                    or str(t.get("official_name") or "").lower() == n_lower
                ):
                    return True
        return False

    def load_local_stats_pair(
        self,
        league_id: str,
        tw_date_str: str,
        season_start_yahoo: str | None = None,
        end_week: int | None = None,
        meta: dict | None = None,
        is_stale_meta: bool = False,
    ) -> tuple[dict | None, dict | None]:
        """
        從本地端 daily/ 與 weekly/ 讀取指定台灣日期對應的 JSON 數據（絕不呼叫網路爬蟲）。
        """
        daily_dir = get_league_daily_dir(league_id)
        weekly_dir = get_league_weekly_dir(league_id)
        yahoo_date = tw_date_to_yahoo_date(tw_date_str)

        daily_stats = None
        if os.path.exists(daily_dir):
            for fname in (
                f"date_{yahoo_date}.json",
                f"{yahoo_date}.json",
                f"date_{tw_date_str}.json",
                f"{tw_date_str}.json",
            ):
                fpath = os.path.join(daily_dir, fname)
                if os.path.exists(fpath):
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        if isinstance(data, dict) and data.get("team_stats"):
                            daily_stats = data
                            break
                    except Exception:
                        continue

        weekly_stats = None
        if os.path.exists(weekly_dir):
            for fname in (
                f"date_{yahoo_date}_weekly.json",
                f"{yahoo_date}_weekly.json",
                f"date_{tw_date_str}_weekly.json",
                f"{tw_date_str}_weekly.json",
            ):
                fpath = os.path.join(weekly_dir, fname)
                if os.path.exists(fpath):
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        if isinstance(data, dict) and data.get("team_stats"):
                            weekly_stats = data
                            break
                    except Exception:
                        continue

            if weekly_stats is None:
                resolved_w = None
                if isinstance(daily_stats, dict) and daily_stats.get("week"):
                    resolved_w = daily_stats["week"]
                elif season_start_yahoo or meta:
                    resolved_w = self.resolve_week_for_yahoo_date(
                        yahoo_date_str=yahoo_date,
                        payload=daily_stats,
                        season_start_yahoo=season_start_yahoo,
                        end_week=end_week,
                        meta=meta,
                        is_stale_meta=is_stale_meta,
                        league_id=league_id,
                    )
                if resolved_w:
                    w_fpath = os.path.join(weekly_dir, f"week_{resolved_w}.json")
                    if os.path.exists(w_fpath):
                        try:
                            with open(w_fpath, "r", encoding="utf-8") as f:
                                data = json.load(f)
                            if isinstance(data, dict) and data.get("team_stats"):
                                weekly_stats = data
                        except Exception:
                            pass

        return daily_stats, weekly_stats

    def _collect_current_season_weekly_entries(
        self,
        league_id: str,
        config: dict | None = None,
        meta: dict | None = None,
        now_tw: datetime | None = None,
    ) -> tuple[dict[int, WeeklyFileEntry], str | None, str | None, int | None, dict, bool]:
        """
        掃描本地 weekly/ 目錄中屬於當季的所有檔案，對每個週次挑選最後一天（結算日）的 WeeklyFileEntry。
        回傳: (final_entry_by_week, season_start_yahoo, season_end_yahoo, end_week, meta, is_stale_meta)
        """
        config = config or {}
        now_tw = now_tw or _get_now_tw()
        if meta is None:
            meta = load_league_metadata(league_id) or {}
        else:
            meta = meta or {}

        season_start_yahoo, season_end_yahoo, end_week, is_stale_meta = self.get_current_season_bounds(
            league_id=league_id,
            config=config,
            meta=meta,
            now_tw=now_tw,
        )

        weekly_dir = get_league_weekly_dir(league_id)
        final_by_week: dict[int, WeeklyFileEntry] = {}
        if not os.path.exists(weekly_dir):
            return final_by_week, season_start_yahoo, season_end_yahoo, end_week, meta, is_stale_meta

        for fn in sorted(os.listdir(weekly_dir)):
            if not fn.endswith(".json"):
                continue
            m = re.match(r"^(?:date_)?(\d{4}-\d{2}-\d{2})_weekly\.json$", fn)
            if not m:
                continue
            y_date = m.group(1)
            if season_start_yahoo and y_date < season_start_yahoo:
                continue
            if season_end_yahoo and y_date > season_end_yahoo:
                continue

            fpath = os.path.join(weekly_dir, fn)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or not data.get("team_stats"):
                    continue
            except Exception:
                continue

            w = self.resolve_week_for_yahoo_date(
                yahoo_date_str=y_date,
                payload=data,
                season_start_yahoo=season_start_yahoo,
                end_week=end_week,
                meta=meta,
                is_stale_meta=is_stale_meta,
            )
            if w is not None and w >= 1:
                w_int = int(w)
                prev_entry = final_by_week.get(w_int)
                if prev_entry is None or y_date >= prev_entry.yahoo_date:
                    final_by_week[w_int] = WeeklyFileEntry(yahoo_date=y_date, week=w_int, payload=data)

        return final_by_week, season_start_yahoo, season_end_yahoo, end_week, meta, is_stale_meta

    @staticmethod
    def _refresh_standings_names(standings_payload: dict, team_mapping: dict) -> dict:
        from src.services.fantasy_stat_toolkit import FantasyStatComparator

        copied = dict(standings_payload)
        rows = []
        for r in standings_payload.get("standings") or []:
            if not isinstance(r, dict):
                continue
            row_copy = dict(r)
            tid = str(row_copy.get("team_id", ""))
            off_name = str(row_copy.get("official_name") or row_copy.get("name") or f"Team {tid}")
            row_copy["official_name"] = off_name
            row_copy["name"] = str(team_mapping.get(tid, row_copy.get("name") or off_name))
            row_copy["gb"] = FantasyStatComparator.format_gb(row_copy.get("gb"))
            w = int(row_copy.get("wins", 0) or 0)
            l = int(row_copy.get("losses", 0) or 0)
            t = int(row_copy.get("ties", 0) or 0)
            row_copy["wins"] = w
            row_copy["losses"] = l
            row_copy["ties"] = t
            row_copy["wlt"] = f"{w}-{l}-{t}"
            rows.append(row_copy)
        copied["standings"] = rows
        return copied

    @staticmethod
    def _load_team_mapping(league_id: str) -> dict:
        m_path = get_league_team_mapping_path(league_id)
        if os.path.exists(m_path):
            try:
                with open(m_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    def _accumulate_matchup_wlt_into_records(
        self,
        base_records: dict[str, dict],
        matchups: list[dict],
        comp,
        stat_categories: list | None,
        team_mapping: dict | None = None,
    ) -> None:
        team_mapping = team_mapping or {}
        for m in matchups:
            t1 = m["team1"]
            t2 = m["team2"]
            t1_id = str(t1["team_id"])
            t2_id = str(t2["team_id"])

            for t_obj in (t1, t2):
                tid = str(t_obj["team_id"])
                if tid not in base_records:
                    base_records[tid] = {
                        "team_id": tid,
                        "name": str(team_mapping.get(tid, t_obj.get("name") or f"Team {tid}")),
                        "official_name": str(t_obj.get("official_name") or t_obj.get("name") or f"Team {tid}"),
                        "wins": 0,
                        "losses": 0,
                        "ties": 0,
                        "base_rank": int(tid) if tid.isdigit() else 999,
                    }
                else:
                    base_records[tid]["name"] = str(
                        team_mapping.get(tid, t_obj.get("name") or base_records[tid]["official_name"])
                    )
                    if t_obj.get("official_name"):
                        base_records[tid]["official_name"] = str(t_obj["official_name"])

            comp_res = comp.compare_stats(
                t1["stats"],
                t2["stats"],
                stat_categories=stat_categories,
            )
            w1 = int(comp_res["wins"])
            l1 = int(comp_res["losses"])
            ties = int(comp_res["ties"])

            base_records[t1_id]["wins"] += w1
            base_records[t1_id]["losses"] += l1
            base_records[t1_id]["ties"] += ties

            base_records[t2_id]["wins"] += l1
            base_records[t2_id]["losses"] += w1
            base_records[t2_id]["ties"] += ties

    def get_settled_standings_for_week(
        self,
        league_id: str,
        target_week: int,
        team_mapping: dict | None = None,
        config: dict | None = None,
        meta: dict | None = None,
        now_tw: datetime | None = None,
        comparator=None,
    ) -> dict | None:
        """
        取得截至指定歷史週次 (target_week) 完賽時的累積聯賽積分排名 (League Standings)。
        1. 若本地已存在 standings/week_{target_week}_standings.json，直接載入並套用最新 team_mapping 暱稱後回傳。
        2. 若尚未有該週快照檔，則尋找最接近且 < target_week 的已知官方快照 (若無則從 0-0-0 開始)，
           依序累加本地 weekly/ 各週最後一天（歷史週結算數據）的即時對戰比項勝負 W-L-T，並重算名次與 GB。
        """
        from src.services.fantasy_stat_toolkit import FantasyStatComparator

        if target_week is None or int(target_week) < 1:
            return None
        target_week = int(target_week)
        team_mapping = team_mapping if team_mapping is not None else self._load_team_mapping(league_id)
        comp = comparator or FantasyStatComparator()

        final_by_week, season_start_yahoo, season_end_yahoo, end_week, meta_obj, is_stale_meta = (
            self._collect_current_season_weekly_entries(
                league_id=league_id,
                config=config,
                meta=meta,
                now_tw=now_tw,
            )
        )
        if end_week and target_week > end_week:
            return None

        standings_dir = get_league_standings_dir(league_id)
        exact_path = os.path.join(standings_dir, f"week_{target_week}_standings.json")
        if os.path.exists(exact_path):
            try:
                with open(exact_path, "r", encoding="utf-8") as f:
                    snap = json.load(f)
                if isinstance(snap, dict) and snap.get("standings"):
                    s_date = str(snap.get("scraped_date") or "")
                    if not (season_start_yahoo and s_date and s_date < season_start_yahoo):
                        return self._refresh_standings_names(snap, team_mapping)
            except Exception:
                pass

        # 尋找最近且 < target_week 的已知當季快照
        base_week = 0
        base_records: dict[str, dict] = {}
        if os.path.exists(standings_dir):
            for w_cand in range(target_week - 1, 0, -1):
                cand_path = os.path.join(standings_dir, f"week_{w_cand}_standings.json")
                if not os.path.exists(cand_path):
                    continue
                try:
                    with open(cand_path, "r", encoding="utf-8") as f:
                        cand_snap = json.load(f)
                    if not isinstance(cand_snap, dict) or not cand_snap.get("standings"):
                        continue
                    s_date = str(cand_snap.get("scraped_date") or "")
                    if season_start_yahoo and s_date and s_date < season_start_yahoo:
                        continue
                    if int(cand_snap.get("completed_week") or 0) == w_cand:
                        base_week = w_cand
                        for r in cand_snap["standings"]:
                            tid = str(r.get("team_id", ""))
                            if not tid:
                                continue
                            off_name = str(r.get("official_name") or r.get("name") or f"Team {tid}")
                            base_records[tid] = {
                                "team_id": tid,
                                "name": str(team_mapping.get(tid, off_name)),
                                "official_name": off_name,
                                "wins": int(r.get("wins", 0) or 0),
                                "losses": int(r.get("losses", 0) or 0),
                                "ties": int(r.get("ties", 0) or 0),
                                "base_rank": int(r.get("rank") or int(tid) if tid.isdigit() else 999),
                            }
                        break
                except Exception:
                    continue

        # 檢查從 base_week + 1 到 target_week 的每一週是否皆有本地歷史週結算數據
        for w_step in range(base_week + 1, target_week + 1):
            if w_step not in final_by_week:
                return None

        stat_categories = None if is_stale_meta else (meta_obj.get("stat_categories") or None)
        last_yahoo_date = ""

        for w_step in range(base_week + 1, target_week + 1):
            entry = final_by_week[w_step]
            last_yahoo_date = entry.yahoo_date
            w_payload = entry.payload
            matchups = self.build_matchups_from_weekly_data(w_payload, team_mapping)
            if not matchups:
                return None

            self._accumulate_matchup_wlt_into_records(
                base_records=base_records,
                matchups=matchups,
                comp=comp,
                stat_categories=stat_categories,
                team_mapping=team_mapping,
            )

        ranked_rows = comp.rank_and_compute_gb(list(base_records.values()))
        return {
            "league_id": league_id,
            "completed_week": target_week,
            "scraped_date": last_yahoo_date,
            "source": "local_weekly_backfill",
            "standings": ranked_rows,
        }

    def backfill_historical_standings(
        self,
        league_id: str,
        max_completed_week: int | None = None,
        team_mapping: dict | None = None,
        config: dict | None = None,
        meta: dict | None = None,
        now_tw: datetime | None = None,
        overwrite: bool = False,
    ) -> dict[int, dict]:
        """
        根據當季本地 weekly/ 已完賽週結算數據生成並回填過往各週 (W1 ~ max_completed_week) 的
        standings/week_<n>_standings.json 與 standings/latest_standings.json 快照。
        """
        team_mapping = team_mapping if team_mapping is not None else self._load_team_mapping(league_id)
        final_by_week, season_start_yahoo, season_end_yahoo, end_week, meta_obj, is_stale_meta = (
            self._collect_current_season_weekly_entries(
                league_id=league_id,
                config=config,
                meta=meta,
                now_tw=now_tw,
            )
        )
        if not final_by_week:
            return {}

        available_weeks = sorted(final_by_week.keys())
        if max_completed_week is None:
            # 若有超過 1 週的資料，預設視最新一週為進行中週次，回填至 max_week - 1；若僅有 1 週則回填該週
            max_w = max(available_weeks)
            max_completed_week = (max_w - 1) if max_w > 1 else max_w

        standings_dir = get_league_standings_dir(league_id)
        os.makedirs(standings_dir, exist_ok=True)

        results: dict[int, dict] = {}
        for w in range(1, int(max_completed_week) + 1):
            w_path = os.path.join(standings_dir, f"week_{w}_standings.json")
            if overwrite and os.path.exists(w_path):
                try:
                    os.remove(w_path)
                except Exception:
                    pass

            settled = self.get_settled_standings_for_week(
                league_id=league_id,
                target_week=w,
                team_mapping=team_mapping,
                config=config,
                meta=meta_obj,
                now_tw=now_tw,
            )
            if not settled or not settled.get("standings"):
                break

            results[w] = settled
            if overwrite or not os.path.exists(w_path):
                with open(w_path, "w", encoding="utf-8") as f:
                    json.dump(settled, f, ensure_ascii=False, indent=2)

        if results:
            latest_w = max(results.keys())
            latest_payload = results[latest_w]
            latest_path = os.path.join(standings_dir, "latest_standings.json")
            should_write_latest = overwrite or not os.path.exists(latest_path)
            if not should_write_latest:
                try:
                    with open(latest_path, "r", encoding="utf-8") as f:
                        existing_latest = json.load(f)
                    if int(existing_latest.get("completed_week") or 0) < latest_w:
                        should_write_latest = True
                except Exception:
                    should_write_latest = True
            if should_write_latest:
                with open(latest_path, "w", encoding="utf-8") as f:
                    json.dump(latest_payload, f, ensure_ascii=False, indent=2)

        return results

    def _load_valid_standings_snapshot(
        self,
        league_id: str,
        filename: str,
        season_start_yahoo: str | None,
        team_mapping: dict,
    ) -> dict | None:
        standings_dir = get_league_standings_dir(league_id)
        fpath = os.path.join(standings_dir, filename)
        if not os.path.exists(fpath):
            return None
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                snap = json.load(f)
            if not isinstance(snap, dict) or not snap.get("standings"):
                return None
            s_date = str(snap.get("scraped_date") or "")
            if season_start_yahoo and s_date and s_date < season_start_yahoo:
                return None
            return self._refresh_standings_names(snap, team_mapping)
        except Exception:
            return None

    def _compute_live_standings_for_week(
        self,
        league_id: str,
        current_week: int,
        live_weekly_data: dict,
        team_mapping: dict,
        config: dict,
        meta_obj: dict,
        is_stale_meta: bool,
        now_tw: datetime,
        comp,
    ) -> tuple[list[dict] | None, str | None]:
        base_records: dict[str, dict] = {}
        if current_week > 1:
            base_settled = self.get_settled_standings_for_week(
                league_id=league_id,
                target_week=current_week - 1,
                team_mapping=team_mapping,
                config=config,
                meta=meta_obj,
                now_tw=now_tw,
                comparator=comp,
            )
            if base_settled and base_settled.get("standings"):
                for r in base_settled["standings"]:
                    tid = str(r.get("team_id", ""))
                    if not tid:
                        continue
                    off_name = str(r.get("official_name") or r.get("name") or f"Team {tid}")
                    base_records[tid] = {
                        "team_id": tid,
                        "name": str(team_mapping.get(tid, r.get("name") or off_name)),
                        "official_name": off_name,
                        "wins": int(r.get("wins", 0) or 0),
                        "losses": int(r.get("losses", 0) or 0),
                        "ties": int(r.get("ties", 0) or 0),
                        "base_rank": int(r.get("rank") or (int(tid) if tid.isdigit() else 999)),
                    }

        matchups = self.build_matchups_from_weekly_data(live_weekly_data, team_mapping)
        if not matchups:
            if base_records:
                return comp.rank_and_compute_gb(list(base_records.values())), None
            return None, None

        stat_categories = None if is_stale_meta else (meta_obj.get("stat_categories") or None)
        self._accumulate_matchup_wlt_into_records(
            base_records=base_records,
            matchups=matchups,
            comp=comp,
            stat_categories=stat_categories,
            team_mapping=team_mapping,
        )

        as_of_date = None
        raw_date = live_weekly_data.get("date")
        if raw_date:
            try:
                as_of_date = _yahoo_date_to_tw_date(str(raw_date))
            except Exception:
                as_of_date = str(raw_date)

        ranked_rows = comp.rank_and_compute_gb(list(base_records.values()))
        return ranked_rows, as_of_date

    def _resolve_current_week_standings(
        self,
        league_id: str,
        current_week: int,
        season_start_yahoo: str | None,
        team_mapping: dict,
        latest_snap: dict | None,
        live_weekly_data: dict | None,
        final_by_week: dict[int, WeeklyFileEntry],
        config: dict,
        meta_obj: dict,
        is_stale_meta: bool,
        now_tw: datetime,
        comp,
        allow_latest_fallback: bool,
    ) -> tuple[list[dict] | None, int | None, bool, str | None, bool]:
        exact_snap = self._load_valid_standings_snapshot(
            league_id=league_id,
            filename=f"week_{current_week}_standings.json",
            season_start_yahoo=season_start_yahoo,
            team_mapping=team_mapping,
        )
        if exact_snap and int(exact_snap.get("completed_week") or 0) == current_week:
            return exact_snap["standings"], current_week, False, None, False
        if latest_snap and int(latest_snap.get("completed_week") or 0) >= current_week:
            cw = int(latest_snap.get("completed_week") or current_week) if allow_latest_fallback else current_week
            return latest_snap["standings"], cw, False, None, False

        if current_week > 1:
            base_check = self.get_settled_standings_for_week(
                league_id=league_id,
                target_week=current_week - 1,
                team_mapping=team_mapping,
                config=config,
                meta=meta_obj,
                now_tw=now_tw,
                comparator=comp,
            )
            if not base_check or not base_check.get("standings"):
                if allow_latest_fallback and latest_snap and latest_snap.get("standings"):
                    cw = int(latest_snap.get("completed_week") or current_week)
                    return latest_snap["standings"], cw, False, None, False
                return None, None, False, None, (not allow_latest_fallback)

        target_live_data = live_weekly_data
        if not target_live_data and current_week in final_by_week:
            target_live_data = final_by_week[current_week].payload

        if target_live_data:
            rows, as_of_date = self._compute_live_standings_for_week(
                league_id=league_id,
                current_week=current_week,
                live_weekly_data=target_live_data,
                team_mapping=team_mapping,
                config=config,
                meta_obj=meta_obj,
                is_stale_meta=is_stale_meta,
                now_tw=now_tw,
                comp=comp,
            )
            if rows:
                return rows, current_week, True, as_of_date, False

        if allow_latest_fallback and latest_snap and latest_snap.get("standings"):
            cw = int(latest_snap.get("completed_week") or current_week)
            return latest_snap["standings"], cw, False, None, False
        return None, None, False, None, (not allow_latest_fallback)

    def load_standings_for_query(
        self,
        league_id: str,
        config: dict | None = None,
        now_tw: datetime | None = None,
        week_mode: str | None = None,
        week_num: int | None = None,
        team_mapping: dict | None = None,
        meta: dict | None = None,
        comparator=None,
        temporal=None,
    ) -> tuple[list[dict] | None, int | None, bool, str | None, bool]:
        """
        根據查詢模式或 TemporalSpec 解析聯賽積分排名 (League Standings)：
        - week_mode is None: 預設 LIVE 動態查詢 (#積分 / #本週積分)
        - week_mode == "last_week": 上週已結算查詢 (#上週積分 / #積分上週)
        - week_mode == "week_offset": 相對前N週已結算查詢 (#前兩週積分 / #上上週積分)
        - week_mode == "specific_week": 指定週次查詢 (#積分 W<n> / #第二週積分)
        回傳: (rows, resolved_week, is_live, as_of_date, is_silent_miss)
        """
        from src.services.fantasy_stat_toolkit import FantasyStatComparator

        if temporal is not None:
            if getattr(temporal, "dimension", "default") == "day":
                return None, None, False, None, True
            t_mode = getattr(temporal, "mode", "default")
            if getattr(temporal, "dimension", "default") == "default" or (
                t_mode == "week_offset" and int(getattr(temporal, "week_offset", 0) or 0) == 0
            ):
                week_mode = None
                week_num = None
            elif t_mode == "week_offset":
                offset = int(getattr(temporal, "week_offset", 0) or 0)
                if offset == -1:
                    week_mode = "last_week"
                    week_num = -1
                else:
                    week_mode = "week_offset"
                    week_num = offset
            elif t_mode == "specific_week":
                week_mode = "specific_week"
                week_num = int(getattr(temporal, "specific_week", 0) or 0)

        config = config or {}
        now_tw = now_tw or _get_now_tw()
        team_mapping = team_mapping if team_mapping is not None else self._load_team_mapping(league_id)
        comp = comparator or FantasyStatComparator()

        final_by_week, season_start_yahoo, season_end_yahoo, end_week, meta_obj, is_stale_meta = (
            self._collect_current_season_weekly_entries(
                league_id=league_id,
                config=config,
                meta=meta,
                now_tw=now_tw,
            )
        )

        preferred_tw_date = get_stats_rule_date(now_tw)
        base_yahoo_date = tw_date_to_yahoo_date(preferred_tw_date)
        live_weekly_data = self.load_local_weekly_data(
            league_id,
            preferred_tw_date=preferred_tw_date,
            now_tw=now_tw,
        )
        if live_weekly_data:
            w_date = str(live_weekly_data.get("date") or "")
            if season_start_yahoo and w_date and w_date < season_start_yahoo:
                live_weekly_data = None
            elif season_end_yahoo and w_date and w_date > season_end_yahoo:
                live_weekly_data = None

        latest_snap = self._load_valid_standings_snapshot(
            league_id=league_id,
            filename="latest_standings.json",
            season_start_yahoo=season_start_yahoo,
            team_mapping=team_mapping,
        )

        current_week: int | None = None
        if live_weekly_data:
            current_week = self.resolve_week_number(league_id, live_weekly_data, config, meta=meta_obj)
        elif final_by_week:
            current_week = max(final_by_week.keys())
        elif latest_snap and int(latest_snap.get("completed_week") or 0) >= 1:
            current_week = int(latest_snap["completed_week"])

        if week_mode is None:
            if current_week is None:
                if latest_snap and latest_snap.get("standings"):
                    cw = int(latest_snap.get("completed_week") or 1)
                    return latest_snap["standings"], cw, False, None, False
                return None, None, False, None, False

            return self._resolve_current_week_standings(
                league_id=league_id,
                current_week=current_week,
                season_start_yahoo=season_start_yahoo,
                team_mapping=team_mapping,
                latest_snap=latest_snap,
                live_weekly_data=live_weekly_data,
                final_by_week=final_by_week,
                config=config,
                meta_obj=meta_obj,
                is_stale_meta=is_stale_meta,
                now_tw=now_tw,
                comp=comp,
                allow_latest_fallback=True,
            )

        if current_week is None:
            current_week = self.resolve_week_for_yahoo_date(
                yahoo_date_str=base_yahoo_date,
                payload=None,
                season_start_yahoo=season_start_yahoo,
                end_week=end_week,
                meta=meta_obj,
                is_stale_meta=is_stale_meta,
                league_id=league_id,
            )
        if current_week is None:
            return None, None, False, None, True

        if week_mode in ("last_week", "week_offset"):
            offset = -1 if week_mode == "last_week" else int(week_num or -1)
            is_season_ended = bool(season_end_yahoo and base_yahoo_date > season_end_yahoo)
            if not is_season_ended and end_week and current_week >= end_week:
                exact_snap = self._load_valid_standings_snapshot(
                    league_id=league_id,
                    filename=f"week_{current_week}_standings.json",
                    season_start_yahoo=season_start_yahoo,
                    team_mapping=team_mapping,
                )
                if (
                    (exact_snap and int(exact_snap.get("completed_week") or 0) == current_week)
                    or (latest_snap and int(latest_snap.get("completed_week") or 0) >= current_week)
                ):
                    is_season_ended = True
            if is_season_ended:
                target_week = current_week if offset == -1 else (current_week + offset + 1)
            else:
                target_week = current_week + offset
            if target_week < 1 or (end_week and target_week > end_week):
                return None, None, False, None, True
            settled = self.get_settled_standings_for_week(
                league_id=league_id,
                target_week=target_week,
                team_mapping=team_mapping,
                config=config,
                meta=meta_obj,
                now_tw=now_tw,
                comparator=comp,
            )
            if not settled or not settled.get("standings"):
                return None, None, False, None, True
            return settled["standings"], target_week, False, None, False

        if week_mode == "specific_week":
            if week_num is None:
                return None, None, False, None, True
            target_week = int(week_num)
            if target_week < 1 or target_week > current_week or (end_week and target_week > end_week):
                return None, None, False, None, True

            if target_week == current_week:
                return self._resolve_current_week_standings(
                    league_id=league_id,
                    current_week=current_week,
                    season_start_yahoo=season_start_yahoo,
                    team_mapping=team_mapping,
                    latest_snap=latest_snap,
                    live_weekly_data=live_weekly_data,
                    final_by_week=final_by_week,
                    config=config,
                    meta_obj=meta_obj,
                    is_stale_meta=is_stale_meta,
                    now_tw=now_tw,
                    comp=comp,
                    allow_latest_fallback=False,
                )

            settled = self.get_settled_standings_for_week(
                league_id=league_id,
                target_week=target_week,
                team_mapping=team_mapping,
                config=config,
                meta=meta_obj,
                now_tw=now_tw,
                comparator=comp,
            )
            if not settled or not settled.get("standings"):
                return None, None, False, None, True
            return settled["standings"], target_week, False, None, False

        return None, None, False, None, True

    def load_personal_matchup_history_for_query(
        self,
        league_id: str,
        target_nickname: str,
        config: dict | None = None,
        now_tw: datetime | None = None,
        team_mapping: dict | None = None,
        meta: dict | None = None,
        comparator=None,
    ) -> dict | None:
        """
        載入指定玩家的當季逐週對戰成績紀錄 (W1 ~ 目前最新週次)：
        回傳:
        {
            "player_info": {
                "team_id": str,
                "my_nickname": str,
                "my_official": str,
                "date_str": str,
                "wlt": str,
                "rank": int | str | None,
            },
            "rows": [
                {
                    "week": int,
                    "opp_team_id": str,
                    "opp_nickname": str,
                    "opp_official": str,
                    "wins": int,
                    "losses": int,
                    "ties": int,
                    "result": "Win" | "Loss" | "Tie",
                    "score": str,
                    "is_live": bool,
                },
                ...
            ],
        }
        若找不到當季 weekly 對戰資料或找不到該玩家則回傳 None。
        """
        from src.services.fantasy_stat_toolkit import FantasyStatComparator

        if not league_id or not target_nickname:
            return None

        config = config or {}
        now_tw = now_tw or _get_now_tw()
        team_mapping = team_mapping if team_mapping is not None else self._load_team_mapping(league_id)
        comp = comparator or FantasyStatComparator()

        final_by_week, season_start_yahoo, season_end_yahoo, end_week, meta_obj, is_stale_meta = (
            self._collect_current_season_weekly_entries(
                league_id=league_id,
                config=config,
                meta=meta,
                now_tw=now_tw,
            )
        )

        preferred_tw_date = get_stats_rule_date(now_tw)
        live_weekly_data = self.load_local_weekly_data(
            league_id,
            preferred_tw_date=preferred_tw_date,
            now_tw=now_tw,
        )
        if live_weekly_data:
            w_date = str(live_weekly_data.get("date") or "")
            if season_start_yahoo and w_date and w_date < season_start_yahoo:
                live_weekly_data = None
            elif season_end_yahoo and w_date and w_date > season_end_yahoo:
                live_weekly_data = None

        week_payloads: dict[int, tuple[dict, str]] = {
            w: (entry.payload, entry.yahoo_date) for w, entry in final_by_week.items()
        }
        if live_weekly_data:
            live_w = self.resolve_week_number(league_id, live_weekly_data, config, meta=meta_obj)
            live_y_date = str(live_weekly_data.get("date") or "")
            if live_w not in week_payloads or (live_y_date and live_y_date >= week_payloads[live_w][1]):
                week_payloads[live_w] = (live_weekly_data, live_y_date)

        if not week_payloads:
            return None

        max_week = max(week_payloads.keys())
        latest_snap = self._load_valid_standings_snapshot(
            league_id=league_id,
            filename="latest_standings.json",
            season_start_yahoo=season_start_yahoo,
            team_mapping=team_mapping,
        )
        exact_max_snap = self._load_valid_standings_snapshot(
            league_id=league_id,
            filename=f"week_{max_week}_standings.json",
            season_start_yahoo=season_start_yahoo,
            team_mapping=team_mapping,
        )
        is_max_week_settled = bool(
            (exact_max_snap and int(exact_max_snap.get("completed_week") or 0) >= max_week)
            or (latest_snap and int(latest_snap.get("completed_week") or 0) >= max_week)
        )

        stat_categories = None if is_stale_meta else (meta_obj.get("stat_categories") or None)
        n_lower = target_nickname.strip().lower()

        target_tid: str | None = None
        my_nickname: str = target_nickname
        my_official: str = ""

        # 先從最新週往回找目標玩家的 team_id 與顯示名稱
        for w_num in sorted(week_payloads.keys(), reverse=True):
            payload, _ = week_payloads[w_num]
            for idx, t in enumerate(payload.get("team_stats") or [], 1):
                tid = str(t.get("team_id") or idx)
                raw_name = str(t.get("name") or f"Team {tid}")
                off_name = str(t.get("official_name") or raw_name)
                disp_name = str(team_mapping.get(tid, raw_name))
                cand_names = {disp_name.lower(), raw_name.lower(), off_name.lower()}
                if n_lower in cand_names:
                    target_tid = tid
                    my_nickname = disp_name
                    my_official = off_name
                    break
            if target_tid is not None:
                break

        if target_tid is None:
            for tid, mapped_name in team_mapping.items():
                if str(mapped_name).strip().lower() == n_lower:
                    target_tid = str(tid)
                    my_nickname = str(mapped_name)
                    break

        if target_tid is None:
            return None

        history_rows: list[dict] = []
        latest_yahoo_date = ""
        cum_w, cum_l, cum_t = 0, 0, 0

        for w_num in sorted(week_payloads.keys()):
            payload, y_date = week_payloads[w_num]
            if y_date and y_date >= latest_yahoo_date:
                latest_yahoo_date = y_date

            matchups = self.build_matchups_from_weekly_data(payload, team_mapping)
            my_team_obj = None
            opp_team_obj = None
            for m in matchups:
                t1 = m.get("team1") or {}
                t2 = m.get("team2") or {}
                if str(t1.get("team_id", "")) == target_tid:
                    my_team_obj = t1
                    opp_team_obj = t2
                    break
                if str(t2.get("team_id", "")) == target_tid:
                    my_team_obj = t2
                    opp_team_obj = t1
                    break

            if not my_team_obj or not opp_team_obj:
                continue

            if not my_official and my_team_obj.get("official_name"):
                my_official = str(my_team_obj["official_name"])

            comp_res = comp.compare_stats(
                my_team_obj.get("stats") or {},
                opp_team_obj.get("stats") or {},
                stat_categories=stat_categories,
            )
            wins = int(comp_res["wins"])
            losses = int(comp_res["losses"])
            ties = int(comp_res["ties"])
            cum_w += wins
            cum_l += losses
            cum_t += ties

            if wins > losses:
                result_str = "Win"
            elif wins < losses:
                result_str = "Loss"
            else:
                result_str = "Tie"

            score_str = f"{wins}:{losses}:{ties}" if ties > 0 else f"{wins}:{losses}"
            is_live_row = (w_num == max_week) and (not is_max_week_settled)

            history_rows.append({
                "week": int(w_num),
                "opp_team_id": str(opp_team_obj.get("team_id", "")),
                "opp_nickname": str(opp_team_obj.get("name") or ""),
                "opp_official": str(opp_team_obj.get("official_name") or ""),
                "wins": wins,
                "losses": losses,
                "ties": ties,
                "result": result_str,
                "score": score_str,
                "is_live": is_live_row,
            })

        if not history_rows:
            return None

        # 結合 load_standings_for_query 取得該玩家目前的累積總戰績與排名
        standings_rows, _, _, as_of_date, _ = self.load_standings_for_query(
            league_id=league_id,
            config=config,
            now_tw=now_tw,
            week_mode=None,
            week_num=None,
            team_mapping=team_mapping,
            meta=meta_obj,
            comparator=comp,
        )
        player_rank = None
        player_wlt = f"{cum_w}-{cum_l}-{cum_t}"
        if standings_rows:
            for sr in standings_rows:
                if str(sr.get("team_id", "")) == target_tid or str(sr.get("name", "")).lower() == my_nickname.lower():
                    player_rank = sr.get("rank")
                    player_wlt = str(sr.get("wlt") or player_wlt)
                    if not my_official and sr.get("official_name"):
                        my_official = str(sr["official_name"])
                    break

        display_date = as_of_date or ""
        if not display_date and latest_yahoo_date:
            try:
                display_date = _yahoo_date_to_tw_date(latest_yahoo_date)
            except Exception:
                display_date = latest_yahoo_date

        return {
            "player_info": {
                "team_id": target_tid,
                "my_nickname": my_nickname,
                "my_official": my_official or my_nickname,
                "date_str": display_date,
                "wlt": player_wlt,
                "rank": player_rank,
            },
            "rows": history_rows,
        }



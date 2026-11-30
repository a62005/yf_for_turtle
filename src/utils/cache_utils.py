import os
import json
from datetime import datetime
from filelock import FileLock
from src.utils import path_utils
from src.utils.path_utils import get_league_metadata_path, get_league_empty_records_path, parse_league_id

def _load_cache(file_path):
    if not os.path.exists(file_path):
        return {}
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}

def _save_cache(data, file_path):
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    temp_file = file_path + '.tmp'
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(temp_file, file_path)

def is_empty_data(key: str) -> bool:
    path = get_league_empty_records_path()
    cache = _load_cache(path)
    return cache.get(key, False)

def mark_empty_data(key: str):
    path = get_league_empty_records_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with FileLock(path + ".lock"):
        cache = _load_cache(path)
        cache[key] = True
        _save_cache(cache, path)

def save_league_metadata(data: dict, league_id: str = None):
    """Save league metadata with a timestamp."""
    path = get_league_metadata_path(league_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with FileLock(path + ".lock"):
        data["last_updated"] = datetime.now().isoformat()
        _save_cache(data, path)

def load_league_metadata(league_id: str = None) -> dict:
    """Load league metadata from cache."""
    return _load_cache(get_league_metadata_path(league_id))


def load_shared_sport_season_schedule(league_id: str = None) -> dict:
    """
    從同運動項目 (如 data/league/nba/) 尋找最新當季已同步過的完整賽季週次表 (week_dates / date_to_week)。
    因為相同運動的所有聯盟在 Yahoo 上的週次起訖日完全一致，只要任一聯盟同步過即可跨聯盟直接共用，不需重複向 Yahoo 抓取。
    """
    sport, _ = parse_league_id(league_id)
    sport_dir = os.path.join(path_utils.DATA_DIR, "league", sport)
    if not os.path.exists(sport_dir):
        return {}

    best_sched = {}
    best_max_date = ""
    best_count = 0

    # 1. 先檢查運動項目層級的共用快取 data/league/<sport>/season_schedule.json
    shared_path = os.path.join(sport_dir, "season_schedule.json")
    candidates = [shared_path]
    try:
        for name in os.listdir(sport_dir):
            sub_meta = os.path.join(sport_dir, name, "metadata.json")
            if os.path.isfile(sub_meta):
                candidates.append(sub_meta)
    except OSError:
        pass

    for c_path in candidates:
        data = _load_cache(c_path)
        if not isinstance(data, dict):
            continue
        d2w = data.get("date_to_week")
        w_dates = data.get("week_dates")
        if not isinstance(d2w, dict) or not d2w or not isinstance(w_dates, dict) or not w_dates:
            continue
        max_d = max(str(k) for k in d2w.keys())
        cnt = len(d2w)
        if (max_d[:4], cnt, max_d) > (best_max_date[:4] if best_max_date else "", best_count, best_max_date):
            best_max_date = max_d
            best_count = cnt
            best_sched = {
                "sport": sport,
                "season": data.get("season") or min(str(k) for k in d2w.keys())[:4],
                "start_date": data.get("start_date") or min(str(k) for k in d2w.keys()),
                "end_date": data.get("end_date") or max_d,
                "end_week": data.get("end_week") or max(int(v) for v in d2w.values() if str(v).isdigit()),
                "week_dates": dict(w_dates),
                "date_to_week": dict(d2w),
            }

    return best_sched


def propagate_sport_season_schedule(league_id: str, schedule_meta: dict) -> None:
    """
    將單一聯盟抓到的當季週次表 (week_dates / date_to_week) 同步寫入同運動項目的共用快取與所有已存在的同運動聯盟 metadata.json。
    確保相同運動的所有聯盟一致且免重複抓取。
    """
    if not isinstance(schedule_meta, dict):
        return
    d2w = schedule_meta.get("date_to_week")
    w_dates = schedule_meta.get("week_dates")
    if not isinstance(d2w, dict) or not d2w or not isinstance(w_dates, dict) or not w_dates:
        return

    sport, _ = parse_league_id(league_id)
    sport_dir = os.path.join(path_utils.DATA_DIR, "league", sport)
    os.makedirs(sport_dir, exist_ok=True)

    shared_payload = {
        "sport": sport,
        "season": schedule_meta.get("season"),
        "start_date": schedule_meta.get("start_date"),
        "end_date": schedule_meta.get("end_date"),
        "end_week": schedule_meta.get("end_week"),
        "week_dates": w_dates,
        "date_to_week": d2w,
        "last_updated": datetime.now().isoformat(),
    }
    shared_path = os.path.join(sport_dir, "season_schedule.json")
    try:
        with FileLock(shared_path + ".lock"):
            _save_cache(shared_payload, shared_path)
    except Exception:
        pass

    # 同步更新同運動底下所有現有聯盟的 metadata.json（保留各聯盟自己的 name 與 stat_categories）
    new_start = str(schedule_meta.get("start_date") or "")
    try:
        for name in os.listdir(sport_dir):
            sub_dir = os.path.join(sport_dir, name)
            if not os.path.isdir(sub_dir) or name in ("default",):
                continue
            sub_lid = f"{sport}.l.{name}"
            if sub_lid == league_id:
                continue
            sub_meta_path = os.path.join(sub_dir, "metadata.json")
            if not os.path.exists(sub_meta_path):
                continue
            try:
                existing = _load_cache(sub_meta_path)
                if not isinstance(existing, dict):
                    continue
                old_end = str(existing.get("end_date") or "")
                old_d2w = existing.get("date_to_week") or {}
                if not old_d2w or (new_start and old_end and new_start > old_end) or len(d2w) > len(old_d2w):
                    existing["season"] = schedule_meta.get("season")
                    existing["start_date"] = schedule_meta.get("start_date")
                    if schedule_meta.get("end_date"):
                        existing["end_date"] = schedule_meta.get("end_date")
                    if schedule_meta.get("end_week"):
                        existing["end_week"] = schedule_meta.get("end_week")
                    existing["week_dates"] = dict(w_dates)
                    existing["date_to_week"] = dict(d2w)
                    existing["sport"] = sport
                    save_league_metadata(existing, sub_lid)
            except Exception:
                continue
    except OSError:
        pass

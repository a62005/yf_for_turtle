import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Literal


@dataclass(frozen=True)
class TemporalSpec:
    dimension: Literal["default", "day", "week"] = "default"
    mode: Literal[
        "default",
        "day_offset",
        "specific_date",
        "week_offset",
        "specific_week",
    ] = "default"
    day_offset: int | None = None
    specific_date: str | None = None
    week_offset: int | None = None
    specific_week: int | None = None
    raw_token: str = ""

    def to_weekly_query_params(self) -> tuple[str | None, int | None, int | None]:
        """
        將 TemporalSpec 轉換為週查詢參數 (week_mode, week_num, week_offset)。
        - week_mode: None (當週預設) | "last_week" (上週) | "week_offset" (前N週) | "specific_week" (W<n>)
        """
        if self.mode == "specific_week":
            return "specific_week", int(self.specific_week), None
        if self.mode == "week_offset":
            offset = int(self.week_offset or 0)
            if offset == -1:
                return "last_week", -1, offset
            if offset < -1:
                return "week_offset", offset, offset
            return None, None, offset
        return None, None, None

    def to_stats_command_tuple(self) -> tuple[str | None, str | int | None]:
        """
        將 TemporalSpec 轉換為 StatsHandler 使用的 (cmd_type, arg) tuple。
        """
        if self.dimension == "default":
            return "combined", None
        if self.mode == "day_offset":
            if self.day_offset == 0:
                return "combined", None
            if self.day_offset == -1:
                return "yesterday", None
            return "day_offset", int(self.day_offset)
        if self.mode == "specific_date":
            return "specific_date", self.specific_date
        if self.mode == "week_offset":
            if self.week_offset == 0:
                return "combined", None
            if self.week_offset == -1:
                return "last_week", None
            return "week_offset", int(self.week_offset)
        if self.mode == "specific_week":
            return "specific_week", int(self.specific_week)
        return None, None


@dataclass(frozen=True)
class ParsedCommandQuery:
    is_valid: bool
    command: str | None = None
    target_name: str | None = None
    temporal: TemporalSpec = TemporalSpec()


_CHINESE_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "兩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


class CommandTemporalParser:
    """
    統一指令時間維度解析器 (CommandTemporalParser)：
    集中負責解析 `#戰績`、`#對戰`、`#比分`、`#玩家`、`#積分` 五大查詢指令中的：
    - 核心功能詞 (`command`)
    - 時間維度規格 (`temporal: TemporalSpec`)
    - 目標聯賽玩家暱稱 (`target_name`)
    """

    SUPPORTED_COMMANDS = ("戰績", "對戰", "比分", "玩家", "積分")

    _TEMPORAL_TOKEN_PATTERN = re.compile(
        r"""
        (?P<full_date_sep>\d{4}[-/]\d{1,2}[-/]\d{1,2})
        | (?P<full_date_8>(?<!\d)\d{8}(?!\d))
        | (?P<md_sep>(?<!\d)\d{1,2}[-/]\d{1,2}(?!\d))
        | (?P<md_cn>(?<!\d)\d{1,2}月\d{1,2}[日號])
        | (?P<rel_week_cur>(?:本|這)(?:週|周|禮拜|星期))
        | (?P<rel_week_up>上+(?:週|周|禮拜|星期))
        | (?P<rel_week_prev>(?:前|上)(?P<rw_prev_num>\d+|[一二兩三四五六七八九十廿]+)(?:個)?(?:週|周|禮拜|星期))
        | (?P<rel_week_ago>(?P<rw_ago_num>\d+|[一二兩三四五六七八九十廿]+)(?:個)?(?:週|周|禮拜|星期)前)
        | (?P<spec_week_cn>第\s*(?P<sw_cn_num>\d+|[一二兩三四五六七八九十廿]+)\s*(?:週|周|禮拜|星期))
        | (?P<spec_week_en>(?<![A-Za-z0-9])(?:week\s*(?P<sw_week_num>\d+)|wk\s*(?P<sw_wk_num>\d+)|w(?P<sw_w_num>\d+))(?![A-Za-z0-9]))
        | (?P<rel_day_fixed>今天|今日|今晚|昨天|昨日|昨晚|大前天|大前日|前天|前日)
        | (?P<rel_day_prev>前(?P<rd_prev_num>\d+|[一二兩三四五六七八九十廿]+)(?:天|日))
        | (?P<rel_day_ago>(?P<rd_ago_num>\d+|[一二兩三四五六七八九十廿]+)(?:天|日)前)
        """,
        re.IGNORECASE | re.VERBOSE,
    )

    @staticmethod
    def parse_chinese_or_arabic_int(raw: str) -> int | None:
        s = (raw or "").strip()
        if not s:
            return None
        if s.isdigit():
            val = int(s)
            return val if val >= 0 else None

        if s == "十":
            return 10
        if s == "廿":
            return 20
        if s.startswith("廿"):
            rem = _CHINESE_DIGITS.get(s[1:])
            return (20 + rem) if rem is not None else None
        if "十" in s:
            parts = s.split("十")
            if len(parts) != 2:
                return None
            tens_str, ones_str = parts
            if tens_str == "":
                tens = 1
            else:
                tens = _CHINESE_DIGITS.get(tens_str)
                if tens is None or tens <= 0:
                    return None
            if ones_str == "":
                ones = 0
            else:
                ones = _CHINESE_DIGITS.get(ones_str)
                if ones is None:
                    return None
            return tens * 10 + ones

        if len(s) == 1 and s in _CHINESE_DIGITS:
            return _CHINESE_DIGITS[s]

        digits = []
        for ch in s:
            if ch not in _CHINESE_DIGITS:
                return None
            digits.append(str(_CHINESE_DIGITS[ch]))
        return int("".join(digits)) if digits else None

    @staticmethod
    def _validate_ymd(year: int, month: int, day: int) -> str | None:
        try:
            dt = datetime(year, month, day)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            return None

    @staticmethod
    def _validate_md(month: int, day: int) -> str | None:
        # Use leap year 2024 or 2028 so 02/29 is syntactically valid at parse stage,
        # while 02/30, 13/40, 00/10 etc. are rejected immediately.
        try:
            datetime(2024, month, day)
            return f"{month:02d}-{day:02d}"
        except ValueError:
            return None

    def _build_temporal_spec_from_match(self, m: re.Match) -> TemporalSpec | None:
        raw_token = m.group(0)
        gd = m.groupdict()

        if gd.get("full_date_sep"):
            parts = re.split(r"[-/]", gd["full_date_sep"])
            ymd = self._validate_ymd(int(parts[0]), int(parts[1]), int(parts[2]))
            if not ymd:
                return None
            return TemporalSpec(
                dimension="day",
                mode="specific_date",
                specific_date=ymd,
                raw_token=raw_token,
            )

        if gd.get("full_date_8"):
            s = gd["full_date_8"]
            ymd = self._validate_ymd(int(s[:4]), int(s[4:6]), int(s[6:8]))
            if not ymd:
                return None
            return TemporalSpec(
                dimension="day",
                mode="specific_date",
                specific_date=ymd,
                raw_token=raw_token,
            )

        if gd.get("md_sep"):
            parts = re.split(r"[-/]", gd["md_sep"])
            md = self._validate_md(int(parts[0]), int(parts[1]))
            if not md:
                return None
            return TemporalSpec(
                dimension="day",
                mode="specific_date",
                specific_date=md,
                raw_token=raw_token,
            )

        if gd.get("md_cn"):
            m_cn = re.match(r"^(\d{1,2})月(\d{1,2})[日號]$", gd["md_cn"])
            if not m_cn:
                return None
            md = self._validate_md(int(m_cn.group(1)), int(m_cn.group(2)))
            if not md:
                return None
            return TemporalSpec(
                dimension="day",
                mode="specific_date",
                specific_date=md,
                raw_token=raw_token,
            )

        if gd.get("rel_week_cur"):
            return TemporalSpec(
                dimension="week",
                mode="week_offset",
                week_offset=0,
                raw_token=raw_token,
            )

        if gd.get("rel_week_up"):
            token = gd["rel_week_up"]
            up_count = 0
            for ch in token:
                if ch == "上":
                    up_count += 1
                else:
                    break
            if up_count < 1:
                return None
            return TemporalSpec(
                dimension="week",
                mode="week_offset",
                week_offset=-up_count,
                raw_token=raw_token,
            )

        if gd.get("rel_week_prev"):
            n = self.parse_chinese_or_arabic_int(gd.get("rw_prev_num") or "")
            if n is None or n < 1:
                return None
            return TemporalSpec(
                dimension="week",
                mode="week_offset",
                week_offset=-n,
                raw_token=raw_token,
            )

        if gd.get("rel_week_ago"):
            n = self.parse_chinese_or_arabic_int(gd.get("rw_ago_num") or "")
            if n is None or n < 1:
                return None
            return TemporalSpec(
                dimension="week",
                mode="week_offset",
                week_offset=-n,
                raw_token=raw_token,
            )

        if gd.get("spec_week_cn"):
            n = self.parse_chinese_or_arabic_int(gd.get("sw_cn_num") or "")
            if n is None or n < 1:
                return None
            return TemporalSpec(
                dimension="week",
                mode="specific_week",
                specific_week=n,
                raw_token=raw_token,
            )

        if gd.get("spec_week_en"):
            num_str = gd.get("sw_week_num") or gd.get("sw_wk_num") or gd.get("sw_w_num")
            if not num_str or not num_str.isdigit():
                return None
            n = int(num_str)
            if n < 1:
                return None
            return TemporalSpec(
                dimension="week",
                mode="specific_week",
                specific_week=n,
                raw_token=raw_token,
            )

        if gd.get("rel_day_fixed"):
            tok = gd["rel_day_fixed"]
            if tok in ("今天", "今日", "今晚"):
                offset = 0
            elif tok in ("昨天", "昨日", "昨晚"):
                offset = -1
            elif tok in ("前天", "前日"):
                offset = -2
            elif tok in ("大前天", "大前日"):
                offset = -3
            else:
                return None
            return TemporalSpec(
                dimension="day",
                mode="day_offset",
                day_offset=offset,
                raw_token=raw_token,
            )

        if gd.get("rel_day_prev"):
            n = self.parse_chinese_or_arabic_int(gd.get("rd_prev_num") or "")
            if n is None or n < 1:
                return None
            return TemporalSpec(
                dimension="day",
                mode="day_offset",
                day_offset=-n,
                raw_token=raw_token,
            )

        if gd.get("rel_day_ago"):
            n = self.parse_chinese_or_arabic_int(gd.get("rd_ago_num") or "")
            if n is None or n < 1:
                return None
            return TemporalSpec(
                dimension="day",
                mode="day_offset",
                day_offset=-n,
                raw_token=raw_token,
            )

        return None

    def _extract_temporal_tokens(self, segment: str) -> tuple[list[TemporalSpec], str, bool]:
        """
        從片段中提取所有時間詞。
        回傳: (specs, remaining_text, has_invalid_date_token)
        """
        text = (segment or "").strip()
        if not text:
            return [], "", False

        specs: list[TemporalSpec] = []
        spans: list[tuple[int, int]] = []
        has_invalid = False

        for m in self._TEMPORAL_TOKEN_PATTERN.finditer(text):
            spec = self._build_temporal_spec_from_match(m)
            if spec is None:
                has_invalid = True
                return [], text, True
            specs.append(spec)
            spans.append(m.span())

        if not spans:
            return [], text, has_invalid

        pieces = []
        last_idx = 0
        for start, end in spans:
            pieces.append(text[last_idx:start])
            last_idx = end
        pieces.append(text[last_idx:])
        remaining = " ".join("".join(pieces).split()).strip()
        return specs, remaining, False

    def contains_temporal_or_invalid_date(self, text: str) -> bool:
        """
        檢查字串中是否包含任何合法時間詞或格式類似日期/時間但無效的 token。
        供 LivePlayerHandler 等明確不支援歷史時間查詢的處理器攔截時間詞。
        """
        specs, _, has_invalid = self._extract_temporal_tokens(text)
        return bool(specs) or has_invalid

    def has_temporal_token(self, text: str) -> bool:
        """contains_temporal_or_invalid_date 的別名。"""
        return self.contains_temporal_or_invalid_date(text)

    def parse(
        self,
        user_text: str,
        expected_command: str | None = None,
        nickname_validator: Callable[[str], bool] | None = None,
    ) -> ParsedCommandQuery:
        if not isinstance(user_text, str):
            return ParsedCommandQuery(is_valid=False)

        text = user_text.strip()
        if not text.startswith("#"):
            return ParsedCommandQuery(is_valid=False)

        body = text[1:].strip()
        if not body:
            return ParsedCommandQuery(is_valid=False)

        commands_to_try = (
            (expected_command,)
            if expected_command in self.SUPPORTED_COMMANDS
            else self.SUPPORTED_COMMANDS
        )

        matched_invalid_cmd: str | None = None

        for cmd in commands_to_try:
            start = 0
            while (idx := body.find(cmd, start)) != -1:
                start = idx + 1
                prefix = body[:idx].strip()
                suffix = body[idx + len(cmd) :].strip()

                # 1. 若有前置片段，前置片段必須完整解析為「單一合法時間詞」且無任何殘留文字
                prefix_specs: list[TemporalSpec] = []
                if prefix:
                    p_specs, p_rem, p_invalid = self._extract_temporal_tokens(prefix)
                    if p_invalid or len(p_specs) != 1 or p_rem != "":
                        continue
                    prefix_specs = p_specs

                # 2. 針對 #對戰 / #比分 / #玩家 / #積分：若無前置時間詞，且後置字串整體直接命中合法玩家暱稱，優先視為該玩家之預設當前查詢
                if (
                    cmd in ("對戰", "比分", "玩家", "積分")
                    and not prefix_specs
                    and suffix
                    and nickname_validator is not None
                    and nickname_validator(suffix)
                ):
                    return ParsedCommandQuery(
                        is_valid=True,
                        command=cmd,
                        target_name=suffix,
                        temporal=TemporalSpec(),
                    )

                # 3. 解析後置片段中的時間詞
                s_specs, s_rem, s_invalid = self._extract_temporal_tokens(suffix)
                if s_invalid:
                    matched_invalid_cmd = cmd
                    continue

                all_specs = prefix_specs + s_specs
                if len(all_specs) > 1:
                    # 單一指令包含兩個以上時間條件 -> 判定為衝突不合規
                    matched_invalid_cmd = cmd
                    continue

                temporal = all_specs[0] if all_specs else TemporalSpec()

                # 4. 依各指令領域規則驗證維度與 target_name
                if cmd == "戰績":
                    if s_rem != "":
                        matched_invalid_cmd = cmd
                        continue
                    return ParsedCommandQuery(
                        is_valid=True,
                        command="戰績",
                        target_name=None,
                        temporal=temporal,
                    )

                if cmd == "積分":
                    if temporal.dimension == "day":
                        matched_invalid_cmd = cmd
                        continue
                    if s_rem != "":
                        if temporal.dimension != "default":
                            # 個人逐週積分戰績不支援搭配時間詞（如 #上週積分 小謝 或 #積分 小謝 W3）
                            matched_invalid_cmd = cmd
                            continue
                        if nickname_validator is None or not nickname_validator(s_rem):
                            matched_invalid_cmd = cmd
                            continue
                        return ParsedCommandQuery(
                            is_valid=True,
                            command="積分",
                            target_name=s_rem,
                            temporal=TemporalSpec(),
                        )
                    return ParsedCommandQuery(
                        is_valid=True,
                        command="積分",
                        target_name=None,
                        temporal=temporal,
                    )

                if cmd in ("對戰", "比分"):
                    if temporal.dimension == "day":
                        matched_invalid_cmd = cmd
                        continue

                # 針對 對戰 / 比分 / 玩家：
                if temporal.dimension == "default":
                    # 無任何時間詞
                    if not s_rem:
                        return ParsedCommandQuery(
                            is_valid=True,
                            command=cmd,
                            target_name=None,
                            temporal=TemporalSpec(),
                        )
                    if nickname_validator is not None and not nickname_validator(s_rem):
                        matched_invalid_cmd = cmd
                        continue
                    return ParsedCommandQuery(
                        is_valid=True,
                        command=cmd,
                        target_name=s_rem,
                        temporal=TemporalSpec(),
                    )
                else:
                    # 明確帶有時間詞 -> 必須帶有合法的聯賽玩家暱稱
                    if not s_rem:
                        matched_invalid_cmd = cmd
                        continue
                    if nickname_validator is not None and not nickname_validator(s_rem):
                        matched_invalid_cmd = cmd
                        continue
                    return ParsedCommandQuery(
                        is_valid=True,
                        command=cmd,
                        target_name=s_rem,
                        temporal=temporal,
                    )

        return ParsedCommandQuery(is_valid=False, command=matched_invalid_cmd)

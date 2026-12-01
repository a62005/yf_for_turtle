"""Flex Message Builder for LINE.

Provides templates for generating structured Flex Messages.
"""

def create_bubble(body_contents: list) -> dict:
    """Wrap body contents into a Flex Bubble.

    Args:
        body_contents: A list of LINE Flex component dicts.

    Returns:
        dict: Flex bubble dictionary.
    """
    return {
        "type": "bubble",
        "body": {
            "type": "box",
            "layout": "vertical",
            "spacing": "md",
            "contents": body_contents
        }
    }


def create_header(title: str, subtitle: str | None = None) -> dict:
    """Create a header box for Flex Messages.

    Args:
        title: Title of the card.
        subtitle: Optional subtitle (str).

    Returns:
        dict: Flex box component.
    """
    header_contents = [
        {
            "type": "text",
            "text": title,
            "weight": "bold",
            "size": "xl",
            "color": "#111111"
        }
    ]
    if subtitle:
        header_contents.append({
            "type": "text",
            "text": subtitle,
            "size": "sm",
            "color": "#555555"
        })
    return {
        "type": "box",
        "layout": "vertical",
        "spacing": "xs",
        "contents": header_contents
    }


def create_separator(color: str = "#EAEAEA") -> dict:
    """Create a refined separator.

    Args:
        color: Hex color string.

    Returns:
        dict: Flex separator component.
    """
    return {
        "type": "separator",
        "color": color
    }


_create_bubble = create_bubble
_create_header = create_header
_create_separator = create_separator


def get_status_color(status: str) -> str:
    """Get hex color code for player injury status.

    Args:
        status: Status code (e.g. "O", "DTD", "GTD", "Q", "D", "P").

    Returns:
        str: Hex color code.
    """
    if not status:
        return "#7F8C8D"
    status_upper = status.upper().strip()
    if status_upper in ("O", "INJ", "OUT", "IL", "IL+", "DL", "DL+"):
        return "#922B21"
    elif status_upper in ("DOUBTFUL", "DOU", "D"):
        return "#D35400"
    elif status_upper in ("QUESTIONABLE", "QUE", "DTD", "Q"):
        return "#E67E22"
    elif status_upper in ("PROBABLE", "PRO", "GTD", "P"):
        return "#F1C40F"
    else:
        return "#7F8C8D"


def build_stats_list_card(title: str, subtitle: str = None, sections: list = None) -> dict:
    """Build a clean stats list card.

    Args:
        title: Main title of the card.
        subtitle: Subtitle.
        sections: List of sections in the following format:
            [
                {
                    "header": "2026-06-24",  # Optional section header
                    "rows": [
                        ("FGM/A", "5/10"),
                        ("FG%", "50.0%"),
                        ...
                    ]
                }
            ]

    Returns:
        dict: LINE Flex bubble message.
    """
    body_contents = []
    body_contents.append(_create_header(title, subtitle))

    if sections:
        for i, sec in enumerate(sections):
            if i > 0:
                body_contents.append(_create_separator())
            section_contents = []
            sec_header = sec.get("header")
            if sec_header:
                section_contents.append({
                    "type": "text",
                    "text": sec_header,
                    "weight": "bold",
                    "size": "md",
                    "color": "#111111"
                })

            rows_contents = []
            for label, val in sec.get("rows", []):
                rows_contents.append({
                    "type": "box",
                    "layout": "horizontal",
                    "contents": [
                        {
                            "type": "text",
                            "text": label,
                            "size": "sm",
                            "color": "#666666",
                            "flex": 5
                        },
                        {
                            "type": "text",
                            "text": str(val),
                            "size": "sm",
                            "weight": "bold",
                            "color": "#111111",
                            "align": "end",
                            "flex": 5
                        }
                    ]
                })

            section_contents.append({
                "type": "box",
                "layout": "vertical",
                "spacing": "xs",
                "contents": rows_contents
            })

            body_contents.append({
                "type": "box",
                "layout": "vertical",
                "spacing": "sm",
                "contents": section_contents
            })

    return _create_bubble(body_contents)



def _build_comparison_row_box(row: list | tuple) -> dict:
    """Helper to build a single comparison row box.

    Args:
        row: A tuple or list containing comparison data:
            (metric_name, my_val, opp_val, status, is_aux, ...)

    Returns:
        dict: Flex box component.
    """
    metric_name = row[0]
    my_val = row[1]
    opp_val = row[2]
    status = row[3] if len(row) > 3 else None
    is_aux = row[4] if len(row) > 4 else False

    # Translate metric ST -> STL
    if metric_name == "ST":
        metric_name = "STL"

    if is_aux:
        left_style = {"size": "xs", "weight": "regular", "color": "#777777"}
        right_style = {"size": "xs", "weight": "regular", "color": "#777777"}
        center_style = {"size": "xs", "weight": "bold", "color": "#999999"}
    else:
        center_style = {"size": "sm", "weight": "bold", "color": "#333333"}
        if status == "my_win":
            left_style = {"size": "16px", "weight": "bold", "color": "#111111"}
            right_style = {"size": "14px", "weight": "regular", "color": "#aaaaaa"}
        elif status == "opp_win":
            left_style = {"size": "14px", "weight": "regular", "color": "#aaaaaa"}
            right_style = {"size": "16px", "weight": "bold", "color": "#111111"}
        else:
            left_style = {"size": "14px", "weight": "regular", "color": "#555555"}
            right_style = {"size": "14px", "weight": "regular", "color": "#555555"}

    return {
        "type": "box",
        "layout": "horizontal",
        "alignItems": "center",
        "contents": [
            {
                "type": "text",
                "text": str(my_val),
                "size": left_style.get("size", "sm"),
                "weight": left_style.get("weight", "regular"),
                "color": left_style.get("color", "#111111"),
                "flex": 4
            },
            {
                "type": "text",
                "text": metric_name,
                "size": center_style.get("size", "sm"),
                "weight": center_style.get("weight", "regular"),
                "color": center_style.get("color", "#333333"),
                "align": "center",
                "flex": 3
            },
            {
                "type": "text",
                "text": str(opp_val),
                "size": right_style.get("size", "sm"),
                "weight": right_style.get("weight", "regular"),
                "color": right_style.get("color", "#111111"),
                "align": "end",
                "flex": 4
            }
        ]
    }


def build_matchup_comparison_card(title: str, subtitle: dict | str = None, comparison_rows: list = None, is_mlb: bool = False) -> dict:
    """Build a matchup comparison card.

    Args:
        title: E.g. "WEEK 6 MATCHUP"
        subtitle: Dict containing nickname, official name and score, or str.
        comparison_rows: List of comparison tuples/lists:
            [
                (metric_name, my_val, opp_val, status, is_aux, is_pitcher)
            ]
        is_mlb: Whether it's an MLB matchup with pitcher/hitter separation.

    Returns:
        dict: LINE Flex bubble message.
    """
    body_contents = []

    if isinstance(subtitle, dict):
        # 週次標題 (E.g. WEEK 6 MATCHUP)
        body_contents.append({
            "type": "text",
            "text": title,
            "weight": "bold",
            "size": "xxs",
            "color": "#cccccc",
            "align": "center",
            "margin": "xs"
        })
        # 第一層：玩家中文暱稱 VS
        body_contents.append({
            "type": "box",
            "layout": "horizontal",
            "contents": [
                {"type": "text", "text": subtitle.get("my_nickname", ""), "weight": "bold", "size": "xl", "color": "#111111", "flex": 4},
                {"type": "text", "text": "VS", "align": "center", "weight": "bold", "size": "sm", "color": "#aaaaaa", "flex": 2},
                {"type": "text", "text": subtitle.get("opp_nickname", ""), "weight": "bold", "size": "xl", "color": "#111111", "align": "end", "flex": 4}
            ]
        })
        # 第二層：Fantasy 官方隊名
        body_contents.append({
            "type": "box",
            "layout": "horizontal",
            "contents": [
                {"type": "text", "text": subtitle.get("my_official", ""), "size": "xxs", "color": "#999999", "flex": 5},
                {"type": "text", "text": " ", "size": "xxs", "flex": 1},
                {"type": "text", "text": subtitle.get("opp_official", ""), "size": "xxs", "color": "#999999", "align": "end", "flex": 5}
            ]
        })
        # 第三層：即時比分對決
        wins_val = subtitle.get("wins", 0)
        losses_val = subtitle.get("losses", 0)
        try:
            w_f = float(wins_val)
            l_f = float(losses_val)
        except (ValueError, TypeError):
            w_f = 0.0
            l_f = 0.0

        if w_f > l_f:
            my_score_style = {"size": "20px", "weight": "bold", "color": "#111111"}
            opp_score_style = {"size": "18px", "weight": "regular", "color": "#aaaaaa"}
        elif w_f < l_f:
            my_score_style = {"size": "18px", "weight": "regular", "color": "#aaaaaa"}
            opp_score_style = {"size": "20px", "weight": "bold", "color": "#111111"}
        else:
            my_score_style = {"size": "20px", "weight": "bold", "color": "#111111"}
            opp_score_style = {"size": "20px", "weight": "bold", "color": "#111111"}

        body_contents.append({
            "type": "box",
            "layout": "horizontal",
            "contents": [
                {"type": "text", "text": str(wins_val), "align": "end", "weight": my_score_style["weight"], "size": my_score_style["size"], "color": my_score_style["color"], "flex": 4},
                {"type": "text", "text": ":", "align": "center", "weight": "bold", "size": "md", "color": "#cccccc", "flex": 2},
                {"type": "text", "text": str(losses_val), "align": "start", "weight": opp_score_style["weight"], "size": opp_score_style["size"], "color": opp_score_style["color"], "flex": 4}
            ]
        })
    else:
        body_contents.append(_create_header(title, subtitle))

    if comparison_rows:
        if is_mlb:
            hitter_rows = []
            pitcher_rows = []
            for row in comparison_rows:
                # 6th item in the row tuple: is_pitcher (row[5])
                is_pitcher = row[5] if len(row) > 5 else False
                if is_pitcher:
                    pitcher_rows.append(row)
                else:
                    hitter_rows.append(row)

            hitter_boxes = [_build_comparison_row_box(row) for row in hitter_rows]
            pitcher_boxes = [_build_comparison_row_box(row) for row in pitcher_rows]

            if hitter_boxes:
                body_contents.append({
                    "type": "box",
                    "layout": "vertical",
                    "spacing": "sm",
                    "contents": hitter_boxes
                })
            if hitter_boxes and pitcher_boxes:
                body_contents.append(_create_separator())
            if pitcher_boxes:
                body_contents.append({
                    "type": "box",
                    "layout": "vertical",
                    "spacing": "sm",
                    "contents": pitcher_boxes
                })
        else:
            rows_boxes = [_build_comparison_row_box(row) for row in comparison_rows]
            body_contents.append({
                "type": "box",
                "layout": "vertical",
                "spacing": "sm",
                "contents": rows_boxes
            })

    return _create_bubble(body_contents)


def get_roster_slot_style(roster_slot: str) -> tuple[str, str, str]:
    """Get (backgroundColor, borderColor, textColor) for a fantasy roster slot pill."""
    slot_upper = str(roster_slot or "").upper().strip()
    if slot_upper in ("IL", "IL+", "IR", "IR+", "DL", "DL+", "NA"):
        return "#EBF5FB", "#AED6F1", "#2980B9"
    if slot_upper in ("BN", "BENCH"):
        return "#F4F6F6", "#D5DBDB", "#566573"
    return "#FDEDEC", "#F5B7B1", "#C0392B"


def build_status_badge_list_card(
    title: str,
    subtitle: str = None,
    items: list = None,
    empty_msg: str = "🟢 目前全隊球員皆健康！",
    top_tag: str | None = None,
    date_str: str | None = None,
) -> dict:
    """Build a card displaying status badges for team members.

    Args:
        title: Main title.
        subtitle: Subtitle.
        items: List of tuples or dicts representing player status:
            Tuple: (name, injury_detail, status_code, status_color[, roster_slot[, return_date]])
            Dict: {"name", "injury", "status", "color", "roster_slot", "return_date"}
        empty_msg: Message to display if there are no items.
        top_tag: Optional centered top tag (e.g. "INJURY REPORT").
        date_str: Optional query date aligned to the bottom-right of the title (e.g. "2026-12-01").

    Returns:
        dict: LINE Flex bubble message.
    """
    body_contents = []
    if top_tag:
        body_contents.append(
            {
                "type": "text",
                "text": str(top_tag),
                "weight": "bold",
                "size": "xxs",
                "color": "#cccccc",
                "align": "center",
                "margin": "xs",
            }
        )

    resolved_date = str(date_str or "").strip()
    if resolved_date:
        header_contents = [
            {
                "type": "box",
                "layout": "horizontal",
                "alignItems": "flex-end",
                "contents": [
                    {
                        "type": "text",
                        "text": title,
                        "weight": "bold",
                        "size": "xl",
                        "color": "#111111",
                        "flex": 1,
                    },
                    {
                        "type": "text",
                        "text": resolved_date,
                        "size": "xs",
                        "weight": "bold",
                        "color": "#888888",
                        "align": "end",
                        "flex": 0,
                    },
                ],
            }
        ]
        if subtitle:
            header_contents.append(
                {
                    "type": "text",
                    "text": subtitle,
                    "size": "xs",
                    "color": "#888888",
                }
            )
        body_contents.append(
            {
                "type": "box",
                "layout": "vertical",
                "spacing": "xs",
                "contents": header_contents,
            }
        )
        body_contents.append(_create_separator())
    else:
        body_contents.append(_create_header(title, subtitle))
        if top_tag:
            body_contents.append(_create_separator())

    if not items:
        body_contents.append({
            "type": "box",
            "layout": "vertical",
            "paddingAll": "lg",
            "contents": [
                {
                    "type": "text",
                    "text": empty_msg,
                    "color": "#27AE60",
                    "weight": "bold",
                    "size": "md",
                    "align": "center"
                }
            ]
        })
    else:
        rows_contents = []
        for item in items:
            if isinstance(item, dict):
                name = item.get("name", "")
                injury = item.get("injury")
                status_code = item.get("status", "")
                badge_color = item.get("color", "#7F8C8D")
                roster_slot = str(item.get("roster_slot") or "").strip()
                return_date = str(item.get("return_date") or "").strip()
            else:
                name = item[0]
                injury = item[1] if len(item) > 1 else None
                status_code = item[2] if len(item) > 2 else ""
                badge_color = item[3] if len(item) > 3 else "#7F8C8D"
                roster_slot = str(item[4] or "").strip() if len(item) > 4 else ""
                return_date = str(item[5] or "").strip() if len(item) > 5 else ""

            left_text = name
            if injury:
                left_text = f"{name} - {injury}"

            if roster_slot or return_date:
                sub_meta_contents = []
                if roster_slot:
                    slot_bg, slot_border, slot_color = get_roster_slot_style(roster_slot)
                    sub_meta_contents.append(
                        {
                            "type": "box",
                            "layout": "vertical",
                            "backgroundColor": slot_bg,
                            "borderColor": slot_border,
                            "borderWidth": "1px",
                            "cornerRadius": "4px",
                            "paddingStart": "6px",
                            "paddingEnd": "6px",
                            "paddingTop": "1px",
                            "paddingBottom": "1px",
                            "flex": 0,
                            "contents": [
                                {
                                    "type": "text",
                                    "text": roster_slot,
                                    "size": "xxs",
                                    "weight": "bold",
                                    "color": slot_color,
                                }
                            ],
                        }
                    )
                if return_date:
                    ret_lower = return_date.lower()
                    if ret_lower.startswith("out for season") or ret_lower.startswith("eta:"):
                        return_display = return_date
                    else:
                        return_display = f"ETA: {return_date}"
                    sub_meta_contents.append(
                        {
                            "type": "text",
                            "text": return_display,
                            "size": "xxs",
                            "color": "#888888",
                            "flex": 1,
                        }
                    )

                left_node = {
                    "type": "box",
                    "layout": "vertical",
                    "spacing": "xs",
                    "flex": 8,
                    "contents": [
                        {
                            "type": "text",
                            "text": left_text,
                            "size": "sm",
                            "color": "#333333",
                        },
                        {
                            "type": "box",
                            "layout": "horizontal",
                            "alignItems": "center",
                            "spacing": "sm",
                            "contents": sub_meta_contents,
                        },
                    ],
                }
            else:
                left_node = {
                    "type": "text",
                    "text": left_text,
                    "size": "sm",
                    "color": "#333333",
                    "gravity": "center",
                    "flex": 8,
                }

            badge_box = {
                "type": "box",
                "layout": "vertical",
                "width": "42px",
                "height": "20px",
                "backgroundColor": badge_color,
                "cornerRadius": "md",
                "justifyContent": "center",
                "alignItems": "center",
                "contents": [
                    {
                        "type": "text",
                        "text": status_code,
                        "color": "#FFFFFF",
                        "size": "xxs",
                        "weight": "bold",
                        "align": "center",
                        "gravity": "center"
                    }
                ]
            }

            rows_contents.append({
                "type": "box",
                "layout": "horizontal",
                "alignItems": "center",
                "spacing": "sm",
                "contents": [
                    left_node,
                    badge_box
                ]
            })

        body_contents.append({
            "type": "box",
            "layout": "vertical",
            "spacing": "md",
            "contents": rows_contents
        })

    return _create_bubble(body_contents)


def build_button_menu_card(title: str, subtitle: str = None, buttons: list = None) -> dict:
    """Build a button menu card.

    Args:
        title: Main title.
        subtitle: Subtitle.
        buttons: List of tuples representing buttons:
            [
                (label, msg_text)
            ]

    Returns:
        dict: LINE Flex bubble message.
    """
    body_contents = []
    body_contents.append(_create_header(title, subtitle))

    if buttons:
        contents = []
        for btn_label, btn_text in buttons:
            if btn_label is None:
                contents.append({
                    "type": "separator",
                    "margin": "md",
                    "color": "#EAEAEA"
                })
                continue

            if btn_text and btn_text.strip():
                action = {
                    "type": "message",
                    "label": btn_label,
                    "text": btn_text
                }
            else:
                action = {
                    "type": "postback",
                    "label": btn_label,
                    "data": "action=ignore"
                }
            contents.append({
                "type": "button",
                "style": "secondary",
                "height": "sm",
                "action": action
            })
        
        buttons_box = {
            "type": "box",
            "layout": "vertical",
            "spacing": "sm",
            "contents": contents
        }
        body_contents.append(buttons_box)

    return _create_bubble(body_contents)


def _build_all_play_opponent_row(item: dict, score_color: str) -> dict:
    opp_name = str(item.get("opp_nickname") or "")
    is_actual = bool(item.get("is_actual_opponent"))
    wins = int(item.get("wins", 0))
    losses = int(item.get("losses", 0))
    ties = int(item.get("ties", 0))
    score_str = f"{wins} : {losses} : {ties}" if ties > 0 else f"{wins} : {losses}"

    if is_actual:
        left_box = {
            "type": "box",
            "layout": "horizontal",
            "alignItems": "center",
            "spacing": "sm",
            "flex": 7,
            "contents": [
                {
                    "type": "text",
                    "text": f"⚔️ {opp_name}",
                    "size": "sm",
                    "weight": "bold",
                    "color": "#111111",
                    "flex": 0,
                },
                {
                    "type": "box",
                    "layout": "vertical",
                    "backgroundColor": "#EBF5FB",
                    "borderColor": "#AED6F1",
                    "borderWidth": "1px",
                    "cornerRadius": "4px",
                    "paddingStart": "6px",
                    "paddingEnd": "6px",
                    "paddingTop": "1px",
                    "paddingBottom": "1px",
                    "flex": 0,
                    "contents": [
                        {
                            "type": "text",
                            "text": "當週對手",
                            "size": "xxs",
                            "weight": "bold",
                            "color": "#2980B9",
                        }
                    ],
                },
            ],
        }
    else:
        left_box = {
            "type": "text",
            "text": opp_name,
            "size": "sm",
            "weight": "regular",
            "color": "#333333",
            "flex": 7,
        }

    return {
        "type": "box",
        "layout": "horizontal",
        "alignItems": "center",
        "contents": [
            left_box,
            {
                "type": "text",
                "text": score_str,
                "size": "sm",
                "weight": "bold",
                "color": score_color,
                "align": "end",
                "flex": 4,
            },
        ],
    }


def build_all_play_score_card(
    title: str,
    player_info: dict,
    win_rows: list[dict],
    tie_rows: list[dict],
    loss_rows: list[dict],
    date_str: str | None = None,
) -> dict:
    """Build an All-Play Score Simulation Flex Message card."""
    resolved_date = str(date_str if date_str is not None else (player_info.get("date_str") or "")).strip()
    name_node = {
        "type": "text",
        "text": str(player_info.get("my_nickname") or ""),
        "weight": "bold",
        "size": "xl",
        "color": "#111111",
    }
    if resolved_date:
        top_header_node = {
            "type": "box",
            "layout": "horizontal",
            "alignItems": "flex-end",
            "contents": [
                {**name_node, "flex": 1},
                {
                    "type": "text",
                    "text": resolved_date,
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "align": "end",
                    "flex": 0,
                },
            ],
        }
    else:
        top_header_node = name_node

    header_contents = [top_header_node]
    my_official = str(player_info.get("my_official") or "").strip()
    if my_official:
        header_contents.append(
            {
                "type": "text",
                "text": my_official,
                "size": "xs",
                "color": "#888888",
            }
        )

    body_contents = [
        {
            "type": "text",
            "text": title,
            "weight": "bold",
            "size": "xxs",
            "color": "#cccccc",
            "align": "center",
            "margin": "xs",
        },
        {
            "type": "box",
            "layout": "vertical",
            "spacing": "xs",
            "contents": header_contents,
        },
    ]

    groups = [
        (f"🟢 勝場 ({len(win_rows)})", "#27AE60", win_rows, "#111111"),
        (f"⚪ 平手 ({len(tie_rows)})", "#7F8C8D", tie_rows, "#555555"),
        (f"🔴 敗場 ({len(loss_rows)})", "#C0392B", loss_rows, "#666666"),
    ]

    for group_title, header_color, rows, score_color in groups:
        if not rows:
            continue
        body_contents.append(_create_separator())
        row_boxes = [_build_all_play_opponent_row(r, score_color) for r in rows]
        body_contents.append(
            {
                "type": "box",
                "layout": "vertical",
                "spacing": "xs",
                "contents": [
                    {
                        "type": "text",
                        "text": group_title,
                        "weight": "bold",
                        "size": "sm",
                        "color": header_color,
                    },
                    {
                        "type": "box",
                        "layout": "vertical",
                        "spacing": "xs",
                        "contents": row_boxes,
                    },
                ],
            }
        )

    return _create_bubble(body_contents)


def build_standings_card(
    top_tag: str,
    title: str,
    subtitle: str,
    rows: list[dict],
) -> dict:
    """Build a League Standings Flex Message card (RK | 玩家 | W-L-T | GB)."""
    header_contents = [
        {
            "type": "text",
            "text": title,
            "weight": "bold",
            "size": "xl",
            "color": "#111111",
        }
    ]
    if subtitle:
        header_contents.append(
            {
                "type": "text",
                "text": subtitle,
                "size": "xs",
                "color": "#888888",
            }
        )

    body_contents = [
        {
            "type": "text",
            "text": top_tag,
            "weight": "bold",
            "size": "xxs",
            "color": "#cccccc",
            "align": "center",
            "margin": "xs",
        },
        {
            "type": "box",
            "layout": "vertical",
            "spacing": "xs",
            "contents": header_contents,
        },
        _create_separator(),
        {
            "type": "box",
            "layout": "horizontal",
            "contents": [
                {
                    "type": "text",
                    "text": "RK",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 2,
                    "align": "start",
                },
                {
                    "type": "text",
                    "text": "玩家",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 5,
                    "align": "start",
                },
                {
                    "type": "text",
                    "text": "W-L-T",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 4,
                    "align": "center",
                },
                {
                    "type": "text",
                    "text": "GB",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 3,
                    "align": "end",
                },
            ],
        },
        _create_separator(),
    ]

    row_boxes = []
    for r in rows or []:
        player_name = str(r.get("name", ""))
        wlt_str = str(
            r.get("wlt")
            or f"{r.get('wins', 0)}-{r.get('losses', 0)}-{r.get('ties', 0)}"
        )
        row_box = {
            "type": "box",
            "layout": "horizontal",
            "alignItems": "center",
            "contents": [
                {
                    "type": "text",
                    "text": str(r.get("rank", "")),
                    "size": "sm",
                    "weight": "regular",
                    "color": "#333333",
                    "flex": 2,
                    "align": "start",
                },
                {
                    "type": "text",
                    "text": player_name,
                    "size": "sm",
                    "weight": "regular",
                    "color": "#333333",
                    "flex": 5,
                    "align": "start",
                },
                {
                    "type": "text",
                    "text": wlt_str,
                    "size": "sm",
                    "weight": "regular",
                    "color": "#333333",
                    "flex": 4,
                    "align": "center",
                },
                {
                    "type": "text",
                    "text": str(r.get("gb", "-")),
                    "size": "sm",
                    "weight": "regular",
                    "color": "#333333",
                    "flex": 3,
                    "align": "end",
                },
            ],
        }
        if player_name:
            row_box["action"] = {
                "type": "message",
                "label": player_name[:20],
                "text": f"#積分 {player_name}",
            }
        row_boxes.append(row_box)

    body_contents.append(
        {
            "type": "box",
            "layout": "vertical",
            "spacing": "xs",
            "contents": row_boxes,
        }
    )

    return _create_bubble(body_contents)


def build_personal_matchup_history_card(
    top_tag: str,
    player_info: dict,
    rows: list[dict],
    date_str: str | None = None,
) -> dict:
    """Build a Personal Season Matchup History Flex Message card (WK | VS | RESULT | SCORE)."""
    resolved_date = str(
        date_str if date_str is not None else (player_info.get("date_str") or "")
    ).strip()
    my_nickname = str(player_info.get("my_nickname") or "")
    name_node = {
        "type": "text",
        "text": my_nickname,
        "weight": "bold",
        "size": "xl",
        "color": "#111111",
    }
    if resolved_date:
        top_header_node = {
            "type": "box",
            "layout": "horizontal",
            "alignItems": "flex-end",
            "contents": [
                {**name_node, "flex": 1},
                {
                    "type": "text",
                    "text": resolved_date,
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "align": "end",
                    "flex": 0,
                },
            ],
        }
    else:
        top_header_node = name_node

    header_contents = [top_header_node]
    my_official = str(player_info.get("my_official") or "").strip()
    if my_official:
        header_contents.append(
            {
                "type": "text",
                "text": my_official,
                "size": "xs",
                "color": "#888888",
            }
        )

    wlt_str = str(player_info.get("wlt") or "").strip()
    rank_val = player_info.get("rank")
    if wlt_str and rank_val is not None and str(rank_val) != "":
        summary_text = f"🏆 累積 {wlt_str} ｜ 目前排名 #{rank_val}"
    elif wlt_str:
        summary_text = f"🏆 累積 {wlt_str}"
    else:
        summary_text = ""

    if summary_text:
        header_contents.append(
            {
                "type": "text",
                "text": summary_text,
                "size": "xs",
                "weight": "bold",
                "color": "#555555",
            }
        )

    body_contents = [
        {
            "type": "text",
            "text": top_tag,
            "weight": "bold",
            "size": "xxs",
            "color": "#cccccc",
            "align": "center",
            "margin": "xs",
        },
        {
            "type": "box",
            "layout": "vertical",
            "spacing": "xs",
            "contents": header_contents,
        },
        _create_separator(),
        {
            "type": "box",
            "layout": "horizontal",
            "contents": [
                {
                    "type": "text",
                    "text": "WK",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 3,
                    "align": "start",
                },
                {
                    "type": "text",
                    "text": "VS",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 4,
                    "align": "start",
                },
                {
                    "type": "text",
                    "text": "RESULT",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 3,
                    "align": "center",
                },
                {
                    "type": "text",
                    "text": "SCORE",
                    "size": "xs",
                    "weight": "bold",
                    "color": "#888888",
                    "flex": 3,
                    "align": "end",
                },
            ],
        },
        _create_separator(),
    ]

    color_by_result = {
        "Win": "#27AE60",
        "Loss": "#C0392B",
        "Tie": "#7F8C8D",
    }

    row_boxes = []
    for r in rows or []:
        week_num = r.get("week", "")
        opp_name = str(r.get("opp_nickname") or "")
        wins = int(r.get("wins", 0) or 0)
        losses = int(r.get("losses", 0) or 0)
        ties = int(r.get("ties", 0) or 0)
        is_live = bool(r.get("is_live"))

        result_label = str(r.get("result") or "")
        if result_label not in color_by_result:
            if wins > losses:
                result_label = "Win"
            elif wins < losses:
                result_label = "Loss"
            else:
                result_label = "Tie"

        score_str = str(
            r.get("score")
            or (f"{wins}:{losses}:{ties}" if ties > 0 else f"{wins}:{losses}")
        )
        status_color = color_by_result[result_label]
        row_weight = "bold" if is_live else "regular"
        row_text_color = "#111111" if is_live else "#333333"

        if is_live:
            wk_node = {
                "type": "box",
                "layout": "horizontal",
                "alignItems": "center",
                "spacing": "xs",
                "flex": 3,
                "contents": [
                    {
                        "type": "text",
                        "text": str(week_num),
                        "size": "sm",
                        "weight": "bold",
                        "color": "#111111",
                        "flex": 0,
                    },
                    {
                        "type": "box",
                        "layout": "vertical",
                        "backgroundColor": "#EBF5FB",
                        "borderColor": "#AED6F1",
                        "borderWidth": "1px",
                        "cornerRadius": "4px",
                        "paddingStart": "6px",
                        "paddingEnd": "6px",
                        "paddingTop": "1px",
                        "paddingBottom": "1px",
                        "flex": 0,
                        "contents": [
                            {
                                "type": "text",
                                "text": "LIVE",
                                "size": "xxs",
                                "weight": "bold",
                                "color": "#2980B9",
                            }
                        ],
                    },
                ],
            }
        else:
            wk_node = {
                "type": "text",
                "text": str(week_num),
                "size": "sm",
                "weight": "regular",
                "color": "#333333",
                "flex": 3,
                "align": "start",
            }

        row_boxes.append(
            {
                "type": "box",
                "layout": "horizontal",
                "alignItems": "center",
                "contents": [
                    wk_node,
                    {
                        "type": "text",
                        "text": opp_name,
                        "size": "sm",
                        "weight": row_weight,
                        "color": row_text_color,
                        "flex": 4,
                        "align": "start",
                    },
                    {
                        "type": "text",
                        "text": result_label,
                        "size": "sm",
                        "weight": "bold",
                        "color": status_color,
                        "flex": 3,
                        "align": "center",
                    },
                    {
                        "type": "text",
                        "text": score_str,
                        "size": "sm",
                        "weight": "bold",
                        "color": status_color,
                        "flex": 3,
                        "align": "end",
                    },
                ],
            }
        )

    body_contents.append(
        {
            "type": "box",
            "layout": "vertical",
            "spacing": "xs",
            "contents": row_boxes,
        }
    )

    return _create_bubble(body_contents)



# coding=utf-8
"""
杂志风格推送排版

将热榜、RSS、新增、独立展示区与 AI 分析编排为刊物结构：
报头（masthead）→ 栏目（numbered columns）→ 速递 → RSS 精选 → 编者按 → 版权行。

设计约束：
- 不引入新数据，只改变排版
- 每个渠道使用自身支持的最简语法（飞书/钉钉 Markdown、Telegram HTML、Slack mrkdwn）
- 不使用 emoji；新增内容用 `NEW` / `·` 标记
- 复用现有字节上限，批次头部/尾部随批次重复
"""

import re
from datetime import datetime
from typing import Dict, List, Optional

from trendradar.report.helpers import clean_title, html_escape
from trendradar.utils.time import (
    DEFAULT_TIMEZONE,
    convert_time_for_display,
    format_iso_time_friendly,
)


RULE = "━━━━━━━━━━━━━━━━━━━━━━━━"
DEFAULT_REGION_ORDER = ["hotlist", "rss", "web_search", "new_items", "standalone", "ai_analysis"]

_EMOJI_RE = re.compile(
    "[\U0001f000-\U0001faff\U00002600-\U000027bf\ufe0f\u200d\u2b50\u2b06\u2b07]"
)
_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s*(.+)|\*\*(.+)\*\*|<b>(.+)</b>|\*(.+)\*|【(.+)】|\[(.+)\])$"
)


class _Format:
    """单个渠道的轻量标记语法。"""

    def __init__(self, channel: str):
        self.channel = channel
        if channel == "feishu":
            self._bold = ("**", "**")
            self._muted = ("<font color='grey'>", "</font>")
            self._link = "markdown"
            self.rule = "---"
        elif channel == "dingtalk":
            self._bold = ("**", "**")
            self._muted = ("", "")
            self._link = "markdown"
            self.rule = "---"
        elif channel == "telegram":
            self._bold = ("<b>", "</b>")
            self._muted = ("<i>", "</i>")
            self._link = "html"
            self.rule = RULE
        elif channel == "slack":
            self._bold = ("*", "*")
            self._muted = ("_", "_")
            self._link = "slack"
            self.rule = RULE
        elif channel == "ntfy":
            self._bold = ("**", "**")
            self._muted = ("_", "_")
            self._link = "markdown"
            self.rule = RULE
        else:  # wework / bark / generic webhook (wework)
            self._bold = ("**", "**")
            self._muted = ("*", "*")
            self._link = "markdown"
            self.rule = RULE

    def bold(self, text: str) -> str:
        if not text:
            return ""
        return f"{self._bold[0]}{text}{self._bold[1]}"

    def muted(self, text: str) -> str:
        if not text:
            return ""
        text = self.escape(text)
        start, end = self._muted
        return f"{start}{text}{end}" if start else text

    def link(self, text: str, url: str) -> str:
        if not url:
            return text
        if self._link == "html":
            return f'<a href="{html_escape(url)}">{html_escape(text)}</a>'
        if self._link == "slack":
            return f"<{url}|{text}>"
        return f"[{text}]({url})"

    def escape(self, text: str) -> str:
        """转义动态文本（仅 Telegram 的 HTML 模式需要）。"""
        return html_escape(text) if self._link == "html" else text

    def section(self, label: str, count: Optional[int] = None) -> str:
        title = f"{label}  ·  {count} 条" if count is not None else label
        return f"{self.rule}\n\n{self.bold(title)}"


class _Block:
    """不可再分的最小排版块；group 为换页时需要重复的栏目标题。"""

    __slots__ = ("text", "group")

    def __init__(self, text: str, group: str = ""):
        self.text = text
        self.group = group


class _Line:
    """标题的两行结构：主标题 + 元信息。"""

    __slots__ = ("headline", "meta", "indent")

    def __init__(self, headline: str, meta: str = "", indent: int = 3):
        self.headline = headline
        self.meta = meta
        self.indent = indent


# ========================================
# 文本工具
# ========================================

def _strip_emoji(text: str) -> str:
    return _EMOJI_RE.sub("", text or "")


def _now_str(now: datetime) -> str:
    return now.strftime("%H:%M")


def _rank_label(title_data: Dict) -> str:
    ranks = title_data.get("ranks") or []
    if not ranks:
        rank = title_data.get("rank")
        ranks = [rank] if rank else []
    if not ranks:
        return ""
    rank = ranks[-1]
    return f"第 {rank} 位" if rank else ""


def _title_line(
    fmt: _Format,
    title_data: Dict,
    index: Optional[int] = None,
    show_source: bool = True,
    show_keyword: bool = False,
) -> _Line:
    title = clean_title(title_data.get("title", "")) or title_data.get("url", "") or ""
    url = title_data.get("mobile_url") or title_data.get("url") or ""
    headline = fmt.bold(fmt.link(title, url) if url else fmt.escape(title))

    prefix = f"{index}. " if index is not None else "·  "
    headline = f"{prefix}{headline}"

    meta_parts = []
    if show_keyword and title_data.get("matched_keyword"):
        meta_parts.append(str(title_data["matched_keyword"]))
    elif show_source and title_data.get("source_name"):
        meta_parts.append(str(title_data["source_name"]))
    rank = _rank_label(title_data)
    if rank:
        meta_parts.append(rank)
    if title_data.get("time_display"):
        meta_parts.append(str(title_data["time_display"]))
    if title_data.get("count", 1) and int(title_data.get("count", 1)) > 1:
        meta_parts.append(f"重复 {title_data['count']} 次")

    meta = " · ".join(meta_parts)
    return _Line(headline, fmt.muted(meta) if meta else "", len(prefix))


def _render_line(line: _Line) -> str:
    if not line.meta:
        return line.headline
    return f"{line.headline}\n{' ' * line.indent}{line.meta}"


def _split_text(text: str, limit: int) -> List[str]:
    """按行切分文本，单行超限时按字符切分。"""
    limit = max(limit, 200)
    chunks: List[str] = []
    current: List[str] = []
    size = 0

    for line in text.split("\n"):
        line_size = len(line.encode("utf-8")) + 1
        if line_size > limit:
            if current:
                chunks.append("\n".join(current))
                current = []
                size = 0
            buf = ""
            buf_size = 0
            for char in line:
                char_size = len(char.encode("utf-8"))
                if buf_size + char_size > limit:
                    chunks.append(buf)
                    buf = ""
                    buf_size = 0
                buf += char
                buf_size += char_size
            if buf:
                chunks.append(buf)
            continue

        if size + line_size > limit and current:
            chunks.append("\n".join(current))
            current = []
            size = 0
        current.append(line)
        size += line_size

    if current:
        chunks.append("\n".join(current))
    return chunks or [""]


# ========================================
# 报头与页脚
# ========================================

def _edition_label(now: datetime) -> str:
    hour = now.hour
    if hour < 6:
        return "夜间版"
    if hour < 11:
        return "早间版"
    if hour < 14:
        return "午间版"
    if hour < 18:
        return "午后版"
    return "晚间版"


def _focus_sentence(stats: List[Dict]) -> str:
    words = [str(stat.get("word", "")).strip() for stat in stats[:3] if stat.get("word")]
    if not words:
        return ""
    if len(words) == 1:
        joined = words[0]
    elif len(words) == 2:
        joined = f"{words[0]}与{words[1]}"
    else:
        joined = f"{'、'.join(words[:-1])}与{words[-1]}"
    return f"本期焦点：{joined}。"


def _masthead(
    fmt: _Format,
    report_data: Dict,
    report_type: str,
    now: datetime,
    rss_items: Optional[List[Dict]],
    rss_new_items: Optional[List[Dict]],
) -> str:
    stats = report_data.get("stats", [])
    hotlist_matched = sum(len(stat.get("titles", [])) for stat in stats)
    hotlist_total = report_data.get("hotlist_total", hotlist_matched)
    platform_total = report_data.get("platform_total", 0)
    failed_count = len(report_data.get("failed_ids", []))
    rss_matched = report_data.get("rss_matched_count", 0)
    if not rss_matched and rss_items:
        rss_matched = sum(stat.get("count", 0) for stat in rss_items)
    hotlist_new = report_data.get("total_new_count", 0)
    rss_new = sum(len(stat.get("titles", [])) for stat in (rss_new_items or []))
    total_new = hotlist_new + rss_new

    lead = []
    if hotlist_total:
        lead.append(f"本期自 {hotlist_total} 条热榜中选录 {hotlist_matched} 条")
    elif hotlist_matched:
        lead.append(f"本期选录 {hotlist_matched} 条")
    if rss_matched:
        lead.append(f"订阅 {rss_matched} 条")
    if total_new:
        lead.append(f"新增 {total_new} 条")
    if platform_total:
        lead.append(f"覆盖 {max(0, platform_total - failed_count)} 个平台")

    deck = ("，".join(lead) + "。" if lead else "") + _focus_sentence(stats)

    lines = [
        "T R E N D R A D A R",
        f"热 点 观 察   ·   {report_type}",
        f"第 {now.timetuple().tm_yday} 期   ·   {now.strftime('%Y 年 %m 月 %d 日')}"
        f"   ·   {_edition_label(now)}",
        "",
    ]
    if deck:
        lines.extend([fmt.rule, "", deck, "", fmt.rule])
    else:
        lines.append(fmt.rule)

    return "\n".join(lines)


def _continuation_header(fmt: _Format, now: datetime) -> str:
    return f"T R E N D R A D A R  ·  续页  ·  {_now_str(now)}"


def _footer(
    fmt: _Format,
    now: datetime,
    update_info: Optional[Dict],
    failed_ids: Optional[List] = None,
) -> str:
    lines = [fmt.rule, ""]
    if failed_ids:
        missing = "、".join(fmt.escape(str(failed)) for failed in failed_ids)
        lines.append(f"编务说明：本期未获取 {missing}。")
    lines.append(f"TRENDRADAR  ·  {now.strftime('%Y-%m-%d %H:%M')} 付印")
    if update_info:
        lines.append(
            f"新版 {update_info.get('remote_version', '')}"
            f" 已发布，当前版本 {update_info.get('current_version', '')}。"
        )
    return "\n".join(lines)


# ========================================
# 区块构建
# ========================================

def _hotlist_blocks(
    stats: List[Dict],
    fmt: _Format,
    display_mode: str,
) -> List[_Block]:
    blocks: List[_Block] = []
    max_count = max((stat.get("count", 0) for stat in stats), default=0)
    column = 0

    for stat in stats:
        titles = stat.get("titles", [])
        if not titles:
            continue
        column += 1
        word = stat.get("word", "")
        count = stat.get("count", len(titles))
        heading = f"{column:02d} ｜ {fmt.escape(str(word))}"
        kicker = (
            f"今日最热，共 {count} 条。"
            if count == max_count
            else f"共 {count} 条。"
        )
        group = f"{fmt.bold(heading)}\n{fmt.muted(kicker)}"

        show_source = display_mode == "keyword"
        show_keyword = display_mode == "platform"
        for index, title_data in enumerate(titles, 1):
            line = _render_line(
                _title_line(
                    fmt,
                    title_data,
                    index=index,
                    show_source=show_source,
                    show_keyword=show_keyword,
                )
            )
            if index == 1:
                blocks.append(_Block(f"{group}\n\n{line}", group))
            else:
                blocks.append(_Block(line, group))

    return blocks


def _rss_blocks(rss_items: List[Dict], fmt: _Format) -> List[_Block]:
    blocks: List[_Block] = []
    column = 0

    for stat in rss_items:
        titles = stat.get("titles", [])
        if not titles:
            continue
        column += 1
        heading = f"{column:02d} ｜ {fmt.escape(str(stat.get('word', '')))}"
        group = f"{fmt.bold(heading)}\n{fmt.muted(f'共 {len(titles)} 条。')}"

        for index, title_data in enumerate(titles, 1):
            line = _render_line(_title_line(fmt, title_data, index=index))
            if index == 1:
                blocks.append(_Block(f"{group}\n\n{line}", group))
            else:
                blocks.append(_Block(line, group))

    return blocks


def _new_titles_blocks(new_titles: List[Dict], fmt: _Format) -> List[_Block]:
    blocks: List[_Block] = []

    for source in new_titles:
        titles = source.get("titles", [])
        if not titles:
            continue
        name = fmt.bold(fmt.escape(str(source.get("source_name") or source.get("source_id") or "")))
        for index, title_data in enumerate(titles):
            line = _render_line(_title_line(fmt, title_data, show_source=False))
            if index == 0:
                blocks.append(_Block(f"{name}\n\n{line}", name))
            else:
                blocks.append(_Block(line, name))

    return blocks


def _rss_new_blocks(rss_new_items: List[Dict], fmt: _Format) -> List[_Block]:
    blocks: List[_Block] = []
    seen = set()

    for stat in rss_new_items:
        for title_data in stat.get("titles", []):
            key = title_data.get("url") or title_data.get("title")
            if key in seen:
                continue
            seen.add(key)
            blocks.append(_Block(_render_line(_title_line(fmt, title_data))))

    return blocks


def _search_item_text(
    fmt: _Format,
    item: Dict,
    index: int,
    show_snippet: bool = False,
) -> str:
    """渲染单条联网搜索结果：主标题 + 来源/时间元信息 + 可选摘要。

    搜索结果条目字段（title, url, source_name, time_display, snippet, authority）
    与 _title_line 期望的结构兼容，因此复用其标题/元信息排版。
    """
    line = _title_line(fmt, item, index=index)
    meta_parts = [line.meta] if line.meta else []
    authority = item.get("authority")
    if isinstance(authority, (int, float)) and authority >= 3:
        meta_parts.append(fmt.muted("权威"))
    if meta_parts:
        line = _Line(line.headline, " · ".join(meta_parts), line.indent)

    text = _render_line(line)
    if show_snippet:
        snippet = clean_title(item.get("snippet") or "")
        if snippet:
            if len(snippet) > 80:
                snippet = snippet[:77].rstrip() + "..."
            text += f"\n{' ' * line.indent}{fmt.muted(snippet)}"
    return text


def _search_blocks(
    search_items: List[Dict],
    fmt: _Format,
    show_snippet: bool = False,
) -> List[_Block]:
    """联网搜索结果区块（按搜索主题分组，与订阅精选同构）。"""
    blocks: List[_Block] = []
    column = 0

    for stat in search_items:
        titles = stat.get("titles", [])
        if not titles:
            continue
        column += 1
        word = stat.get("word") or stat.get("query") or "未命名主题"
        heading = f"{column:02d} ｜ {fmt.escape(str(word))}"
        group = f"{fmt.bold(heading)}\n{fmt.muted(f'共 {len(titles)} 条。')}"

        for index, item in enumerate(titles, 1):
            line = _search_item_text(fmt, item, index, show_snippet=show_snippet)
            if index == 1:
                blocks.append(_Block(f"{group}\n\n{line}", group))
            else:
                blocks.append(_Block(line, group))

    return blocks


def _search_new_blocks(
    search_new_items: List[Dict],
    fmt: _Format,
    show_snippet: bool = False,
) -> List[_Block]:
    """联网搜索本次新增区块（与订阅速递同构，按 url/标题去重）。"""
    blocks: List[_Block] = []
    seen = set()

    for stat in search_new_items:
        for item in stat.get("titles", []):
            key = item.get("url") or item.get("title")
            if key in seen:
                continue
            seen.add(key)
            blocks.append(_Block(_search_item_text(fmt, item, 1, show_snippet=show_snippet)))

    return blocks


def _standalone_blocks(
    standalone_data: Dict,
    fmt: _Format,
    timezone: str,
) -> List[_Block]:
    blocks: List[_Block] = []

    for platform in standalone_data.get("platforms", []):
        items = platform.get("items", [])
        if not items:
            continue
        name = fmt.bold(fmt.escape(str(platform.get("name") or platform.get("id") or "")))
        for index, item in enumerate(items, 1):
            title_data = {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "mobile_url": item.get("mobileUrl", ""),
                "ranks": item.get("ranks", []),
                "rank": item.get("rank"),
                "count": item.get("count", 1),
                "time_display": _standalone_time(item),
            }
            line = _render_line(
                _title_line(fmt, title_data, index=index, show_source=False)
            )
            if index == 1:
                blocks.append(_Block(f"{name}\n\n{line}", name))
            else:
                blocks.append(_Block(line, name))

    for feed in standalone_data.get("rss_feeds", []):
        items = feed.get("items", [])
        if not items:
            continue
        name = fmt.bold(fmt.escape(str(feed.get("name") or feed.get("id") or "")))
        for index, item in enumerate(items, 1):
            published = item.get("published_at", "")
            friendly = (
                format_iso_time_friendly(published, timezone, include_date=True)
                if published
                else ""
            )
            meta = " · ".join(part for part in (item.get("author", ""), friendly) if part)
            title = clean_title(item.get("title", "")) or item.get("url", "")
            url = item.get("url", "")
            line = _Line(
                f"{index}. {fmt.bold(fmt.link(title, url) if url else fmt.escape(title))}",
                fmt.muted(meta) if meta else "",
                len(f"{index}. "),
            )
            if index == 1:
                blocks.append(_Block(f"{name}\n\n{_render_line(line)}", name))
            else:
                blocks.append(_Block(_render_line(line), name))

    return blocks


def _standalone_time(item: Dict) -> str:
    first_time = item.get("first_time", "")
    last_time = item.get("last_time", "")
    if first_time and last_time and first_time != last_time:
        return f"{convert_time_for_display(first_time)} 至 {convert_time_for_display(last_time)}"
    if first_time:
        return convert_time_for_display(first_time)
    return ""


def _ai_blocks(ai_content: str, fmt: _Format) -> List[_Block]:
    text = _strip_emoji(ai_content)
    paragraphs = re.split(r"\n\s*\n", text)
    blocks: List[_Block] = []

    for paragraph in paragraphs:
        paragraph = paragraph.strip()
        if not paragraph:
            continue

        # 去掉重复的 “AI 热点分析” 大标题
        if "AI 热点分析" in paragraph and len(paragraph) <= 30:
            continue

        lines = paragraph.split("\n")
        converted = []
        for line in lines:
            stripped = line.strip()
            match = _HEADING_RE.match(stripped)
            if match:
                heading = next((g for g in match.groups() if g), "").strip()
                if heading and "AI 热点分析" not in heading:
                    converted.append(fmt.bold(heading))
                continue
            converted.append(line)

        block_text = "\n".join(converted).strip()
        if block_text:
            blocks.append(_Block(block_text))

    return blocks


# ========================================
# 打包
# ========================================

def _with_footer(body: str, footer: str) -> str:
    """拼页脚；正文已以分割线收尾时去掉页脚重复的那条。"""
    rule, _, rest = footer.partition("\n")
    if rest and body.endswith(f"\n\n{rule}"):
        return f"{body}\n\n{rest.lstrip(chr(10))}"
    return f"{body}\n\n{footer}"


def _pack(
    blocks: List[_Block],
    first_header: str,
    cont_header: str,
    footer: str,
    max_bytes: int,
) -> List[str]:
    if not blocks:
        return []

    batches: List[str] = []
    current = first_header
    has_content = False

    for block in blocks:
        reserve = len(cont_header.encode("utf-8")) + len(footer.encode("utf-8")) + 256
        limit = max_bytes - reserve
        pieces = _split_text(block.text, limit) if len(block.text.encode("utf-8")) > limit else [block.text]
        group = block.group

        for index, piece in enumerate(pieces):
            candidate = f"{current}\n\n{piece}"
            if len(f"{candidate}\n\n{footer}".encode("utf-8")) <= max_bytes:
                current = candidate
                has_content = True
                continue

            # 当前页收尾；报头页即使还没有正文也单独成页
            batches.append(_with_footer(current, footer))

            current = cont_header
            if group and not (index == 0 and block.text.startswith(group)):
                current += f"\n\n{group}"
            current += f"\n\n{piece}"
            has_content = True

            if len(f"{current}\n\n{footer}".encode("utf-8")) > max_bytes:
                current = f"{cont_header}\n\n{piece}"

    if has_content:
        batches.append(_with_footer(current, footer))

    return batches


# ========================================
# 入口
# ========================================

def render_magazine_batches(
    report_data: Dict,
    format_type: str = "feishu",
    update_info: Optional[Dict] = None,
    max_bytes: int = 4000,
    mode: str = "daily",
    region_order: Optional[List[str]] = None,
    get_time_func=None,
    rss_items: Optional[List[Dict]] = None,
    rss_new_items: Optional[List[Dict]] = None,
    timezone: str = DEFAULT_TIMEZONE,
    display_mode: str = "keyword",
    ai_content: Optional[str] = None,
    standalone_data: Optional[Dict] = None,
    rank_threshold: int = 10,
    report_type: str = "热点分析报告",
    show_new_section: bool = True,
    search_items: Optional[List[Dict]] = None,
    search_new_items: Optional[List[Dict]] = None,
    show_search_snippet: bool = False,
    **_,
) -> List[str]:
    """生成杂志风格的推送批次。"""
    fmt = _Format(format_type)
    now = get_time_func() if get_time_func else datetime.now()
    region_order = region_order or DEFAULT_REGION_ORDER

    first_header = _masthead(fmt, report_data, report_type, now, rss_items, rss_new_items)
    cont_header = _continuation_header(fmt, now)
    footer = _footer(fmt, now, update_info, report_data.get("failed_ids", []))

    blocks: List[_Block] = []

    for region in region_order:
        if region == "hotlist":
            stats = report_data.get("stats", [])
            if stats:
                blocks.extend(_hotlist_blocks(stats, fmt, display_mode))

        elif region == "rss":
            if rss_items:
                section = fmt.section(
                    "订 阅 精 选",
                    sum(len(stat.get("titles", [])) for stat in rss_items),
                )
                rss_blocks = _rss_blocks(rss_items, fmt)
                if rss_blocks:
                    rss_blocks[0].text = f"{section}\n\n{rss_blocks[0].text}"
                    blocks.extend(rss_blocks)

        elif region == "web_search":
            if search_items:
                section = fmt.section(
                    "搜 索 观 察",
                    sum(len(stat.get("titles", [])) for stat in search_items),
                )
                search_blocks = _search_blocks(
                    search_items, fmt, show_snippet=show_search_snippet
                )
                if search_blocks:
                    search_blocks[0].text = f"{section}\n\n{search_blocks[0].text}"
                    blocks.extend(search_blocks)

        elif region == "new_items":
            if show_new_section:
                new_titles = report_data.get("new_titles", [])
                new_blocks = _new_titles_blocks(new_titles, fmt)
                if new_blocks:
                    count = sum(len(source.get("titles", [])) for source in new_titles)
                    section = fmt.section("速 递")
                    deck = fmt.muted(f"本时段新增 {count} 条。")
                    new_blocks[0].text = f"{section}\n{deck}\n\n{new_blocks[0].text}"
                    blocks.extend(new_blocks)

                rss_new_blocks = _rss_new_blocks(rss_new_items or [], fmt)
                if rss_new_blocks:
                    count = len(rss_new_blocks)
                    section = fmt.section("订 阅 速 递", count)
                    rss_new_blocks[0].text = f"{section}\n\n{rss_new_blocks[0].text}"
                    blocks.extend(rss_new_blocks)

                search_new_blocks = _search_new_blocks(
                    search_new_items or [], fmt, show_snippet=show_search_snippet
                )
                if search_new_blocks:
                    section = fmt.section("搜 索 速 递", len(search_new_blocks))
                    search_new_blocks[0].text = (
                        f"{section}\n\n{search_new_blocks[0].text}"
                    )
                    blocks.extend(search_new_blocks)

        elif region == "standalone":
            if standalone_data:
                standalone_blocks = _standalone_blocks(standalone_data, fmt, timezone)
                if standalone_blocks:
                    count = sum(
                        len(block.get("items", []))
                        for key in ("platforms", "rss_feeds")
                        for block in standalone_data.get(key, [])
                    )
                    section = fmt.section("榜 单 全 录", count)
                    standalone_blocks[0].text = f"{section}\n\n{standalone_blocks[0].text}"
                    blocks.extend(standalone_blocks)

        elif region == "ai_analysis":
            if ai_content:
                ai_blocks = _ai_blocks(ai_content, fmt)
                if ai_blocks:
                    section = fmt.section("本 期 观 察")
                    ai_blocks[0].text = f"{section}\n\n{ai_blocks[0].text}"
                    blocks.extend(ai_blocks)


    if not blocks:
        if mode == "incremental":
            message = "增量模式下暂无新增内容"
        elif mode == "current":
            message = "当前榜单模式下暂无匹配内容"
        else:
            message = "暂无匹配内容"
        return [f"{first_header}\n\n{message}\n\n{footer}"]

    # 报头已以分割线结尾，首个区块若也以分割线开头则去掉，避免连续两条
    rule_prefix = f"{fmt.rule}\n\n"
    if blocks[0].text.startswith(rule_prefix):
        blocks[0].text = blocks[0].text[len(rule_prefix):]

    return _pack(blocks, first_header, cont_header, footer, max_bytes)

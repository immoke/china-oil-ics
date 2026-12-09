"""计算国内成品油调价窗口并导出 iCalendar 提醒。"""

import argparse
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import chain, islice
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5


PROJECT_DIR = Path(__file__).resolve().parent
CALENDAR_PATH = PROJECT_DIR / "work_calendar.json"
ICS_PATH = PROJECT_DIR / "china-oil.ics"
ANCHOR = date(2026, 11, 26)
CHINA_TZID = "Asia/Shanghai"
BEIJING = timezone(timedelta(hours=8), CHINA_TZID)
ONE_DAY = timedelta(days=1)
WORKDAYS_PER_WINDOW = 10
DEFAULT_TIMES = 80


@dataclass(frozen=True)
class WorkCalendar:
    years: frozenset[int]
    holidays: frozenset[date]
    makeup_days: frozenset[date]

    def is_workday(self, day: date) -> bool:
        if day.year not in self.years:
            raise ValueError(f"缺少 {day.year} 年放假调休安排")
        return day in self.makeup_days or (
            day.weekday() < 5 and day not in self.holidays
        )


def iso_date(value: str) -> date:
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError(f"日期须使用 YYYY-MM-DD 格式，收到 {value}")
    return day


def is_gov_cn(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme == "https" and parsed.hostname in {"www.gov.cn", "app.www.gov.cn"}


def load_calendar(path: Path) -> WorkCalendar:
    data = json.loads(path.read_text(encoding="utf-8"))
    years = set()
    holidays = set()
    makeup_days = set()

    for year, calendar in data.items():
        year = int(year)
        if calendar.get("estimated") or not is_gov_cn(calendar["source"]):
            raise ValueError(f"{year} 年需要中国政府网的正式放假通知")
        years.add(year)
        for start, end in calendar["holidays"]:
            first, last = iso_date(start), iso_date(end)
            if not (first.year <= year <= last.year and first <= last):
                raise ValueError(f"{year} 年假期区间无效（{start} 至 {end}）")
            holidays.update(
                first + timedelta(days=offset)
                for offset in range((last - first).days + 1)
            )
        for value in calendar["makeup_days"]:
            day = iso_date(value)
            if day.year != year or day.weekday() < 5:
                raise ValueError(f"{year} 年周末补班日期无效（{day}）")
            makeup_days.add(day)

    if ANCHOR.year not in years or not set(range(ANCHOR.year, max(years) + 1)) <= years:
        raise ValueError("需要从调价基准年份开始的连续官方工作日历")
    if holidays & makeup_days:
        raise ValueError("同一天同时列为放假和补班")
    return WorkCalendar(
        frozenset(years), frozenset(holidays), frozenset(makeup_days),
    )


def calculate_windows(anchor: date, calendar: WorkCalendar) -> Iterator[date]:
    """排除起算日，每数满十个工作日返回一个窗口。"""
    day = anchor
    workdays = 0
    end = date(max(calendar.years), 12, 31)
    while day < end:
        day += ONE_DAY
        if calendar.is_workday(day):
            workdays += 1
            if workdays == WORKDAYS_PER_WINDOW:
                yield day
                workdays = 0


def fold_ics_line(line: str) -> Iterator[bytes]:
    encoded = line.encode("utf-8")
    while len(encoded) > 75:
        end = 75
        while encoded[end] & 0xC0 == 0x80:
            end -= 1
        yield encoded[:end]
        encoded = b" " + encoded[end:]
    yield encoded


def render_ics(windows: list[date]) -> bytes:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//iMoke//CN Oil Price Windows//ZH",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:国内成品油调价窗口",
        f"X-WR-TIMEZONE:{CHINA_TZID}",
        "REFRESH-INTERVAL;VALUE=DURATION:P1W",
        "X-PUBLISHED-TTL:P1W",
        "BEGIN:VTIMEZONE",
        f"TZID:{CHINA_TZID}",
        "BEGIN:STANDARD",
        "DTSTART:19920101T000000",
        "TZOFFSETFROM:+0800",
        "TZOFFSETTO:+0800",
        "TZNAME:CST",
        "END:STANDARD",
        "END:VTIMEZONE",
    ]
    for day in windows:
        description = f"调价窗口 {day} 24:00（北京时间）。实际结果以国家发展改革委公告为准。"
        reminders = (
            (day, "明天0时油价调整", "eve"),
            (day + ONE_DAY, "今日0时油价调整（已调整）", "day"),
        )
        for reminder_day, title, kind in reminders:
            uid = uuid5(NAMESPACE_URL, f"urn:imoke:cn-oil-price:{day}:{kind}")
            lines.extend((
                "BEGIN:VEVENT",
                f"UID:{uid}",
                "SEQUENCE:1",
                f"DTSTAMP:{stamp}",
                f"DTSTART;TZID={CHINA_TZID}:{reminder_day:%Y%m%d}T090000",
                f"SUMMARY:{title}",
                f"DESCRIPTION:{description}",
                "TRANSP:TRANSPARENT",
            ))
            lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    folded = (part for line in lines for part in fold_ics_line(line))
    return b"\r\n".join(folded) + b"\r\n"


def write_file(path: Path, content: bytes) -> None:
    with TemporaryDirectory(dir=path.parent) as folder:
        temporary_file = Path(folder) / path.name
        temporary_file.write_bytes(content)
        temporary_file.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="导出国内成品油调价窗口的 ICS 日历。",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--start-date", type=iso_date, metavar="YYYY-MM-DD",
        help="保留最后一条提醒在指定日期或之后的调价窗口，默认北京时间今天",
    )
    parser.add_argument(
        "--times", type=int, default=DEFAULT_TIMES, metavar="次数",
        help="调价窗口导出上限，默认 %(default)s，最多导出到官方日历覆盖年底",
    )
    args = parser.parse_args()
    if args.times < 1:
        parser.error("--times 必须为正整数")

    try:
        calendar = load_calendar(CALENDAR_PATH)
        start = args.start_date or datetime.now(BEIJING).date()
        if start < ANCHOR:
            raise ValueError(f"最早可用的开始日期为 {ANCHOR}")
        covered = chain((ANCHOR,), calculate_windows(ANCHOR, calendar))
        upcoming = (day for day in covered if day + ONE_DAY >= start)
        windows = list(islice(upcoming, args.times))
        if not windows:
            print("官方调休表覆盖范围内暂无待导出的调价窗口")
            return 0
        content = render_ics(windows)
        if ICS_PATH.exists():
            stamp_line = rb"(?m)^DTSTAMP:[0-9T]+Z\r?\n"
            if re.sub(stamp_line, b"", content) == re.sub(stamp_line, b"", ICS_PATH.read_bytes()):
                print("调价窗口日历无变化")
                return 0
        write_file(ICS_PATH, content)
        print(f"已导出 {len(windows)} 轮，{2 * len(windows)} 条北京时间 09:00 提醒")
        print(f"调价窗口日期 {windows[0]} 至 {windows[-1]}（北京时间）")
        print(f"ICS 文件 {ICS_PATH}")
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f"错误 {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())

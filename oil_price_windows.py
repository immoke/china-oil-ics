"""计算国内成品油调价窗口并导出 iCalendar 提醒。"""

import argparse
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5


PROJECT_DIR = Path(__file__).resolve().parent
CALENDAR_PATH = PROJECT_DIR / "work_calendar.json"
ICS_PATH = PROJECT_DIR / "china-oil.ics"
ANCHOR = date(2026, 11, 26)
BEIJING = timezone(timedelta(hours=8))
ONE_DAY = timedelta(days=1)
WORKDAYS_PER_WINDOW = 10
DEFAULT_TIMES = 80


@dataclass(frozen=True)
class WorkCalendar:
    years: frozenset[int]
    estimated_years: frozenset[int]
    holidays: frozenset[date]
    makeup_days: frozenset[date]

    def is_workday(self, day: date) -> bool:
        if day.year not in self.years:
            raise ValueError(f"缺少 {day.year} 年放假调休安排")
        return day in self.makeup_days or (
            day.weekday() < 5 and day not in self.holidays
        )


@dataclass(frozen=True)
class Window:
    day: date
    estimated_calendar: bool = False


def iso_date(value: str) -> date:
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError(f"日期须使用 YYYY-MM-DD 格式，收到 {value}")
    return day


def load_calendar(path: Path) -> WorkCalendar:
    data = json.loads(path.read_text(encoding="utf-8"))
    years = set()
    estimated_years = set()
    holidays = set()
    makeup_days = set()

    for year, calendar in data.items():
        year = int(year)
        years.add(year)
        if calendar.get("estimated", False):
            estimated_years.add(year)
        for start, end in calendar["holidays"]:
            first, last = iso_date(start), iso_date(end)
            if not (first.year == last.year == year and first <= last):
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

    if not years:
        raise ValueError("放假调休表为空")
    if holidays & makeup_days:
        raise ValueError("同一天同时列为放假和补班")
    return WorkCalendar(
        frozenset(years), frozenset(estimated_years),
        frozenset(holidays), frozenset(makeup_days),
    )


def calculate_windows(anchor: date, calendar: WorkCalendar) -> Iterator[date]:
    """排除起算日，每数满十个工作日返回一个窗口。"""
    day = anchor
    workdays = 0
    while True:
        day += ONE_DAY
        if calendar.is_workday(day):
            workdays += 1
            if workdays == WORKDAYS_PER_WINDOW:
                yield day
                workdays = 0


def schedule(calendar: WorkCalendar) -> Iterator[Window]:
    yield Window(ANCHOR)
    first_counted_year = (ANCHOR + ONE_DAY).year
    for day in calculate_windows(ANCHOR, calendar):
        estimated = any(
            first_counted_year <= year <= day.year for year in calendar.estimated_years
        )
        yield Window(day, estimated_calendar=estimated)


def fold_ics_line(line: str) -> Iterator[bytes]:
    encoded = line.encode("utf-8")
    while len(encoded) > 75:
        end = 75
        while encoded[end] & 0xC0 == 0x80:
            end -= 1
        yield encoded[:end]
        encoded = b" " + encoded[end:]
    yield encoded


def render_ics(windows: list[Window]) -> bytes:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//iMoke//CN Oil Price Windows//ZH",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:国内成品油调价窗口",
        "REFRESH-INTERVAL;VALUE=DURATION:P1W",
        "X-PUBLISHED-TTL:P1W",
    ]
    for window in windows:
        day = window.day
        description = f"调价窗口 {day} 24:00（北京时间）。实际结果以国家发展改革委公告为准。"
        if window.estimated_calendar:
            description += "窗口日期使用未公布年度的节假日估算。"
        reminders = (
            (day - ONE_DAY, "明天0时油价调整", "eve"),
            (day, "今日0时油价调整", "day"),
        )
        for reminder_day, title, kind in reminders:
            uid = uuid5(NAMESPACE_URL, f"urn:imoke:cn-oil-price:{day}:{kind}")
            lines.extend((
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{reminder_day:%Y%m%d}",
                f"DTEND;VALUE=DATE:{reminder_day + ONE_DAY:%Y%m%d}",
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
        help="从指定日期（含当天）筛选调价窗口，默认北京时间今天",
    )
    parser.add_argument(
        "--times", type=int, default=DEFAULT_TIMES, metavar="次数",
        help="导出的调价窗口次数，默认 %(default)s",
    )
    args = parser.parse_args()
    if args.times < 1:
        parser.error("--times 必须为正整数")

    try:
        calendar = load_calendar(CALENDAR_PATH)
        start = args.start_date or datetime.now(BEIJING).date()
        if start < ANCHOR:
            raise ValueError(f"最早可用的开始日期为 {ANCHOR}")
        if start.year not in calendar.years:
            raise ValueError(f"缺少 {start.year} 年日历数据")

        upcoming = (window for window in schedule(calendar) if window.day >= start)
        windows = list(islice(upcoming, args.times))
        content = render_ics(windows)
        if ICS_PATH.exists():
            stamp_line = rb"(?m)^DTSTAMP:[0-9T]+Z\r?\n"
            if re.sub(stamp_line, b"", content) == re.sub(stamp_line, b"", ICS_PATH.read_bytes()):
                print("调价窗口日历无变化")
                return 0
        write_file(ICS_PATH, content)
        print(f"已导出 {len(windows)} 轮，{2 * len(windows)} 条全天事件")
        print(f"调价窗口日期 {windows[0].day} 至 {windows[-1].day}（北京时间）")
        print(f"ICS 文件 {ICS_PATH}")
        estimated_count = sum(window.estimated_calendar for window in windows)
        if estimated_count:
            print(f"其中 {estimated_count} 轮使用节假日估算，详情见事件说明")
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f"错误 {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())

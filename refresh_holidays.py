"""用已发布的全国放假调休数据替换下一份估算表。"""

import json
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

from oil_price_windows import CALENDAR_PATH, iso_date, write_file


HOLIDAY_DATA = "https://raw.githubusercontent.com/NateScarlet/holiday-cn/master"


def convert_calendar(year: int, data: dict) -> dict:
    if data["year"] != year:
        raise ValueError(f"节假日数据年份与 {year} 不符")
    source = next(
        (
            url for url in data["papers"]
            if urlsplit(url).scheme == "https"
            and urlsplit(url).hostname in {"www.gov.cn", "app.www.gov.cn"}
        ),
        None,
    )
    if source is None:
        raise ValueError("节假日数据缺少中国政府网通知来源")

    days = {}
    for entry in data["days"]:
        day = iso_date(entry["date"])
        off = entry["isOffDay"]
        if day.year != year or day in days or not isinstance(off, bool):
            raise ValueError(f"无效的节假日条目 {day}")
        if not off and day.weekday() < 5:
            raise ValueError(f"补班日期不是周末 {day}")
        days[day] = off

    holidays = sorted(day for day, off in days.items() if off)
    makeup_days = sorted(day for day, off in days.items() if not off)
    if not holidays or holidays[0].month != 1 or holidays[-1].month < 10:
        raise ValueError(f"{year} 年全年节假日安排尚不完整")
    return {
        "source": source,
        "holidays": [[day.isoformat(), day.isoformat()] for day in holidays],
        "makeup_days": [day.isoformat() for day in makeup_days],
    }


def main() -> None:
    calendar = json.loads(CALENDAR_PATH.read_text(encoding="utf-8"))
    pending = sorted(year for year, data in calendar.items() if data.get("estimated"))
    if not pending:
        return

    year = pending[0]
    try:
        with urlopen(f"{HOLIDAY_DATA}/{year}.json", timeout=15) as response:
            published = convert_calendar(int(year), json.load(response))
    except HTTPError as exc:
        if exc.code == 404:
            print(f"{year} 年调休表待发布，继续使用本地估算")
        else:
            print(f"节假日源返回 HTTP {exc.code}，继续使用本地日历", file=sys.stderr)
        return
    except (URLError, TimeoutError, KeyError, TypeError, ValueError) as exc:
        print(f"节假日源暂不可用（{exc}），继续使用本地日历", file=sys.stderr)
        return

    calendar[year] = published
    content = json.dumps(calendar, ensure_ascii=False, indent=2) + "\n"
    write_file(CALENDAR_PATH, content.encode("utf-8"))
    print(f"已更新 {year} 年放假调休安排")


if __name__ == "__main__":
    main()

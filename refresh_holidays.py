"""从中国政府网的年度通知读取放假和调休安排。"""

import json
import re
import sys
from datetime import date
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from oil_price_windows import CALENDAR_PATH, is_gov_cn, write_file


HOLIDAY_DATA = "https://raw.githubusercontent.com/NateScarlet/holiday-cn/master"
FESTIVALS = ("元旦", "春节", "清明节", "劳动节", "端午节", "中秋节", "国庆节")
FESTIVAL_NAMES = "|".join(FESTIVALS)
SECTION = re.compile(
    rf"[一二三四五六七八九十]+、((?:{FESTIVAL_NAMES})(?:[、，](?:{FESTIVAL_NAMES}))*)[：:]"
)
CHINESE_DATE = re.compile(r"(?:(\d{4})年)?(?:(\d{1,2})月)?(\d{1,2})日")


def extract_dates(text: str, year: int) -> list[date]:
    month = None
    days = []
    for found_year, found_month, day in CHINESE_DATE.findall(text):
        if found_year:
            year = int(found_year)
        elif found_month == "1" and month == 12:
            year += 1
        if found_month:
            month = int(found_month)
        if month is None:
            raise ValueError(f"日期缺少月份（{text}）")
        days.append(date(year, month, int(day)))
    return days


def parse_notice(year: int, html: str) -> dict:
    text = unescape(re.sub(r"<[^>]+>", "", html))
    text = re.sub(r"\s+|[（(][^）)]*[）)]", "", text)
    title = f"国务院办公厅关于{year}年部分节假日安排的通知"
    if title not in text:
        raise ValueError(f"中国政府网通知标题与 {year} 年不符")
    parts = SECTION.split(text.split("节假日期间", 1)[0])
    names = [name for group in parts[1::2] for name in re.split("[、，]", group)]
    if sorted(names) != sorted(FESTIVALS):
        raise ValueError(f"{year} 年节假日通知的节日条目不完整")

    holidays = []
    makeup_days = set()
    for section in parts[2::2]:
        period, marker, details = section.partition("放假")
        dates = extract_dates(period, year)
        if not marker or len(dates) not in (1, 2):
            raise ValueError(f"{year} 年节假日通知中的休假区间无法识别")
        first, last = dates[0], dates[-1]
        if not (first <= last and first.year <= year <= last.year):
            raise ValueError(f"无效休假区间 {first} 至 {last}")
        holidays.append([first.isoformat(), last.isoformat()])

        for sentence in details.split("。"):
            if sentence.endswith("上班"):
                workdays = extract_dates(sentence, year)
                if not workdays or any(day.year != year or day.weekday() < 5 for day in workdays):
                    raise ValueError(f"{year} 年节假日通知中的补班日期无法识别")
                makeup_days.update(workdays)

    return {
        "holidays": sorted(holidays),
        "makeup_days": [day.isoformat() for day in sorted(makeup_days)],
    }


def read_gov_notice(year: int, source: str) -> dict:
    if not is_gov_cn(source):
        raise ValueError("放假调休通知需要中国政府网链接")
    with urlopen(source, timeout=15) as response:
        if not is_gov_cn(response.geturl()):
            raise ValueError("放假调休通知跳转到了非中国政府网站")
        html = response.read().decode(response.headers.get_content_charset() or "utf-8")
    return {"source": source, **parse_notice(year, html)}


def main() -> None:
    calendar = json.loads(CALENDAR_PATH.read_text(encoding="utf-8"))
    year = max(map(int, calendar)) + 1
    try:
        with urlopen(f"{HOLIDAY_DATA}/{year}.json", timeout=15) as response:
            index = json.load(response)
        source = next((url for url in index.get("papers", []) if is_gov_cn(url)), None)
        if not source or index["year"] != year:
            raise ValueError(f"未找到 {year} 年中国政府网的通知链接")
        published = read_gov_notice(year, source)
    except HTTPError as exc:
        if exc.code == 404:
            print(f"尚未取得 {year} 年中国政府网的调休通知")
        else:
            print(f"节假日源返回 HTTP {exc.code}，继续使用本地日历", file=sys.stderr)
        return
    except (URLError, TimeoutError, KeyError, TypeError, ValueError) as exc:
        print(f"节假日源暂不可用（{exc}），继续使用本地日历", file=sys.stderr)
        return

    calendar[str(year)] = published
    content = json.dumps(calendar, ensure_ascii=False, indent=2) + "\n"
    write_file(CALENDAR_PATH, content.encode("utf-8"))
    print(f"已更新 {year} 年放假调休安排")


if __name__ == "__main__":
    main()

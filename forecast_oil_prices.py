"""每日测算下一轮国内成品油调价幅度，按窗口保存 CSV。"""

import csv
import io
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from html.parser import HTMLParser
from pathlib import Path
from itertools import chain
from statistics import median
from urllib.request import Request, urlopen

from oil_price_windows import (
    ANCHOR, BEIJING, CALENDAR_PATH, PROJECT_DIR, WorkCalendar,
    calculate_windows, load_calendar, write_file,
)


FORECAST_DIR = PROJECT_DIR / "forecasts"
JLC_URL = "https://oil.315i.com/chengpy.html"
SCI_URL = "https://energy.sci99.com/product/refined_oil"
THRESHOLD = Decimal("50")
GASOLINE_FACTOR = Decimal("0.00078")
DIESEL_FACTOR = Decimal("0.00085")
ROW_DATE = "记录日期"
QUOTE_DATE = "最新测算日期"
RAW = "测算调幅_元每吨"
PREDICTION = "预测调幅_元每吨"
CSV_FIELDS = (
    ROW_DATE, "调价窗口", QUOTE_DATE, "数据状态", RAW, PREDICTION, "预测结果",
    "92号汽油估算_元每升", "0号柴油估算_元每升",
    "金联创测算日", "金联创_元每吨", "卓创资讯测算日", "卓创资讯_元每吨",
)

JLC_SECTION = re.compile(
    r"对应幅度\s*[（(]\s*元\s*[/／]\s*吨\s*[）)]\s*"
    r"(\d{1,2})月\s*(\d{1,2})日(.{1,160}?)"
    r"工作日\s*[：:]\s*\d{1,2}\s*窗口期\s*[：:]\s*"
    r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日"
)
SCI_SECTION = re.compile(
    r"预测幅度\s*[：:]\s*(.{1,120}?)\s*监测日期\s*[：:]\s*"
    r"第\s*\d{1,2}\s*个工作日\s*调价窗口\s*[：:]\s*"
    r"(\d{1,2})月\s*(\d{1,2})日(?:\s*24\s*时)?\s*"
    r"更新时间\s*[：:]\s*(\d{4}-\d\d-\d\d)"
)
AMOUNT = re.compile(r"(上调|下调|上涨|下跌)\s*(\d+(?:\.\d+)?)\s*元\s*[/／]\s*吨")


@dataclass(frozen=True)
class Quote:
    name: str
    published: date
    yuan_per_ton: Decimal


class PageText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = False

    def handle_starttag(self, tag, attrs) -> None:
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag) -> None:
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def fetch_text(url: str) -> str:
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; china-oil-ics/1.0)"})
    with urlopen(request, timeout=12) as response:
        raw = response.read()
        encoding = response.headers.get_content_charset() or "utf-8"
    try:
        html = raw.decode(encoding)
    except UnicodeDecodeError:
        html = raw.decode("gb18030")
    parser = PageText()
    parser.feed(html)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def parse_amount(value: str) -> Decimal:
    match = AMOUNT.search(value)
    if match:
        direction, digits = match.groups()
        magnitude = Decimal(digits)
        return -magnitude if direction in {"下调", "下跌"} else magnitude
    if re.search(r"搁浅|不作调整|不调整|不调价|零调整|(?<![0-9.])0\s*元\s*[/／]\s*吨", value):
        return Decimal(0)
    raise ValueError("未识别调幅")


def parse_jlc(text: str, today: date, window: date) -> Quote:
    match = JLC_SECTION.search(text)
    if not match:
        raise ValueError("未找到原油变化率栏")
    month, day, description, year, target_month, target_day = match.groups()
    if date(int(year), int(target_month), int(target_day)) != window:
        raise ValueError("来源的调价窗口与当前窗口不符")
    month, day = int(month), int(day)
    report_year = window.year - ((month, day) > (window.month, window.day))
    published = date(report_year, month, day)
    if published > today:
        raise ValueError("来源的发布日期晚于记录日")
    return Quote("金联创", published, parse_amount(description))


def parse_sci(text: str, today: date, window: date) -> Quote:
    match = SCI_SECTION.search(text)
    if not match:
        raise ValueError("未找到成品油调价栏")
    description, month, day, published = match.groups()
    published = date.fromisoformat(published)
    month, day = int(month), int(day)
    target_year = published.year + ((month, day) < (published.month, published.day))
    if date(target_year, month, day) != window or published > today:
        raise ValueError("来源的调价窗口或发布日期不符")
    return Quote("卓创资讯", published, parse_amount(description))


def fetch_quotes(today: date, window: date) -> list[Quote]:
    def get(source):
        name, url, parser = source
        try:
            return parser(fetch_text(url), today, window)
        except (OSError, ValueError) as exc:
            print(f"{name}暂不可用（{exc}）", file=sys.stderr)
            return None

    sources = (("金联创", JLC_URL, parse_jlc), ("卓创资讯", SCI_URL, parse_sci))
    with ThreadPoolExecutor(max_workers=2) as pool:
        return [quote for quote in pool.map(get, sources) if quote is not None]


def next_window(today: date, calendar: WorkCalendar) -> date | None:
    dates = chain((ANCHOR,), calculate_windows(ANCHOR, calendar))
    return next((day for day in dates if day >= today), None)


def snapshot(today: date, window: date, quotes: list[Quote], history: list[dict]) -> dict:
    previous = max(
        (row for row in history if row[RAW] and row[ROW_DATE] <= today.isoformat()),
        key=lambda row: (row[QUOTE_DATE], row[ROW_DATE]),
        default=None,
    )
    latest = max((quote.published for quote in quotes), default=None)
    if previous and (latest is None or latest.isoformat() < previous[QUOTE_DATE]):
        status = "当日测算" if previous[QUOTE_DATE] == today.isoformat() else "沿用最近测算"
        return {**previous, ROW_DATE: today.isoformat(), "数据状态": status}

    row = {ROW_DATE: today.isoformat(), "调价窗口": window.isoformat()}
    if latest is None:
        return {**row, "数据状态": "无可用测算"}

    raw = median(quote.yuan_per_ton for quote in quotes if quote.published == latest)
    prediction = raw if abs(raw) >= THRESHOLD else Decimal(0)
    direction = "预计不调" if prediction == 0 else ("预计上调" if prediction > 0 else "预计下调")
    row.update({
        QUOTE_DATE: latest.isoformat(),
        "数据状态": "当日测算" if latest == today else "沿用最近测算",
        RAW: format(raw, "f"),
        PREDICTION: format(prediction, "f"),
        "预测结果": direction,
        "92号汽油估算_元每升": per_liter(prediction, GASOLINE_FACTOR),
        "0号柴油估算_元每升": per_liter(prediction, DIESEL_FACTOR),
    })
    for quote in quotes:
        row[f"{quote.name}测算日"] = quote.published.isoformat()
        row[f"{quote.name}_元每吨"] = format(quote.yuan_per_ton, "f")
    return row


def per_liter(prediction: Decimal, factor: Decimal) -> str:
    value = (prediction * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return format(value, "+.2f") if value else "0.00"


def record_forecast(today: date, window: date, quotes: list[Quote]) -> tuple[Path, dict]:
    path = FORECAST_DIR / f"{window.isoformat()}.csv"
    history = []
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames != list(CSV_FIELDS):
                raise ValueError(f"历史 CSV 字段不符（{path.name}）")
            history = list(reader)

    row = snapshot(today, window, quotes, history)
    by_date = {item[ROW_DATE]: item for item in history}
    by_date[today.isoformat()] = row
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(by_date[key] for key in sorted(by_date))
    content = output.getvalue().encode("utf-8-sig")
    if not path.exists() or path.read_bytes() != content:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_file(path, content)
    return path, row


def main() -> int:
    try:
        today = datetime.now(BEIJING).date()
        calendar = load_calendar(CALENDAR_PATH)
        window = next_window(today, calendar)
        if window is None:
            print("官方调休表覆盖范围内没有可预测的调价窗口")
            return 0
        quotes = fetch_quotes(today, window)
        path, row = record_forecast(today, window, quotes)
        print(f"{today} → {window} 窗口（北京时间 24:00）")
        if PREDICTION in row:
            print(f"{row['预测结果']} {row[PREDICTION]} 元/吨，测算 {row[RAW]} 元/吨（{row['数据状态']}，{row[QUOTE_DATE]}）")
        else:
            print(row["数据状态"])
        print(f"预测历史 {path}")
        return 0
    except (KeyError, TypeError, ValueError, OSError, csv.Error) as exc:
        print(f"记录失败（{exc}）", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

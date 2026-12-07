# 国内成品油调价窗口日历

订阅国内汽、柴油调价窗口。默认滚动提供未来 **80 轮**，约三年。每个窗口固定有两条全天提醒，**即使当期不调价，也会保留对应日期的两条提醒**。

## 订阅

| 方式 | 地址 |
| --- | --- |
| jsDelivr CDN | [https://cdn.jsdelivr.net/gh/immoke/china-oil-ics@main/china-oil.ics](https://cdn.jsdelivr.net/gh/immoke/china-oil-ics@main/china-oil.ics) |
| GitHub Raw | [https://raw.githubusercontent.com/immoke/china-oil-ics/main/china-oil.ics](https://raw.githubusercontent.com/immoke/china-oil-ics/main/china-oil.ics) |

复制地址，在日历客户端选择通过网址订阅。客户端和 CDN 各自决定刷新时间。定期订阅可接收后续更新。

## 日历里有什么

| 日期 | 标题 |
| --- | --- |
| 调价窗口的前一天 | 明天0时油价调整 |
| 调价窗口当天 | 今日0时油价调整 |

以 12 月 10 日的窗口为例，提醒落在 12 月 9 日和 12 月 10 日。根据发改委机制，窗口时间为北京时间 12 月 10 日 24:00，即 12 月 11 日 00:00。实际是否调价以当期公告为准。[《石油价格管理办法》第七条](https://www.ndrc.gov.cn/xxgk/zcfb/tz/201601/W020190905506573420251.pdf#page=2)

## 日期怎么算

从 2026-11-26 的调价窗口开始，向后每 10 个工作日生成一轮。放假日期跳过，指定的周末补班计入。尚未公布调休安排的年份，按法定假日和公历农历对照表估算，受影响的事件会在说明中标出。[起算窗口公告](https://www.ndrc.gov.cn/xwdt/xwfb/202611/t20261126_1409082.html) · [全国年节及纪念日放假办法](https://app.www.gov.cn/govdata/gov/202411/12/521605/article.html) · [香港天文台对照表](https://www.hko.gov.hk/tc/gts/time/conversion1_text.htm)

## 自动更新

[GitHub Actions 配置](.github/workflows/update.yml)在**北京时间每周一 01:00**运行，也可在 Actions 中手动启动。每次检查下一份正式年度调休数据、重新生成滚动日历，文件有变化时更新默认分支。调休数据源暂不可用时，继续使用仓库中的日历表。[holiday-cn](https://github.com/NateScarlet/holiday-cn)

## 本地生成

需要 Python 3.10 或更新版本，使用标准库。

```bash
python oil_price_windows.py
python oil_price_windows.py --start-date="2026-12-07" --times=80
```

`--start-date` 默认为北京时间今天，`--times` 默认为 80。生成的文件为 [china-oil.ics](china-oil.ics)。

## 参考

- [chinese-oil-price-data](https://github.com/luckkyboy/chinese-oil-price-data)
- [oil-pricing-ics](https://github.com/xezzon/oil-pricing-ics/tree/gh)

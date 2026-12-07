# 国内成品油调价窗口日历

订阅国内汽、柴油调价窗口。默认最多生成未来 **80 轮**，截至中国政府网公布的年度调休安排覆盖范围。每轮有两条北京时间 09:00 的提醒，**即使当期不调价，也会保留对应日期的两条提醒**。

## 订阅

| 方式 | 地址 |
| --- | --- |
| jsDelivr CDN | [https://cdn.jsdelivr.net/gh/immoke/china-oil-ics@main/china-oil.ics](https://cdn.jsdelivr.net/gh/immoke/china-oil-ics@main/china-oil.ics) |
| GitHub Raw | [https://raw.githubusercontent.com/immoke/china-oil-ics/main/china-oil.ics](https://raw.githubusercontent.com/immoke/china-oil-ics/main/china-oil.ics) |

复制地址，在日历客户端选择通过网址订阅。客户端和 CDN 各自决定刷新时间。定期订阅可接收后续更新。

## 日历里有什么

| 日期 | 时间（Asia/Shanghai） | 标题 |
| --- | --- | --- |
| 调价窗口的前一天 | 09:00 | 明天0时油价调整 |
| 调价窗口当天 | 09:00 | 今日0时油价调整（已完成） |

以 12 月 10 日的窗口为例，提醒在 12 月 9 日 09:00 和 12 月 10 日 09:00。根据发改委机制，窗口时间为北京时间 12 月 10 日 24:00，即 12 月 11 日 00:00。实际是否调价以当期公告为准。[《石油价格管理办法》第七条](https://www.ndrc.gov.cn/xxgk/zcfb/tz/201601/W020190905506573420251.pdf#page=2)

## 日期怎么算

从 2026-11-26 的调价窗口开始，向后每 10 个工作日生成一轮。放假和周末补班日期取自中国政府网（`gov.cn`）的国务院办公厅年度通知。放假跳过，指定的周末补班计入。官方调休表覆盖到哪一年，窗口就算到哪一年年底。[起算窗口公告](https://www.ndrc.gov.cn/xwdt/xwfb/202611/t20261126_1409082.html) · [年度调休安排与来源](work_calendar.json)

## 自动更新

[GitHub Actions 配置](.github/workflows/update.yml)在**北京时间每周一 01:00**运行，也可在 Actions 中手动启动。脚本通过 holiday-cn 查找下一年通知的链接，直接从中国政府网通知读取放假和补班日期。通知尚未发布或暂时无法读取时，沿用仓库中已有的官方日历。文件有变化时更新默认分支。

## 每日调幅预测

[每日预测 workflow](.github/workflows/daily-forecast.yml) 按北京时间每天 10:30 运行，周末和法定节假日也记录。每次选择按官方调休表推算的最近一轮窗口，窗口结束后切换到下一轮。

[预测历史](forecasts/) 每轮一个 CSV，文件名是对应的窗口日期。每天保存一行，包括机构测算日期、原始测算幅度、经过 50 元/吨门槛后的预测、每升粗略折算值和各机构的数值。同日重跑更新当日一行，旧日期的记录保留。来源没有新测算时沿用同一轮最近测算并标出日期。没有同轮可用测算时，记录“无可用测算”，金额留空。

脚本以当前窗口最新测算日的可用机构调幅取中位数，调幅绝对值低于 50 元/吨时预测不调。92 号汽油和 0 号柴油按每 100 元/吨约变动 0.078 元/升和 0.085 元/升折算，实际售价以各省公告为准。[金联创](https://oil.315i.com/chengpy.html) · [卓创资讯](https://energy.sci99.com/product/refined_oil) · [《石油价格管理办法》](https://www.ndrc.gov.cn/xxgk/zcfb/tz/201601/W020190905506573420251.pdf#page=2)

```bash
python forecast_oil_prices.py
```

## 本地生成

需要 Python 3.10 或更新版本，使用标准库。

```bash
python oil_price_windows.py
python oil_price_windows.py --start-date="2026-12-07" --times=80
```

`--start-date` 默认为北京时间今天，`--times` 默认为 80，是导出窗口数的上限。生成的文件为 [china-oil.ics](china-oil.ics)。覆盖范围内没有可用窗口时，跳过文件写入。

## 致谢

- 感谢 [NateScarlet/holiday-cn](https://github.com/NateScarlet/holiday-cn) 提供开源工作日历和国务院办公厅放假通知链接。
- 感谢 [luckkyboy/chinese-oil-price-data](https://github.com/luckkyboy/chinese-oil-price-data) 提供调价窗口日期的数据参考。
- 感谢 [xezzon/oil-pricing-ics](https://github.com/xezzon/oil-pricing-ics/tree/gh) 提供 ICS 订阅和发布方式的参考。

# 历史大事件时间线数据库（公元前—2026-12-17）

[![validate-timeline](https://github.com/zdbpython/history-timeline/actions/workflows/validate.yml/badge.svg)](https://github.com/zdbpython/history-timeline/actions/workflows/validate.yml)
[![release](https://img.shields.io/github/v/release/zdbpython/history-timeline)](https://github.com/zdbpython/history-timeline/releases)

> GitHub：https://github.com/zdbpython/history-timeline
>
> GitHub 版本只提交最终数据与可复现脚本，**不提交 `data/raw/` 的 156.1 MB 中间响应**；克隆后运行抓取脚本可重建。
>
> 158,152 条带完整「年-月-日」的历史记录 ｜ 366 天全覆盖 ｜ 公元前 292 条 ｜ 2 月 29 日 226 条 ｜ 验收 34/34 通过
>
> 主键不是「月-日」，而是可排序、可精确查询的 `date_full`；公元后用 `YYYY-MM-DD`，公元前用负数年份 `-YYYY-MM-DD`。

## 1. 交付清单

| 文件/目录 | 说明 |
|---|---|
| `data/timeline.csv` | 全量时间线，UTF-8 BOM，44.4 MB，按年份/月/日升序 |
| `data/timeline.json` | 同一份数据的 JSON 数组，95.8 MB |
| `data/by_day/MM-DD.json` | 366 个「月-日」索引，供“历史上的今天”直接读取，95.8 MB |
| `data/china_modern.csv` | 中国近现代专题（自动标记 `region=CN` 的事件），5,148 条 |
| `data/china_modern_curated.csv/.json` | 512 条人工专题条目，含 `aliases`、来源链接、备注 |
| `data/official_chronology.csv` | 940 条《中华人民共和国大事记》2019/2009 合并去重条目 |
| `data/wikimedia_selected.csv` | 604 条 Wikimedia selected feed 条目（已抓 121/366 天） |
| `data/textbook_volumes.csv` | 59 册教材的册次、321 单元、531 条课目录 |
| `data/textbook_undated_people.csv` | 11 位无确证月日人物 |
| `data/textbook_extracted_events.csv` | 59 册正文抽出的 696 条带完整年月日段落 |
| `data/textbook_extracted_people.csv` | 59 册正文提及的 751 条人物 |
| `data/china_modern_coverage.json` | 中国近现代覆盖报告：187/187 年、366/366 个 MM-DD、6.55% 具体日期 |
| `query.py` | 查询具体日期 / 月-日，支持公元前、2 月 29 日、`--json` |
| `scripts/fetch_sources.py` | 可复跑抓取脚本，原始响应落盘 `data/raw/`，断点续跑、限速、重试 |
| `scripts/build_timeline.py` | 清洗、去重、打分、生成三个交付数据文件 |
| `scripts/validate.py` | 自动验收：日期、索引、公元前、2/29、四条验收事件排名 |
| `config/curated_seeds.json` | 39 条重点事件种子（含 4 条验收事件），可编辑 |
| `config/scoring.json` | 可调关键词权重、类型基础分、跨源加分 |
| `data/build_report.json` | 本次构建统计 |
| `data/validation_report.json` | 本次验收明细 |
| `data/source_status.json` | 8 个候选源实测结果 |

## 2. 需求口径与最终结果

- **完整时间线**：公元前 4713 年—2026-12-17（`as_of` 取构建当天；当年未来的日期自动排除）。
- **精确日期**：每条记录都有 `year`、`month`、`day`，并生成 `date_full`；没有年份的节日、无年份的“月-日”条目一律不进入主库。
- **类型**：`event`（事件，38,142 条）、`birth`（出生，77,258 条）、`death`（逝世，42,752 条）。
- **排序**：`timeline.csv` / `timeline.json` 按 `(year, month, day, -score)` 升序；同一个具体日期内按重要性降序。
- **“历史上的今天”**：`data/by_day/07-20.json` 等 366 个文件，每个文件内按分数降序。
- **验收结果**：4 条指定事件在各自具体日期均排第一。
- **中国近现代专题**：512 条人工条目 + 940 条官方大事记；合计 **999 条净新增**（208 + 791），其余与已有事件合并，不重复计数；覆盖 187/187 个年份、366/366 个 MM-DD，具体日期覆盖率 6.55%。
- **Wikimedia selected 补充**：已通过 Cloudflare Worker 抓取 121/366 天，解析 604 条，476 条与已有事件合并、128 条净新增；全库净新增合计 **1,127 条**。

## 3. 数据源实测（8 个候选，先测后用）

实测时间：2026-12-17 12:22（Asia/Shanghai）。直连不可达的源通过本机临时代理补测；完整机器可读结果见 [`data/source_status.json`](data/source_status.json)。

| 候选源 | 类型 | 实测可达性 | 样本/数据量 | 年份字段 | 结论 |
|---|---|---|---|---|---|
| [history-today-cn](https://github.com/coco23888/history-today-cn) | GitHub 开源数据集 | 200，jsDelivr 镜像 10.2 MB | 366 天；样本 182 条/天，173 条有 `year`，缺的从正文年份补 | ✅ 有 | **主源**；简体中文，已清洗，62,399 条可用 |
| [百度百科·历史上的今天](https://baike.baidu.com/calendar) | 官方 CMS 静态 JSON | 200，380 KB/月 | 12 个月 JSON；样本 397 条，397 条有 `year` | ✅ 有 | **次源**；中文，4,732 条可用，带词条链接 |
| [Muffinlabs History API](https://history.muffinlabs.com/) | 免费 API | 200，427 KB/天 | 366 天；原始 Events/Births/Deaths = 140,042 条 | ✅ 有 | **英文事件 + 出生/逝世补充**；保留 89,624 条有实质描述者 |
| [Wikimedia OnThisDay API](https://api.wikimedia.org/feed/v1/wikipedia/zh/onthisday/selected/7/20) | 官方 API | 直连/浏览器超时；Cloudflare Worker 代理 200，约 50–80 KB/天 | 121 天样本 → 604 条，均有 `year` | ✅ 有 | 已部分入库；`selected` 每日≤4–6 条，剩余天受 429 限速待补 |
| [Wikidata SPARQL](https://query.wikidata.org/) | 官方结构化 API | 直连 000；代理 200 但返回 203 B 错误体 | 无可解析结果 | ✅ 理论上有 | 未采用；需稳定放行 query.wikidata.org，并处理日期精度 |
| [API Ninjas Historical Events](https://api-ninjas.com/api/historicalevents) | 付费/需注册 API | 400（无 key） | 需注册 | ✅ 有 | 未采用；`fetch_sources.py` 已留 `API_NINJAS_KEY` 接口 |
| [OnThisDay.com](https://www.onthisday.com/) | 可爬网页 | 代理 403 | HTML | ✅ 有 | 未采用；反爬明确 |
| [History.com This Day in History](https://www.history.com/this-day-in-history) | 可爬网页 | 代理 200，465 KB HTML | HTML | ✅ 有 | 未采用；HTML 解析成本高，且条款/反爬不适合批量抓 |

> 选源优先级：带完整年份的结构化数据/API > 可爬网页 > 需注册 API。只有“月-日”没有“年”的源，不论页面多漂亮，都不进入主库。
>
> Wikipedia 系（中文数据集、Muffinlabs、Wikimedia API）同属一个知识家族：`sources` 会保留全部来源，但跨源加分只按 `wikipedia` / `baidu` / `curated` / `china_modern` / `official` / `wikimedia` 六个独立家族计算，避免把同一套维基内容重复算成多源佐证。

### 3.1 中国近现代专题层（本轮补充）

- **512 条**人工专题条目，优先中学历史/大众通识级事件，全部精确到公历 `YYYY-MM-DD`。
- **208 条净新增**进主库；**304 条**与主库已有事件是同一件事，只增加 `ChinaModern` 来源，不重复插入。
- **940 条官方大事记**：2019 版 699 条 + 2009 版 518 条，按“同日 + 文本覆盖率/高辨识度关键词”合并去重；**791 条净新增**，149 条并入已有事件，不重复插入。
- 覆盖：**187/187 个年份**（1840–2026）、**366/366 个 MM-DD**、4,473 个具体日期（6.55%）。
- 这个口径**不承诺** 1840—今天每个具体日期都有广为人知事件；硬凑 68,287 天会引入大量日常新闻，违背“广为人知”的要求。
- **Wikimedia selected feed**：Cloudflare Worker 反代 `https://wikimedia.268268268.xyz`，已抓 121/366 天；604 条精选条目，476 条并入已有事件、128 条净新增。Wikimedia 对高频请求返回 429，尚未跑满 366 天；剩余天可分批慢速补抓。
- 人民日报电子版页面本次返回 403，未作为逐条 URL；正文以可访问的新华网/中国理论网/中新网为准。
- 清单：[china_modern_curated.csv](data/china_modern_curated.csv) ｜ [china_modern_coverage.json](data/china_modern_coverage.json)

### 3.2 教材常考层（最高优先）

按“小学/初中/高中教材中出现过、广为人知”的标准单独维护：

- **72 条教材事件**：72/72 已命中或补入；优先级 **130**。
- **126 位教材人物**：123 位有精确出生/逝世日期（115 位命中已有记录 + 8 位补入）；优先级 **90**。
- **全册目录**：**59 册**（语文/历史/道德与法治/思想政治；小学—高中），**321 个单元 / 531 条课目录**；36 个实体已映射到具体册次/课。
- **正文抽取**：59 册 PDF **全部带原生文字层**，共约 **398 万字符**，未做 OCR；抽出 **696 条带完整年月日的事件段落**（508 条净新增、188 条合并）和 **751 条人物提及**（全部命中现有出生/逝世记录，0 条新增）。
- 剩余 **11 位**（老子、墨子、韩非、司马迁、张衡、陶渊明、关汉卿、罗贯中、施耐庵、吴承恩、吴敬梓）生卒月日无确证，**没有伪造精确日期**，单列在 `textbook_undated_people.csv`。
- 字段：`textbook=true`、`textbook_levels`、`textbook_subjects`、`textbook_must=true`、`textbook_ids`、`textbook_volumes`、`textbook_lessons`。
- 清单：[textbook_index.json](config/textbook_index.json) ｜ [textbook_volumes.json](config/textbook_volumes.json) ｜ [textbook_volumes.csv](data/textbook_volumes.csv) ｜ [textbook_coverage.json](data/textbook_coverage.json)
- 正文来源：[textbook_extracted_events.csv](data/textbook_extracted_events.csv) ｜ [textbook_extracted_people.csv](data/textbook_extracted_people.csv)

> 说明：电子课本网语文册页主要公开“单元”目录，单课正文是图片；因此语文多为单元级索引，历史/道法/思政能到课。没有把图片页 OCR 成假课名。

查询：

```bash
python query.py 1969-07-20 --textbook
python query.py 07-20 --textbook --level 初中 --subject 历史
python query.py 1881-09-25 --textbook --type birth
```

### 3.3 社区实践参考（本仓库采纳的约定）

发布前参考了几个同类项目的常见做法：

| 项目 | 做法 | 本仓库采纳 |
|---|---|---|
| [history-today-cn](https://github.com/coco23888/history-today-cn) | 366 天数据、稳定 ID、审计脚本、LICENSE/NOTICE、数据字典 | 366 个 `by_day` 索引 + 自动验收 + 许可拆分 |
| [muffinista/really-simple-history-api](https://github.com/muffinista/really-simple-history-api) | API 服务 + 原始页面解析 + 可重跑抓取 | 原始响应本地缓存、断点续跑、单源失败不阻塞 |
| [ctrl-maud/slashyear](https://github.com/ctrl-maud/slashyear) | 每条事件保留维基修订/引用出处 | 每条记录保留 `sources`/`url`，重点事件多源合并 |
| [MarketingPipeline/OnThisDay.js](https://github.com/MarketingPipeline/OnThisDay.js) | 按日期取“历史上的今天”的轻量接口 | `query.py` 支持 `YYYY-MM-DD` 与 `MM-DD` 两种入口 |

共同规律：**最终数据 + 可复现脚本 + 数据字典 + 许可/署名 + 自动校验**，比把几百 MB 原始缓存塞进仓库更重要。因此 GitHub 仓库排除 `data/raw/`，但保留完整抓取代码。

## 4. 清洗、去重、合并

### 4.1 年份与日期

- `"前153"` / `"公元前221"` / `"-45"` → 负数年份：`-153`、`-221`、`-45`。
- `"1969"` / `"1969年"` / `"70"` → 正数年份。
- `year` 字段为空但正文以「前4713年：…」开头时，从正文补年份，并写入 `flags=year_from_text`。
- 年份 `0`、超过 2030、低于 -5000、无法解析的条目：删除并计数（本次删除未知/非法年份 529 条）。
- 节日、纪念日、只有「月-日」的条目：删除（本次 1,967 条）。
- `date_full`：
  - 公元后：`1969-07-20`、`0045-03-15`（年份补足 4 位）
  - 公元前：`-0045-03-15` 表示公元前 45 年 3 月 15 日；`year=-45`
  - 历史纪年没有公元 0 年；`-1` 表示公元前 1 年。
- 2 月 29 日单独保留并索引；本次 226 条。非闰年的 2/29 会加 `flags=nonleap_feb29`（本次无）。
- 农历、跨年表述：不擅自改日期。来源日期页本身给的是公历索引，正文出现「农历」「除夕」「12月31日夜」时写 `flags=lunar_text` / `cross_year_text`，保留原索引，便于人工复核；本次分别标记 6 条、4 条。没有可靠转换表时，硬改日期比标记更危险。

### 4.2 HTML 与文本

- 去掉 `<a>`、`<br>` 等标签，反转义 `&nbsp;`，清理 `[1]` 类角标、`更多>>`。
- 百度条目采用「标题 + 描述」；若描述已包含标题则不重复拼接。
- 正文最长 320 字，优先在句号/分号处截断；保留完整可读性。
- 出生/逝世条目海量，Muffinlabs 原始 120,031 条；主库只保留描述 ≥50 字者（89,624 条中 69,613 条出生/逝世），过滤掉 49,775 条只有姓名/极短描述的条目；原始响应仍保留在 `data/raw/muffinlabs/`。

### 4.3 去重合并

1. **精确去重**：同一 `year + month + day + type + 规范化文本` 只留一条；本次 3 条。
2. **近似去重**：同一日期/年份/类型内，中文按字符二元组 Jaccard ≥ 0.40 或包含关系合并；英文按词元 Jaccard ≥ 0.65。标题与「标题 + 描述」的包含关系直接合并；本次 199 条。
3. **重点事件种子合并**：39 条种子按别名（中英文）匹配同日同年事件，合并来源后以种子文案为准；本次 37 条命中、2 条新增（源库当天没有对应条目）。
4. **跨语言**：没有高置信度别名时不强行合并。比如 1969-07-20 的足球战争在中英文各有一条，保留两条并各自有来源；不做“看起来像就合并”的高风险操作。重点事件（阿波罗、开国大典、莱特兄弟、日本投降等）已通过别名合并为一条，并带 4 个来源。
5. **中国近现代专题**：512 条人工条目按“同日 + 类型 + 别名/文本”匹配；208 条在主库没有对应事件，作为净新增；304 条与已有事件是同一条，只把 `ChinaModern` 加入来源，**不重复插入**。
6. **官方大事记**：940 条 2019/2009 合并条目按“同日 + 文本覆盖率 + 高辨识度关键词”匹配；791 条净新增，149 条并入已有事件；2019 版优先，2009 版只补缺口。

## 5. 统一 Schema

`timeline.json` 是数组；`by_day/MM-DD.json` 是 `{date_key, month, day, count, events}`；CSV 字段如下：

| 字段 | 类型 | 说明 |
|---|---|---|
| `date_full` | string | `1969-07-20` 或 `-0045-01-01` |
| `year` | int | 带符号年份；`-45` = 公元前 45 年 |
| `month` | int | 1–12 |
| `day` | int | 1–31；2/29 允许 |
| `event` | string | 事件描述 |
| `type` | string | `event` / `birth` / `death` |
| `score` | int | 重要性分数，同日排序依据 |
| `sources` | string | 管道分隔，如 `Curated|BaiduBaike|MuffinLabs|Wikipedia-ZH` |
| `source` | string | 主来源 |
| `url` | string | 主来源链接；百度条目为词条链接，维基为日期页/种子链接 |
| `score_detail` | string | 可解释打分拆解 |
| `flags` | string | `bc` / `leap_day` / `year_approx` / `year_from_text` / `lunar_text` / `cross_year_text` / `nonleap_feb29` |
| `seed` | bool | 是否重点种子事件 |
| `region` | string | 自动标记：`CN` 或空；中国近现代为 `CN` |
| `era` | string | `近代`（1840–1949）/ `现代`（1949–2026）/ 空 |
| `china_modern` | bool | 是否命中/新增中国近现代专题 |
| `official_chronology` | bool | 是否命中/新增《中华人民共和国大事记》 |
| `wikimedia_selected` | bool | 是否命中/新增 Wikimedia selected feed |
| `textbook` | bool | 是否教材常考事件/人物 |
| `textbook_levels` | string | 小学/初中/高中，管道分隔 |
| `textbook_subjects` | string | 历史/语文/科学等，管道分隔 |
| `textbook_must` | bool | 是否必须项 |
| `textbook_ids` | string | 教材清单稳定 ID |
| `textbook_volumes` | string | 命中的教材册次（管道分隔） |
| `textbook_lessons` | string | 命中的单元/课目录（管道分隔） |
| `note` | string | 人工备注（如验收说明） |

> CSV 为 Excel 兼容使用 `utf-8-sig`；Python 读取请用 `encoding="utf-8-sig"`。

## 6. 重要性打分（可解释、可调）

规则在 [`config/scoring.json`](config/scoring.json)，无需改代码即可调权重。

普通事件：

```text
score = 类型基础分
      + 关键词组加分（每组只算一次，封顶 40）
      + 跨来源家族加分（每个额外家族 +6，封顶 +12）
      + 链接/参考资料加分（最多 +3）
      + 百度推荐标记加分（+3）
```

重点种子：

```text
score = 种子 priority（95–140）
      + 跨来源家族加分
      + 链接加分
      + 推荐标记加分
```

中国近现代专题新增条目：

```text
score = 专题基础分 55
      + 跨来源家族加分
      + 链接加分
      + 推荐标记加分
```

官方大事记新增条目：

```text
score = 官方大事记基础分 60
      + 跨来源家族加分
      + 链接加分
      + 推荐标记加分
```

Wikimedia selected 新增条目：

```text
score = selected 基础分 55
      + 跨来源家族加分
      + 链接加分
      + 推荐标记加分
```

教材常考事件/人物：

```text
score = 教材事件 130 / 教材人物 90
      + 跨来源家族加分
      + 链接加分
      + 推荐标记加分
```

- 事件基础分 5；出生/逝世基础分 0。这样“名人出生/逝世”不会仅凭身份压过重大事件。
- 关键词组包括：首次/里程碑、登月/深空、投降/终战、建国/成立、独立/解放、革命/政变、战争/战役、条约/协定、发明/发现、灾难/事故、航天/太空、奥运/大会、王朝/帝国、国家元首。
- 每一行都有 `score_detail`，例如：
  `seed=140;family=+12;links=+3;recommend=+0;total=155`
- 同一具体日期内按 `score` 降序；全量时间线按日期升序、同日按分数降序。

## 7. 验收结果（34/34 PASS）

运行：

```bash
python scripts/validate.py
```

本次结果：

```text
PASS 时间线非空 :: rows=158152
PASS 时间线按年月日升序、同日按分数降序 :: numeric year sort (BC first)
PASS CSV 与 JSON 行数一致 :: csv=158152 json=158152
PASS 日期字段合法且 date_full 一致 :: bad=[] count=0
PASS 包含公元前记录 :: count=265 min_year=-4713
PASS 公元前日期格式正确 :: -0045-01-01
PASS 包含 2 月 29 日记录与索引 :: records=226 index=True
PASS by_day 覆盖 366 天 :: files=366
PASS by_day 索引内容/排序一致 :: bad=[] count=0
PASS by_day 计数汇总等于时间线 :: sum=158152 json=158152
PASS 验收 1969-07-20 排名第一 :: top=155 美国阿波罗11号登月舱...
PASS 验收 1949-10-01 排名第一 :: top=156 中华人民共和国开国大典...
PASS 验收 1903-12-17 排名第一 :: top=157 美国莱特兄弟...
PASS 验收 1945-08-15 排名第一 :: top=158 日本昭和天皇...
PASS 同一月-日按分数降序 :: bad=[]
PASS query.py 1969-07-20 命中 :: count=4 top=美国阿波罗11号...
PASS 任意日期 2026-01-01 可在索引中过滤 :: count=6
PASS 无完全重复事件 :: duplicate_groups=0
PASS 中国近现代专题导出存在 :: events=5148
PASS 中国近现代专题条目 >= 500 :: curated=512
PASS 官方大事记配置 >= 900 :: official=940
PASS 官方大事记净新增 >= 500 :: new=791
PASS Wikimedia selected 配置 >= 400 :: selected=604
PASS Wikimedia selected 净新增 >= 50 :: new=128
PASS 教材事件全部覆盖 :: 72/72
PASS 教材人物覆盖 >= 120 :: 123/126
PASS 教材全册目录 >= 50 册 :: volumes=59
PASS 教材单元/课目录 >= 400 :: units=321 lessons=531
PASS 教材实体映射到册次 >= 30 :: mapped=36
PASS 教材正文抽取事件 >= 500 :: new=508
PASS 教材正文抽取人物 >= 700 :: matched=751 new=0
PASS 教材 undated 说明存在 :: 11 位生卒月日不可考人物单独列明
PASS 中国近现代每年至少 1 条事件 :: missing=[]
PASS 中国近现代 366 个 MM-DD 全覆盖 :: 366/366
```

具体日期查询示例：

```bash
python query.py 1969-07-20 --limit 3
```

```text
# 1969-07-20 历史事件（共 4 条，按重要性排序，显示 3 条）

 1. 【155 分】1969-07-20 ｜ 事件
    美国阿波罗11号登月舱在月球静海着陆，尼尔·阿姆斯特朗随后成为首位踏上月球的人类。
    来源：Curated ｜ MuffinLabs ｜ BaiduBaike ｜ Wikipedia-ZH
    打分：seed=140;family=+12;links=+3;recommend=+0;total=155
```

## 8. 复跑

```bash
# 1) 抓取三源原始响应（已存在且可解析的文件自动跳过）
python scripts/fetch_sources.py --source all

# 2) 清洗、去重、打分、生成数据
python scripts/build_timeline.py

# 3) 自动验收
python scripts/validate.py

# 4) 查询
python query.py 1969-07-20
python query.py 07-20
```

仓库内置 GitHub Actions：`.github/workflows/validate.yml`，每次 push 自动跑 `validate.py` 并冒烟测试 `query.py`。

`wikimedia-daily.yml` 每天 09:10（Asia/Shanghai）补抓 30 天 Wikimedia selected feed，按 8 秒/请求限速；进度文件提交到 `data/wikimedia_selected/`，可断点续跑。当前已 121/366 天。

### 网络受限时的两种走法

```bash
# A. 本地代理（例如 Clash Verge / mihomo 的混合端口）
python scripts/fetch_sources.py --source all --proxy http://127.0.0.1:7899
python scripts/fetch_sources.py --probe --proxy http://127.0.0.1:7899

# B. 只用中文可达源（百度 + GitHub 数据集），Muffinlabs 失败不阻塞
python scripts/fetch_sources.py --source baike
python scripts/fetch_sources.py --source history-cn
python scripts/build_timeline.py

# C. 可选：补抓 4 个验收日的 Wikimedia 官方 API 抽查响应
python scripts/fetch_sources.py --source wikimedia-spot --proxy http://127.0.0.1:7899
```

- 每个源单独重试 3 次，429/5xx 退避；全局限速 0.34 秒/请求；单源失败只打印错误，不中断其它源。
- `data/raw/` 保留原始响应：`baike/01..12.json`、`muffinlabs/01-01..12-31.json`、`history-today-cn/merged.json`、`wiki-zh-Hans.json`；`wikimedia/` 另有 4 个验收日抽查响应，`wikimedia-selected/` 是 121 天 selected feed。
- 代理配置只在运行时通过 `--proxy` 传入，不写入仓库；订阅 token 不落盘、不打印。
- `API_NINJAS_KEY` 环境变量已预留；未配置时 `--source api-ninjas` 安全跳过。
- 反爬处理：百度请求带 `Referer`；GitHub raw 走 jsDelivr/gh-proxy 镜像；Wikimedia 走本机代理；403/406 的网页源直接放弃并换同类源，不硬撞、不伪造 cookie。

## 9. 查询脚本

```bash
python query.py 1969-07-20                  # 精确到日
python query.py 07-20                       # 每年 7 月 20 日
python query.py 07-20 --year 1969           # 月-日 + 年份
python query.py -0045-01-01                 # 公元前 45 年 1 月 1 日
python query.py 07-20 --type event          # 只看事件
python query.py 07-20 --region CN --era 现代 # 中国现代
python query.py 07-20 --limit 10            # 只看前 10
python query.py 07-20 --all                 # 全部
python query.py 07-20 --json                # 机器可读
```

- `query.py` 先读 `data/by_day/MM-DD.json`，再按 `year` 过滤；不加载 95.8 MB 的 `timeline.json`，日常查询约 0.1–0.2 秒。
- 负数日期直接作为第一个参数即可；若 shell 把 `-0045-...` 当选项，可写成 `python query.py -- -0045-01-01`。
- 中国近现代可用 `--region CN`、`--era 近代`、`--era 现代` 过滤；512 条专题清单见 `data/china_modern_curated.csv`。

## 10. 已知限制（不要假装没有）

1. **不是每一条都是“大事件”**：来源包含大量出生/逝世和中小事件，共 158,152 条。按 `score` 取前 N 或 `--type event` 使用；不要直接把 15 万条全部当“年度十大”。
2. **维基系来源不是独立三方**：`Wikipedia-ZH`、`MuffinLabs`、Wikimedia API 同源；跨源加分只算一个 `wikipedia` 家族。百度是独立中文源，`Curated` 是重点种子，`ChinaModern` 是人工专题层。
3. **跨语言重复保留**：没有高置信度别名时不强行合并中英文条目；重点事件已人工合并。若要做纯中文库，可用 `--type event` 并自行按 `event` 语言过滤；后续可加 `lang` 字段。
4. **公元前日期**：来源日期页给的是公历索引；早期历史纪年、儒略历/格里高利历转换、不同文明的历法起点存在争议。`-4713-01-01` 这类条目是历法纪元/传说日期，不等于现代考古学确认的事件日。
5. **农历/跨年**：只标记、不改日；日期页索引优先。需要严格农历换算时，应接入专门历法库并逐条复核。
6. **百度百科是 2014 年前后快照为主**：近年条目偏少；`source_status` 中已记录其样本与限制。百度内容版权归百度，本仓库仅做个人研究/索引，不声明版权、不商用。
7. **Wikimedia/Wikidata 在本机直连不可达**：本次通过临时代理补测；Wikidata 返回 203 B 错误体，未采用。复跑需要稳定网络/代理。
8. **排名不是“历史重要性”的客观真值**：分数是关键词 + 里程碑 + 跨源 + 链接的可解释启发式，适合“历史上的今天”排序，不等同学术评价。权重可改 `config/scoring.json`。
9. **中国近现代覆盖率仍不是 100%**：512 条人工专题 + 940 条官方大事记，合计 999 条净新增；具体日期覆盖 6.55%。如果强行补满 68,287 天，需要大量非“广为人知”的日常新闻，未采用。
10. **官方大事记来源限制**：人民日报电子版页面本次返回 403，未作为逐条 URL；2019 版以新华网/中国理论网全文、2009 版以中新网全文为准。人民网分页版可访问，但本轮没有逐页绑定每一页的 URL。

## 11. 来源与许可

- 中文维基数据经 [`history-today-cn`](https://github.com/coco23888/history-today-cn) 整理，遵循 **CC BY-SA 4.0**；转载/再分发需署名并以相同方式共享。原始条目来自中文维基百科“历史上的今天”日期页。
- Muffinlabs 数据来自 Wikipedia，遵循 Wikipedia 的 **CC BY-SA** 条款；API 本身免费但无 SLA。
- 百度百科内容版权归百度；本仓库仅保存抓取快照用于个人检索/研究，不再分发为商业产品。
- Wikimedia API 与 Wikidata 的内容遵循各自 Wikimedia 条款。
- 512 条 `ChinaModern` 专题条目的事实描述与链接主要来自维基日期页/词条和百度百科，遵循对应上游许可；不改变百度内容的版权归属。
- 940 条 `OfficialChronology` 来自新华社/中央党史和文献研究院《中华人民共和国大事记》2019 版与 2009 版，版权归原作者/发布机构；本仓库仅做检索索引与日期整理。
- 604 条 `WikimediaSelected` 来自 Wikimedia OnThisDay selected feed（中文），遵循 Wikipedia/Wikimedia 的 **CC BY-SA** 条款。
- 本项目代码采用 **MIT License**（见 [`LICENSE`](LICENSE)）；`data/` 下的数据文件按上游许可使用（Wikipedia 衍生内容为 **CC BY-SA 4.0**，百度内容版权归百度），详见 [`NOTICE.md`](NOTICE.md)。

## 12. 目录结构

```text
history-timeline/
├─ README.md
├─ LICENSE
├─ NOTICE.md
├─ query.py
├─ requirements.txt
├─ .github/workflows/validate.yml
├─ .github/workflows/wikimedia-daily.yml
├─ config/
│  ├─ curated_seeds.json       # 39 条重点种子
│  ├─ china_modern_events.json # 512 条中国近现代专题
│  ├─ official_chronology_events.json # 940 条官方大事记
│  ├─ wikimedia_selected_events.json  # 604 条 selected feed 条目
│  ├─ textbook_index.json             # 72 事件 + 126 人物
│  ├─ textbook_volumes.json           # 59 册 / 321 单元 / 531 课目录
│  ├─ textbook_extracted_events.json  # 696 条正文日期段落
│  ├─ textbook_extracted_people.json  # 751 条正文人物
│  └─ scoring.json             # 可调打分规则
├─ data/
│  ├─ timeline.csv
│  ├─ timeline.json
│  ├─ by_day/                  # 366 个 MM-DD.json
│  ├─ china_modern.csv
│  ├─ china_modern_curated.csv/.json
│  ├─ china_modern_coverage.json
│  ├─ official_chronology.csv
│  ├─ wikimedia_selected.csv
│  ├─ textbook_coverage.json
│  ├─ textbook_undated_people.csv
│  ├─ textbook_volumes.csv
│  ├─ textbook_extracted_events.csv
│  ├─ textbook_extracted_people.csv
│  ├─ textbook_text/           # 59 册 PDF/TXT（约 1.5GB，本地不提交）
│  ├─ wikimedia_selected/       # 已提交的 selected 进度（121 天）
│  ├─ RAW_README.md             # 原始缓存说明（raw/ 不提交）
│  ├─ build_report.json
│  ├─ validation_report.json
│  └─ source_status.json
├─ scripts/
   ├─ fetch_sources.py
   ├─ fetch_wikimedia_selected.py
   ├─ build_timeline.py
   ├─ parse_official_chronicle.py
   ├─ parse_wikimedia_selected.py
   ├─ fetch_textbook_pdfs.py
   ├─ extract_textbook_entities.py
   └─ validate.py
└─ infra/cloudflare-worker/wikimedia-proxy.js
```

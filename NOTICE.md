# 数据来源、署名与许可

本仓库的**代码**采用 MIT License（见 `LICENSE`）。
`data/timeline.csv`、`data/timeline.json`、`data/by_day/` 等**数据文件**是上游内容的衍生整理，按下列上游许可使用，**不适用 MIT**。

## 1. 中文维基 / history-today-cn

- 主源：中文维基百科「历史上的今天」日期页（366 天）。
- 整理与简体化：https://github.com/coco23888/history-today-cn
- 许可：**Creative Commons Attribution-ShareAlike 4.0 International（CC BY-SA 4.0）**
- 要求：再分发/修改需署名、注明许可、并以相同方式共享。
- 许可文本：https://creativecommons.org/licenses/by-sa/4.0/

本仓库的数据整理者：zdbpython / history-timeline contributors。
本仓库不是维基媒体基金会或 history-today-cn 的官方项目。

## 2. Muffinlabs History API

- 站点：https://history.muffinlabs.com/
- 数据来自 Wikipedia 的「On this day」内容。
- 许可：遵循 Wikipedia 的 **CC BY-SA** 条款；API 免费但无 SLA。
- 本仓库只保留英文事件用于交叉验证与补充，未上传其原始 366 天响应缓存。

## 3. 百度百科「历史上的今天」

- 页面：https://baike.baidu.com/calendar
- 百度百科 CMS 公开 JSON 快照（以 2014 年前后内容为主）。
- 版权归百度；本仓库仅做个人研究/检索用途，不声明版权、不商用、不再分发为商业产品。
- 本仓库不提交百度原始响应缓存；如需复跑请遵守百度网站条款与 robots/频率限制。

## 4. Wikimedia / Wikidata

- Wikimedia OnThisDay API：https://api.wikimedia.org/
- Wikidata：https://query.wikidata.org/
- 内容遵循各自 Wikimedia 条款；本仓库仅保存 4 个验收日的 Wikimedia 抽查响应，未批量分发。

## 5. 人工整理的种子事件

`config/curated_seeds.json` 中的 39 条种子由本项目人工整理，事实性描述尽量使用中性表述；涉及第三方百科的链接仅作为出处指引，不改变上游版权归属。

`config/china_modern_events.json` 与 `data/china_modern_curated.*` 中的 512 条中国近现代专题条目，事实描述与链接主要来自维基日期页/词条和百度百科词条，同样不改变上游版权归属；专题层不声称独立于这些来源。

`config/wikimedia_selected_events.json` 与 `data/wikimedia_selected.csv` 来自 Wikimedia OnThisDay selected feed（中文），遵循 Wikipedia/Wikimedia 的 **CC BY-SA** 条款；本项目只做日期索引与去重整理。

## 6. 免责声明

历史日期存在历法差异、纪年争议、来源快照偏差与翻译差异。本仓库是检索/排序工具，不是学术定本；重要用途请回查原始来源。

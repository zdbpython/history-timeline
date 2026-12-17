# 原始响应缓存（不提交到 GitHub）

GitHub 仓库只提交**可复现脚本 + 最终数据**。本地 `data/raw/` 是抓取中间件，约 156 MB，已被 `.gitignore` 排除。

## 目录

```text
data/raw/
├─ baike/                 # 百度百科 CMS 12 个月 JSON
├─ muffinlabs/            # 366 天 JSON（英文事件）
├─ history-today-cn/      # merged.json + wiki-zh-Hans.json
├─ wikimedia/             # 4 个验收日的 Wikimedia API 抽查响应
└─ wikimedia-selected/    # Cloudflare Worker 抓取的 selected feed（91 天）
```

## 重建

```bash
python scripts/fetch_sources.py --source all
python scripts/build_timeline.py
python scripts/validate.py
```

网络受限时：

```bash
python scripts/fetch_sources.py --source all --proxy http://127.0.0.1:7899
```

原始响应只用于重放同一构建；不保证上游永久不变。

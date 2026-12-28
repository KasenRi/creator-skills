# creator-skills

面向自媒体、直播与短视频创作工作流的 **AI Agent Skills** 开源合集，覆盖「素材采集与回放下载 -> 语音转写与飞书入库 -> ASR 清洗与大纲进阶分色拆解 -> AI 视频镜头规划与生成」完整链路。

兼容 Antigravity、Claude Code、Codex、Hermes、OpenCode 等支持 Agent Skills 标准 (`SKILL.md`) 的 AI 工具。

---

## 快速安装

### 安装全部 Skills

```bash
npx skills add KasenRi/creator-skills -y -g
```

### 按需安装单个 Skill

```bash
# ASR 逐字稿清洗 + 大纲/逐句意图分色拆解（双模式）
npx skills add KasenRi/creator-skills --skill asr-transcript-breakdown -y -g

# 游戏直播教学口播稿洗稿、双模型审改与严格体检
npx skills add KasenRi/creator-skills --skill 视频文稿-游戏直播教学 -y -g

# 抖音关键词采集 + 下载 + 转写 + 飞书知识库入库
npx skills add KasenRi/creator-skills --skill douyin-collect-to-feishu -y -g

# 浏览器 HLS 回放抓取与无损 MP4 合并校验
npx skills add KasenRi/creator-skills --skill browser-hls-download -y -g

# UPdream 多模型视频镜头规划、生成、质检与记账
npx skills add KasenRi/creator-skills --skill updream -y -g

# 小云雀（XiaoYunQue / Pippit CN）视频镜头规划、样片转正与质检
npx skills add KasenRi/creator-skills --skill xiaoyunque -y -g
```

---

## 创作工作流一览

```mermaid
flowchart LR
    A["素材采集 / 回放捕获<br/>douyin-collect-to-feishu<br/>browser-hls-download"] --> B["文案拆解与洗稿<br/>asr-transcript-breakdown<br/>视频文稿-游戏直播教学"]
    B --> C["AI 视频规划与生成<br/>updream / xiaoyunque"]
```

---

## Skill 清单

### 1. 文案清洗与拆解

| Skill | 路径 | 功能简介 | 依赖 / 备注 |
|---|---|---|---|
| **`asr-transcript-breakdown`** | [`skills/asr-transcript-breakdown`](skills/asr-transcript-breakdown/SKILL.md) | 双模式（v3.1）：模式一对 ASR 逐字稿低程度纠错、补标点、禁用破折号并做大纲进阶分色拆解；模式二面向洗稿审阅，如实事后映射逐段逐句大白话意图、`原稿原意 → 直播对位点` 对照、修正优先级标灰虚段，强制校验表格列数/状态非空与完整词组 `<span>` 着色 | 依赖 [`lark-cli`](https://github.com/larksuite/cli)（`lark-doc`） |
| **`视频文稿-游戏直播教学`** | [`skills/视频文稿-游戏直播教学`](skills/视频文稿-游戏直播教学/SKILL.md) | 游戏直播教学口播稿 v3.2：置顶最高优先级语感真源《大飞老师亲笔语感基准与删改刀法》（EPL-20 亲笔 Before vs After 对照 + 5 条亲笔刀法：90% 金句保真、砍操作说明书严控原稿 0.85～1.15 倍、真行话直给、适度软植入、标准业务转化收尾）+ 硬权限隔离双模型分工 + 6 条直播红线 + 嵌入 `asr-transcript-breakdown` 模式二 + `lint_script.py` 防发胖与 `AI_TONE_RE` 拦截（[CHANGELOG](skills/视频文稿-游戏直播教学/CHANGELOG.md)） | 依赖 `asr-transcript-breakdown` 与 `lark-cli`；历史版本见 Tag `video-script-v1.0` / `v2.0` / `v2.1` / `v3.0` / `v3.1` / `v3.2` |

### 2. 视频素材采集与回放下载

| Skill | 路径 | 功能简介 | 依赖 / 备注 |
|---|---|---|---|
| **`douyin-collect-to-feishu`** | [`skills/douyin-collect-to-feishu`](skills/douyin-collect-to-feishu/SKILL.md) | 按关键词在已登录浏览器采集抖音视频、按点赞筛选与随机抽样、下载校验、分段转写，并在飞书知识库父节点下自动建子文档（含可播放视频） | 源仓库：[KasenRi/douyin-collect-to-feishu](https://github.com/KasenRi/douyin-collect-to-feishu) |
| **`browser-hls-download`** | [`skills/browser-hls-download`](skills/browser-hls-download/SKILL.md) | 从已登录浏览器提取 HLS 回放播放清单，使用 aria2 断点续传并无损合并、校验成品 MP4，支持跨机迁移下载 | 源仓库：[KasenRi/browser-hls-download-skill](https://github.com/KasenRi/browser-hls-download-skill) |

### 3. AI 视频镜头生成与质检

| Skill | 路径 | 功能简介 | 依赖 / 备注 |
|---|---|---|---|
| **`updream`** | [`skills/updream`](skills/updream/SKILL.md) | 通过 UPdream 调用全平台 30 款视频模型（Seedance 2.5/2.0、Kling 4.0、Wan 3.0、VIDU、Hailuo、Veo 等），支持多账号切换、积分预估、并行生成、对口型包络对齐、抽帧质检与 CSV 台账 | 需配合插件：[KasenRi/magpie-plugin-updream](https://github.com/KasenRi/magpie-plugin-updream) |
| **`xiaoyunque`** | [`skills/xiaoyunque`](skills/xiaoyunque/SKILL.md) | 通过小云雀（XiaoYunQue / Pippit CN）调用 11 款视频模型（含 Seedance 2.5 样片两阶段转正、Wan 3.0、HappyHorse 1.1），支持多账号管理、积分预算门禁、循环轮询下载、抽帧质检与台账记账 | 需配合插件：[KasenRi/magpie-plugin-xiaoyunque](https://github.com/KasenRi/magpie-plugin-xiaoyunque) |

---

## 目录结构

```text
creator-skills/
├── README.md
├── LICENSE
└── skills/
    ├── asr-transcript-breakdown/
    │   └── SKILL.md
    ├── browser-hls-download/
    │   ├── SKILL.md
    │   ├── agents/
    │   ├── references/
    │   ├── scripts/
    │   └── tests/
    ├── douyin-collect-to-feishu/
    │   ├── SKILL.md
    │   ├── .env.example
    │   └── scripts/
    ├── updream/
    │   ├── SKILL.md
    │   ├── references/
    │   └── scripts/
    ├── xiaoyunque/
    │   ├── SKILL.md
    │   ├── references/
    │   └── scripts/
    └── 视频文稿-游戏直播教学/
        ├── SKILL.md
        ├── CHANGELOG.md
        ├── examples/
        ├── references/
        └── scripts/
```

---

## 相关配套仓库

- [KasenRi/douyin-comments-collect](https://github.com/KasenRi/douyin-comments-collect)：抖音评论采集工作流（本地 Camofox、楼中楼翻页、JSON/Markdown 导出）
- [KasenRi/Douyin-Redbook-url2words](https://github.com/KasenRi/Douyin-Redbook-url2words)：抖音 / 小红书视频链接转文字服务
- [KasenRi/magpie-plugin-updream](https://github.com/KasenRi/magpie-plugin-updream)：UPdream MCP / Magpie 插件本体
- [KasenRi/magpie-plugin-xiaoyunque](https://github.com/KasenRi/magpie-plugin-xiaoyunque)：小云雀 MCP / Magpie 插件本体

## License

[MIT](LICENSE)

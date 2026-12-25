---
name: douyin-csv-to-feishu-agy
description: >-
  douyin-collect-to-feishu 的 AGY / CSV 变体：读取社媒助手等导出的抖音 CSV（含音频/视频直链），并发下载并检测音轨截断、自动补抽与切片，利用 AGY 并行子会话直接读取 mp3 音频逐字转写（免 CDP 浏览器、免第三方 Gemini API Key），做质量体检与反幻觉校验后，幂等批量写入飞书知识库纯文案子文档并逐篇读回校验。当用户提供抖音 CSV 并希望免浏览器、免外部转写 API 批量剪藏到飞书时使用。
---
# 抖音 CSV → AGY 并行音频转写 → 飞书纯文案剪藏

> **关联 Skill**：本 Skill 是 [`douyin-collect-to-feishu`](../douyin-collect-to-feishu/SKILL.md) 的 **AGY / CSV 变体与关联 Skill**，两者共享相同的飞书文档结构、合规原则与校验标准。
>
> | 维度 | `douyin-collect-to-feishu` | `douyin-csv-to-feishu-agy`（本 Skill） |
> |---|---|---|
> | 数据来源 | 国内 VPS 上已登录 Chromium（CDP）按关键词现采 | 用户提供社媒助手等导出的抖音 CSV（含直链） |
> | 转写引擎 | 第三方 Gemini 兼容 HTTP API | AGY / 支持直接读音频的 Agent 并行子会话（`invoke_subagent` + `view_file`） |
> | 飞书产物 | 含可播放视频块（33+23）的子文档 | 纯文案 + 原视频链接子文档（不强行嵌入大视频） |
> | 适用场景 | 关键词实时探索、少而精、需内嵌视频 | 批量归档某博主/专题导出清单、免浏览器免 API Key |
>
> **下游联动**：入库后的纯文案飞书文档可直接交给 [`asr-transcript-breakdown`](../asr-transcript-breakdown/SKILL.md) 做低程度 ASR 纠错、大纲进阶拆解与分色标注。

## 输入

- 抖音 CSV 文件路径（如社媒助手导出，常见列：`视频ID`、`视频链接`、`视频类型`、`视频描述`、`点赞量`、`收藏量`、`评论量`、`分享量`、`发布时间`、`视频时长`、`视频标签`、`达人昵称`、`所属合集`、`视频文件链接`、`音频文件链接`）
- 工作目录 `<WORK_DIR>`（存放下载音频、切片、批次清单、转写文本、Markdown 文档与断点续传状态）
- 飞书知识库父节点 `<WIKI_PARENT_TOKEN>`（支持裸 token 或完整飞书 `/wiki/...` 链接）
- 可选：标题模式 `--title-mode likes|douyin`（**默认 `likes`**，即 `<点赞数>赞 | <标题>｜<aweme_id>`，点赞数去千位逗号便于阅读与检索；传 `douyin` 可切回旧格式 `抖音｜<标题>｜<aweme_id>`）
- 可选：筛选参数（`--min-likes`、`--types`、`--limit`、`--only-ids`、`--exclude-ids`）
- 可选：飞书站点域名 `<FEISHU_DOMAIN>`（如 `https://your-org.feishu.cn`，仅用于拼装日志与状态表中的展示链接）

## 合规与安全

- 只处理公开可访问的数据，仅用于个人或团队内部学习归档，不要二次分发。
- 绝不打印、上传或将 Cookie、Token、API Key、带签名的临时播放地址（如 `douyinvod`、`play_addr`）写入飞书文档或仓库文件。
- 所有写入飞书知识库的操作一律显式使用 `--as user`，先校验父节点与权限，避免误写。

---

## 0. 前置条件检查（开跑前逐项检查）

1. **基础依赖**：确认 `python3`、`ffmpeg`、`ffprobe`、`lark-cli` 可用，且工作目录所在磁盘有足够空间。
   ```bash
   command -v python3 ffmpeg ffprobe lark-cli
   ```
2. **飞书授权与父节点校验**：
   - 运行 `lark-cli auth status`，确认 `brand=feishu` 且 `user` 身份已登录有效。
   - **远端隔离 VM 注意**：若在无法交互打开浏览器的远端沙箱/VM 中运行，需提前在本机或已授权环境中完成 `lark-cli` 用户授权配置，不要在远端盲目执行交互式登录命令。
   - 校验目标父节点可读并确认 `space_id` / `node_token`：
     ```bash
     lark-cli wiki +node-get --as user --node-token "<WIKI_PARENT_TOKEN>"
     ```
3. **环境变量（推荐，非必需）**：
   - 可通过 `FEISHU_WIKI_PARENT_TOKEN` 和 `FEISHU_DOMAIN` 传入默认目标节点与站点域名，命令行参数优先。
   - 设置 `LARKSUITE_CLI_NO_UPDATE_NOTIFIER=1` 与 `LARKSUITE_CLI_NO_SKILLS_NOTIFIER=1` 可避免通知文本干扰 JSON 解析（脚本已自动注入）。

---

## 1. CSV 解析、并发下载、截断补抽与音频切片

运行 `scripts/prepare_csv_audio.py`：

```bash
python3 scripts/prepare_csv_audio.py \
  --csv "<PATH_TO_CSV>" \
  --work-dir "<WORK_DIR>" \
  --workers 6 \
  --trunc-threshold 10 \
  --segment-sec 300 \
  --no-split-sec 330 \
  --batch-size 5
```

该脚本自动完成：
1. **解析 CSV**：兼容 `utf-8-sig` / `utf-8` / `gb18030` 编码；支持从 `视频链接` 兜底提取 `aweme_id`；解析逗号/中文单位点赞数与 `XX分XX秒` / `01:23` / `0秒` 等时长格式；写出 `manifest.json`。日志中**绝不打印**签名直链。
2. **并发下载音频**：携带桌面 Chrome UA 与 `Referer: https://www.douyin.com/` 下载 `音频文件链接`。
3. **音轨截断检测与视频补抽**：用 `ffprobe` 检测真实音频时长，若下载失败或 `CSV时长 - 实际音频时长 > 10s`（常见于部分抖音条目仅提供截断音频轨），自动下载 `视频文件链接` 并用 `ffmpeg` 补抽完整音轨；默认在补抽完成后逐个删除临时 mp4（保留可用 `--keep-videos`）。记录 `audio_status.json`。
4. **统一转码与切片**：统一转为 `16kHz`、单声道、`48kbps` mp3；时长 `<= 330s` 不切，否则按 `<= 300s` 切片存入 `<WORK_DIR>/segments/<aweme_id>/`。写出 `segments_plan.json`。
5. **生成均衡批次清单**：按文件体积降序（LPT 贪心装箱）生成 `<WORK_DIR>/batches/batch_XX.json`（每条含 `aweme_id`、`audio_path`、`out_txt`、`size`、`duration_sec`），便于并行子会话负载均衡。也可通过 `--batch-count N` 显式指定目标批次数，或用 `--max-batch-bytes` 控制单批体量。

常用可选参数：`--dry-run`（仅解析 CSV 生成清单）、`--skip-download`（仅对已有音频重新切片分批）、`--min-likes 500`、`--types 视频,图文`、`--limit 10`。

---

## 2. 并行拉起 AGY 子会话逐字转写

按 `<WORK_DIR>/batches/batch_XX.json` 并行调用 `invoke_subagent`（例如每批一个子会话，并发数按环境额度控制，常见 4～8 并发）。每个子会话直接用 `view_file` 读取各条目的 `audio_path`（`.mp3`），并将纯文本结果写入对应的 `out_txt`。

### 子会话提示词硬规范（必须原样传递给每个子会话）

- **输出格式**：逐字转写为简体中文纯文本，**不要时间戳**（禁止 `[00:00]`），整理成自然段落（段间空一行），不要标题、不要 Markdown 代码块、不要额外解释或开场白。
- **保真原则**：原样保留说话人的口语词、语气词、专有名词和行业术语，不做书面化润色或改写。
- **反幻觉硬规则**：
  - 若音频只有纯背景音乐、环境音、静音、或没有可辨识的中文口播（常见于 CSV 标注 `0秒` 的图文配乐条目），**必须且只能**写入：`[无明显人声/纯背景音乐]`
  - **严禁**根据视频标题、文件名或联想编造任何不存在的口播内容。
- **落盘校验**：每完成一条立即写入 `out_txt`，全部完成后回报成功条数、`[无明显人声/纯背景音乐]` 条目列表及任何失败条目（不要猜测或跳过）。

若某个批次有失败条目，修复或单独重跑该条目对应切片即可，无需重跑已成功的 `.txt`。

---

## 3. 合并切片、质量体检与生成 Markdown

运行 `scripts/build_docs.py`：

```bash
python3 scripts/build_docs.py \
  --work-dir "<WORK_DIR>" \
  --title-mode likes \
  --min-cps 1.5 \
  --strict
```

- **标题模式**：
  - `--title-mode likes`（**默认**）：`<点赞数>赞 | <简短标题>｜<aweme_id>`（点赞数去除千位逗号，例如 `123赞 | 视频标题｜<aweme_id>`）
  - `--title-mode douyin`（旧格式，可选）：`抖音｜<简短标题>｜<aweme_id>`
- **合并与清洗**：按 `segments_plan.json` 顺序合并各切片 `.txt`，剥离偶发的代码围栏与 `[00:00]` 时间戳，折叠多余空行；纯 BGM 条目统一输出 `[无明显人声/纯背景音乐]` 并标记 `bgm_only: true`。
- **质量体检**：
  - 检查零缺失切片（`--strict` 下有缺失立即非零退出）。
  - 计算非 BGM 条目的去空白语速密度（字/秒），低于 `--min-cps`（默认 `1.5`）时输出**可疑漏转告警**，供人工复听抽查或重转。
  - 硬性断言：检查生成内容不含 `douyinvod` / `play_addr` 等签名播放地址泄露、不含 Markdown 代码块围栏、不含残留 `[00:00]` 时间戳。
  - `0秒` CSV 条目若音频实际时长 > 0，会在基本信息中注明 `CSV标0秒（音频实际 N 秒）`。
- **输出产物**：`<WORK_DIR>/transcripts/<aweme_id>.txt`、`<WORK_DIR>/docs/<aweme_id>.md`、`<WORK_DIR>/docs_manifest.json`。

### 生成的飞书 Markdown 模板（纯文案 + 原视频链接）

```markdown
## 基本信息

- **标题/描述**：<视频描述原文，含话题标签>
- **作者**：<作者昵称>
- **类型**：<视频/图文>
- **发布时间**：<YYYY-MM-DD HH:MM>
- **时长**：<原始时长或实测回退>
- **点赞**：<n>｜**收藏**：<n>｜**评论**：<n>｜**分享**：<n>
- **所属合集**：<可选>
- **视频标签**：<可选>
- **原视频链接**：https://www.douyin.com/video/<aweme_id>
- **采集日期**：<YYYY-MM-DD>

## 完整转写

第一段转写正文……

第二段转写正文……
```

---

## 4. 幂等批量写入飞书知识库子节点

> **重要**：`lark-cli docs +create --content @<path>` 要求使用**相对当前工作目录的路径**（如 `@./docs/<aweme_id>.md`）。`scripts/upload_to_feishu.py` 会自动以 `--work-dir` 作为 `cwd` 并计算 `@./...` 相对路径。

运行 `scripts/upload_to_feishu.py`（建议先用 `--limit 1` 冒烟测一篇，确认无误再跑全量）：

```bash
python3 scripts/upload_to_feishu.py \
  --work-dir "<WORK_DIR>" \
  --parent-token "<WIKI_PARENT_TOKEN>" \
  --domain "<FEISHU_DOMAIN>" \
  --as-identity user \
  --check-children
```

机制说明：
- **幂等与断点续传**：每成功创建并校验一篇即写入 `<WORK_DIR>/upload_state.json`。重跑时自动跳过 `ok=true` 且 `verified=true` 的文档；若某篇已创建但未通过校验，仅重跑校验而不重复建文档。
- **限流退避**：遇到 `429`、`99991400`、`rate`、`502/503/504`、`timeout` 等瞬态错误自动指数退避重试。
- **参数化**：不写死任何个人路径、租户域名或父节点 token；也可改用环境变量 `FEISHU_WIKI_PARENT_TOKEN` 与 `FEISHU_DOMAIN`。

---

## 5. 逐篇读回校验与全量子节点核对

`upload_to_feishu.py` 在上传过程中会自动逐篇执行，也可用 `--verify-only --check-children` 单独重跑验收：

1. **`docs +fetch` 内容校验**：
   - 存在 `<h2>基本信息</h2>` 和 `<h2>完整转写</h2>`，且顺序正确。
   - 存在 `<ul>` 与 `<b>` 字段名加粗。
   - 无 `douyinvod` / `play_addr` 播放直链泄露。
   - 无 `<pre` / `<code` 代码块。
   - 无 `[00:00]` / `[00:00:00]` 时间戳。
2. **`wiki +node-get` 挂载位置校验**：
   - `parent_node_token` 等于目标父节点规范化后的 `node_token`。
3. **`wiki +node-list --page-all` 全量子节点数量核对**（加 `--check-children`）：
   - 核对父节点下实际子节点总数与 `docs_manifest.json` / `upload_state.json` 一致，防止漏传或重复建档。

---

## 6. 存量飞书子文档原地批量改名（可选）

如果知识库中已有按旧格式（如 `抖音｜<标题>｜<aweme_id>`）创建的子文档，可用 `scripts/rename_wiki_titles.py` 原地批量改为 `<点赞数>赞 | <标题>｜<aweme_id>`，**不新建、不删除、不改动正文**：

```bash
# 先校验并预览（不调 API）
python3 scripts/rename_wiki_titles.py --work-dir "<WORK_DIR>" --dry-run

# 建议先单篇冒烟测试，核对侧边栏标题与文档内 <title> 同步且正文无损
python3 scripts/rename_wiki_titles.py --work-dir "<WORK_DIR>" --limit 1

# 全量执行并同步本地 upload_state.json / docs_manifest.json / 可选索引 Markdown
python3 scripts/rename_wiki_titles.py \
  --work-dir "<WORK_DIR>" \
  --index-md "<OPTIONAL_INDEX_MD>" \
  --old-prefix "抖音｜" \
  --as-identity user
```

机制说明：
- 底层调用 `lark-cli drive +update-title --as user --url <wiki_url> --title <new_title> --format json`，实测可**自动同步更新知识库节点标题与文档内 `<title>`**，正文内容保持不变。
- 默认 `0.4s` 请求间隔，遇到 `99991400` / `429` / `5xx` / 超时自动指数退避重试，进度原子写入 `<WORK_DIR>/rename_state.json` 支持断点续传。
- 全量完成后自动将原文件备份至 `<WORK_DIR>/backup_before_rename/`，再同步更新 `upload_state.json`、`docs_manifest.json` 及可选 `--index-md`（表格单元格内的 `|` 会自动转义为 `\|`，避免 GFM 表格错列）。

## 汇报清单

完成后向用户汇报：
- CSV 总条数、筛选后条数、实际补抽音轨条数
- 切片总数、纯 BGM 条数（`[无明显人声/纯背景音乐]`）、低语速告警条目（字/秒 < 阈值）
- 飞书入库成功/跳过/失败数、父节点实际子节点核对结果（如有批量改名，一并汇报改名成功/失败数与格式校验结果）
- 抽样或清单化的飞书文档链接及原视频链接
- 任何偏差或需人工复核的条目

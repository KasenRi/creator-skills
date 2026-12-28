#!/usr/bin/env python3
"""
从飞书知识库「已发布」节点同步全部历史已发口播稿到 references/已发布历史稿全量库.md。

默认保留文件顶部的【学神禁皮总则 + 选题与核心案例去重索引表】（位于 TOP_INDEX_START..END 之间），
并自动重算每一期正文在文件中的精确起止行号（Lxxx-Lyyy），方便按需局部读取而不污染写稿上下文。

用法：
  python3 scripts/sync_published_feishu.py
  python3 scripts/sync_published_feishu.py --from-json /path/to/published_14.json
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SPACE_ID = "7664535496038599860"
PUBLISHED_PARENT_TOKEN = "Cs3kwIJAyiEXZCk3UfecMbLrnae"
PUBLISHED_WIKI_URL = f"https://qcn0w7p93lbu.feishu.cn/wiki/{PUBLISHED_PARENT_TOKEN}"

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT = SKILL_DIR / "references" / "已发布历史稿全量库.md"

DEFAULT_TOP_INDEX = """<!-- TOP_INDEX_START -->
# 已发布历史稿全量库（学神禁皮 · 去重与认知对齐专库）

- **飞书源目录（只读）**：https://qcn0w7p93lbu.feishu.cn/wiki/Cs3kwIJAyiEXZCk3UfecMbLrnae
- **同步脚本**：`python3 scripts/sync_published_feishu.py`

---

## 一、使用铁律：「学神禁皮」与分级按需读取

1. **分级读取（严禁全文硬塞污染语感）**：
   - 平时洗稿或搭框架时，**只读本文件顶部第 1～55 行**（即本页【神韵提炼】与【已发选题与核心案例去重索引表】）。
   - 仅当本期选题与某期高度撞车、需要核对具体说法边界时，才按表中标注的 `Lxxx-Lyyy` 行号局部按需读取对应单期，**严禁一次性把下方两万多字旧稿全文塞进写稿上下文**。
2. **学神（允许在搭框架阶段借鉴的内功）**：
   - **痛点切入角度**：不讲行业宏大报告，第一眼直接戳 18～24 岁想靠打游戏变现/吃这碗饭的新人当下正卡着的真痛点（没人看、不敢张嘴、瞎熬时长、怕熟人、乱换游戏）。
   - **目标观众认知水位**：默认受众在宿舍/出租屋/网吧打瓦、三角洲、王者、和平、LOL，三五百块都要盘算，听不懂互联网黑话，只吃大白话因果和现场演出来的例子。
   - **短句推进密度**：一句只推一个意思，问句抛出立刻替观众作答，抽象判断后面紧跟具体游戏画面或示范台词。
3. **禁皮（严禁照搬与缝合的红线）**：
   - **严禁覆盖对标原稿语感**：单篇洗稿的外显节奏、松弛度与口语词，100% 以**当前待洗原稿**为准，禁止拿旧稿的咆哮腔或四级小标题模板去覆盖原稿。
   - **严禁拼接旧稿原句与复用旧案例**：下方索引表里列出的已用比喻、段子和示范台词（如“十七张牌吃屏幕”“欢迎用户147258”“今天修手机明天挑大粪”“高考刷五三”“二大爷进直播间”等），新稿一律避开，另起新例。
   - **严禁复读疲劳资历背书与廉价黑话**：原稿没有自我介绍的，严禁强加“干了五六年直播运营”“带过七八百个主播”“老运营”；严禁强塞“醒醒吧”“今晚开播就能用上”；新稿禁用 `搞米 / 挣米 / 搞点米 / 搞到米`（改用“变现 / 挣这份钱 / 吃这碗饭”）。注：账号标准业务转化收口（`觉得有用，点个收藏关注。你正在播什么游戏？卡在哪一步了？发在评论区，我来帮你看。`）允许按需使用。

---

## 二、已发选题与核心案例去重索引表（共 {{TOTAL_COUNT}} 期）

| 期序 | 飞书期号与主题 | 核心观点骨架（防撞题/对齐认知） | 已用案例 / 比喻 / 示范台词（新稿禁复用） | 正文定位 |
|---|---|---|---|---|
| 01 | `EP01`（已发1）自然流5个算法大坑 | ①人少更要张嘴防恶性循环；②推流看质量不看硬熬时长（首播≤1.5h，跌破进房线立停）；③刷同行打不了推流标签（真实观众才定标签，禁亲友挂机/0门槛福袋）；④推荐占比>40%号就没死别乱注销；⑤别被老粉挂机撑出的假整体停留骗了，盯非粉停留与转粉。 | 挂大厅躺床上刷短剧；补两刀回泉水挂机骂系统不给MVP；《三角洲》开播前先去人多/出红点打架搜红；打瓦连打三四小时隐藏分烂掉；近7场连涨4天15%第5天翻倍；0门槛福袋招来爷爷奶奶号。 | {{LOC_01}} |
| 02 | `EPL-02`（已发2）7天从3人到30人在线（四层漏斗） | 推流不是靠运气熬板凳，而是阶梯晋级赛随堂测验，分四层承接：曝光（封面标题）→进入率（外显看点）→停留（生死核心，禁放默片）→互动与转化（点赞/弹幕/小手柄）。 | 推流比作打晋级赛；刷推荐页大拇指划得比职业哥拉枪还快；掉人比跳楼还快；嘴巴贴封条放默片。 | {{LOC_02}} |
| 03 | `EPL-03`（已发3）没才艺嘴笨怎么选赛道（5步法） | ①内向走低互动强氛围、外向放开搞笑+才艺；②新手禁上来选纯聊天（门槛最高，改走细分情绪共情）；③禁买顶配设备交“三天包热门”智商税，手机播3~5场测两赛道看互动和停留；④测通别手欠乱换风格；⑤真实松弛感压过完美假人。 | 内向硬装话痨像坐牢脚趾抠地；跳舞像做广播体操；设备摆满桌像开演唱会；今天温柔明天疯癫像川剧变脸；精致完美假人。 | {{LOC_03}} |
| 04 | `EPL-04`（已发4）播半个月起不来（前30分钟生死局） | 开播前30分钟定全场生死，系统只盯进房停留、互动密度、划出率；起号三板斧：①30秒立有用人设（避坑良心老哥/逆袭导师，新人慎学脱口秀神人）；②用嘴把观众拉进有用游戏场景；③立Flag给悬念钩子。 | 网上人均国服第一鬼才信；《无畏契约》开局教诡眼道具瞄点扫5个；《和平精英》跳P城苟分钢枪打法；“十七张牌你能秒我当场吃电脑屏幕”；下播前抽三水友免费打晋级赛。 | {{LOC_04}} |
| 05 | `EP02`（已发5）游戏直播变现最致命3个大坑 | ①破除“技术好就有人看”的傲慢（观众下班进房只图找乐子或占便宜，卖情绪价值或实用路线）；②起号期禁十来人在线就熬七八小时等老板割韭菜；③人气起来后既别害羞不敢卡灯牌，也别只舔榜一冷落围观穷哥们（没观众围观大哥也不刷）。 | BLG播不好下放替补（调侃）；机枪king不是靠技术火；王者原创刷野/三角洲最快过二员/瓦奶妈冰墙邪修点位；10人在线想养老板吃大户不如马路上讹老太太。 | {{LOC_05}} |
| 06 | `EP04`（已发6）播不起来纯是方法全错 | 不违规播蜘蛛纸牌都有人看；三大错：①播太杂打乱口播+画面标签（起号只死磕单游戏单细分卖点）；②零粉硬挤晚7~12点黄金档且作息乱（应错峰凌晨或早>中>下，避整点提前10分钟抢跑）；③乱改头像名字、屏幕贴“新人求关注”无记忆点。 | 今天三角洲明天瓦后天三国百将牌=“今天修手机明天挑大粪”，系统塞老太太刷玫瑰大拇指；三角洲定死炼金改枪发改枪码；晚黄金档跟陈泽/梦泪并排；S赛阴间时间；“给阿姨倒一杯卡布奇诺”。 | {{LOC_06}} |
| 07 | `EP03`（已发7）最公平的两件事：高考与做直播 | ①播手游别研究顶配电脑（二手本足够）；②别幻想菜鸡挨揍观众自动陪你傻乐；③做直播像高考刷《五三》拆同行标准答案；④禁客服式念“欢迎用户147258老板上车吗”或挂“墨镜上车”坐牢，直播=游戏内容+主播表演+立Flag。 | 播王者先问买电脑=“小学生霸占小米之家单纯想玩”；海鲜市场七八百二手游戏本 vs 海景房主机、网吧卓威包间；你是369啊（69哥打瓦也被喷）；高考刷《五三》分档；挂“墨镜上车”放BGM坐牢。 | {{LOC_07}} |
| 08 | `EP05`（已发8）主播开播必经的5个阶段与破局 | ①萌新入场（两三人别幻想平台考察，先播够10场）→②焦虑期（半夜看同行满屏礼物焦躁，先让前100人因一句话停下）→③播死期（发朋友圈“沉淀”纯属懒，拿最狠黑粉接梗破局）→④迷茫期（80在线几百音浪，没想清吃特效/推广/带粉看号哪条路）→⑤平静期。 | 浑身有蚂蚁在爬；发朋友圈“调整状态沉淀一下”；黑粉比亲妈都懂你哪里不行；80人在线连墨镜都没人刷。 | {{LOC_08}} |
| 09 | `EPL-07`（已发9）新人一场直播到底播多久 | 叫新人硬拉时长的都是傻蛋；四阶段：①前14天起号期定死时间只播1~2h；②第15天养数据期（万曝光50在线）2h+；③30天稳定期2~3h（掉人立刻下播止损）；④成熟变现期拆两场×2h。死守“连续3个15分钟数据下滑立刻下播”递增原则。 | 精力顶天撑2~2.5小时，超时嘴皮子一软留存跳水；连续三个15分钟下滑果断下播保场均数据。 | {{LOC_09}} |
| 10 | `EPL-09`（已发10）直播的底层逻辑（7条心理与精分法） | 开播首秒即全服PVP无新手光环：①破“边播边练”提前备整活嘴硬预案；②嘴别停卖情绪状态（禁眼神散复读机）；③嘴瓢别道歉（观众慕强，嘴硬自嘲变效果）；④别怕熟人刷到；⑤没人时“自问自答自言自语”练精分捧哏；⑥爱死黑粉当免费员工；⑦冷板凳是练兵场。 | 直播间不是菜市场是全服PVP；白给嘴硬“我不送队友能起来吗”；小脸惨白适合整蛊赛道；二大爷/前同事进房；对着白墙精分“稳个der对面蹲了三个”；黑粉打白工；塞一万人你接得住吗。 | {{LOC_10}} |
| 11 | `EPL-12`（已发11）新手开播大全套（5点实操） | 用“刷到闷葫芦主播一秒划走”反照自己：①嘴别停（先说眼前5件事再顺嘴蹦梗）；②挑开黑时最逗或最爱科研的一面做人设；③接弹幕不念弹幕（挑舔包加载垃圾时间回+别跟一人聊太久）；④定死时间一天一场2h；⑤后台找运营复盘+黑粉做效果稳心态。 | “老师我嘴笨”→“那就下播”；“诶云朵”“对面是你爹啊这都不打？说到爹求义父关注”；瓦刁钻点位/三角洲改枪码卡战备/和平单三；喊麦“你问主播哪里人我是你的心上人”；舔包加载垃圾时间。 | {{LOC_11}} |
| 12 | `EPL-13`（已发12）从零做游戏主播到跑通5步路线 | ①选火的大盘游戏（不会做内容退选最爱玩的）；②必开新号（老号标签乱，实名占了注销等7天）；③花3~5天装饰主页跑活账号；④必发与直播强相关的版本变动视频且必须本人真声配音（防音画不符秒划走）；⑤不断播、挂吸睛贴片、3秒不冷场演满2~3h。 | 老号乱播系统懵“推给老头儿看吗”；三角洲改枪/王者新版本打野+“百分百出卡操作学不学”；放《大东北是我滴家乡》念“欢迎孙笑川”贴比心兔兔；贴“国一红狼/嘴最硬的红狼”；3秒不说话算炸单；下播三症状。 | {{LOC_12}} |
| 13 | `EPL-16`（已发13）个位数在线没人说话怎么办 | ①先拉满声音和笑脸状态（禁一脸死相送人头砸桌子散播负能量，没人也演得像几千人在线逗观众刷“主播好菜”破冰）；②连麦开黑禁开自由麦只顾跟队友聊冷落弹幕（点评队友、小心心投票整活），提前备投稿吃瓜小故事钩住路人。 | 送人头砸桌子音效；小凌“嘿嘿嘿我是傻福”引弹幕互动；人才市场播得好的不开自由麦；备稿吃瓜钩子“观众投稿固玩妹妹朋友圈改错分组”。 | {{LOC_13}} |
| 14 | `EPL-15`（已发14）过年前60天（7周）起号执行表 | 第1周养活人号+备忘录写清受众/看点/变现+发视频测500播放风控+私密直播调麦压枪声；第2~3周打进精彩局再开播守4铁律复盘；第4周扒最佳两场固化爆款模板；第5周给变现加档位（区分路人与老板）；第6周建粉丝群留熟客；第7周整理SOP清单。 | 发视频不足500播放判风控换号；私密直播测游戏BGM别盖人声；三角洲准备过二员/瓦起大枪再点开播；带粉分“日常跑刀普通车”与“机密绝密挑战车”双档位、心愿单满整活惩罚。 | {{LOC_14}} |
| 15 | `EPL-18`（已发15）游戏直播到底聊什么（5步出活法） | 解决高专注游戏（三角洲/瓦）播不出节目效果的5步：①把想法和成品拆分，开黑灵光一现立刻手机录音；②把浅念头立成开局Flag制造悬念；③先亮争议态度再给二选一撬动潜水弹幕（禁水词扣1/666）；④把翻车和黑粉做成节目（禁破防拉黑，嘴硬+立赌约）；⑤不筛选不憋大招，赛马机制重在不下场。 | 卡战备进场丢枪只带小刀和手术包，12分钟绝密航天带50万物资撤离；开黑全程不准说“马了”；开大保险箱停两分钟猜老六/几红；18万哈夫币平民改枪码硬刚满改枪；对枪白给嘴硬“这不是外挂？”；黑粉立赌约一毛钱灯牌当三天气氛组；赛马不下场。 | {{LOC_15}} |
<!-- TOP_INDEX_END -->"""


def run_lark_cli(args: list[str]) -> dict:
    out = subprocess.check_output(["lark-cli"] + args, text=True)
    return json.loads(out)


def fetch_from_feishu() -> list[dict]:
    res = run_lark_cli([
        "wiki", "+node-list", "--as", "user",
        "--space-id", SPACE_ID,
        "--parent-node-token", PUBLISHED_PARENT_TOKEN,
    ])
    nodes = res.get("data", {}).get("nodes", [])
    records = []
    for idx, n in enumerate(nodes, 1):
        doc = run_lark_cli([
            "docs", "+fetch", "--as", "user",
            "--doc", n["obj_token"],
            "--doc-format", "markdown",
        ])
        doc_info = doc.get("data", {}).get("document", {})
        records.append({
            "index": idx,
            "title": n["title"],
            "node_token": n["node_token"],
            "obj_token": n["obj_token"],
            "revision_id": doc_info.get("revision_id"),
            "raw_md": doc_info.get("content", ""),
        })
    return records


def clean_episode_markdown(raw_md: str) -> str:
    text = raw_md.replace("\r\n", "\n")

    # 1. 若存在双栏对比 <grid>，仅取第一栏（左栏为实录已发定稿，右栏为旧参考原稿）
    if "<grid>" in text and "<column" in text:
        m = re.search(r"<column[^>]*>(.*?)</column>", text, flags=re.S)
        if m:
            text = m.group(1)

    # 2. 截断分隔线之后的附带原文/录音/旧版草稿（如 EPL-09 的 --- / ## 原文 / ## P1 / EP05 的 ## 录音）
    split_patterns = [
        r"\n---\s*\n",
        r"\n##\s*\*?\*?(?:原文|录音|原稿|旧版|P1|P2|P3)\b",
    ]
    for pat in split_patterns:
        m = re.search(pat, text)
        if m:
            text = text[: m.start()]

    # 3. 剥离飞书媒体附件标签 <figure>...</figure> 与残余 HTML 标签
    text = re.sub(r"<figure[^>]*>.*?</figure>", "", text, flags=re.S)
    text = re.sub(r"</?(?:grid|column)[^>]*>", "", text)

    # 4. 去掉首行重复的一级标题 # ...
    lines = text.splitlines()
    cleaned_lines = []
    skipped_h1 = False
    for ln in lines:
        s = ln.strip()
        if not skipped_h1 and s.startswith("# "):
            skipped_h1 = True
            continue
        cleaned_lines.append(s.replace(r"\~", "~"))

    body = "\n".join(cleaned_lines).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body


def build_markdown(records: list[dict], top_template: str) -> str:
    # 先用占位符渲染顶部，计算精确行数后再回填每期起止行号
    top_filled = top_template.replace("{{TOTAL_COUNT}}", str(len(records)))

    episode_blocks: list[tuple[int, list[str]]] = []
    for r in records:
        idx = r["index"]
        title = r["title"].strip()
        wiki_link = f"https://qcn0w7p93lbu.feishu.cn/wiki/{r['node_token']}"
        body = clean_episode_markdown(r["raw_md"])
        block_lines = [
            f"### [{idx:02d}] {title}",
            f"- 飞书链接：{wiki_link} （`revision_id: {r.get('revision_id')}`）",
            "",
            *body.splitlines(),
            "",
        ]
        episode_blocks.append((idx, block_lines))

    header_between = [
        "",
        "---",
        "",
        f"## 三、已发历史稿纯净正文存档（同步时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}）",
        "",
        "> 提醒：以下正文仅供撞题时按行号局部核查边界，**严禁整篇塞入写稿上下文，严禁摘抄原句或复读开头/结尾套话**。",
        "",
    ]

    extra_count = sum(1 for r in records if f"{{{{LOC_{r['index']:02d}}}}}" not in top_template)
    top_lines = top_filled.splitlines()
    cur_line = len(top_lines) + extra_count + len(header_between) + 1

    loc_map: dict[int, str] = {}
    all_body_lines: list[str] = []
    for idx, blines in episode_blocks:
        start_ln = cur_line
        end_ln = cur_line + len(blines) - 2  # 不算末尾空行
        loc_map[idx] = f"`L{start_ln}-L{end_ln}`"
        all_body_lines.extend(blines)
        cur_line += len(blines)

    for idx, loc in loc_map.items():
        placeholder = f"{{{{LOC_{idx:02d}}}}}"
        top_filled = top_filled.replace(placeholder, loc)

    # 若飞书新增了超过 14 期而顶部索引表尚未手写摘要，自动在表尾追加待补充提示行
    extra_rows = []
    for r in records:
        idx = r["index"]
        if f"{{{{LOC_{idx:02d}}}}}" not in top_template:
            loc = loc_map[idx]
            extra_rows.append(
                f"| {idx:02d} | `{r['title'][:28]}` | （新同步期数，请补充核心观点摘要） | （请补充已用案例） | {loc} |"
            )
    if extra_rows:
        top_filled = top_filled.replace(
            "<!-- TOP_INDEX_END -->",
            "\n".join(extra_rows) + "\n<!-- TOP_INDEX_END -->",
        )

    final_lines = top_filled.splitlines() + header_between + all_body_lines
    return "\n".join(final_lines).rstrip() + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="同步飞书「已发布」全部历史口播稿到本地去重参考库")
    ap.add_argument("--from-json", type=Path, help="从已抓取的 JSON 文件构建（免重复请求飞书）")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="输出 Markdown 路径")
    args = ap.parse_args()

    records = (
        json.loads(args.from_json.read_text(encoding="utf-8"))
        if args.from_json
        else fetch_from_feishu()
    )
    if not records:
        print("未获取到任何已发布文稿！", file=sys.stderr)
        return 1

    md = build_markdown(records, DEFAULT_TOP_INDEX)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(md, encoding="utf-8")
    print(f"✓ 已同步 {len(records)} 期历史已发稿至: {args.out}（共 {len(md.splitlines())} 行，{len(md)} 字符）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

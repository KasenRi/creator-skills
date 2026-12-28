#!/usr/bin/env python3
"""
视频文稿-游戏直播教学 v3.2 体检脚本 (lint_script.py)

硬错（返回 1）：空稿、Markdown 符号残留（**、行首 #、>、-、|）、破折号残留（—— 或 —）。
提示（默认返回 0，加 --strict 时返回 1）：
  1. AI 腔与高压缩书面词（AI_TONE_RE）：轻则…重则、要么是…要么、先看清…再决定、
     倒了一茬又一茬、纯素人、攒信任、立人设、重配画面和聊法、反之、亦或、
     赋能|抓手|闭环|心智|矩阵；
  2. 开头资历自吹与廉价营销黑话（CLICHE_RE）：(做/干/入行/深耕)...五六年、七八百个、
     老运营、我们内部带新手起号、醒醒吧、今晚开播就能用上、大全套全部给你、告别个位数在线、
     搞米 / 挣米 / 搞点米 / 搞到米；
  3. 篇幅防发胖门禁（传入 --source 或 --source-chars 时生效）：
     洗稿口播字数超过原稿 1.15 倍时触发 [篇幅发胖] 告警（目标区间 0.85～1.15 倍）；
  4. 客观底线提示：要点序号重复或跳号、自贬/公文敷衍词、具体收益承诺说法、正文中途求赞、
     超长无逗号憋气段（默认 >36 字）、长括号注释、斜杠、重复标点、违和油腻称呼。

v3.2 亲笔习惯校准说明：
  - 移出并放行账号标准业务转化收尾（“发在评论区，我来帮你看” / “打在评论区，我来帮你看” / “卡在哪一步”）
    以及原稿常见自然连接词“无非”；
  - 放行真人口语缓冲词（其实/说白了/大概/可能/我觉得/你想想/也就是说/还有就是）、
    规范词“变现”、贴原无小标题清单体起句长度与自然段尾语气词；
  - 新增 --source / --source-chars 篇幅防发胖核验，未传原稿时若清单体单条均长 >135 字亦输出防发胖参考提醒。
"""
import argparse
import re
import sys
from pathlib import Path

CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
             "六": 6, "七": 7, "八": 8, "九": 9}

# 行首的要点序号：第一点，/ 第二步：/ 第三， / 第1条、
POINT_RE = re.compile(
    r"^\s*第([一二三四五六七八九十]{1,3}|\d{1,2})(点|步|条|招|板斧|种|个[^\s，,：:、]{0,2})?\s*(?:[，,：:、]|就是)\s*(.*)$"
)

# AI 腔、工整排比模板与高压缩书面词拦截（v3.2：移出并放行原稿自然连接词“无非”）
AI_TONE_RE = re.compile(
    r"轻则[^。！？!?\n]{1,10}重则"
    r"|要么是[^。！？!?\n]{1,20}要么"
    r"|先看清[^。！？!?\n]{1,15}再决定"
    r"|倒了一茬又一茬"
    r"|纯素人"
    r"|攒信任"
    r"|立人设"
    r"|重配画面和聊法"
    r"|反之"
    r"|亦或"
    r"|赋能|抓手|闭环|心智|矩阵"
)

# 开头资历自吹 + 爹味模板 + 廉价营销黑话黑名单
# v3.2：移出并放行账号标准业务转化收口（发/打在评论区，我来帮你看 / 卡在哪一步）
CLICHE_RE = re.compile(
    r"(?:做|干|入行|深耕)[^，,。！？!?\n]{0,8}五六年"
    r"|(?:做|干|入行|深耕)了?五六年(?:的)?(?:直播|运营|这行|主播)"
    r"|带过[^，,。！？!?\n]{0,10}七八百"
    r"|七八百个"
    r"|没有一千[，,、\s]*也有七八百"
    r"|老运营"
    r"|我们内部带新手起号"
    r"|醒醒吧"
    r"|今晚开播就能用上"
    r"|大全套全部给你"
    r"|告别个位数在线"
    r"|搞[点到]?米|挣[点到]?米"
)

# 破折号硬禁（同步 asr-transcript-breakdown 与飞书 XML 铁律）
DASH_RE = re.compile(r"——|—")

# 放行真人口语缓冲词（其实/说白了/大概/可能/我觉得/你想想/也就是说/还有就是），
# 仅拦明显破坏教学可信度的公文敷衍词与自贬词
HEDGE_RE = re.compile(
    r"个人觉得|个人建议|因人而异|不好说|不敢打包票|仅供参考|"
    r"我也没整明白|我也不太懂|我也没整太通透|失败主播"
)

# 移除泛词“变现”（推荐用“变现 / 挣这份钱 / 吃这碗饭”替代廉价黑话“搞米/挣米”）
INCOME_RE = re.compile(
    r"月入|年入|日入|收入|收益|回本|月薪|提现|分成|能赚\S{0,4}[钱万千]|赚了\S{0,4}[钱万千]|\d+\s*万"
)
CTA_RE = re.compile(r"点赞|收藏|三连|点个关注|点点关注|求关注|求个关注")
CRINGE_RE = re.compile(r"宝宝|宝子|柴柴|亲们|小伙伴们|集美")
TRAIL_PARTICLE_RE = re.compile(r"(对吧|好吧|对不对|是不是|然后|啊|吧|呀|嘛|哈)[。！？!?…~～\s]*$")
MD_RE = re.compile(r"^\s*(#{1,6}\s|>\s?|[-*]\s|\|)|\*\*")
PAREN_RE = re.compile(r"[（(]([^）)]*)[）)]")
SLASH_RE = re.compile(r"(?<![A-Za-z0-9])/(?![A-Za-z0-9])")
DUP_PUNCT_RE = re.compile(r"[，,]{2,}|[、]{2,}|。[，,]|[，,]。")

CLAUSE_SPLIT_RE = re.compile(r"[，,。！？!?；;：:—…\n]+")
STRIP_RE = re.compile(r"[\s，,。！？!?；;：:“”\"'‘’—…·《》、（）()\-~～]+")

SPEECH_RATE_PER_MIN = 320  # 作者实测：EPL-12 1267 字 / 234.8 秒
MAX_BLOAT_RATIO = 1.15
MIN_TARGET_RATIO = 0.85


def cn_to_int(s: str) -> int:
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if s.startswith("十"):
        return 10 + CN_DIGITS.get(s[1], 0)
    if "十" in s:
        a, _, b = s.partition("十")
        return CN_DIGITS.get(a, 0) * 10 + (CN_DIGITS.get(b, 0) if b else 0)
    return CN_DIGITS.get(s, 0)


def units(text: str) -> int:
    """估算口播长度：汉字算 1，连续字母数字算 2。"""
    cleaned = STRIP_RE.sub("", text)
    ascii_tokens = re.findall(r"[A-Za-z0-9.]+", cleaned)
    return len(re.sub(r"[A-Za-z0-9.]+", "", cleaned)) + 2 * len(ascii_tokens)


def snippet(line: str, start: int, end: int, pad: int = 8) -> str:
    a, b = max(0, start - pad), min(len(line), end + pad)
    return ("…" if a else "") + line[a:b] + ("…" if b < len(line) else "")


def headline_of(rest: str) -> str:
    m = re.search(r"[。！？!?]", rest)
    return rest[: m.start()] if m else rest


def lint(
    text: str,
    max_clause: int,
    max_headline: int,
    check_headline: bool = False,
    source_chars: int | None = None,
):
    errors: list[str] = []
    hints: list[str] = []
    infos: list[str] = []

    lines = [ln.rstrip() for ln in text.splitlines()]
    numbered = [(i, ln) for i, ln in enumerate(lines, 1) if ln.strip()]
    if not numbered:
        return ["文稿为空"], hints, infos, {}

    # 1. 找要点序号：取出现最多的那一种后缀（点/步/……），避免把要点内部的“第一，第二，”当成要点
    cands = []
    for i, ln in numbered:
        m = POINT_RE.match(ln)
        if m:
            cands.append((i, cn_to_int(m.group(1)), m.group(2) or "", m.group(3)))
    points = []
    if cands:
        counts: dict[str, int] = {}
        for c in cands:
            counts[c[2]] = counts.get(c[2], 0) + 1
        best = max(counts, key=lambda k: (counts[k], k != ""))
        points = [c for c in cands if c[2] == best]
        have = {p[1] for p in points}
        for c in cands:
            if c[2] != best and c[1] not in have and 0 < c[1] <= len(points) + 1:
                points.append(c)
                have.add(c[1])
        points.sort(key=lambda c: c[0])
        nums = [p[1] for p in points]
        seen = set()
        for p in points:
            if p[1] in seen:
                hints.append(f"[L{p[0]} 序号重复] 第{p[1]} 出现了不止一次（一篇里有两组序号时可放行）")
            seen.add(p[1])
        expected = list(range(1, len(set(nums)) + 1))
        if sorted(set(nums)) != expected:
            hints.append(f"[序号跳号] 要点序号是 {sorted(set(nums))}，应为 {expected}")

    # 2. 分块：开头 / 各要点 / 结尾（末尾连续含求赞、评论、下一期的行）
    ending_start = len(lines) + 1
    for i, ln in reversed(numbered):
        if CTA_RE.search(ln) or re.search(r"评论区|下一期|下期", ln):
            ending_start = i
        else:
            break
    if points and ending_start <= points[-1][0]:
        ending_start = len(lines) + 1
    blocks = []
    first_point_line = points[0][0] if points else ending_start
    blocks.append(("开头", 1, first_point_line - 1))
    for k, p in enumerate(points):
        end = (points[k + 1][0] - 1) if k + 1 < len(points) else ending_start - 1
        blocks.append((f"第{p[1]}{p[2]}", p[0], end))
    if ending_start <= len(lines):
        blocks.append(("结尾", ending_start, len(lines)))

    # 3. 要点句长度（默认放行贴原无小标题清单体，仅记录参考；加 --check-headline 时入 hints）
    for p in points:
        h = headline_of(p[3])
        u = units(h)
        if u > max_headline:
            msg = f"[L{p[0]} 要点起句较长] 「{h[:28]}{'…' if len(h) > 28 else ''}」约 {u} 字（贴原无小标题清单体正常放行）"
            if check_headline:
                hints.append(msg)
            else:
                infos.append(msg)

    # 4. 要点块段尾（口语语气词降级为 infos，避免逼迫正文硬补 AI 总结句）
    for name, a, b in blocks:
        if not name.startswith("第"):
            continue
        body = [ln for ln in lines[a - 1:b] if ln.strip()]
        if not body:
            hints.append(f"[{name} 空要点] 只有序号没有内容")
            continue
        last = body[-1].strip()
        m = TRAIL_PARTICLE_RE.search(last)
        if m:
            infos.append(f"[{name} 段尾语气词] 收在「{m.group(1)}」上：「{last[-20:]}」（口语自然收尾可放行，勿强加总结句）")
        elif not re.search(r"[。！？!?…”」]$", last):
            hints.append(f"[{name} 段尾] 最后一句没有句末标点：「{last[-20:]}」")

    # 5. 逐行检查
    for i, ln in numbered:
        in_ending = i >= ending_start
        if MD_RE.search(ln):
            errors.append(f"[L{i} Markdown 残留] 「{ln.strip()[:24]}」口播念不出来")
        for m in DASH_RE.finditer(ln):
            errors.append(f"[L{i} 破折号禁用] 「{m.group(0)}」：{snippet(ln, m.start(), m.end())} → 请改为逗号、句号或单个半角空格")
        for m in AI_TONE_RE.finditer(ln):
            hints.append(
                f"[L{i} AI 腔/书面排比] 「{m.group(0)}」：{snippet(ln, m.start(), m.end())} → 请打散为不对称真人口语碎词"
            )
        for m in CLICHE_RE.finditer(ln):
            word = m.group(0)
            if re.fullmatch(r"(?:搞|挣)[点到]?米", word):
                hints.append(
                    f"[L{i} 廉价营销黑话] 「{word}」：{snippet(ln, m.start(), m.end())} → 改为“变现 / 挣这份钱 / 吃这碗饭”"
                )
            else:
                hints.append(
                    f"[L{i} 疲劳套话] 「{word}」：{snippet(ln, m.start(), m.end())} → 原稿无此话或用户未指定时严禁机械硬塞"
                )
        for m in HEDGE_RE.finditer(ln):
            hints.append(f"[L{i} 自贬/公文敷衍] 「{m.group(0)}」：{snippet(ln, m.start(), m.end())}")
        for m in INCOME_RE.finditer(ln):
            hints.append(f"[L{i} 收益说法] 「{m.group(0)}」：{snippet(ln, m.start(), m.end())} → 具体收益不写")
        if not in_ending and i > first_point_line - 1:
            for m in CTA_RE.finditer(ln):
                hints.append(f"[L{i} 正文求赞] 「{m.group(0)}」：{snippet(ln, m.start(), m.end())}（示范台词里的可放行）")
        for m in CRINGE_RE.finditer(ln):
            hints.append(f"[L{i} 违和称呼] 「{m.group(0)}」")
        for m in PAREN_RE.finditer(ln):
            inner = m.group(1).strip()
            if units(inner) <= 6:
                infos.append(f"[L{i} 舞台提示] {m.group(0)}")
            else:
                hints.append(f"[L{i} 长括号] {m.group(0)}：口播念不出来，化进正文或删掉")
        for m in SLASH_RE.finditer(ln):
            hints.append(f"[L{i} 斜杠] {snippet(ln, m.start(), m.end())}：改成“或者”“和”")
        for m in DUP_PUNCT_RE.finditer(ln):
            hints.append(f"[L{i} 重复标点] 「{m.group(0)}」：{snippet(ln, m.start(), m.end())}")
        for clause in CLAUSE_SPLIT_RE.split(PAREN_RE.sub("", ln)):
            c = clause.strip()
            if c and units(c) > max_clause:
                hints.append(f"[L{i} 无逗号超长气口] 约 {units(c)} 字未断句：「{c}」→ 可加逗号自然换气，切勿删虚词硬压成四字词")

    total_chars = units(text)
    ratio = None
    if source_chars and source_chars > 0:
        ratio = total_chars / source_chars
        if ratio > MAX_BLOAT_RATIO:
            hints.append(
                f"[篇幅发胖] 当前约 {total_chars} 字，为原稿（{source_chars} 字）的 {ratio:.2f} 倍（上限 {MAX_BLOAT_RATIO:.2f} 倍）"
                " → 请对照大飞老师刀法二砍掉设备/软件操作说明书与强行加戏，清单体可整条删水精简"
            )
        elif ratio < MIN_TARGET_RATIO:
            infos.append(
                f"[篇幅精简] 当前约 {total_chars} 字，为原稿（{source_chars} 字）的 {ratio:.2f} 倍（低于 0.85 倍；若为主动砍除偏水条目可正常放行）"
            )
    elif len(points) >= 8 and (total_chars / len(points)) > 135:
        infos.append(
            f"[防发胖提醒] 当前清单体共 {len(points)} 条、约 {total_chars} 字（单条均长 {total_chars / len(points):.0f} 字，高于大飞老师亲笔基准 ~107 字/条），"
            "建议传 --source <原稿文件> 校验是否超过原稿 1.15 倍，排查是否塞入了操作说明书或凑数举例"
        )

    stats = {
        "lines": len(numbered),
        "points": len(points),
        "chars": total_chars,
        "source_chars": source_chars,
        "ratio": ratio,
        "blocks": [(n, a, b) for n, a, b in blocks],
    }
    return errors, hints, infos, stats


def main() -> int:
    ap = argparse.ArgumentParser(description="游戏直播教学口播稿体检（v3.2：亲笔习惯校准 + 防发胖检查 + AI_TONE_RE + 零破折号）")
    ap.add_argument("file", type=Path)
    ap.add_argument("--source", type=Path, help="对标原稿纯文本路径（用于核验 0.85～1.15 倍防发胖门禁）")
    ap.add_argument("--source-chars", type=int, help="对标原稿口播字数（与 --source 二选一）")
    ap.add_argument("--max-clause", type=int, default=36, help="单个无逗号气口的提示阈值（默认 36 字，放行自然口语）")
    ap.add_argument("--max-headline", type=int, default=10, help="粗纲独立小标题字数阈值（默认 10 字，配合 --check-headline 生效）")
    ap.add_argument("--check-headline", action="store_true", help="对粗纲独立小标题启用字数告警（贴原无小标题清单体默认关闭）")
    ap.add_argument("--strict", action="store_true", help="提示也返回非零（主页面终稿要求 --strict 通过）")
    args = ap.parse_args()

    if not args.file.is_file():
        print(f"找不到文件: {args.file}", file=sys.stderr)
        return 2

    src_chars = args.source_chars
    if args.source:
        if not args.source.is_file():
            print(f"找不到原稿文件: {args.source}", file=sys.stderr)
            return 2
        src_chars = units(args.source.read_text(encoding="utf-8"))

    text = args.file.read_text(encoding="utf-8")
    errors, hints, infos, stats = lint(
        text, args.max_clause, args.max_headline, args.check_headline, source_chars=src_chars
    )

    print(f"=== 口播稿体检 (v3.2): {args.file.name} ===")
    if stats:
        mins = stats["chars"] / SPEECH_RATE_PER_MIN
        ratio_str = f" | 原稿比 {stats['ratio']:.2f}x（原稿 {stats['source_chars']} 字）" if stats.get("ratio") is not None else ""
        print(f"非空行 {stats['lines']} | 要点 {stats['points']} 个 | 约 {stats['chars']} 字 | "
              f"按作者语速约 {mins:.1f} 分钟{ratio_str}")
        print("分块：" + "  ".join(f"{n}(L{a}-{b})" for n, a, b in stats["blocks"] if b >= a))

    if errors:
        print(f"\n[必须改 x{len(errors)}]")
        for e in errors:
            print(f"  ✗ {e}")
    if hints:
        print(f"\n[看一眼 x{len(hints)}]（主页面定稿须 0 提示通过 --strict；AI 腔、资历自吹、搞米/挣米与篇幅发胖必须清零）")
        for h in hints:
            print(f"  ! {h}")
    if infos:
        print(f"\n[放行/参考 x{len(infos)}]")
        for s in infos:
            print(f"  · {s}")
    if not errors and not hints:
        print("\n✓ 没有机械错误，也没有提示。")
    elif not errors:
        print("\n✓ 没有机械错误。")

    if errors or (args.strict and hints):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

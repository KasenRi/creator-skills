#!/usr/bin/env python3
"""
视频文稿-游戏直播教学 底线自动体检脚本 (lint_script.py)
用途：对最终口播定稿做客观机械初筛（书面语黑名单、违和尴尬称呼、超长憋气分句、中途断流讨赞词、不可念符号）。
注意：本脚本仅做底线排雷，不能替代 AI Agent 的三级大纲映射与逐句 [视频念稿] 情绪曲线语义分析。
"""
import argparse
import re
import sys
from pathlib import Path

WRITTEN_BLACKLIST = {
    "方法论": "职场书面黑话 → 建议换为：跑通的路子 / 现成的打法 / 套路",
    "确定感": "心理学书面词 → 建议换为：心里有底 / 准信儿 / 踏实底气",
    "内容组织力": "教培书面词 → 建议换为：会不会挑活儿攒片子 / 把素材剪出彩",
    "组织力测试": "教培书面词 → 建议换为：测你会不会挑素材攒片子",
    "冗长": "纯书面词 → 建议换为：老长一段 / 又长又碎",
    "兼顾": "偏公文书面语 → 建议换为：两头都得占 / 两头都得顾上",
    "无法": "书面否定词 → 建议换为：……不了 / 没法……",
    "终究": "文艺书面词 → 建议换为：说到底",
    "终归": "偏书面词 → 建议换为：说到底",
    "消耗更小": "心理报告腔 → 建议换为：干着没那么心累 / 不折腾人",
    "成就感更高": "心理报告腔 → 建议换为：越干越来劲 / 更有劲儿",
    "诸多": "文言书面词 → 建议换为：好多 / 一大堆",
    "旨在": "公文词 → 建议换为：就是为了",
    "而言": "书面虚词 → 建议换为：来说",
    "不仅如此": "书面连词 → 建议换为：而且 / 更要命的是",
    "赋能": "互联网黑话 → 严禁使用",
    "抓手": "互联网黑话 → 严禁使用",
    "颗粒度": "互联网黑话 → 严禁使用",
    "底层逻辑": "谨慎使用 → 对精神小伙优先说：说白了背后的死规矩 / 门道",
    "进行测试": "公文动宾结构 → 建议换为：直接测 / 做个测试",
    "进行对比": "公文动宾结构 → 建议换为：拿来比一比 / 一对照",
    "进行调整": "公文动宾结构 → 建议换为：调一下",
    "直播道路": "朗诵鸡汤腔 → 建议换为：搞米的路子 / 自己的道",
}

CRINGE_TERMS = {
    "宝宝": "严重违背 [18~24岁精神小伙] 对象感，面对面极度尴尬 → 换为：兄弟 / 你",
    "宝子": "严重违背对象感 → 换为：兄弟 / 你",
    "集美": "严重违背对象感 → 严禁使用",
    "亲们": "客服腔 → 严禁使用",
    "小伙伴们": "少儿节目腔 → 换为：兄弟们 / 大伙儿",
    "各位观众": "播音主持腔 → 严禁使用",
    "柴柴": "幼态自称违背老哥平视对话感 → 换为：我 / 哥",
}

MID_INTERRUPT_PATTERNS = [
    (r"干货比较长", "违背黄金开头【快速/简单】原则，极易吓跑受众"),
    (r"先把点赞", "开头/中途未给价值先讨赞，打断留存"),
    (r"单独再出一期|单出一期", "正文中途跑题预告，打断当前干货情绪流"),
]

UNREADABLE_SYMBOLS = [
    (r"[（(][^）)]+[）)]", "含括号注释（口播念不出来，须化入正文或删去舞台提示）"),
    (r"(?<![A-Za-z0-9])/(?![A-Za-z0-9])", "含斜杠并列符（口播须改为‘或者’‘和’或顿号）"),
]

CLAUSE_SPLIT_RE = re.compile(r"[，,。！？!?；;：:—…\n]+")
STRIP_PUNCT_RE = re.compile(r"[\s，,。！？!?；;：:“”\"'‘’—…·《》、\-]+")


def count_spoken_units(text: str) -> int:
    """粗算口播音节长度：每个汉字算1，连续英文/数字词组按2个音节估算。"""
    cleaned = STRIP_PUNCT_RE.sub("", text)
    ascii_tokens = re.findall(r"[A-Za-z0-9.]+", cleaned)
    non_ascii = re.sub(r"[A-Za-z0-9.]+", "", cleaned)
    return len(non_ascii) + 2 * len(ascii_tokens)


def lint_text(text: str, max_clause_units: int = 24) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    paragraphs = [p.strip() for p in text.splitlines() if p.strip()]
    if not paragraphs:
        errors.append("文稿为空！")
        return errors, warnings

    for idx, para in enumerate(paragraphs, start=1):
        for term, reason in CRINGE_TERMS.items():
            if term in para:
                errors.append(f"[P{idx} 对象感硬错] 命中违和称呼「{term}」：{reason}")

        for term, reason in WRITTEN_BLACKLIST.items():
            if term in para:
                warnings.append(f"[P{idx} 书面语/黑话警告] 命中「{term}」：{reason}")

        for pat, reason in UNREADABLE_SYMBOLS:
            for m in re.finditer(pat, para):
                errors.append(f"[P{idx} 口播符号硬错] 命中「{m.group(0)}」：{reason}")

        for pat, reason in MID_INTERRUPT_PATTERNS:
            if re.search(pat, para):
                errors.append(f"[P{idx} 断流/吓退硬错] 命中「{pat}」：{reason}")

        # 非首尾段落检测中途讨赞
        if 1 < idx < len(paragraphs):
            if re.search(r"点赞|收藏|三连|点个关注", para):
                warnings.append(f"[P{idx} 中途断流警告] 正文中段出现求赞/求关注词，建议收束到结尾段")

        # 气口憋气长分句检测
        for clause in CLAUSE_SPLIT_RE.split(para):
            clause = clause.strip()
            if not clause:
                continue
            units = count_spoken_units(clause)
            if units > max_clause_units:
                warnings.append(
                    f"[P{idx} 憋气长分句警告] 单气口约 {units} 音节（阈值 {max_clause_units}）：「{clause}」→ 建议加气口或拆短"
                )

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="游戏直播教学口播文稿底线体检")
    parser.add_argument("file", type=Path, help="待检口播稿路径")
    parser.add_argument("--max-clause", type=int, default=24, help="单气口最大估算音节数（默认24）")
    parser.add_argument("--strict", action="store_true", help="将警告也视为非零退出码")
    args = parser.parse_args()

    if not args.file.is_file():
        print(f"找不到文件: {args.file}", file=sys.stderr)
        return 2

    text = args.file.read_text(encoding="utf-8")
    errors, warnings = lint_text(text, max_clause_units=args.max_clause)

    paras = [p.strip() for p in text.splitlines() if p.strip()]
    char_count = len(STRIP_PUNCT_RE.sub("", text))
    print(f"=== 口播稿体检报告: {args.file.name} ===")
    print(f"自然段数: {len(paras)} | 纯字数(去标点): {char_count} | 预估正常语速时长: ~{char_count / 250:.1f} 分钟")

    if errors:
        print(f"\n[硬性问题 x{len(errors)}]")
        for e in errors:
            print(f"  ✗ {e}")
    if warnings:
        print(f"\n[复核提示 x{len(warnings)}]")
        for w in warnings:
            print(f"  ! {w}")

    if not errors and not warnings:
        print("\n✓ 零硬错、零书面语/憋气告警，机械底线体检全部通过！")

    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

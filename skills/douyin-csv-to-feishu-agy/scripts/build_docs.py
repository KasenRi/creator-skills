#!/usr/bin/env python3
"""Merge transcribed segments, run quality/safety checks, and build Feishu Markdown docs."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from typing import Any

BGM_MARKER = "[无明显人声/纯背景音乐]"
PLAY_URL_PATTERNS = ("douyinvod", "play_addr")


def clean_title_snippet(desc: str, max_len: int = 32) -> str:
    s = re.sub(r"#\S+", "", desc or "")
    s = re.sub(r"\s+", " ", s).strip()
    s = (
        s.replace("/", "／")
        .replace("\\", "＼")
        .replace("|", "｜")
        .replace("\n", " ")
        .strip(" -_｜，。")
    )
    if not s:
        s = "无标题"
    if len(s) > max_len:
        s = s[:max_len].rstrip(" ，。、") + "…"
    return s


def format_likes_prefix(item: dict[str, Any]) -> str:
    raw = str(item.get("digg") or "").strip().replace(",", "").replace("，", "")
    if raw:
        return raw
    num = item.get("digg_num")
    if num is not None:
        return str(num)
    return "0"


def build_doc_title(item: dict[str, Any], title_mode: str, max_len: int) -> str:
    short = clean_title_snippet(item.get("desc", ""), max_len=max_len)
    aid = item["aweme_id"]
    if title_mode == "likes":
        likes = format_likes_prefix(item)
        return f"{likes}赞 | {short}｜{aid}"
    return f"抖音｜{short}｜{aid}"


def normalize_transcript(text: str) -> str:
    t = (text or "").strip()
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    t = re.sub(r"\[\d{1,2}:\d{2}(?::\d{2})?\]\s*", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def resolve_segment_txt(seg_path: str, work_dir: str) -> str:
    base = seg_path[:-4] + ".txt" if seg_path.endswith(".mp3") else f"{seg_path}.txt"
    if os.path.isabs(base):
        return base
    return os.path.join(work_dir, base)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge segment transcripts, run anti-hallucination/density/URL-leak checks, and generate Feishu Markdown docs."
    )
    parser.add_argument("--work-dir", default=".", help="Working directory (default: current dir).")
    parser.add_argument("--manifest", default="", help="Path to manifest.json (default: <work-dir>/manifest.json).")
    parser.add_argument("--segments-plan", default="", help="Path to segments_plan.json (default: <work-dir>/segments_plan.json).")
    parser.add_argument("--audio-status", default="", help="Path to audio_status.json (optional, default: <work-dir>/audio_status.json).")
    parser.add_argument("--docs-dir", default="", help="Output Markdown docs directory (default: <work-dir>/docs).")
    parser.add_argument("--transcripts-dir", default="", help="Output merged transcripts directory (default: <work-dir>/transcripts).")
    parser.add_argument("--output-manifest", default="", help="Output docs manifest JSON (default: <work-dir>/docs_manifest.json).")
    parser.add_argument("--collect-date", default=dt.date.today().isoformat(), help="Collect date label YYYY-MM-DD (default: today).")
    parser.add_argument(
        "--title-mode",
        choices=("likes", "douyin"),
        default="likes",
        help="Doc title format (default: 'likes' => <likes>赞 | <title>｜<id>; 'douyin' => 抖音｜<title>｜<id>).",
    )
    parser.add_argument("--title-max-len", type=int, default=32, help="Max length of title snippet (default: 32).")
    parser.add_argument(
        "--min-cps",
        type=float,
        default=1.5,
        help="Warn if non-BGM chars/sec is below this threshold (default: 1.5).",
    )
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any segment is missing.")
    parser.add_argument("--fail-on-low-cps", action="store_true", help="Exit non-zero if any non-BGM item triggers low-cps warning.")
    args = parser.parse_args()

    work_dir = os.path.abspath(args.work_dir)
    manifest_path = args.manifest or os.path.join(work_dir, "manifest.json")
    plan_path = args.segments_plan or os.path.join(work_dir, "segments_plan.json")
    astatus_path = args.audio_status or os.path.join(work_dir, "audio_status.json")
    docs_dir = args.docs_dir or os.path.join(work_dir, "docs")
    transcripts_dir = args.transcripts_dir or os.path.join(work_dir, "transcripts")
    output_manifest = args.output_manifest or os.path.join(work_dir, "docs_manifest.json")

    with open(manifest_path, encoding="utf-8") as f:
        items: list[dict[str, Any]] = json.load(f)
    with open(plan_path, encoding="utf-8") as f:
        plan: dict[str, list[str]] = json.load(f)
    astatus: dict[str, dict[str, Any]] = {}
    if os.path.exists(astatus_path):
        with open(astatus_path, encoding="utf-8") as f:
            astatus = json.load(f)

    os.makedirs(docs_dir, exist_ok=True)
    os.makedirs(transcripts_dir, exist_ok=True)

    meta_out: list[dict[str, Any]] = []
    missing_segs: list[tuple[str, str]] = []
    bgm_only: list[str] = []
    low_cps_warnings: list[dict[str, Any]] = []

    for it in items:
        aid = it["aweme_id"]
        parts = plan.get(aid, [])
        if not parts:
            missing_segs.append((aid, "<no_segments_in_plan>"))
            continue

        seg_texts: list[str] = []
        ok = True
        for p in parts:
            tf = resolve_segment_txt(p, work_dir)
            if not os.path.exists(tf) or os.path.getsize(tf) < 5:
                missing_segs.append((aid, tf))
                ok = False
            else:
                with open(tf, encoding="utf-8") as f:
                    seg_texts.append(normalize_transcript(f.read()))
        if not ok:
            continue

        non_bgm = [s for s in seg_texts if s and "无明显人声/纯背景音乐" not in s]
        if non_bgm:
            transcript = "\n\n".join([s for s in seg_texts if s])
            is_bgm = False
        else:
            transcript = BGM_MARKER
            is_bgm = True
            bgm_only.append(aid)

        t_out = os.path.join(transcripts_dir, f"{aid}.txt")
        with open(t_out, "w", encoding="utf-8") as f:
            f.write(transcript + "\n")

        dur_disp = str(it.get("duration_str") or "")
        real_dur = float(astatus.get(aid, {}).get("duration") or 0.0)
        csv_dur = float(it.get("duration_sec") or 0.0)
        eff_dur = real_dur if real_dur > 0 else csv_dur
        if dur_disp in ("0秒", "") and real_dur > 0:
            dur_disp = f"CSV标0秒（音频实际 {int(round(real_dur))} 秒）"

        compact_len = len(re.sub(r"\s+", "", transcript))
        cps = round(compact_len / eff_dur, 2) if (not is_bgm and eff_dur > 0) else 0.0
        if not is_bgm and eff_dur > 0 and args.min_cps > 0 and cps < args.min_cps:
            low_cps_warnings.append({
                "aweme_id": aid,
                "chars": compact_len,
                "duration_sec": round(eff_dur, 2),
                "cps": cps,
            })

        desc_one = re.sub(r"\s+", " ", it.get("desc") or "").strip()
        share_url = f"https://www.douyin.com/video/{aid}"
        info_lines = [
            f"- **标题/描述**：{desc_one}",
            f"- **作者**：{it.get('author', '')}",
            f"- **类型**：{it.get('type', '视频')}",
            f"- **发布时间**：{it.get('create_time', '')}",
            f"- **时长**：{dur_disp}",
            f"- **点赞**：{it.get('digg', '')}｜**收藏**：{it.get('collect', '')}｜**评论**：{it.get('comment', '')}｜**分享**：{it.get('share', '')}",
        ]
        if it.get("collection"):
            info_lines.append(f"- **所属合集**：{it['collection']}")
        if it.get("tags"):
            info_lines.append(f"- **视频标签**：{it['tags']}")
        info_lines.append(f"- **原视频链接**：{share_url}")
        info_lines.append(f"- **采集日期**：{args.collect_date}")

        md = (
            "## 基本信息\n\n"
            + "\n".join(info_lines)
            + "\n\n## 完整转写\n\n"
            + transcript
            + "\n"
        )

        # Hard safety checks: never leak signed play URLs, code blocks, or timestamps
        md_lower = md.lower()
        for pat in PLAY_URL_PATTERNS:
            if pat in md_lower:
                raise RuntimeError(f"Leaked play URL pattern '{pat}' detected in {aid}")
        if "```" in md:
            raise RuntimeError(f"Markdown code fence detected in {aid}")
        if re.search(r"\[\d{1,2}:\d{2}(?::\d{2})?\]", md):
            raise RuntimeError(f"Timestamp marker detected in {aid}")

        doc_title = build_doc_title(it, args.title_mode, args.title_max_len)
        md_path = os.path.join(docs_dir, f"{aid}.md")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(md)

        meta_out.append({
            "index": it.get("index"),
            "aweme_id": aid,
            "type": it.get("type", "视频"),
            "title": doc_title,
            "md_path": md_path,
            "chars": len(transcript),
            "compact_chars": compact_len,
            "duration_sec": round(eff_dur, 2),
            "cps": cps,
            "low_cps": (not is_bgm and eff_dur > 0 and args.min_cps > 0 and cps < args.min_cps),
            "digg": it.get("digg", ""),
            "create_time": it.get("create_time", ""),
            "duration_str": dur_disp,
            "share_url": share_url,
            "bgm_only": is_bgm,
            "segments": len(parts),
        })

    with open(output_manifest, "w", encoding="utf-8") as f:
        json.dump(meta_out, f, ensure_ascii=False, indent=2)

    print(
        f"BUILT: {len(meta_out)}/{len(items)} docs, missing_segs={len(missing_segs)}, "
        f"bgm_only={len(bgm_only)}, low_cps={len(low_cps_warnings)}",
        flush=True,
    )
    if missing_segs:
        print("First 10 missing:", missing_segs[:10], flush=True)
    if bgm_only:
        print("BGM-only items:", bgm_only, flush=True)
    if low_cps_warnings:
        print(f"LOW_CPS (<{args.min_cps} chars/s) warnings:", low_cps_warnings[:20], flush=True)

    if args.strict and missing_segs:
        sys.exit(1)
    if args.fail_on_low_cps and low_cps_warnings:
        sys.exit(2)


if __name__ == "__main__":
    main()

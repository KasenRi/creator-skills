#!/usr/bin/env python3
"""Parse Douyin CSV exports, download & verify audio, extract truncated tracks, segment, and build balanced batches."""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any

DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_REFERER = "https://www.douyin.com/"

COLUMN_ALIASES = {
    "aweme_id": ["视频ID", "作品ID", "aweme_id", "id"],
    "video_page_url": ["视频链接", "作品链接", "分享链接", "video_page_url", "share_url"],
    "type": ["视频类型", "作品类型", "内容类型", "type"],
    "desc": ["视频描述", "作品描述", "标题", "描述", "desc"],
    "digg": ["点赞量", "点赞数", "点赞", "digg_count", "digg"],
    "collect": ["收藏量", "收藏数", "收藏", "collect_count", "collect"],
    "comment": ["评论量", "评论数", "评论", "comment_count", "comment"],
    "share": ["分享量", "分享数", "转发量", "分享", "share_count", "share"],
    "recommend": ["推荐量", "推荐", "recommend"],
    "create_time": ["发布时间", "create_time", "publish_time"],
    "duration_str": ["视频时长", "时长", "duration"],
    "tags": ["视频标签", "标签", "tags"],
    "author_uid": ["达人UID", "作者UID", "author_uid"],
    "author_url": ["达人链接", "作者主页", "author_url"],
    "author": ["达人昵称", "作者昵称", "作者", "author"],
    "search_hint": ["大家都在搜", "search_hint"],
    "collection": ["所属合集", "合集", "collection"],
    "cover_url": ["视频封面链接", "封面链接", "cover_url"],
    "video_url": ["视频文件链接", "视频下载地址", "视频直链", "video_url"],
    "audio_url": ["音频文件链接", "音频下载地址", "音频直链", "audio_url"],
    "pic_count": ["图片数量", "pic_count"],
    "pic_urls": ["视频图片链接", "图片链接", "pic_urls"],
}


def pick_col(row: dict[str, str], keys: list[str]) -> str:
    for k in keys:
        if k in row and row[k] is not None:
            return str(row[k]).strip()
    return ""


def first_http_url(raw: str) -> str:
    if not raw:
        return ""
    m = re.search(r"https?://[^\s,;|\"']+", raw)
    return m.group(0).strip() if m else ""


def extract_aweme_id(raw_id: str, page_url: str) -> str:
    rid = (raw_id or "").strip().lstrip("'")
    if re.fullmatch(r"\d{8,25}", rid):
        return rid
    if page_url:
        m = re.search(r"/(?:video|note)/(\d{8,25})", page_url)
        if m:
            return m.group(1)
        m2 = re.search(r"modal_id=(\d{8,25})", page_url)
        if m2:
            return m2.group(1)
    return rid


def parse_count(raw: str) -> int:
    s = (raw or "").strip().replace(",", "").replace("，", "").replace(" ", "")
    if not s:
        return 0
    try:
        if s.endswith("亿"):
            return int(round(float(s[:-1]) * 100_000_000))
        if s.endswith("万") or s.lower().endswith("w"):
            return int(round(float(s[:-1]) * 10_000))
        if s.lower().endswith("k"):
            return int(round(float(s[:-1]) * 1_000))
        return int(float(s))
    except ValueError:
        return 0


def parse_duration_sec(raw: str) -> float:
    s = (raw or "").strip()
    if not s:
        return 0.0
    # HH:MM:SS or MM:SS
    m_colon = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{1,2}(?:\.\d+)?)", s)
    if m_colon:
        h = int(m_colon.group(1) or 0)
        m = int(m_colon.group(2))
        sec = float(m_colon.group(3))
        return h * 3600 + m * 60 + sec
    # Chinese format: X时Y分Z秒 / X小时Y分Z秒 / X秒
    total = 0.0
    matched = False
    for pat, mult in (
        (r"(\d+(?:\.\d+)?)\s*(?:小时|时|h)", 3600.0),
        (r"(\d+(?:\.\d+)?)\s*(?:分钟|分|m)", 60.0),
        (r"(\d+(?:\.\d+)?)\s*(?:秒钟|秒|s)", 1.0),
    ):
        m = re.search(pat, s, flags=re.IGNORECASE)
        if m:
            total += float(m.group(1)) * mult
            matched = True
    if matched:
        return total
    try:
        return float(s)
    except ValueError:
        return 0.0


def load_id_set(spec: str | None) -> set[str]:
    if not spec:
        return set()
    if spec.startswith("@"):
        path = spec[1:]
        with open(path, encoding="utf-8") as f:
            return {line.strip() for line in f if line.strip() and not line.strip().startswith("#")}
    return {x.strip() for x in spec.split(",") if x.strip()}


def read_csv_rows(csv_path: str, encoding: str) -> list[dict[str, str]]:
    encodings = ["utf-8-sig", "utf-8", "gb18030"] if encoding == "auto" else [encoding]
    last_err: Exception | None = None
    for enc in encodings:
        try:
            with open(csv_path, encoding=enc, newline="") as f:
                reader = csv.DictReader(f)
                rows = [dict(r) for r in reader]
            return rows
        except UnicodeDecodeError as e:
            last_err = e
    raise RuntimeError(f"Failed to decode CSV with {encodings}: {last_err}")


def probe_duration(path: str) -> float:
    if not os.path.exists(path) or os.path.getsize(path) < 128:
        return 0.0
    try:
        r = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if r.returncode != 0:
            return 0.0
        val = (r.stdout or "").strip()
        return float(val) if val else 0.0
    except Exception:
        return 0.0


def download_file(url: str, dest: str, timeout: int, retries: int) -> bool:
    tmp_path = f"{dest}.part"
    headers = {"User-Agent": DEFAULT_UA, "Referer": DEFAULT_REFERER}
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status >= 400:
                    continue
                with open(tmp_path, "wb") as out:
                    while True:
                        chunk = resp.read(1024 * 256)
                        if not chunk:
                            break
                        out.write(chunk)
            if os.path.exists(tmp_path) and os.path.getsize(tmp_path) >= 128:
                os.replace(tmp_path, dest)
                return True
        except (urllib.error.URLError, TimeoutError, OSError):
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
        if attempt + 1 < retries:
            import time
            time.sleep(2 ** attempt)
    return False


def transcode_to_mp3(src: str, dst: str) -> bool:
    tmp_dst = f"{dst}.tmp.mp3"
    try:
        r = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                src,
                "-vn",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-b:a",
                "48k",
                "-c:a",
                "libmp3lame",
                tmp_dst,
            ],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if r.returncode == 0 and os.path.exists(tmp_dst) and os.path.getsize(tmp_dst) >= 128:
            os.replace(tmp_dst, dst)
            return True
    except Exception:
        pass
    if os.path.exists(tmp_dst):
        try:
            os.remove(tmp_dst)
        except OSError:
            pass
    return False


def segment_audio(mp3_path: str, seg_dir: str, duration: float, segment_sec: int, no_split_sec: int) -> list[str]:
    os.makedirs(seg_dir, exist_ok=True)
    if duration <= no_split_sec or segment_sec <= 0:
        dst = os.path.join(seg_dir, "seg_000.mp3")
        if os.path.abspath(mp3_path) != os.path.abspath(dst):
            if not (os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(mp3_path)):
                with open(mp3_path, "rb") as src_f, open(dst, "wb") as dst_f:
                    while True:
                        buf = src_f.read(1024 * 256)
                        if not buf:
                            break
                        dst_f.write(buf)
        return [os.path.abspath(dst)]

    pattern = os.path.join(seg_dir, "seg_%03d.mp3")
    # Remove stale segments from previous runs with different segment_sec
    for name in sorted(os.listdir(seg_dir)):
        if re.fullmatch(r"seg_\d{3}\.mp3", name):
            try:
                os.remove(os.path.join(seg_dir, name))
            except OSError:
                pass
    r = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            mp3_path,
            "-f",
            "segment",
            "-segment_time",
            str(segment_sec),
            "-c",
            "copy",
            pattern,
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg segment failed for {mp3_path}: {(r.stderr or '').strip()[:200]}")
    segs = [
        os.path.abspath(os.path.join(seg_dir, name))
        for name in sorted(os.listdir(seg_dir))
        if re.fullmatch(r"seg_\d{3}\.mp3", name) and os.path.getsize(os.path.join(seg_dir, name)) >= 128
    ]
    return segs


def process_item(
    item: dict[str, Any],
    audio_dir: str,
    video_dir: str,
    trunc_threshold: float,
    timeout: int,
    retries: int,
    keep_videos: bool,
    skip_download: bool,
) -> tuple[str, dict[str, Any]]:
    aid = item["aweme_id"]
    csv_dur = float(item.get("duration_sec") or 0.0)
    mp3_path = os.path.join(audio_dir, f"{aid}.mp3")
    raw_audio_path = os.path.join(audio_dir, f"{aid}.raw")
    video_path = os.path.join(video_dir, f"{aid}.mp4")

    # Reuse already normalized audio if it looks complete
    if os.path.exists(mp3_path) and os.path.getsize(mp3_path) >= 128:
        dur = probe_duration(mp3_path)
        if skip_download or dur > 0 and (csv_dur <= 0 or (csv_dur - dur) <= trunc_threshold):
            return aid, {
                "status": "cached",
                "size": os.path.getsize(mp3_path),
                "duration": round(dur, 2),
                "source": "existing_mp3",
            }

    if skip_download:
        return aid, {"status": "missing", "size": 0, "duration": 0.0, "source": "none"}

    audio_url = item.get("audio_url", "")
    video_url = item.get("video_url", "")
    audio_ok = False
    audio_dur = 0.0
    source = "none"

    if audio_url and download_file(audio_url, raw_audio_path, timeout=timeout, retries=retries):
        audio_dur = probe_duration(raw_audio_path)
        is_truncated = csv_dur > 0 and (csv_dur - audio_dur) > trunc_threshold
        if audio_dur > 0 and not is_truncated:
            if transcode_to_mp3(raw_audio_path, mp3_path):
                audio_ok = True
                source = "audio_url"
        try:
            os.remove(raw_audio_path)
        except OSError:
            pass

    if not audio_ok and video_url:
        os.makedirs(video_dir, exist_ok=True)
        if download_file(video_url, video_path, timeout=max(timeout, 180), retries=retries):
            if transcode_to_mp3(video_path, mp3_path):
                audio_ok = True
                source = "video_fallback"
            if not keep_videos and os.path.exists(video_path):
                try:
                    os.remove(video_path)
                except OSError:
                    pass

    if not audio_ok:
        return aid, {"status": "failed", "size": 0, "duration": round(audio_dur, 2), "source": source}

    final_dur = probe_duration(mp3_path)
    status = "ok"
    if csv_dur > 0 and (csv_dur - final_dur) > trunc_threshold:
        status = "truncated_warn"
    return aid, {
        "status": status,
        "size": os.path.getsize(mp3_path),
        "duration": round(final_dur, 2),
        "source": source,
    }


def build_batches(
    entries: list[dict[str, Any]],
    batch_size: int,
    max_batch_bytes: int,
    batch_count: int,
) -> list[list[dict[str, Any]]]:
    if not entries:
        return []
    # Sort descending by byte size for balanced LPT packing
    sorted_entries = sorted(entries, key=lambda x: x["size"], reverse=True)

    if batch_count > 0:
        n = min(batch_count, len(sorted_entries))
        bins: list[list[dict[str, Any]]] = [[] for _ in range(n)]
        totals = [0] * n
        for e in sorted_entries:
            idx = min(range(n), key=lambda i: (totals[i], len(bins[i])))
            bins[idx].append(e)
            totals[idx] += e["size"]
        return [b for b in bins if b]

    if max_batch_bytes > 0:
        bins = []
        totals = []
        for e in sorted_entries:
            placed = False
            for i in sorted(range(len(bins)), key=lambda idx: totals[idx]):
                if len(bins[i]) < batch_size and (totals[i] + e["size"] <= max_batch_bytes or not bins[i]):
                    bins[i].append(e)
                    totals[i] += e["size"]
                    placed = True
                    break
            if not placed:
                bins.append([e])
                totals.append(e["size"])
        return bins

    # Estimate batch count from batch_size, then LPT-balance across those batches
    est_batches = max(1, (len(sorted_entries) + batch_size - 1) // batch_size)
    bins = [[] for _ in range(est_batches)]
    totals = [0] * est_batches
    for e in sorted_entries:
        candidates = [i for i in range(est_batches) if len(bins[i]) < batch_size]
        idx = min(candidates, key=lambda i: (totals[i], len(bins[i])))
        bins[idx].append(e)
        totals[idx] += e["size"]
    return [b for b in bins if b]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse Douyin CSV, download audio (with video fallback for truncated tracks), segment mp3s, and generate balanced batch JSON files."
    )
    parser.add_argument("--csv", required=True, help="Path to exported Douyin CSV file.")
    parser.add_argument("--work-dir", default=".", help="Working directory for outputs (default: current dir).")
    parser.add_argument("--encoding", default="auto", help="CSV encoding: auto (default), utf-8-sig, utf-8, gb18030.")
    parser.add_argument("--workers", type=int, default=6, help="Concurrent download/transcode workers (default: 6).")
    parser.add_argument(
        "--trunc-threshold",
        type=float,
        default=10.0,
        help="Seconds gap (CSV duration - probed audio duration) to trigger video-track extraction (default: 10).",
    )
    parser.add_argument("--segment-sec", type=int, default=300, help="Target max segment duration in seconds (default: 300).")
    parser.add_argument("--no-split-sec", type=int, default=330, help="Do not split audio at or below this duration in seconds (default: 330).")
    parser.add_argument("--batch-size", type=int, default=5, help="Max segments per batch JSON (default: 5).")
    parser.add_argument("--max-batch-bytes", type=int, default=0, help="Optional soft cap on bytes per batch (0 = disabled).")
    parser.add_argument("--batch-count", type=int, default=0, help="Optional fixed number of balanced batches (overrides --batch-size).")
    parser.add_argument("--min-likes", type=int, default=0, help="Optional minimum like count filter.")
    parser.add_argument("--types", default="", help="Optional comma-separated 视频类型 filter, e.g. 视频,图文.")
    parser.add_argument("--limit", type=int, default=0, help="Optional cap on number of CSV items to process (0 = all).")
    parser.add_argument("--only-ids", default="", help="Optional comma-separated aweme_ids or @file.")
    parser.add_argument("--exclude-ids", default="", help="Optional comma-separated aweme_ids or @file.")
    parser.add_argument("--keep-videos", action="store_true", help="Keep downloaded fallback mp4 videos instead of deleting after extraction.")
    parser.add_argument("--timeout", type=int, default=120, help="HTTP download timeout in seconds (default: 120).")
    parser.add_argument("--retries", type=int, default=3, help="HTTP download retry count (default: 3).")
    parser.add_argument("--skip-download", action="store_true", help="Skip network downloads and only re-segment/re-batch existing audio.")
    parser.add_argument("--dry-run", action="store_true", help="Parse CSV and write manifest.json only; no downloads or ffmpeg.")
    args = parser.parse_args()

    work_dir = os.path.abspath(args.work_dir)
    os.makedirs(work_dir, exist_ok=True)
    audio_dir = os.path.join(work_dir, "audio")
    video_dir = os.path.join(work_dir, "videos")
    segments_dir = os.path.join(work_dir, "segments")
    batches_dir = os.path.join(work_dir, "batches")

    allowed_types = {t.strip() for t in args.types.split(",") if t.strip()}
    only_ids = load_id_set(args.only_ids)
    exclude_ids = load_id_set(args.exclude_ids)

    raw_rows = read_csv_rows(args.csv, args.encoding)
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in raw_rows:
        page_url = first_http_url(pick_col(row, COLUMN_ALIASES["video_page_url"]))
        aid = extract_aweme_id(pick_col(row, COLUMN_ALIASES["aweme_id"]), page_url)
        if not aid or aid in seen_ids:
            continue
        if only_ids and aid not in only_ids:
            continue
        if aid in exclude_ids:
            continue
        item_type = pick_col(row, COLUMN_ALIASES["type"]) or "视频"
        if allowed_types and item_type not in allowed_types:
            continue
        digg_str = pick_col(row, COLUMN_ALIASES["digg"])
        digg_num = parse_count(digg_str)
        if args.min_likes and digg_num < args.min_likes:
            continue
        dur_str = pick_col(row, COLUMN_ALIASES["duration_str"])
        seen_ids.add(aid)
        items.append({
            "index": len(items) + 1,
            "aweme_id": aid,
            "video_page_url": page_url or f"https://www.douyin.com/video/{aid}",
            "type": item_type,
            "desc": pick_col(row, COLUMN_ALIASES["desc"]),
            "digg": digg_str,
            "digg_num": digg_num,
            "collect": pick_col(row, COLUMN_ALIASES["collect"]),
            "comment": pick_col(row, COLUMN_ALIASES["comment"]),
            "share": pick_col(row, COLUMN_ALIASES["share"]),
            "recommend": pick_col(row, COLUMN_ALIASES["recommend"]),
            "create_time": pick_col(row, COLUMN_ALIASES["create_time"]),
            "duration_str": dur_str,
            "duration_sec": parse_duration_sec(dur_str),
            "tags": pick_col(row, COLUMN_ALIASES["tags"]),
            "author": pick_col(row, COLUMN_ALIASES["author"]),
            "author_uid": pick_col(row, COLUMN_ALIASES["author_uid"]),
            "author_url": first_http_url(pick_col(row, COLUMN_ALIASES["author_url"])),
            "collection": pick_col(row, COLUMN_ALIASES["collection"]),
            "search_hint": pick_col(row, COLUMN_ALIASES["search_hint"]),
            "cover_url": first_http_url(pick_col(row, COLUMN_ALIASES["cover_url"])),
            "video_url": first_http_url(pick_col(row, COLUMN_ALIASES["video_url"])),
            "audio_url": first_http_url(pick_col(row, COLUMN_ALIASES["audio_url"])),
            "pic_count": pick_col(row, COLUMN_ALIASES["pic_count"]),
            "pic_urls": pick_col(row, COLUMN_ALIASES["pic_urls"]),
        })
        if args.limit > 0 and len(items) >= args.limit:
            break

    manifest_path = os.path.join(work_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

    print(f"PARSED: {len(items)} items (from {len(raw_rows)} CSV rows) -> {manifest_path}", flush=True)
    if args.dry_run:
        return

    os.makedirs(audio_dir, exist_ok=True)
    os.makedirs(segments_dir, exist_ok=True)
    os.makedirs(batches_dir, exist_ok=True)

    audio_status: dict[str, dict[str, Any]] = {}
    fallback_count = 0
    failed_ids: list[str] = []
    truncated_warn_ids: list[str] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {
            pool.submit(
                process_item,
                it,
                audio_dir,
                video_dir,
                args.trunc_threshold,
                args.timeout,
                args.retries,
                args.keep_videos,
                args.skip_download,
            ): it["aweme_id"]
            for it in items
        }
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            aid, st = fut.result()
            audio_status[aid] = st
            if st.get("source") == "video_fallback":
                fallback_count += 1
            if st["status"] in ("failed", "missing"):
                failed_ids.append(aid)
            elif st["status"] == "truncated_warn":
                truncated_warn_ids.append(aid)
            if i % 10 == 0 or i == len(items):
                print(
                    f"AUDIO [{i}/{len(items)}] {aid}: {st['status']} ({st['duration']}s, src={st['source']})",
                    flush=True,
                )

    audio_status_path = os.path.join(work_dir, "audio_status.json")
    with open(audio_status_path, "w", encoding="utf-8") as f:
        json.dump(audio_status, f, ensure_ascii=False, indent=2)

    # Segment audio and collect batch entries
    segments_plan: dict[str, list[str]] = {}
    batch_entries: list[dict[str, Any]] = []
    for it in items:
        aid = it["aweme_id"]
        st = audio_status.get(aid, {})
        if st.get("status") in ("failed", "missing"):
            continue
        mp3_path = os.path.join(audio_dir, f"{aid}.mp3")
        dur = float(st.get("duration") or probe_duration(mp3_path))
        seg_dir = os.path.join(segments_dir, aid)
        segs = segment_audio(mp3_path, seg_dir, dur, args.segment_sec, args.no_split_sec)
        segments_plan[aid] = segs
        for sp in segs:
            seg_dur = probe_duration(sp)
            batch_entries.append({
                "aweme_id": aid,
                "audio_path": sp,
                "out_txt": sp[:-4] + ".txt",
                "size": os.path.getsize(sp),
                "duration_sec": round(seg_dur, 2),
            })

    segments_plan_path = os.path.join(work_dir, "segments_plan.json")
    with open(segments_plan_path, "w", encoding="utf-8") as f:
        json.dump(segments_plan, f, ensure_ascii=False, indent=2)

    # Clean old batch files before writing fresh balanced plan
    for name in os.listdir(batches_dir):
        if re.fullmatch(r"batch_\d+\.json", name):
            try:
                os.remove(os.path.join(batches_dir, name))
            except OSError:
                pass

    batches = build_batches(batch_entries, max(1, args.batch_size), max(0, args.max_batch_bytes), max(0, args.batch_count))
    for idx, b in enumerate(batches, 1):
        bpath = os.path.join(batches_dir, f"batch_{idx:02d}.json")
        with open(bpath, "w", encoding="utf-8") as f:
            json.dump(b, f, ensure_ascii=False, indent=2)

    print(
        f"DONE: items={len(items)}, ready={len(segments_plan)}, failed={len(failed_ids)}, "
        f"video_fallback={fallback_count}, truncated_warn={len(truncated_warn_ids)}, "
        f"segments={len(batch_entries)}, batches={len(batches)}",
        flush=True,
    )
    if failed_ids:
        print("FAILED_IDS:", ",".join(failed_ids[:20]), flush=True)
    if truncated_warn_ids:
        print("TRUNCATED_WARN_IDS:", ",".join(truncated_warn_ids[:20]), flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Batch-rename existing Feishu wiki child docs to '<digg>赞 | <title>｜<aweme_id>' in place."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

RETRYABLE_NEEDLES = (
    "99991400",
    "rate limit",
    "rate_limit",
    "too many requests",
    "429",
    "500",
    "502",
    "503",
    "504",
    "timeout",
    "timed out",
    "connection reset",
    "eof",
    "temporary",
)

LIKES_TITLE_RE = re.compile(r"^\d+赞 \| ")


def clean_digits(raw: Any) -> str:
    val = str(raw if raw is not None else "").replace(",", "").replace("，", "").strip()
    if not val.isdigit():
        raise ValueError(f"Non-numeric likes count: {raw!r}")
    return val


def make_new_title(old_title: str, digg_raw: Any, aweme_id: str, old_prefix: str = "抖音｜") -> str:
    if LIKES_TITLE_RE.match(old_title):
        return old_title
    digg_clean = clean_digits(digg_raw)
    if old_prefix and old_title.startswith(old_prefix):
        rest = old_title[len(old_prefix) :]
    else:
        raise ValueError(f"Unexpected title format for {aweme_id}: {old_title!r}")
    new_title = f"{digg_clean}赞 | {rest}"
    expected_re = re.compile(r"^\d+赞 \| .+｜" + re.escape(aweme_id) + r"$")
    if not expected_re.match(new_title):
        raise ValueError(f"Generated title failed format check for {aweme_id}: {new_title!r}")
    return new_title


def atomic_write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def is_retryable(output_text: str) -> bool:
    low = output_text.lower()
    return any(n in low for n in RETRYABLE_NEEDLES)


def make_lark_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
    env["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
    return env


def rename_wiki_node(
    wiki_url: str,
    new_title: str,
    as_identity: str,
    max_retries: int,
    timeout: int,
    env: dict[str, str],
) -> dict[str, Any]:
    cmd = [
        "lark-cli",
        "drive",
        "+update-title",
        "--as",
        as_identity,
        "--url",
        wiki_url,
        "--title",
        new_title,
        "--format",
        "json",
    ]
    delay = 1.5
    last_err = ""
    for attempt in range(1, max_retries + 1):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as exc:
            last_err = f"timeout: {exc}"
            if attempt < max_retries:
                print(f"  [retry {attempt}/{max_retries}] timeout, sleeping {delay:.1f}s", flush=True)
                time.sleep(delay)
                delay = min(delay * 2, 30.0)
                continue
            break

        raw_out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        if proc.returncode == 0:
            try:
                data = json.loads(proc.stdout)
                if data.get("ok") and data.get("data", {}).get("updated"):
                    return data
            except json.JSONDecodeError:
                pass
            last_err = f"unexpected rc=0 output: {raw_out.strip()[:300]}"
        else:
            last_err = f"rc={proc.returncode}: {raw_out.strip()[:400]}"

        if is_retryable(raw_out) and attempt < max_retries:
            print(f"  [retry {attempt}/{max_retries}] transient error, sleeping {delay:.1f}s: {last_err[:150]}", flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 30.0)
            continue
        break

    raise RuntimeError(last_err)


def build_plan(
    upload_state_path: Path,
    docs_manifest_path: Path | None,
    index_md_path: Path | None,
    old_prefix: str,
) -> list[dict[str, Any]]:
    us: dict[str, dict[str, Any]] = json.loads(upload_state_path.read_text(encoding="utf-8"))
    dm_map: dict[str, dict[str, Any]] = {}
    if docs_manifest_path and docs_manifest_path.exists():
        dm_list: list[dict[str, Any]] = json.loads(docs_manifest_path.read_text(encoding="utf-8"))
        dm_map = {item["aweme_id"]: item for item in dm_list}

    idx_text = index_md_path.read_text(encoding="utf-8") if (index_md_path and index_md_path.exists()) else None

    plan: list[dict[str, Any]] = []
    for aid, v in us.items():
        old_title = v["title"]
        digg_val = v.get("digg")
        if dm_map and aid in dm_map:
            d = dm_map[aid]
            if d.get("title") != old_title:
                raise SystemExit(f"Title mismatch for {aid}: state={old_title!r} vs manifest={d.get('title')!r}")
            if digg_val in (None, ""):
                digg_val = d.get("digg")
            elif str(d.get("digg")) != str(digg_val):
                raise SystemExit(f"Digg mismatch for {aid}: state={digg_val!r} vs manifest={d.get('digg')!r}")

        new_title = make_new_title(old_title, digg_val, aid, old_prefix=old_prefix)
        wiki_url = v["wiki_url"]
        if idx_text is not None:
            escaped_new = new_title.replace("|", r"\|")
            if (
                f"[{old_title}]({wiki_url})" not in idx_text
                and f"[{new_title}]({wiki_url})" not in idx_text
                and f"[{escaped_new}]({wiki_url})" not in idx_text
            ):
                raise SystemExit(f"Entry missing in index markdown for {aid}: {old_title!r}")

        plan.append(
            {
                "aweme_id": aid,
                "document_id": v.get("document_id", ""),
                "wiki_url": wiki_url,
                "node_token": wiki_url.rstrip("/").split("/")[-1],
                "digg": str(digg_val),
                "old_title": old_title,
                "new_title": new_title,
            }
        )
    return plan


def update_local_files(
    plan: list[dict[str, Any]],
    upload_state_path: Path,
    docs_manifest_path: Path | None,
    index_md_path: Path | None,
    backup_dir: Path,
) -> None:
    targets = [upload_state_path]
    if docs_manifest_path and docs_manifest_path.exists():
        targets.append(docs_manifest_path)
    if index_md_path and index_md_path.exists():
        targets.append(index_md_path)

    backup_dir.mkdir(parents=True, exist_ok=True)
    for p in targets:
        bp = backup_dir / p.name
        if not bp.exists():
            shutil.copy2(p, bp)

    by_aid = {x["aweme_id"]: x for x in plan}

    us = json.loads(upload_state_path.read_text(encoding="utf-8"))
    for aid, v in us.items():
        if aid in by_aid:
            v["title"] = by_aid[aid]["new_title"]
    atomic_write_json(upload_state_path, us)

    if docs_manifest_path and docs_manifest_path.exists():
        dm = json.loads(docs_manifest_path.read_text(encoding="utf-8"))
        for item in dm:
            aid = item["aweme_id"]
            if aid in by_aid:
                item["title"] = by_aid[aid]["new_title"]
        atomic_write_json(docs_manifest_path, dm)

    idx_replaced = 0
    if index_md_path and index_md_path.exists():
        idx_text = index_md_path.read_text(encoding="utf-8")
        for x in plan:
            old_link = f"[{x['old_title']}]({x['wiki_url']})"
            escaped_new_title = x["new_title"].replace("|", r"\|")
            new_link = f"[{escaped_new_title}]({x['wiki_url']})"
            if old_link in idx_text:
                idx_text = idx_text.replace(old_link, new_link, 1)
                idx_replaced += 1
            elif new_link in idx_text:
                idx_replaced += 1
            else:
                raise RuntimeError(f"Could not locate link in index markdown for {x['aweme_id']}")
        atomic_write_text(index_md_path, idx_text)

    updated_names = [p.name for p in targets]
    suffix = f" ({idx_replaced}/{len(plan)} links)" if (index_md_path and index_md_path.exists()) else ""
    print(f"Updated local files: {', '.join(updated_names)}{suffix}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Batch-rename existing Feishu wiki child docs in place via `lark-cli drive +update-title` "
            "from '<old_prefix><title>｜<aweme_id>' to '<likes>赞 | <title>｜<aweme_id>'. "
            "Updates both wiki node title and docx <title> without modifying document body."
        )
    )
    parser.add_argument("--work-dir", default=".", help="Working directory (default: current dir).")
    parser.add_argument("--upload-state", default="", help="Path to upload_state.json (default: <work-dir>/upload_state.json).")
    parser.add_argument("--docs-manifest", default="", help="Optional path to docs_manifest.json (default: <work-dir>/docs_manifest.json if exists).")
    parser.add_argument("--rename-state", default="", help="Idempotent progress file (default: <work-dir>/rename_state.json).")
    parser.add_argument("--index-md", default="", help="Optional Markdown index file whose table links should be updated ('|' escaped as '\\|').")
    parser.add_argument("--backup-dir", default="", help="Backup dir before updating local files (default: <work-dir>/backup_before_rename).")
    parser.add_argument("--old-prefix", default="抖音｜", help="Existing title prefix to replace (default: '抖音｜').")
    parser.add_argument("--as-identity", choices=("user", "bot"), default="user", help="lark-cli identity (default: user).")
    parser.add_argument("--sleep", type=float, default=0.4, help="Seconds to sleep between requests (default: 0.4).")
    parser.add_argument("--max-retries", type=int, default=6, help="Max retries on rate-limit/transient errors (default: 6).")
    parser.add_argument("--timeout", type=int, default=60, help="Per-request CLI timeout in seconds (default: 60).")
    parser.add_argument("--limit", type=int, default=0, help="Process at most N pending items (0 = all; use 1 for smoke test).")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print planned renames without calling Feishu API.")
    parser.add_argument("--no-local-sync", action="store_true", help="Do not modify local JSON/index files after renaming.")
    args = parser.parse_args()

    work_dir = Path(args.work_dir).resolve()
    upload_state_path = Path(args.upload_state).resolve() if args.upload_state else work_dir / "upload_state.json"
    if args.docs_manifest:
        docs_manifest_path: Path | None = Path(args.docs_manifest).resolve()
    else:
        default_dm = work_dir / "docs_manifest.json"
        docs_manifest_path = default_dm if default_dm.exists() else None
    rename_state_path = Path(args.rename_state).resolve() if args.rename_state else work_dir / "rename_state.json"
    index_md_path: Path | None = Path(args.index_md).resolve() if args.index_md else None
    backup_dir = Path(args.backup_dir).resolve() if args.backup_dir else work_dir / "backup_before_rename"

    if not upload_state_path.exists():
        raise SystemExit(f"upload_state.json not found: {upload_state_path}")

    plan = build_plan(upload_state_path, docs_manifest_path, index_md_path, old_prefix=args.old_prefix)
    pending = [x for x in plan if x["old_title"] != x["new_title"]]
    max_len = max((len(x["new_title"]) for x in plan), default=0)
    print(f"Validation OK: total={len(plan)}, need_rename={len(pending)}, max_title_len={max_len}", flush=True)

    if args.dry_run:
        for x in pending[:10]:
            print(f"  DRY-RUN {x['aweme_id']}: {x['old_title']} -> {x['new_title']}")
        if len(pending) > 10:
            print(f"  ... ({len(pending) - 10} more)")
        return

    rename_state: dict[str, Any] = {}
    if rename_state_path.exists():
        rename_state = json.loads(rename_state_path.read_text(encoding="utf-8"))

    env = make_lark_env()
    ok_count = 0
    skip_count = 0
    renamed_now = 0
    failures: list[tuple[str, str, str]] = []

    for i, item in enumerate(plan, 1):
        aid = item["aweme_id"]
        prev = rename_state.get(aid)
        if item["old_title"] == item["new_title"] or (prev and prev.get("ok") and prev.get("new_title") == item["new_title"]):
            skip_count += 1
            ok_count += 1
            continue

        if args.limit > 0 and renamed_now >= args.limit:
            print(f"Reached --limit {args.limit}; stopping early (resume anytime).", flush=True)
            break

        try:
            res = rename_wiki_node(
                item["wiki_url"],
                item["new_title"],
                as_identity=args.as_identity,
                max_retries=args.max_retries,
                timeout=args.timeout,
                env=env,
            )
            returned_title = res.get("data", {}).get("title")
            if returned_title != item["new_title"]:
                raise RuntimeError(f"Returned title mismatch: got {returned_title!r}, expected {item['new_title']!r}")
            rename_state[aid] = {
                "ok": True,
                "node_token": item["node_token"],
                "document_id": item["document_id"],
                "old_title": item["old_title"],
                "new_title": item["new_title"],
            }
            atomic_write_json(rename_state_path, rename_state)
            ok_count += 1
            renamed_now += 1
        except Exception as exc:
            err_msg = str(exc)
            failures.append((aid, item["old_title"], err_msg))
            rename_state[aid] = {
                "ok": False,
                "node_token": item["node_token"],
                "document_id": item["document_id"],
                "old_title": item["old_title"],
                "new_title": item["new_title"],
                "error": err_msg,
            }
            atomic_write_json(rename_state_path, rename_state)
            print(f"[{i}/{len(plan)}] FAIL {aid}: {err_msg}", flush=True)

        if i % 10 == 0 or i == len(plan):
            print(
                f"[{i}/{len(plan)}] progress: ok={ok_count}, renamed={renamed_now}, skipped={skip_count}, fail={len(failures)}",
                flush=True,
            )
        if args.sleep > 0:
            time.sleep(args.sleep)

    print(
        f"DONE: ok={ok_count}/{len(plan)}, renamed={renamed_now}, skipped={skip_count}, fail={len(failures)}",
        flush=True,
    )
    if failures:
        sys.exit(2)

    if not args.no_local_sync and (args.limit == 0 or ok_count == len(plan)):
        update_local_files(plan, upload_state_path, docs_manifest_path, index_md_path, backup_dir)


if __name__ == "__main__":
    main()

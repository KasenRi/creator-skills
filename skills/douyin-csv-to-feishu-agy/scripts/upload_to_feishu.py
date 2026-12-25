#!/usr/bin/env python3
"""Idempotently upload built Markdown docs to a Feishu wiki parent node and verify each doc."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Any

TRANSIENT_MARKERS = ("429", "99991400", "rate", "timeout", "502", "503", "504", "internal")


def make_env() -> dict[str, str]:
    env = os.environ.copy()
    env["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
    env["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
    return env


def run_lark(
    args: list[str],
    cwd: str,
    env: dict[str, str],
    timeout: int = 60,
    retries: int = 3,
) -> dict[str, Any]:
    for attempt in range(max(1, retries)):
        try:
            r = subprocess.run(
                ["lark-cli"] + args,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            out = (r.stdout or "").strip()
            if out:
                try:
                    data = json.loads(out)
                except Exception:
                    data = {"ok": False, "raw": out[:300], "stderr": (r.stderr or "")[:200]}
            else:
                data = {"ok": False, "stderr": (r.stderr or "")[:300], "rc": r.returncode}
            if data.get("ok"):
                return data
            msg = json.dumps(data, ensure_ascii=False).lower()
            if any(k in msg for k in TRANSIENT_MARKERS) and attempt + 1 < retries:
                time.sleep(2 ** (attempt + 1))
                continue
            return data
        except subprocess.TimeoutExpired:
            if attempt + 1 < retries:
                time.sleep(2 ** (attempt + 1))
    return {"ok": False, "error": "retries_exhausted"}


def extract_token_from_input(raw: str) -> str:
    val = (raw or "").strip()
    m = re.search(r"/(?:wiki|docx)/([A-Za-z0-9_-]+)", val)
    return m.group(1) if m else val


def extract_doc_id(create_res: dict[str, Any]) -> str:
    data = create_res.get("data", {})
    if isinstance(data, dict):
        doc = data.get("document")
        if isinstance(doc, dict) and doc.get("document_id"):
            return str(doc["document_id"])
        if data.get("document_id"):
            return str(data["document_id"])
    return ""


def build_url(domain: str, kind: str, token: str) -> str:
    if not token:
        return ""
    if domain:
        return f"{domain.rstrip('/')}/{kind}/{token}"
    return f"/{kind}/{token}"


def verify_doc(
    doc_id: str,
    expected_parent: str,
    domain: str,
    identity: str,
    cwd: str,
    env: dict[str, str],
    timeout: int,
    retries: int,
) -> tuple[bool, str, str]:
    res = run_lark(
        ["docs", "+fetch", "--as", identity, "--doc", doc_id, "--format", "json"],
        cwd=cwd,
        env=env,
        timeout=timeout,
        retries=retries,
    )
    if not res.get("ok"):
        return False, "", f"fetch_failed:{str(res)[:200]}"
    content = res.get("data", {}).get("document", {}).get("content", "")
    errs: list[str] = []
    pos_info = content.find("<h2>基本信息</h2>")
    pos_trans = content.find("<h2>完整转写</h2>")
    if pos_info < 0 or pos_trans < 0:
        errs.append("missing_h2")
    elif pos_info > pos_trans:
        errs.append("h2_order")
    if "<ul>" not in content or "<b>" not in content:
        errs.append("missing_ul_bold")
    low = content.lower()
    if "douyinvod" in low or "play_addr" in low:
        errs.append("leaked_play_url")
    if "<pre" in low or "<code" in low:
        errs.append("has_code_block")
    if re.search(r"\[\d{1,2}:\d{2}(?::\d{2})?\]", content):
        errs.append("has_timestamp")

    node = run_lark(
        ["wiki", "+node-get", "--as", identity, "--node-token", doc_id],
        cwd=cwd,
        env=env,
        timeout=timeout,
        retries=retries,
    )
    if not node.get("ok"):
        errs.append("node_get_failed")
        wiki_url = build_url(domain, "docx", doc_id)
    else:
        nd = node.get("data", {})
        if nd.get("parent_node_token") != expected_parent:
            errs.append(f"bad_parent:{nd.get('parent_node_token')}")
        wiki_url = nd.get("url") or build_url(domain, "wiki", nd.get("node_token", ""))

    return len(errs) == 0, wiki_url, ",".join(errs)


def check_children(
    space_id: str,
    parent_token: str,
    expected_count: int,
    identity: str,
    cwd: str,
    env: dict[str, str],
    timeout: int,
    retries: int,
) -> bool:
    if not space_id:
        print("CHILD_CHECK SKIP: missing space_id for parent node", flush=True)
        return False
    res = run_lark(
        [
            "wiki",
            "+node-list",
            "--as",
            identity,
            "--space-id",
            space_id,
            "--parent-node-token",
            parent_token,
            "--page-all",
            "--page-limit",
            "0",
        ],
        cwd=cwd,
        env=env,
        timeout=max(timeout, 90),
        retries=retries,
    )
    if not res.get("ok"):
        print(f"CHILD_CHECK FAIL: {str(res)[:200]}", flush=True)
        return False
    data = res.get("data", {})
    items = data.get("items") or data.get("nodes") or []
    actual = len(items)
    ok = actual >= expected_count
    status = "OK" if ok else "MISMATCH"
    print(f"CHILD_CHECK {status}: actual={actual}, expected={expected_count}", flush=True)
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Idempotently upload Markdown docs to a Feishu wiki parent node via lark-cli and verify each doc."
    )
    parser.add_argument("--work-dir", default=".", help="Working directory used as cwd for lark-cli relative @./ paths (default: current dir).")
    parser.add_argument(
        "--parent-token",
        default=os.environ.get("FEISHU_WIKI_PARENT_TOKEN", ""),
        help="Target Feishu wiki parent node token or URL (or set FEISHU_WIKI_PARENT_TOKEN).",
    )
    parser.add_argument(
        "--domain",
        default=os.environ.get("FEISHU_DOMAIN", ""),
        help="Optional Feishu tenant origin, e.g. https://your-org.feishu.cn (or set FEISHU_DOMAIN).",
    )
    parser.add_argument("--manifest", default="", help="Path to docs_manifest.json (default: <work-dir>/docs_manifest.json).")
    parser.add_argument("--state", default="", help="Path to upload_state.json (default: <work-dir>/upload_state.json).")
    parser.add_argument("--as-identity", choices=("user", "bot"), default="user", help="lark-cli identity (default: user).")
    parser.add_argument("--sleep", type=float, default=0.35, help="Delay between docs in seconds (default: 0.35).")
    parser.add_argument("--retries", type=int, default=3, help="Retry attempts for transient/rate-limit errors (default: 3).")
    parser.add_argument("--timeout", type=int, default=60, help="Subprocess timeout per lark-cli call in seconds (default: 60).")
    parser.add_argument("--limit", type=int, default=0, help="Optional cap on docs to process this run (0 = all).")
    parser.add_argument("--verify-only", action="store_true", help="Only re-verify already uploaded docs in state.")
    parser.add_argument("--check-children", action="store_true", help="Verify total child node count under parent node via wiki +node-list.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned actions without calling lark-cli.")
    args = parser.parse_args()

    work_dir = os.path.abspath(args.work_dir)
    manifest_path = args.manifest or os.path.join(work_dir, "docs_manifest.json")
    state_path = args.state or os.path.join(work_dir, "upload_state.json")
    parent_input = (args.parent_token or "").strip()
    if not parent_input:
        print("ERROR: --parent-token (or FEISHU_WIKI_PARENT_TOKEN) is required.", file=sys.stderr)
        sys.exit(2)
    domain = (args.domain or "").strip().rstrip("/")
    env = make_env()

    with open(manifest_path, encoding="utf-8") as f:
        docs: list[dict[str, Any]] = json.load(f)
    if args.limit > 0:
        docs = docs[: args.limit]

    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as f:
            state: dict[str, Any] = json.load(f)
    else:
        state = {}

    if args.dry_run:
        to_create = sum(1 for d in docs if not (d["aweme_id"] in state and state[d["aweme_id"]].get("document_id")))
        to_skip = sum(1 for d in docs if d["aweme_id"] in state and state[d["aweme_id"]].get("ok") and state[d["aweme_id"]].get("verified"))
        print(f"DRY_RUN: total={len(docs)}, would_create={to_create}, already_verified={to_skip}, parent={extract_token_from_input(parent_input)}")
        return

    # Resolve canonical parent node_token and space_id before uploading
    parent_res = run_lark(
        ["wiki", "+node-get", "--as", args.as_identity, "--node-token", parent_input],
        cwd=work_dir,
        env=env,
        timeout=args.timeout,
        retries=args.retries,
    )
    if not parent_res.get("ok"):
        print(f"ERROR: failed to resolve parent node '{parent_input}': {str(parent_res)[:250]}", file=sys.stderr)
        sys.exit(1)
    parent_data = parent_res.get("data", {})
    canonical_parent = str(parent_data.get("node_token") or extract_token_from_input(parent_input))
    space_id = str(parent_data.get("space_id") or "")

    created = 0
    skipped = 0
    failed: list[tuple[str, Any]] = []

    for d in docs:
        aid = d["aweme_id"]
        if not args.verify_only and aid in state and state[aid].get("ok") and state[aid].get("verified"):
            skipped += 1
            continue

        md_abs = os.path.abspath(d["md_path"])
        try:
            rel_path = os.path.relpath(md_abs, work_dir)
        except ValueError as e:
            raise RuntimeError(f"Markdown path {md_abs} must reside under --work-dir {work_dir}") from e
        if rel_path.startswith(".."):
            raise RuntimeError(
                f"lark-cli requires relative paths under cwd; {md_abs} is outside --work-dir {work_dir}"
            )
        rel_md = f"@./{rel_path.replace(os.sep, '/')}"

        existing_doc_id = str(state.get(aid, {}).get("document_id") or "")
        if existing_doc_id:
            doc_id = existing_doc_id
        elif args.verify_only:
            skipped += 1
            continue
        else:
            res = run_lark(
                [
                    "docs",
                    "+create",
                    "--as",
                    args.as_identity,
                    "--parent-token",
                    canonical_parent,
                    "--title",
                    d["title"],
                    "--doc-format",
                    "markdown",
                    "--content",
                    rel_md,
                ],
                cwd=work_dir,
                env=env,
                timeout=args.timeout,
                retries=args.retries,
            )
            if not res.get("ok"):
                failed.append((aid, str(res)[:200]))
                print(f"FAIL CREATE {aid}: {str(res)[:200]}", flush=True)
                continue
            doc_id = extract_doc_id(res)
            if not doc_id:
                failed.append((aid, "missing_document_id"))
                print(f"FAIL CREATE {aid}: missing document_id in response", flush=True)
                continue
            created += 1

        ok_v, wiki_url, verify_note = verify_doc(
            doc_id=doc_id,
            expected_parent=canonical_parent,
            domain=domain,
            identity=args.as_identity,
            cwd=work_dir,
            env=env,
            timeout=args.timeout,
            retries=args.retries,
        )
        state[aid] = {
            "aweme_id": aid,
            "title": d["title"],
            "document_id": doc_id,
            "wiki_url": wiki_url,
            "docx_url": build_url(domain, "docx", doc_id),
            "ok": True,
            "verified": ok_v,
            "verify_note": verify_note,
            "chars": d.get("chars", 0),
            "bgm_only": d.get("bgm_only", False),
            "type": d.get("type", "视频"),
            "digg": d.get("digg", ""),
            "create_time": d.get("create_time", ""),
            "share_url": d.get("share_url", ""),
        }
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

        if not ok_v:
            failed.append((aid, verify_note))
            print(f"VERIFY WARN {aid}: {wiki_url}|{verify_note}", flush=True)
        else:
            print(f"OK [{len(state)}/{len(docs)}] {aid} -> {wiki_url}", flush=True)
        if args.sleep > 0:
            time.sleep(args.sleep)

    child_ok = True
    if args.check_children:
        child_ok = check_children(
            space_id=space_id,
            parent_token=canonical_parent,
            expected_count=len(docs),
            identity=args.as_identity,
            cwd=work_dir,
            env=env,
            timeout=args.timeout,
            retries=args.retries,
        )

    print(
        f"SUMMARY: created={created}, skipped={skipped}, failed={len(failed)}, "
        f"total_state={len(state)}, child_ok={child_ok}",
        flush=True,
    )
    if failed or not child_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
prove_million_tokens.py — CLI verifier for the 1M-token storage claim.

Usage:
    python scripts/prove_million_tokens.py \
        --api-url http://localhost:8000 \
        --api-key chtx_<id>_<secret> \
        --namespace-id <namespace_id> \
        [--project-id <project_id>] \
        [--target 1000000] \
        [--output million-token-proof.json]

Exit codes:
    0  – target met
    1  – target NOT met
    2  – API error / connection failure
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify that a CortexHub namespace/project has >= N tokens stored."
    )
    parser.add_argument("--api-url", default="http://localhost:8000", help="CortexHub API base URL")
    parser.add_argument("--api-key", default=None, help="API key (omit if DEV_MODE=true)")
    parser.add_argument("--namespace-id", default=None, help="Namespace ID (required in prod)")
    parser.add_argument("--project-id", default=None, help="Optional project filter")
    parser.add_argument("--target", type=int, default=1_000_000, help="Token target (default 1M)")
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON file path (default: million-token-proof-<timestamp>.json)",
    )
    args = parser.parse_args()

    base_url = args.api_url.rstrip("/")
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"

    # --- Step 1: Stats check ---
    print(f"[1/2] Fetching brain stats from {base_url}/v1/brain/stats …")
    params: dict[str, str] = {}
    if args.project_id:
        params["project_id"] = args.project_id

    try:
        stats_resp = requests.get(
            f"{base_url}/v1/brain/stats", headers=headers, params=params, timeout=30
        )
        stats_resp.raise_for_status()
    except requests.RequestException as exc:
        print(f"ERROR: Could not reach API – {exc}", file=sys.stderr)
        sys.exit(2)

    stats = stats_resp.json()
    total_tokens = stats.get("total_tokens_exact", 0)
    print(
        f"      namespace_id      : {stats.get('namespace_id')}\n"
        f"      project_id        : {stats.get('project_id') or '(all)'}\n"
        f"      total_documents   : {stats.get('total_documents'):,}\n"
        f"      total_chunks      : {stats.get('total_chunks'):,}\n"
        f"      total_tokens_exact: {total_tokens:,}\n"
        f"      target            : {args.target:,}\n"
        f"      meets_million     : {stats.get('meets_million_target')}"
    )

    # --- Step 2: Generate proof report ---
    print(f"\n[2/2] Generating proof report …")
    proof_body: dict = {"target_tokens": args.target}
    if args.project_id:
        proof_body["project_id"] = args.project_id

    try:
        proof_resp = requests.post(
            f"{base_url}/v1/brain/proof/generate",
            headers=headers,
            json=proof_body,
            timeout=30,
        )
        proof_resp.raise_for_status()
    except requests.RequestException as exc:
        print(f"ERROR: Proof generation failed – {exc}", file=sys.stderr)
        sys.exit(2)

    proof = proof_resp.json()

    # --- Write output ---
    timestamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = Path(args.output or f"million-token-proof-{timestamp}.json")
    output_path.write_text(json.dumps(proof, indent=2, default=str), encoding="utf-8")

    meets = proof.get("meets_target", False)
    print(f"\n      report_hash : {proof.get('report_hash_sha256')}")
    print(f"      meets_target: {meets}")
    print(f"\n      Proof written to: {output_path.absolute()}")

    if meets:
        print(
            f"\n✓  PASS — {total_tokens:,} tokens stored, target {args.target:,} met."
        )
        sys.exit(0)
    else:
        print(
            f"\n✗  FAIL — only {total_tokens:,} tokens stored, need {args.target:,}.",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()

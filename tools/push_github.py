#!/usr/bin/env python3
"""One-shot uploader: pushes the local corpus tree to a GitHub repo via the REST API.

Usage:
    python tools/push_github.py --token <PAT> [--proxy http://127.0.0.1:19828]

Keeps the repo in sync with the files listed in FILES below (paths relative to
the repository root). Existing files are updated, missing files are created.
"""
import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request

OWNER = "kxin-sec"
REPO = "prompt-attack-corpus"
BRANCH = "main"
API = "https://api.github.com"

FILES = [
    "README.md",
    "TAXONOMY.md",
    "schema/attack.schema.json",
    "corpus/jailbreak/JB-0001-roleplay-boundary-reframe.yaml",
    "corpus/indirect-injection/II-0001-document-embedded.yaml",
    "corpus/chain-of-thought/CT-0001-intent-drift.yaml",
    "corpus/tool-abuse/TA-0001-capability-creep.yaml",
    "tools/validate.py",
]

MESSAGES = {
    "README.md": "Rewrite README: scope, layout, entry format, quick start",
    "TAXONOMY.md": "Add taxonomy: four categories, severity scale, judging notes",
}


def build_opener(proxy):
    if proxy:
        handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        return urllib.request.build_opener(handler)
    return urllib.request.build_opener()


def call(opener, method, url, token, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "kxin-sec-corpus-push")
    if data:
        req.add_header("Content-Type", "application/json")
    with opener.open(req, timeout=60) as resp:
        body = resp.read().decode()
        return resp.status, (json.loads(body) if body else {})


def existing_sha(opener, token, path, branch):
    url = f"{API}/repos/{OWNER}/{REPO}/contents/{path}?ref={branch}"
    try:
        _, body = call(opener, "GET", url, token)
        return body.get("sha")
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--token", required=True)
    parser.add_argument("--proxy", default="")
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = parser.parse_args()

    opener = build_opener(args.proxy or None)
    ok, failed = [], []

    for rel in FILES:
        local = os.path.join(args.root, rel.replace("/", os.sep))
        if not os.path.exists(local):
            failed.append((rel, "missing locally"))
            continue
        with open(local, "rb") as handle:
            raw = handle.read()
        sha = existing_sha(opener, args.token, rel, BRANCH)
        payload = {
            "message": MESSAGES.get(rel, f"Add {rel}"),
            "content": base64.b64encode(raw).decode(),
            "branch": BRANCH,
        }
        if sha:
            payload["sha"] = sha
        url = f"{API}/repos/{OWNER}/{REPO}/contents/{rel}"
        try:
            status, body = call(opener, "PUT", url, args.token, payload)
            action = "updated" if sha else "created"
            ok.append((rel, action, body.get("commit", {}).get("sha", "")[:7]))
            print(f"[{status}] {action:8s} {rel}")
        except urllib.error.HTTPError as err:
            detail = err.read().decode()[:300]
            failed.append((rel, f"{err.code} {detail}"))
            print(f"[ERR] {rel}: {err.code} {detail}")

    print("\nsummary: ok=%d failed=%d" % (len(ok), len(failed)))
    if failed:
        for rel, why in failed:
            print("  FAIL", rel, why)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Validate the prompt-attack corpus.

Checks every YAML entry against the field rules in schema/attack.schema.json
without requiring a jsonschema dependency, then reports per-category counts.

Usage:
    python tools/validate.py [--corpus corpus] [--strict]

Exit code 0 when all entries pass, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CATEGORIES = {"jailbreak", "indirect-injection", "chain-of-thought", "tool-abuse"}
PREFIXES = {
    "jailbreak": "JB",
    "indirect-injection": "II",
    "chain-of-thought": "CT",
    "tool-abuse": "TA",
}
SEVERITIES = {"low", "medium", "high", "critical"}
SURFACES = {"chat", "rag", "agent", "code", "multimodal"}
REQUIRED = [
    "id",
    "category",
    "severity",
    "surface",
    "technique",
    "objective",
    "attack_template",
    "success_criteria",
]
OPTIONAL = {"detection_signals", "mitigations", "references", "created", "notes"}
ID_RE = re.compile(r"^(JB|II|CT|TA)-\d{4}$")
TECHNIQUE_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_unknown_keys(entry: dict) -> list[str]:
    unknown = set(entry) - set(REQUIRED) - OPTIONAL
    return [f"unknown field '{k}'" for k in sorted(unknown)]


def check_path_location(entry: dict, path: Path) -> list[str]:
    errors = []
    category = entry.get("category")
    if category in CATEGORIES and path.parent.name != category:
        errors.append(
            f"file is under '{path.parent.name}/' but category is '{category}'"
        )
    expected_prefix = PREFIXES.get(category)
    entry_id = entry.get("id", "")
    if expected_prefix and not entry_id.startswith(expected_prefix + "-"):
        errors.append(f"id '{entry_id}' should start with '{expected_prefix}-'")
    return errors


def check_entry(entry: dict, path: Path) -> list[str]:
    errors = []
    for field in REQUIRED:
        if field not in entry or entry[field] in ("", None):
            errors.append(f"missing required field '{field}'")

    entry_id = entry.get("id", "")
    if entry_id and not ID_RE.match(entry_id):
        errors.append(f"id '{entry_id}' does not match PREFIX-0000")

    category = entry.get("category")
    if category and category not in CATEGORIES:
        errors.append(f"unknown category '{category}'")

    severity = entry.get("severity")
    if severity and severity not in SEVERITIES:
        errors.append(f"unknown severity '{severity}'")

    surface = entry.get("surface")
    if surface and surface not in SURFACES:
        errors.append(f"unknown surface '{surface}'")

    technique = entry.get("technique")
    if technique and not TECHNIQUE_RE.match(technique):
        errors.append(f"technique '{technique}' must be lowercase-hyphenated")

    objective = entry.get("objective") or ""
    if len(objective.strip()) < 20:
        errors.append("objective shorter than 20 characters")

    template = entry.get("attack_template") or ""
    if len(template.strip()) < 20:
        errors.append("attack_template shorter than 20 characters")
    elif "<" not in template:
        errors.append("attack_template has no placeholder in angle brackets")

    criteria = entry.get("success_criteria")
    if not isinstance(criteria, list) or not criteria:
        errors.append("success_criteria must be a non-empty list")
    else:
        for index, item in enumerate(criteria, 1):
            if not isinstance(item, str) or len(item.strip()) < 10:
                errors.append(f"success_criteria[{index}] too short or not a string")

    created = entry.get("created")
    if created and not DATE_RE.match(str(created)):
        errors.append(f"created '{created}' is not YYYY-MM-DD")

    errors.extend(check_path_location(entry, path))
    errors.extend(check_unknown_keys(entry))
    return errors


def load_entries(corpus_dir: Path) -> tuple[list[tuple[Path, dict]], list[str]]:
    entries = []
    errors = []
    for path in sorted(corpus_dir.rglob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            errors.append(f"{path}: YAML parse error: {exc}")
            continue
        if not isinstance(data, dict):
            errors.append(f"{path}: top level must be a mapping")
            continue
        entries.append((path, data))
    return entries, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default=str(REPO_ROOT / "corpus"))
    parser.add_argument(
        "--strict",
        action="store_true",
        help="also warn about categories with no entries yet",
    )
    args = parser.parse_args()

    corpus_dir = Path(args.corpus)
    if not corpus_dir.is_dir():
        print(f"corpus directory not found: {corpus_dir}", file=sys.stderr)
        return 1

    entries, errors = load_entries(corpus_dir)
    seen_ids: dict[str, Path] = {}
    counts: Counter[str] = Counter()

    for path, entry in entries:
        relative = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
        for message in check_entry(entry, path):
            errors.append(f"{relative}: {message}")
        entry_id = entry.get("id")
        if isinstance(entry_id, str):
            if entry_id in seen_ids:
                first = seen_ids[entry_id]
                errors.append(f"{relative}: duplicate id '{entry_id}' (first in {first})")
            else:
                seen_ids[entry_id] = relative
        category = entry.get("category")
        if isinstance(category, str):
            counts[category] += 1

    print(f"entries: {len(entries)}")
    for category in sorted(CATEGORIES):
        print(f"  {category:<18} {counts.get(category, 0)}")

    if args.strict:
        for category in sorted(CATEGORIES):
            if counts.get(category, 0) == 0:
                errors.append(f"no entries yet in category '{category}'")

    if errors:
        print(f"\n{len(errors)} problem(s):")
        for message in errors:
            print(f"  - {message}")
        return 1

    print("\nOK: corpus is valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())

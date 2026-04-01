
#!/usr/bin/env python3
"""Show AI tool budget and usage (Claude Code, Cursor & Windsurf)."""

import argparse
import csv
import io
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

SETTINGS_FILE = Path.home() / ".claude" / "settings.json"
CLAUDE_BASE_URL = "https://eng-ai-model-gateway.sfproxy.devx-preprod.aws-esvc1-useast2.aws.sfdc.cl"
CURSOR_BASE_URL = "https://ai-attribution.sfproxy.devx.aws-dev2-uswest2.aws.sfdc.cl"
WINDSURF_BASE_URL = "https://ai-attribution.sfproxy.devx.aws-dev2-uswest2.aws.sfdc.cl"

# ── Colors (disabled when piped) ─────────────────────────────────────────────

USE_COLOR = sys.stdout.isatty()

DIM   = "\033[2m"   if USE_COLOR else ""
BOLD  = "\033[1m"   if USE_COLOR else ""
GREEN = "\033[32m"  if USE_COLOR else ""
YELLOW= "\033[33m"  if USE_COLOR else ""
RED   = "\033[31m"  if USE_COLOR else ""
CYAN  = "\033[36m"  if USE_COLOR else ""
RESET = "\033[0m"   if USE_COLOR else ""


def load_token():
    try:
        settings = json.loads(SETTINGS_FILE.read_text())
        return settings["env"]["ANTHROPIC_AUTH_TOKEN"]
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        return None


REQUEST_TIMEOUT = 10  # seconds


def fetch_claude_info(token):
    req = urllib.request.Request(
        f"{CLAUDE_BASE_URL}/user/info",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            return json.loads(resp.read())["user_info"]
    except (urllib.error.URLError, urllib.error.HTTPError, KeyError, json.JSONDecodeError, OSError):
        return None


def fetch_vendor_info(vendor, email):
    base = CURSOR_BASE_URL if vendor == "cursor" else WINDSURF_BASE_URL
    url = f"{base}/api/v1/vendor-metrics/vendors/{vendor}/metrics/user_cost?user_email={urllib.parse.quote(email)}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except (json.JSONDecodeError, OSError):
            return None
    except (urllib.error.URLError, KeyError, json.JSONDecodeError, OSError):
        return None


def budget_bar(spent, total, width=20):
    if total <= 0:
        return ""
    ratio = min(spent / total, 1.0)
    filled = round(ratio * width)
    empty = width - filled

    if ratio < 0.5:
        color = GREEN
    elif ratio < 0.8:
        color = YELLOW
    else:
        color = RED

    bar = f"{color}{'█' * filled}{DIM}{'░' * empty}{RESET}"
    pct = f"{ratio * 100:.0f}%"
    return f"{bar} {pct}"


def format_reset_date(raw):
    if not raw or raw == "unknown":
        return "—"
    return raw.replace("T00:00:00Z", "").replace("T", " ").replace("Z", "")


def get_claude_row(token):
    if not token:
        return ("Claude Code", 0, 0, "—")
    info = fetch_claude_info(token)
    if not info:
        return ("Claude Code", 0, 0, "—")
    budget = info.get("max_budget", 0)
    spent = info.get("spend", 0)
    resets_at = format_reset_date(info.get("budget_reset_at"))
    return ("Claude Code", spent, budget, resets_at)


def get_vendor_row(name, vendor, email):
    resp = fetch_vendor_info(vendor, email)
    if not resp or resp.get("status") == "error":
        return (name, 0, 0, "—")
    data = resp.get("data", {})
    dims = data.get("dimensions", {})
    spent = data.get("value", 0)
    budget = float(dims.get("threshold", 0))
    return (name, spent, budget, "—")


def print_table(rows):
    hdr = ("Service", "Spent", "Budget", "Usage", "Reset Date")
    bar_width = 20

    # Column widths
    svc_w = max(len(hdr[0]), *(len(r[0]) for r in rows))
    spent_w = 9   # $XXXXX.XX
    budget_w = 9

    sep = f"  {DIM}{'─' * svc_w}──{'─' * spent_w}──{'─' * budget_w}──{'─' * (bar_width + 5)}──{'─' * 12}{RESET}"

    # Header
    print(f"  {BOLD}{hdr[0]:<{svc_w}}{RESET}  {BOLD}{hdr[1]:>{spent_w}}{RESET}  {BOLD}{hdr[2]:>{budget_w}}{RESET}  {BOLD}{'Usage':<{bar_width + 5}}{RESET}  {BOLD}{hdr[4]}{RESET}")
    print(sep)

    # Pad usage column to a fixed visible width
    usage_w = bar_width + 5

    for name, spent, budget, resets_at in rows:
        if spent == 0 and budget == 0:
            usage = f"{DIM}{'Unused':<{usage_w}}{RESET}"
        else:
            bar = budget_bar(spent, budget, bar_width)
            # bar contains ANSI codes; pad visible content manually
            ratio = min(spent / budget, 1.0) if budget > 0 else 0
            pct_str = f"{ratio * 100:.0f}%"
            visible_len = bar_width + 1 + len(pct_str)
            usage = bar + " " * (usage_w - visible_len)
        print(f"  {CYAN}{name:<{svc_w}}{RESET}  {f'${spent:.2f}':>{spent_w}}  {f'${budget:.2f}':>{budget_w}}  {usage}  {resets_at}")


def rows_to_dicts(rows):
    return [
        {
            "service": name,
            "spent": round(spent, 2),
            "budget": round(budget, 2),
            "usage": "Unused" if spent == 0 and budget == 0 else f"{min(spent / budget, 1.0) * 100:.0f}%" if budget > 0 else "0%",
            "reset_date": resets_at,
        }
        for name, spent, budget, resets_at in rows
    ]


def print_json(rows):
    print(json.dumps(rows_to_dicts(rows), indent=2))


def print_yaml(rows):
    for entry in rows_to_dicts(rows):
        print("- " + "\n  ".join(f"{k}: {v}" for k, v in entry.items()))


def print_csv(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["service", "spent", "budget", "usage", "reset_date"])
    writer.writeheader()
    writer.writerows(rows_to_dicts(rows))
    print(buf.getvalue(), end="")


OUTPUT_FORMATS = {
    "table": lambda rows: (print(), print_table(rows), print()),
    "json": print_json,
    "yaml": print_yaml,
    "csv": print_csv,
}


def main():
    parser = argparse.ArgumentParser(description="Show AI tool budget and usage.")
    parser.add_argument(
        "-o", "--output",
        choices=OUTPUT_FORMATS,
        default="table",
        help="output format (default: table)",
    )
    args = parser.parse_args()

    token = load_token()
    email = f"{os.environ.get('USER', 'unknown')}@salesforce.com"

    rows = [
        get_claude_row(token),
        get_vendor_row("Cursor", "cursor", email),
        get_vendor_row("Windsurf", "windsurf", email),
    ]

    OUTPUT_FORMATS[args.output](rows)


if __name__ == "__main__":
    main()


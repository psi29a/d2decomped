#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""List, read and triage Coverity Scan issues through Coverity Connect's REST v2.

  tools/coverity.py list [--impact High|Medium|Low] [--all]   CID, impact, type, file:line, function
  tools/coverity.py show CID [CID ...]                         each issue's columns, and its line as the scan read it
  tools/coverity.py history                                    every issue the project has had: by checker, place, week
  tools/coverity.py build-log FILE                             what a scan couldn't read: crashed files, functions dropped
  tools/coverity.py triage CID [CID ...] --as fp|intentional|bug --comment TEXT

Auth, first that's set:
  - an authentication key in the macOS Keychain (scan8: user menu, Authentication Keys):
      security add-generic-password -s coverity-scan -a SCAN_USERNAME -w
  - COVERITY_USER + COVERITY_KEY in the environment
  - the authentication key file Coverity downloads (JSON with username and key),
    at COVERITY_KEY_FILE or ~/.coverity.key
  - the browser's session: COVERITY_SESSION (cookie COVJSESSIONID-build) + COVERITY_XSRF
    (cookie XSRF-TOKEN), from devtools; expires about an hour idle
COVERITY_HOST (scan8.scan.coverity.com) and COVERITY_PROJECT (psi29a-d2decomped) override.
"""
import argparse
import base64
import collections
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

HOST = os.environ.get("COVERITY_HOST", "scan8.scan.coverity.com")
PROJECT = os.environ.get("COVERITY_PROJECT", "psi29a-d2decomped")
REPO = pathlib.Path(__file__).resolve().parent.parent
COLUMNS = ["cid", "displayImpact", "displayType", "displayFile", "lineNumber", "displayFunction", "status", "classification",
           "lastDetectedId"]
HISTORY_COLUMNS = ["cid", "checker", "displayType", "displayFile", "classification", "firstDetected", "lastDetected", "lastDetectedId"]
THIRD_PARTY = ("/build/", "/usr/")                              # FetchContent and FFmpeg's build, the system's headers
CLASSIFICATIONS = {"fp": "False Positive", "intentional": "Intentional", "bug": "Bug"}


def auth_headers() -> dict[str, str]:
    user, key = os.environ.get("COVERITY_USER"), os.environ.get("COVERITY_KEY")
    if not (user and key) and sys.platform == "darwin":
        found = subprocess.run(["security", "find-generic-password", "-s", "coverity-scan", "-g"], capture_output=True, text=True)
        account = re.search(r'"acct"<blob>="([^"]*)"', found.stdout)
        password = re.search(r'^password: "(.*)"$', found.stderr, re.M)
        if account and password:
            user, key = account.group(1), password.group(1)
    key_file = pathlib.Path(os.environ.get("COVERITY_KEY_FILE", pathlib.Path.home() / ".coverity.key"))
    if not (user and key) and key_file.is_file():
        try:                                                  # unreadable or not the key's JSON: on to the session
            stored = json.loads(key_file.read_text())
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            print(f"coverity: {key_file} unusable ({error}); trying COVERITY_SESSION", file=sys.stderr)
            stored = {}
        if isinstance(stored, dict) and stored.get("username") and stored.get("key"):
            user, key = stored["username"], stored["key"]
    if user and key:
        return {"Authorization": "Basic " + base64.b64encode(f"{user}:{key}".encode()).decode()}
    session, xsrf = os.environ.get("COVERITY_SESSION"), os.environ.get("COVERITY_XSRF")
    if session and xsrf:
        return {"Cookie": f"isAuthenticated=true; COVJSESSIONID-build={session}; XSRF-TOKEN={xsrf}", "X-XSRF-TOKEN": xsrf}
    sys.exit("no Coverity credentials: see tools/coverity.py --help")


def call(method: str, path: str, params: dict | None = None, body: dict | None = None) -> dict:
    url = f"https://{HOST}{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": "d2d-coverity/1", **auth_headers()})
    try:
        with urllib.request.urlopen(request) as response:
            text = response.read().decode()
    except urllib.error.HTTPError as error:
        sys.exit(f"{method} {path}: HTTP {error.code}: {error.read().decode()[:400]}")
    if text.lstrip().startswith("<"):                          # a login page: the redirect was followed
        sys.exit(f"{method} {path}: got HTML, not JSON (credentials refused or session expired)")
    return json.loads(text) if text.strip() else {}


def search(cids: list[int] | None = None, every: bool = False) -> list[dict[str, str]]:
    """The last snapshot's issues, or with every, each one the project has had (fixed ones too)."""
    filters = [{"columnKey": "project", "matchMode": "oneOrMoreMatch",
                "matchers": [{"class": "Project", "name": PROJECT, "type": "nameMatcher"}]}]
    if cids:
        filters.append({"columnKey": "cid", "matchMode": "oneOrMoreMatch",
                        "matchers": [{"type": "idMatcher", "id": str(cid)} for cid in cids]})
    body = {"filters": filters, "columns": HISTORY_COLUMNS if every else COLUMNS}
    if not every:
        body["snapshotScope"] = {"show": {"scope": "last()", "includeOutdatedSnapshots": False}}
    rows, offset = [], 0
    while True:
        page = call("POST", "/api/v2/issues/search",
                    {"locale": "en_us", "offset": offset, "rowCount": 200, "includeColumnLabels": "true",
                     "queryType": "byProject" if every else "bySnapshot"}, body)
        rows += [{cell["key"]: cell["value"] for cell in row} for row in page.get("rows", [])]
        offset += 200
        if offset >= page.get("totalRows", 0):
            return rows


def triage_store() -> str:
    projects = call("GET", f"/api/v2/projects/{urllib.parse.quote(PROJECT, safe='')}", {"includeStreams": "true", "locale": "en_us"})
    stream = projects["projects"][0]["streams"][0]["name"]
    streams = call("GET", f"/api/v2/streams/{urllib.parse.quote(stream, safe='')}", {"locale": "en_us"})
    return streams["streams"][0]["triageStoreName"]


SNAPSHOTS: dict[str, dict] = {}


def snapshot(snapshot_id: str) -> dict:
    """A snapshot's record: sourceVersion is the commit the scan built (the workflow's GITHUB_SHA)."""
    if snapshot_id not in SNAPSHOTS:
        found = call("GET", f"/api/v2/snapshots/{snapshot_id}", {"locale": "en_us"})
        SNAPSHOTS[snapshot_id] = found.get("snapshots", [found])[0]          # the record itself, or wrapped in a list
    return SNAPSHOTS[snapshot_id]


def source_line(file: str, line: str, commit: str = "") -> str:
    """The line as the scanned commit had it (main moves between scans), else as the checkout has it."""
    path = file.lstrip("/")
    try:
        number = int(line)
    except ValueError:
        return "(no line)"
    if commit:
        scanned = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{path}"], capture_output=True, text=True, check=False)
        if scanned.returncode == 0 and number <= len(scanned.stdout.splitlines()):
            return f"at {commit[:9]}: " + scanned.stdout.splitlines()[number - 1].strip()
    try:
        current = (REPO / path).read_text().splitlines()[number - 1].strip()
    except (OSError, IndexError):
        return "(not in this checkout)"
    return f"in this checkout ({commit[:9] or 'the scanned commit'} not fetched): {current}"


SCAN_ROOT = "/home/runner/work/d2decomped/d2decomped/"         # the workflow's checkout, in the log's paths
CRASHED = re.compile(r"cov-emit returned with signal \d+ \((\w+)\) for file (\S+)")
NOT_EMITTED = re.compile(r'"([^"]+)",\s+line\s+(\d+):\s+warning #1563:\s+function\s+"([^"]+)"\s+not\s+emitted')
FRONT_END = re.compile(r"warning #(\d+)(?:-D)?: ([^\n]+)")


def build_log(path: str) -> None:
    """The coverity-build-log artifact's cov-build log, summed up: a file that crashed the front end
    isn't analyzed at all, a function it couldn't parse isn't either (the rest of its file is)."""
    text = pathlib.Path(path).read_text(errors="replace")
    crashed = sorted({(signal, file.replace(SCAN_ROOT, "")) for signal, file in CRASHED.findall(text)})
    print(f"{len(crashed)} files the front end crashed on (none of each analyzed):")
    for signal, file in crashed:
        print(f"  {file}  ({signal})")
    dropped = collections.Counter((" ".join(function.split()), "".join(file.split()).replace(SCAN_ROOT, ""), line)
                                  for file, line, function in NOT_EMITTED.findall(text))   # the log wraps long names
    print(f"\n{len(dropped)} functions not emitted (each skipped where it was compiled; times seen):")
    for (function, file, line), seen in dropped.most_common():
        print(f"  {function}  {file}:{line}  x{seen}")
    print("\nfront-end warnings, commonest first:")
    for (number, message), seen in collections.Counter(FRONT_END.findall(text)).most_common(8):
        print(f"  {seen:>6}  #{number}: {message.strip()[:90]}")


def history() -> None:
    """Every first-party issue: open, fixed or triaged, by checker, by place, by the week it arrived."""
    rows = [row for row in search(every=True) if not row["displayFile"].startswith(THIRD_PARTY)]
    if not rows:
        sys.exit("no issues")
    def day(text: str) -> datetime.date:
        return datetime.datetime.strptime(text, "%m/%d/%y").date()
    latest = max(day(row["lastDetected"]) for row in rows)
    def state(row: dict[str, str]) -> str:
        if row.get("classification") not in (None, "", "Unclassified"):
            return "triaged"
        return "open" if day(row["lastDetected"]) == latest else "fixed"
    states = collections.Counter(state(row) for row in rows)
    print(f"{len(rows)} first-party issues, {day(min(r['firstDetected'] for r in rows))}..{latest}: "
          + ", ".join(f"{count} {name}" for name, count in states.most_common()))
    print("\nchecker                          all  tests  open  triaged")
    by_checker = collections.defaultdict(list)
    for row in rows:
        by_checker[row["checker"]].append(row)
    for checker, found in sorted(by_checker.items(), key=lambda item: -len(item[1])):
        tests = sum(row["displayFile"].startswith("/tests/") for row in found)
        print(f"{checker:<32} {len(found):>4} {tests:>6} {sum(state(r) == 'open' for r in found):>5} "
              f"{sum(state(r) == 'triaged' for r in found):>8}")
    print("\narrived (week of)   new  top checkers")
    weeks = collections.defaultdict(collections.Counter)
    for row in rows:
        first = day(row["firstDetected"])
        weeks[first - datetime.timedelta(days=first.weekday())][row["checker"]] += 1
    for week, checkers in sorted(weeks.items()):
        print(f"{week}  {sum(checkers.values()):>6}  " + ", ".join(f"{name} {count}" for name, count in checkers.most_common(3)))
    last = snapshot(max((row["lastDetectedId"] for row in rows if row.get("lastDetectedId")), key=int))
    # Files cov-build couldn't compile aren't analyzed at all: the workflow's coverity-build-log names them.
    print(f"\nlast scan: {str(last.get('sourceVersion', '?'))[:9]} ({last.get('codeVersionDate', '?')}), "
          f"{last.get('buildSuccessCount', '?')} files built, {last.get('buildFailureCount', '?')} failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("--impact")
    listing.add_argument("--all", action="store_true", help="triaged ones too")
    commands.add_parser("history")
    log = commands.add_parser("build-log")
    log.add_argument("path")
    show = commands.add_parser("show")
    show.add_argument("cids", type=int, nargs="+")
    triage = commands.add_parser("triage")
    triage.add_argument("cids", type=int, nargs="+")
    triage.add_argument("--as", dest="classification", choices=CLASSIFICATIONS, required=True)
    triage.add_argument("--comment", required=True)
    args = parser.parse_args()

    if args.command == "list":
        for row in search():
            if args.impact and row["displayImpact"] != args.impact: continue
            if not args.all and row.get("classification") not in (None, "", "Unclassified"): continue
            print(f'{row["cid"]}  {row["displayImpact"]:<6} {row["displayType"]:<45} {row["displayFile"]}:{row["lineNumber"]}  {row["displayFunction"]}')
    elif args.command == "show":
        for row in search(args.cids):
            print(json.dumps(row, indent=2))
            commit = snapshot(row["lastDetectedId"]).get("sourceVersion", "") if row.get("lastDetectedId") else ""
            print("   ", source_line(row["displayFile"], row.get("lineNumber", ""), commit))
    elif args.command == "history":
        history()
    elif args.command == "build-log":
        build_log(args.path)
    else:
        call("PUT", "/api/v2/issues/triage", {"triageStoreName": triage_store()},
             {"cids": args.cids, "attributeValuesList": [{"attributeName": "Classification", "attributeValue": CLASSIFICATIONS[args.classification]},
                                                         {"attributeName": "Comment", "attributeValue": args.comment}]})
        print(f"{len(args.cids)} marked {CLASSIFICATIONS[args.classification]}")


if __name__ == "__main__":
    main()

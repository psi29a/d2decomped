#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The same checks on every pull request, whoever (or whatever agent) wrote it.

Usage: tools/pr_guard.py [BASE [HEAD]]   (default origin/main HEAD; reads the diff BASE...HEAD)

  FAIL  a FUN_/LAB_ address outside game.exe's code, or any address outside
        its image: evidence that can't be true
  FAIL  a new binary file outside assets/ and docs/screenshots/, a symlink, or a
        file that must stay local (game-strings.tsv, decompiled C, the Ghidra project,
        MPQs, saves)
  FAIL  risky surface (network, downloads, process launches, workflows, the
        agent instructions, a long byte table) without the `security-reviewed`
        label, which only a maintainer adds after reading it
  FAIL  a FUN_ address inside another function's body in game-functions.tsv:
        made up, or a label (write LAB_ for code inside a function)
  WARN  a FUN_ address in no function's body (Ghidra misses code reached
        through tables: say how you know)
  FAIL  a file the branch touches with an #include block, Python imports, a
        CMake source list or an address-keyed research table out of order
        (AGENTS.md 7: add where it sorts, not at the end)
  FAIL  an added line naming a tools/ script that isn't in the PR's head tree (the
        PR may add it): a citation nobody can re-run (AGENTS.md "Evidence")
  FAIL  a test the branch touches whose `int main(...)` isn't a function-try-block
        (`int main() try { ... } catch (const std::exception& error)`): Coverity's
        uncaught exception, which clang-tidy can't see through another file
  FAIL  an added range-for over a braced list whose later elements name no type
        (`: { std::pair{ 0, 1 }, { 1, 0 } }`, `{ Expected{ ... }, { ... } }`): GCC deduces it, Coverity's front end
        can't and drops the whole function from its analysis (AGENTS.md 7)
  WARN  docs/PLAN.md changed: the maintainer's, updated after a merge

With --sorted, only the order check: what .githooks/pre-push runs.

Labels come from PR_LABELS (a JSON list; CI passes the PR's labels).
A passing run proves the evidence is possible, not that it's right: a
reviewer still re-runs it (AGENTS.md "Evidence").
"""
import bisect, json, os, re, subprocess, sys

TEXT = (0x401000, 0x6cb5a1)  # game.exe 1.14d .text, from its PE header
IMAGE = ((0x400000, 0x401000), (0x401000, 0x6cb5a1), (0x6cc000, 0x704a10), (0x705000, 0x994ca4), (0x995000, 0x996988))
BINARY_OK = ("assets/", "docs/screenshots/")
LOCAL_ONLY = re.compile(r"(^|/)game-strings\.tsv$|\.decomp\.c$|\.c\.ghidra$|^docs/research/re/[^/]*\.c$"
                        r"|^tools/ghidra/project/|\.(gpr|rep|mpq|d2s|exe|dll)$", re.IGNORECASE)
REVIEW_LABEL = "security-reviewed"
# Paths that steer CI or every contributor's agent.
RISKY_PATHS = re.compile(r"^(\.github/|AGENTS\.md$|CLAUDE\.md$|\.claude/|CONTRIBUTING\.md$|LEGAL\.md$)")
TOOL_PATH = re.compile(r"(?<![\w/.])tools/[\w./-]+\.(?:py|sh|java|cpp)\b")
RISKY_CODE = [  # (what, pattern) on added lines outside .md files
    ("a URL", re.compile(r"https?://")),
    ("a download", re.compile(r"FetchContent_Declare|ExternalProject_Add|\bcurl\b|\bwget\b|Invoke-WebRequest|urlopen")),
    ("networking", re.compile(r"\bsocket\s*\(|WinHttp|InternetOpen|QNetwork|\bconnect\s*\(|\brequests\.|\bhttpx\b"
                              r"|\burllib|http\.client|aiohttp|\bfetch\s*\(|XMLHttpRequest|Net\.WebClient")),
    ("a process launch", re.compile(r"\bsystem\s*\(|\bpopen\s*\(|CreateProcess|ShellExecute|subprocess|os\.system|\bexecv|\beval\s*\(")),
    ("encoded data", re.compile(r"b64decode|base64")),
    ("a long byte table", re.compile(r"(0x[0-9a-fA-F]{2}\s*,\s*){16}")),
]
FUN = re.compile(r"\b(?:thunk_)?(FUN|LAB)_([0-9a-fA-F]{8})\b")
HEX = re.compile(r"\b0x([0-9a-fA-F]{6,8})\b")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def added_lines(base, head):
    """(path, line number, text) for every line the branch adds."""
    path, number = None, 0
    for line in git("diff", "--unified=0", "--no-color", f"{base}...{head}").splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            number = int(re.search(r"\+(\d+)", line).group(1))
        elif line.startswith("+") and path:
            yield path, number, line[1:]
            number += 1


SOURCE_LINE = re.compile(r"[\w/.${}-]+\.(?:cpp|hpp)")
PY_IMPORT = re.compile(r"(?:from (\S+) import |import (?=(\S+)))")
ORDER_MATTERS = re.compile(r"win(sock|dows)|shlobj|objbase", re.I)       # <winsock2.h> before <windows.h>


def unsorted_runs(path, lines):
    """(line, what) for each run that should sort and doesn't: a block of #include lines,
    a block of Python imports (`import`s, then `from`s), a CMake list of source files.
    New entries go where they sort, not at the end (AGENTS.md 7)."""
    key = str.strip
    if path.endswith((".cpp", ".hpp")):
        member = lambda line: line.startswith("#include")
    elif path.endswith(".py"):
        member = lambda line: bool(PY_IMPORT.match(line))
        key = lambda line: (line.startswith("from"), (PY_IMPORT.match(line).group(1) or PY_IMPORT.match(line).group(2)).lower())
    elif path.endswith("CMakeLists.txt"):
        member = lambda line: bool(SOURCE_LINE.fullmatch(line.strip()))
    else:
        return []
    found, run = [], []
    for number, line in enumerate([*lines, ""], 1):
        if member(line):
            run.append(line.strip())
            continue
        if len(run) > 1 and run != sorted(run, key=key) and not any(ORDER_MATTERS.search(entry) for entry in run):
            first = next(i for i, (have, want) in enumerate(zip(run, sorted(run, key=key))) if have != want)
            found.append((number - len(run) + first, run[first]))
        run = []
    return found


ADDRESS_KEY = re.compile(r"\|\s*(address|addr|fn|function)\s*\|", re.I)
IN_ORDER = re.compile(r"\b(order|route|chain|sequence|in turn)\b", re.I)
TABLE_ADDRESS = re.compile(r"(?:FUN_|LAB_|0x)(?:00)?([4-7][0-9a-f]{5})\b")


def unsorted_tables(lines):
    """(line, address) for each research table keyed by address (its first column Address,
    Addr, fn) whose rows don't run in address order, unless the heading or the two lines
    above say it follows an order of its own ("in call order", "route")."""
    found, heading = [], ""
    for number, line in enumerate(lines):
        if line.startswith("#"):
            heading = line
        if not (ADDRESS_KEY.match(line) and number + 1 < len(lines) and set(lines[number + 1].strip()) <= set("|-: ")):
            continue
        if IN_ORDER.search(" ".join([heading, *lines[max(0, number - 2):number]])):
            continue
        keys, row = [], number + 2
        while row < len(lines) and lines[row].startswith("|"):
            hit = TABLE_ADDRESS.search(lines[row].strip("|").split("|")[0])
            if hit:
                keys.append((int(hit.group(1), 16), row + 1))
            row += 1
        for (low, _), (high, at) in zip(keys, keys[1:]):
            if high < low:
                found.append((at, f"{high:08x}"))
                break
    return found


def unsorted(base, head):
    """The order checks on each file the branch adds or changes, as the head has it."""
    found = []
    for path in git("diff", "--name-only", "--no-renames", "--diff-filter=d", f"{base}...{head}").splitlines():
        if not (path.endswith((".cpp", ".hpp", ".py", "CMakeLists.txt")) or
                (path.startswith("docs/research/") and path.endswith(".md"))):
            continue
        lines = git("show", f"{head}:{path}").splitlines()
        found += [f"{path}:{number}: {entry} is out of order" for number, entry in unsorted_runs(path, lines)]
        if path.endswith(".md"):
            found += [f"{path}:{number}: {address} is out of address order (a table in another order says so above it)"
                      for number, address in unsorted_tables(lines)]
    return found


TYPED_LIST = re.compile(r"for \([^;{}]*?:\s*\{\s*[A-Za-z_][\w:]*(?:<[^{};()]*>)?\{")   # std::pair{, Expected{, ...


def untyped_list(text):
    """True when a range-for's braced list on this line has a later element that's a bare `{`."""
    for match in TYPED_LIST.finditer(text):
        depth = 0
        for index in range(text.index("{", text.index(":", match.start())), len(text)):
            char = text[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    break
            elif char == "," and depth == 1 and text[index + 1:].lstrip().startswith("{"):
                return True
    return False


MAIN = re.compile(r"^int main\(([^)]*)\)\s*(try\s*)?\{")


def uncaught_mains(base, head):
    """Each test the branch adds or changes whose main doesn't catch (tests/README.md)."""
    found = []
    for path in git("diff", "--name-only", "--no-renames", "--diff-filter=d", f"{base}...{head}").splitlines():
        if not (path.startswith("tests/") and path.endswith(".cpp")):
            continue
        for number, line in enumerate(git("show", f"{head}:{path}").splitlines(), 1):
            match = MAIN.match(line)
            if match and not match.group(2):
                found.append(f"{path}:{number}: main doesn't catch: `int main({match.group(1)}) try {{ ... }} "
                             "catch (const std::exception& error) { ... }` (tests/README.md)")
    return found


def in_ranges(address, ranges):
    return any(low <= address < high for low, high in ranges)


def check(base, labels, entries, head="HEAD"):
    fails, warns, risky = [], [], []
    for row in git("diff", "--numstat", "--no-renames", "--diff-filter=d", f"{base}...{head}").splitlines():
        added, _, path = row.split("\t", 2)
        if LOCAL_ONLY.search(path):
            fails.append(f"{path}: must stay local (game files and game.exe's bytes; LEGAL.md)")
        elif added == "-" and not path.startswith(BINARY_OK):
            fails.append(f"{path}: a binary file (allowed only under {', '.join(BINARY_OK)})")
        if RISKY_PATHS.match(path):
            risky.append(f"{path}: steers CI or contributors' agents")
        if path == "docs/PLAN.md":
            warns.append(f"{path}: the maintainer updates it after a merge; put the status in the PR body "
                         "(every PR that edits it conflicts with the others)")
    for row in git("diff", "--raw", "--no-renames", "--diff-filter=d", f"{base}...{head}").splitlines():
        meta, path = row.split("\t", 1)
        if meta.split()[1] == "120000":
            fails.append(f"{path}: a symlink (it points into its author's machine: ignore it instead)")
    for path, number, text in added_lines(base, head):
        where = f"{path}:{number}"
        if path.startswith("docs/research/re/game-"):
            continue  # the exported tables themselves
        if not path.startswith(("tools/test_", "tools/pr_guard.py")):  # made-up addresses, section ends
            check_addresses(where, text, entries, fails, warns)
            for tool in TOOL_PATH.findall(text):
                if not git("ls-tree", "--name-only", head, "--", tool).strip():   # the PR head, not the base checkout CI runs from
                    fails.append(f"{where}: {tool} isn't in the tree: commit it, or say the check can't be re-run")
        if path.endswith((".cpp", ".hpp")) and untyped_list(text):
            fails.append(f"{where}: a braced list's later elements name no type: write its type "
                         "(`std::pair{{...}}`, `Expected{{...}}`) on each, or Coverity skips the function (AGENTS.md 7)")
        if not path.endswith(".md"):
            for what, pattern in RISKY_CODE:
                if pattern.search(text):
                    risky.append(f"{where}: {what}: {text.strip()[:100]}")
    fails += unsorted(base, head)
    fails += uncaught_mains(base, head)
    if risky and REVIEW_LABEL not in labels:
        fails += [f"needs the `{REVIEW_LABEL}` label (a maintainer reads these first): {r}" for r in risky]
    return fails, warns, risky


def check_addresses(where, text, entries, fails, warns):
    for kind, digits in FUN.findall(text):
        address = int(digits, 16)
        if not in_ranges(address, (TEXT,)):
            fails.append(f"{where}: {kind}_{digits} is outside game.exe's code (.text)")
        elif kind == "FUN" and address not in entries:
            holder = body_holding(address, entries)
            if holder is not None:
                fails.append(f"{where}: FUN_{digits} is inside FUN_{holder:08x}'s body: "
                             f"not a function (LAB_{digits} if it's a label)")
            else:
                warns.append(f"{where}: FUN_{digits} isn't a function entry in game-functions.tsv")
    for digits in HEX.findall(text):
        address = int(digits, 16)
        if 0x400000 <= address < 0xa00000 and not in_ranges(address, IMAGE):
            fails.append(f"{where}: 0x{digits} is between game.exe's sections")


def function_ranges():
    """game-ranges.tsv: the bodies Ghidra split, entry -> [(low, high)] inclusive."""
    try:
        with open("docs/research/re/game-ranges.tsv") as f:
            rows = [line.rstrip("\n").split("\t") for line in list(f)[1:]]
    except FileNotFoundError:
        return {}
    return {int(address, 16): [tuple(int(end, 16) for end in part.split("-")) for part in parts.split(",")] for address, parts in rows}


SPLIT = function_ranges()


def body_holding(address, entries, split=None):
    """The function whose body holds `address`: a split one's ranges, else entry + size."""
    split = SPLIT if split is None else split
    for entry, spans in split.items():
        if any(low <= address <= high for low, high in spans):
            return entry
    starts = sorted(entries)
    holder = starts[bisect.bisect_right(starts, address) - 1] if address > starts[0] else None
    if holder is not None and holder not in split and address < holder + entries[holder]:
        return holder
    return None


def function_entries():
    with open("docs/research/re/game-functions.tsv") as f:
        rows = [line.split("\t") for line in list(f)[1:]]
    return {int(address, 16): int(size) for address, _, size, *_ in rows}  # entry: body size


if __name__ == "__main__":
    args = [arg for arg in sys.argv[1:] if arg != "--sorted"]
    base = args[0] if args else "origin/main"
    head = args[1] if len(args) > 1 else "HEAD"
    if "--sorted" in sys.argv:
        found = unsorted(base, head)
        for line in found:
            print("FAIL ", line)
        print(f"pr_guard --sorted: {len(found)} FAIL against {base}")
        sys.exit(1 if found else 0)
    labels = json.loads(os.environ.get("PR_LABELS") or "[]")
    fails, warns, risky = check(base, labels, function_entries(), head)
    for line in warns:
        print("WARN ", line)
    for line in fails:
        print("FAIL ", line)
    if risky and REVIEW_LABEL in labels:
        print(f"ok    {len(risky)} risky lines, reviewed (`{REVIEW_LABEL}`)")
    print(f"pr_guard: {len(fails)} FAIL, {len(warns)} WARN against {base}")
    sys.exit(1 if fails else 0)

# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00540460 (count_party_control_sub_size) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python count_party_control_sub_size.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540460

FUN_00540460 counts the members of one party-control sub. The game pointer
arrives in ECX and the sub id in DX. XrefsTo measured the one call site
00540868, in FUN_005407a0 (PARTY_RemoveUnitFromParty in party.md). Plain
`ret`, no stack arguments and no prologue, so EBX, ESI, EDI and EBP come
back as they went in.

The body reads the control list at [game + 0x1d2c] and halts on assert line
0xd2 through the reporter (0x408090 for the site, 0x408a60 with the empty
string 0x6cc837, then exit -1) when that pointer is null. Otherwise it takes
the first sub from [list + 4], compares the low word of [sub] against DX,
follows [sub + 8] on a miss and returns the count on a hit. The high word of
the id dword stays unread and the walk carries no bound.

On a hit the count walks the member chain at [sub + 4]: each member's next
link is at +4, one count per non-null step, and the answer lands in EAX. A
miss hands -1. ECX comes back 0 on both paths and EDX keeps the incoming id.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x540460
LINE_SITE = 0x408090          # assert line in, site dword out
REPORT = 0x408A60             # (text, site) reporter
EXIT = 0x681E09               # exit(code)
EMPTY_TEXT = 0x6CC837
ABORT_LINE = 0xD2
EXIT_CODE = 0xFFFFFFFF

GAME_LIST_OFF = 0x1D2C        # the control list pointer inside the game block
GAME_SIZE = 0x1D40
CTL_SIZE = 0x10               # the control block this test scripts
CTL_COUNT_OFF = 0x0           # a count field the walk itself leaves unread
CTL_FIRST_OFF = 0x4           # the first sub of the chain
SUB_SIZE = 0x10
SUB_ID_OFF = 0x0              # low word: the sub id; the high word is padding
SUB_MEMBER_OFF = 0x4          # the head of the member chain
SUB_NEXT_OFF = 0x8            # the next sub
MEMBER_SIZE = 0x10
MEMBER_WORD_OFF = 0x0         # a stamped id word the bent walk can land on
MEMBER_NEXT_OFF = 0x4         # the next member
MEMBER_WORD = 0xF7F7
LIMIT = 400
FILL = 0xB7
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000


class FatalAbort(Exception):
    """The exit call ran: the halt path was taken."""


class Rig:
    """Hooks the reporter so a halt is observed as an event with its arguments."""

    def __init__(self, machine):
        self.reset()
        machine.hook(LINE_SITE, self.on_line, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def reset(self):
        self.line = None
        self.site = None
        self.text = None
        self.reported_site = None
        self.code = None

    def on_line(self, e):
        self.line = e.arg(0)
        self.site = 0x5AA50000 + (e.arg(0) & 0xFFFF)
        return self.site

    def on_report(self, e):
        self.text = e.arg(0)
        self.reported_site = e.arg(1)
        return 0

    def on_exit(self, e):
        self.code = e.arg(0)
        raise FatalAbort()


def scenario(machine, case):
    """Script one game block, one control block, the sub chain and the member chains."""
    game = machine.alloc(GAME_SIZE)
    case["game"] = game
    case["ctl"] = 0
    if not case["null_list"]:
        ctl = machine.alloc(CTL_SIZE)
        machine.w32(ctl + CTL_COUNT_OFF, case["count"])
        machine.w32(game + GAME_LIST_OFF, ctl)
        case["ctl"] = ctl
    subs = len(case["nodes"])
    span = machine.alloc(SUB_SIZE * max(subs, 1))
    for index, node in enumerate(case["nodes"]):
        at = span + index * SUB_SIZE
        members = node["members"]
        member_span = machine.alloc(MEMBER_SIZE * max(members, 1))
        for m in range(members):
            machine.w32(member_span + m * MEMBER_SIZE + MEMBER_WORD_OFF, MEMBER_WORD)
            machine.w32(member_span + m * MEMBER_SIZE + MEMBER_NEXT_OFF,
                        member_span + (m + 1) * MEMBER_SIZE if m + 1 < members else 0)
        machine.w32(at + SUB_ID_OFF, node["id"] | (node["pad"] << 16))
        machine.w32(at + SUB_MEMBER_OFF, member_span if members else 0)
        machine.w32(at + SUB_NEXT_OFF, span + (index + 1) * SUB_SIZE if index + 1 < subs else 0)
        machine.mu.mem_write(at + 0xC, bytes([FILL]) * 4)
        node["addr"] = at
    if case["ctl"] and subs:
        machine.w32(case["ctl"] + CTL_FIRST_OFF, span)
    case["images"] = [(game, GAME_SIZE), (span, SUB_SIZE * max(subs, 1))]
    if case["ctl"]:
        case["images"].append((case["ctl"], CTL_SIZE))
    case["before"] = [(base, machine.read(base, size)) for base, size in case["images"]]


def stock_find(case):
    """The index of the sub the stock walk returns: the first whose low word matches."""
    query = case["query"] & 0xFFFF
    for index, node in enumerate(case["nodes"]):
        if node["id"] == query:
            return index
    return None


def predict(case):
    """What must happen, from inputs only."""
    if case["null_list"]:
        return ("halt", ABORT_LINE)
    index = stock_find(case)
    if index is None:
        return ("count", 0xFFFFFFFF)
    return ("count", case["nodes"][index]["members"])


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    if name == "null_list_ok":                      # a missing list reads as a miss
        return ("count", 0xFFFFFFFF) if case["null_list"] else predict(case)
    if name == "halt_line_wrong":
        return ("halt", 0xD3) if case["null_list"] else predict(case)
    if case["null_list"]:
        return predict(case)
    if name == "chain_ends_early":                  # the walk stops at the first sub
        node = case["nodes"][0] if case["nodes"] else None
        if node is not None and node["id"] == case["query"] & 0xFFFF:
            return ("count", node["members"])
        return ("count", 0xFFFFFFFF)
    if name == "compare_dword":                     # the high word joins the compare
        for node in case["nodes"]:
            if node["id"] | (node["pad"] << 16) == case["query"]:
                return ("count", node["members"])
        return ("count", 0xFFFFFFFF)
    if name == "next_is_plus_four":                 # the chain link is the member head
        node = case["nodes"][0] if case["nodes"] else None
        if node is None:
            return ("count", 0xFFFFFFFF)
        if node["id"] == case["query"] & 0xFFFF:
            return ("count", node["members"])
        if node["members"] and MEMBER_WORD == case["query"] & 0xFFFF:
            return ("count", node["members"] - 1)
        return ("count", 0xFFFFFFFF)
    index = stock_find(case)
    if index is None:
        return ("count", 0) if name == "miss_returns_zero" else ("count", 0xFFFFFFFF)
    node = case["nodes"][index]
    count = node["members"]
    if name == "count_plus_one":
        count += 1
    elif name == "count_stops_at_first":
        count = 1 if count else 0
    elif name == "empty_chain_counts_one":
        count = 1 if count == 0 else count
    elif name == "count_reads_sub_next":            # the chain starts at the next sub
        if index + 1 < len(case["nodes"]):
            count = 1 + case["nodes"][index + 1]["members"]
        else:
            count = 0
    return ("count", count)


MUTATIONS = {
    "null_list_ok": "a null list returns -1 instead of halting on line 0xd2",
    "miss_returns_zero": "a missing id returns 0 instead of -1",
    "compare_dword": "the whole id dword is compared against DX, high word included",
    "chain_ends_early": "the walk stops at the first sub and drops the +8 link",
    "next_is_plus_four": "the chain link is read at +4, the member head, instead of +8",
    "count_reads_sub_next": "the member chain starts at [sub + 8], the next sub",
    "count_plus_one": "the member count comes out one too high",
    "count_stops_at_first": "the count stops after the first member",
    "empty_chain_counts_one": "a sub without members counts as one",
    "halt_line_wrong": "the halt reports line 0xd3 instead of 0xd2",
}


def make_case(rng):
    subs = rng.randrange(0, 5)
    nodes = [{"id": rng.randrange(0, 24), "pad": rng.randrange(1 << 16),
              "members": rng.randrange(0, 4)} for _ in range(subs)]
    if nodes and rng.randrange(2):
        query = rng.choice(nodes)["id"]
    else:
        query = rng.randrange(1 << 16)
    return {"nodes": nodes, "query": query, "count": rng.randrange(1 << 16),
            "null_list": rng.random() < 0.08}


FIXED_CASES = [
    {"nodes": [{"id": 7, "pad": 0xBEEF, "members": 2}, {"id": 12, "pad": 0, "members": 0},
               {"id": 5, "pad": 0, "members": 3}],
     "query": 5, "count": 7, "null_list": False},   # the last sub, 3 members
    {"nodes": [{"id": 4, "pad": 0, "members": 1}, {"id": 5, "pad": 0, "members": 0}],
     "query": 99, "count": 0, "null_list": False},  # the chain ends: -1
    {"nodes": [], "query": 3, "count": 0, "null_list": True},   # a null list halts
    {"nodes": [{"id": 7, "pad": 0xBEEF, "members": 1}],
     "query": 7, "count": 0, "null_list": False},   # only the low word takes part
    {"nodes": [{"id": 9, "pad": 0, "members": 0}, {"id": 3, "pad": 0, "members": 0}],
     "query": 3, "count": 0, "null_list": False},   # a hit with no members: 0
    {"nodes": [{"id": 3, "pad": 0, "members": 2}, {"id": 9, "pad": 0, "members": 1}],
     "query": 9, "count": 0, "null_list": False},   # the second sub, past a member head
    {"nodes": [{"id": 5, "pad": 0, "members": 2}, {"id": 6, "pad": 0, "members": 0}],
     "query": 5, "count": 0, "null_list": False},   # the found sub has a member-less next
    {"nodes": [{"id": 8, "pad": 0, "members": 3}],
     "query": 8, "count": 0, "null_list": False},   # one sub, 3 members
]


def describe(outcome):
    kind, value = outcome
    return f"a halt on line {value:#x}" if kind == "halt" else f"{value:#010x}"


def run(machine, case):
    """One call; FatalAbort when the halt path runs. Returns the left-behind state."""
    mu = machine.mu
    machine.call(FUNC, ecx=case["game"], edx=case["query"], limit=LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    return {"eax": mu.reg_read(UC_X86_REG_EAX), "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX), "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI), "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP)}


def check_case(machine, case, rig):
    rig.reset()
    scenario(machine, case)
    want = predict(case)
    try:
        got = run(machine, case)
    except FatalAbort:
        got = ("halt", rig.line)
    diffs = []
    if isinstance(got, tuple):
        if got != want:
            diffs.append(f"the run gave {describe(got)}, the model says {describe(want)}")
    elif want[0] == "halt":
        diffs.append(f"the run returned {got['eax']:#010x}, the model says {describe(want)}")
    elif got["eax"] != want[1]:
        diffs.append(f"EAX is {got['eax']:#010x}, the model says {want[1]:#010x}")
    if want[0] == "halt":
        if rig.text != EMPTY_TEXT:
            diffs.append(f"the report text is {rig.text}, want {EMPTY_TEXT:#x}")
        if rig.code != EXIT_CODE:
            diffs.append(f"the exit code is {rig.code:#x}, want {EXIT_CODE:#x}")
        if rig.reported_site != rig.site:
            diffs.append(f"the site passed on is {rig.reported_site:#x}, want {rig.site:#x}")
    else:
        for name, keep in (("ebx", EBX_KEEP), ("esi", ESI_KEEP), ("edi", EDI_KEEP)):
            if got[name] != keep:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
        if got["ecx"] != 0:
            diffs.append(f"ECX came back {got['ecx']:#010x}, want 0")
        if got["edx"] != case["query"] & 0xFFFFFFFF:
            diffs.append(f"EDX came back {got['edx']:#010x}, want the incoming id")
        if got["ebp"] != 0:
            diffs.append(f"EBP came back {got['ebp']:#010x}, want 0")
        if got["esp"] != ENTRY_ESP:
            diffs.append(f"ESP came back {got['esp']:#010x}, want {ENTRY_ESP:#010x}")
        if got["eip"] != emu.RET_MAGIC:
            diffs.append(f"EIP came back {got['eip']:#010x}, want {emu.RET_MAGIC:#010x}")
    for base, image in case["before"]:
        after = machine.read(base, len(image))
        if after != image:
            spot = next(i for i, (a, b) in enumerate(zip(after, image, strict=True)) if a != b)
            diffs.append(f"the block at {base:#010x} changed at +{spot:#x}: "
                         f"{after[spot]:#02x} -> {image[spot]:#02x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    rig.reset()
    scenario(machine, case)
    bent = mutated_predict(name, case)
    try:
        got = run(machine, case)
    except FatalAbort:
        got = ("halt", rig.line)
    outcome = got if isinstance(got, tuple) else ("count", got["eax"])
    if outcome == bent:
        return None
    return f"the real run gave {describe(outcome)}, the bent model says {describe(bent)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    rig = Rig(machine)
    for index, case in enumerate(cases):
        try:
            check_case(machine, case, rig)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} count_party_control_sub_size")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case, rig)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00540290 (party_control_sub_find) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_control_sub_find.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540290

FUN_00540290 walks the party-control list of one game and returns the sub
whose 16-bit id matches, or 0 when no sub carries it. The game pointer
arrives in EAX and the id in CX: the caller FUN_005405a0 (FindUnitWithFilter)
loads its ECX into EDI, keeps the party id FUN_00554630 returned in ECX and
calls with EAX = EDI, while the inline copy inside FUN_00540460
(CountPartyControlSubSize) reads the same list from [ecx + 0x1d2c] and
compares DX. Plain `ret`, no stack arguments.

The body reads the list pointer at [game + 0x1d2c] and halts on assert line
0xd2 through the reporter (0x408090 for the site, 0x408a60 with the empty
string 0x6cc837, then exit -1) when that pointer is null. Otherwise it takes
the first sub from [list + 4], compares the low word of [sub] against CX,
follows [sub + 8] on a miss and returns the sub on a hit, or 0 when the chain
ends. The high word of the id dword stays unread and the walk carries no
bound, so the loop runs until it finds the id or reaches a null link.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x540290
LINE_SITE = 0x408090          # assert line in, site dword out
REPORT = 0x408A60             # (text, site) reporter
EXIT = 0x681E09               # exit(code)
EMPTY_TEXT = 0x6CC837
ABORT_LINE = 0xD2
EXIT_CODE = 0xFFFFFFFF

GAME_LIST_OFF = 0x1D2C        # the control list pointer inside the game block
GAME_SIZE = 0x1D40
CTL_SIZE = 0x10               # the control block this test scripts
NODE_SIZE = 0x10
CTL_COUNT_OFF = 0x0           # a count field the walk itself leaves unread
CTL_FIRST_OFF = 0x4           # the first sub of the chain
NODE_ID_OFF = 0x0             # low word: the sub id; the high word is padding
NODE_TAIL_OFF = 0x4           # unread here; the bent walk reads it as a link
NODE_NEXT_OFF = 0x8           # the next sub
LIMIT = 400
FILL = 0xB7


class FatalAbort(Exception):
    """The exit call ran: the halt path was taken."""


def wrap32(value):
    return value & 0xFFFFFFFF


class Rig:
    """Hooks the reporter so a halt is observed as an event with its arguments."""

    def __init__(self, machine):
        self.line = None
        self.site = None
        self.text = None
        self.reported_site = None
        self.code = None
        machine.hook(LINE_SITE, self.on_line, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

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
    """Script one game block, one control block and the sub chain."""
    game = machine.alloc(GAME_SIZE)
    case["game"] = game
    case["ctl"] = 0
    if not case["null_list"]:
        ctl = machine.alloc(CTL_SIZE)
        machine.w32(ctl + CTL_COUNT_OFF, case["count"])
        machine.w32(game + GAME_LIST_OFF, ctl)
        case["ctl"] = ctl
    subs = len(case["nodes"])
    span = machine.alloc(NODE_SIZE * max(subs, 1))
    for index, node in enumerate(case["nodes"]):
        at = span + index * NODE_SIZE
        machine.w32(at + NODE_ID_OFF, node["id"] | (node["pad"] << 16))
        machine.w32(at + NODE_TAIL_OFF, node["tail"])
        machine.w32(at + NODE_NEXT_OFF, span + (index + 1) * NODE_SIZE if index + 1 < subs else 0)
        machine.mu.mem_write(at + 0xC, bytes([FILL]) * 4)
        node["addr"] = at
    if case["ctl"] and subs:
        machine.w32(case["ctl"] + CTL_FIRST_OFF, span)
    case["images"] = [(game, GAME_SIZE), (span, NODE_SIZE * max(subs, 1))]
    if case["ctl"]:
        case["images"].append((case["ctl"], CTL_SIZE))
    case["before"] = [(base, machine.read(base, size)) for base, size in case["images"]]


def first_node(case):
    """The head of the chain the stock walk starts from."""
    return case["nodes"][0] if case["nodes"] else None


def stock_match(case):
    """The sub the stock walk returns: the first whose low word matches CX."""
    query = case["query"] & 0xFFFF
    for node in case["nodes"]:
        if node["id"] == query:
            return node
    return None


def predict(case):
    """What must happen, from inputs only."""
    if case["null_list"]:
        return ("halt", ABORT_LINE)
    node = stock_match(case)
    return ("sub", node["addr"] if node else 0)


def bent_chain(case, name):
    """The node a bent walk lands on, or None when it finds nothing."""
    query = case["query"]
    if name == "match_returns_control":
        return first_node(case) if stock_match(case) else None
    if name == "last_node_skipped":
        chain = case["nodes"][:-1]
    elif name == "next_is_plus_four":
        chain = []
        node = first_node(case)
        while node:
            chain.append(node)
            tail = node["tail"]
            node = next((other for other in case["nodes"] if other["addr"] == tail), None)
    else:
        chain = case["nodes"]
    if name == "dword_compare":
        for node in chain:
            if node["id"] | (node["pad"] << 16) == query:
                return node
        return None
    for node in chain:
        if node["id"] == query & 0xFFFF:
            return node
    return None


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    if name == "null_list_ok":                      # a missing list reads as a miss
        return ("sub", 0) if case["null_list"] else predict(case)
    if case["null_list"]:
        return predict(case)
    if name == "first_node_offset_zero":            # the walk starts at the control block
        if case["count"] & 0xFFFF == case["query"] & 0xFFFF:
            return ("sub", case["ctl"])
        return ("sub", 0)
    if name == "empty_chain_returns_head":          # a missing chain hands back the control block
        if not case["nodes"]:
            return ("sub", case["ctl"])
        return predict(case)
    node = bent_chain(case, name)
    if name == "match_returns_control":
        return ("sub", case["ctl"] if node else 0)
    return ("sub", node["addr"] if node else 0)


MUTATIONS = {
    "first_node_offset_zero": "the walk starts at the control block instead of [list + 4]",
    "next_is_plus_four": "the chain link is read at +4 instead of +8",
    "dword_compare": "the whole id dword is compared against ECX, high word included",
    "empty_chain_returns_head": "an empty chain hands back the control block",
    "last_node_skipped": "the final sub of the chain is dropped before it is compared",
    "null_list_ok": "a null list returns 0 instead of halting on line 0xd2",
    "match_returns_control": "a hit returns the control block instead of the sub",
}


def make_case(rng):
    subs = rng.randrange(0, 6)
    nodes = [{"id": rng.randrange(0, 24), "pad": rng.randrange(1 << 16), "tail": 0}
             for _ in range(subs)]
    query = rng.choice([rng.randrange(0, 24), rng.randrange(1 << 16),
                        rng.randrange(0, 24) | (rng.randrange(1, 8) << 16)])
    return {"nodes": nodes, "query": query, "count": rng.randrange(1 << 16),
            "null_list": rng.random() < 0.08}


FIXED_CASES = [
    {"nodes": [{"id": 7, "pad": 0xBEEF, "tail": 0}, {"id": 12, "pad": 0, "tail": 0},
               {"id": 5, "pad": 0, "tail": 0}],
     "query": 7, "count": 7, "null_list": False},          # the first sub matches
    {"nodes": [{"id": 4, "pad": 0, "tail": 0}, {"id": 5, "pad": 0, "tail": 0}],
     "query": 5, "count": 0, "null_list": False},          # the middle one, past a miss
    {"nodes": [{"id": 9, "pad": 0, "tail": 0}, {"id": 3, "pad": 0, "tail": 0}],
     "query": 3, "count": 0, "null_list": False},          # the last sub of the chain
    {"nodes": [{"id": 4, "pad": 0, "tail": 0}, {"id": 5, "pad": 0, "tail": 0}],
     "query": 99, "count": 0, "null_list": False},         # the chain ends: 0
    {"nodes": [], "query": 3, "count": 0, "null_list": False},   # an empty chain
    {"nodes": [{"id": 1, "pad": 0, "tail": 0}], "query": 1, "count": 0, "null_list": True},
    {"nodes": [{"id": 7, "pad": 0, "tail": 0}, {"id": 9, "pad": 0, "tail": 0}],
     "query": 0x10007, "count": 0, "null_list": False},    # only CX takes part in the compare
    {"nodes": [{"id": 9, "pad": 0, "tail": 0}, {"id": 3, "pad": 0, "tail": 0}],
     "query": 7, "count": 7, "null_list": False},          # the count collides with the id
]


def describe(outcome):
    kind, value = outcome
    return f"a halt on line {value:#x}" if kind == "halt" else f"{value:#010x}"


def check_case(machine, case, rig):
    scenario(machine, case)
    want = predict(case)
    try:
        got = run(machine, case)
    except FatalAbort:
        got = ("halt", rig.line)
    diffs = []
    if got[0] != want[0] or got[1] != want[1]:
        diffs.append(f"the run gave {describe(got)}, the model says {describe(want)}")
    if want[0] == "halt":
        if rig.text != EMPTY_TEXT:
            diffs.append(f"the report text is {rig.text}, want {EMPTY_TEXT:#x}")
        if rig.code != EXIT_CODE:
            diffs.append(f"the exit code is {rig.code:#x}, want {EXIT_CODE:#x}")
        if rig.reported_site != rig.site:
            diffs.append(f"the site passed on is {rig.reported_site:#x}, want {rig.site:#x}")
    for base, image in case["before"]:
        after = machine.read(base, len(image))
        if after != image:
            spot = next(i for i, (a, b) in enumerate(zip(after, image, strict=True)) if a != b)
            diffs.append(f"the block at {base:#010x} changed at +{spot:#x}: "
                         f"{after[spot]:#02x} -> {image[spot]:#02x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def run(machine, case):
    """One call; FatalAbort when the halt path runs."""
    value = machine.call(FUNC, ecx=case["query"], regs={"eax": case["game"]}, limit=LIMIT)
    return ("sub", wrap32(value))


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    bent = mutated_predict(name, case)
    try:
        got = run(machine, case)
    except FatalAbort:
        got = ("halt", ABORT_LINE)
    if got == bent:
        return None
    return f"the real run gave {describe(got)}, the bent model says {describe(bent)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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

    for index, case in enumerate(cases):
        try:
            check_case(machine, case, Rig(machine))
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} party_control_sub_find")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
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
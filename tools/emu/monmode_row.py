# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0065b500 (the monmode row address) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monmode_row.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0065b500

Two stack words (`ret 8`), the answer in EAX: an index at or above the count
at 0x96d4b8 answers 0; kind 0 computes the row address `index * 0x34 +
[0x96d4c0]` (the monmode Mode2 mirror) and kind 1 over 0x96d4c4 (Mode3),
datatbls.md "Token, missile and overlay tables"; no row is read — a wrapped
address of zero asserts through FUN_00408090 with line 0x126 or 0x129,
reports the empty string at 0x6cc837 with the caller address, and exits
fatally; any other kind answers 0. tok_overlay.py fills these tables without
running this accessor, and engine_cof_path.py, engine_cof_request.py and
composit_cof.py hook it as a scripted callee, so no registered oracle executes
its body.

Mutants, each on the model side only: the count gate expected off by one or
signed; the two mirrors expected swapped; the stride expected 0x30; a wrapped
zero address expected to answer 0 instead of asserting; the kind-1 line
expected 0x128; the reported file expected ".\\ENGINE\\Gfx.cpp" (a string that
exists in the binary); the reported caller address expected as 0. Each must
fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ADDR = 0x65B500
COUNT = 0x96D4B8                       # the monmode row count
MODE2 = 0x96D4C0                       # the Mode2 mirror pointer
MODE3 = 0x96D4C4                       # the Mode3 mirror pointer
CALLER_IP = 0x408090                   # takes the line, hands back the caller address
REPORT = 0x408A60                      # (file string, caller address), plain cdecl
FATAL_EXIT = 0x681E09                  # never returns
FILE_PTR = 0x6CC837                    # an empty string: only the line names the file
MISREAD_FILE = ".\\ENGINE\\Gfx.cpp"    # a distinct string that exists in game.exe, for one mutant
CALLER_RET = 0xC0DEBEEF                # what the caller-address step is hooked to hand back

M32 = 0xFFFFFFFF
STRIDE = 0x34


def _u32(value):
    return value & M32


class FatalExit(Exception):
    """game.exe reached its fatal-exit boundary; carries the reported line."""


def predict(kind, address):
    """(events, answer or None); None marks the fatal path when the address wrapped to zero."""
    if address != 0:
        return [], _u32(address)
    line = {0: 0x126, 1: 0x129}[kind]
    return [("caller", line), ("report", "", CALLER_RET), ("fatal", M32)], None   # `push -1`


def mutated(name, case):
    """(events, answer or None); with no claim, the plain model. Each bend must diverge."""
    index, kind = case["index"], case["kind"]
    if name == "count_off_by_one":
        gated = _u32(index) > case["count"]
    elif name == "count_signed":
        signed = index - (1 << 32) if index >> 31 else index
        gated = signed >= case["count"]                  # a negative index passes the gate
    else:
        gated = _u32(index) >= case["count"]
    if gated or kind not in (0, 1):
        return [], 0
    base = case["mode2_base"] if kind == 0 else case["mode3_base"]
    stride = 0x30 if name == "row_stride_0x30" else STRIDE
    address = _u32(base + index * stride)
    if name == "mode_bases_swapped":
        other = case["mode3_base"] if kind == 0 else case["mode2_base"]
        address = _u32(other + index * STRIDE)
    events, answer = predict(kind, address)
    if name == "zero_address_returns_zero" and answer is None:
        return [], 0
    if name == "line_off_by_one_kind1" and answer is None:
        events = [("caller", 0x128)] + events[1:]
    if name == "file_string_wrong":
        events = [("report", MISREAD_FILE, e[2]) if e[0] == "report" else e for e in events]
    if name == "caller_value_not_passed":
        events = [("report", e[1], 0) if e[0] == "report" else e for e in events]
    return events, answer


MUTATIONS = ("count_off_by_one", "count_signed", "mode_bases_swapped", "row_stride_0x30",
             "zero_address_returns_zero", "line_off_by_one_kind1", "file_string_wrong",
             "caller_value_not_passed")


class Rig:
    """Hooks the three boundaries; records their arguments in order."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(CALLER_IP, self.on_caller_ip, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_fatal, 0)

    def reset(self):
        self.events = []

    def on_caller_ip(self, e):
        self.events.append(("caller", e.arg(0)))
        return CALLER_RET

    def on_report(self, e):
        self.events.append(("report", e.cstr(e.arg(0)), e.arg(1)))   # the caller address is a value, not a pointer
        return 0

    def on_fatal(self, e):
        self.events.append(("fatal", e.arg(0)))
        raise FatalExit(e.arg(0))


def scenario(machine, case):
    """Script the count and the two mirror bases."""
    machine.w32(COUNT, case["count"])
    machine.w32(MODE2, case["mode2_base"])
    machine.w32(MODE3, case["mode3_base"])


FIXED_CASES = [
    {"index": 2, "kind": 0, "count": 5},                 # a plain Mode2 address
    {"index": 4, "kind": 0, "count": 4},                 # the index at the count: gated to 0
    {"index": M32 - 1, "kind": 0, "count": 5},           # an unsigned-huge index: gated to 0
    {"index": 1, "kind": 1, "count": 3},                 # the Mode3 mirror answers
    {"index": 1, "kind": 2, "count": 3},                 # any other kind: 0
    {"index": 2, "kind": 0, "count": 5, "mode2_base": (-2 * STRIDE) & M32},   # the address wraps to zero: line 0x126
    {"index": 3, "kind": 1, "count": 5, "mode3_base": (-3 * STRIDE) & M32},   # same over Mode3: line 0x129
]


def make_case(rng):
    """A scripted world; the boundaries are drawn from the count."""
    count = rng.randrange(0, 5)
    kind = rng.choice((0, 1, 0, 1, 2, 3, M32 - 1))
    index = rng.choice([rng.randrange(0, max(count + 2, 2)), count, count + 1, M32 - 1,
                        rng.getrandbits(3)])
    return {"index": _u32(index), "kind": _u32(kind), "count": count,
            "mode2_base": rng.getrandbits(32) or 1, "mode3_base": rng.getrandbits(32) or 1,
            "claim": None}


def verify(machine, events_seen, case):
    """Run the real function and diff it against the model; returns problems."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    want_events, want_answer = mutated(case["claim"], case)
    try:
        answer = machine.call(ADDR, case["index"], case["kind"], limit=50_000)
        got_eip = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        got_esp = machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32
        if got_eip != emu.RET_MAGIC:
            return ["did not return to the stub"]
        if (got_esp - entry_stack) & M32 != 0:           # `ret 8` must have popped its two words
            return [f"stack left at +{(got_esp - entry_stack) & M32}, want it back at its entry"]
        if events_seen != want_events:
            return [f"events {events_seen}, the model expects {want_events}"]
        if answer & M32 != (want_answer or 0):
            return [f"EAX {answer:#x}, the model says {want_answer}"]
    except FatalExit as fatal:
        if want_answer is not None:
            return [f"fatal at line {fatal.args[0]:#x}, the model answers {want_answer}"]
        if events_seen != want_events:
            return [f"events {events_seen}, the model expects {want_events}"]
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = [make_case(rng) for _ in range(5)]
    for fixed in FIXED_CASES:                            # the boundaries the sweep must hit
        case = make_case(rng)
        case.update({key: _u32(value) if isinstance(value, int) and value >= 0 else value
                     for key, value in fixed.items()})
        cases.append(case)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index_, case in enumerate(cases):
        scenario(machine, case)
        rig.reset()
        problems = verify(machine, rig.events, case)
        if problems:
            raise SystemExit(f"case {index_}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} monmode_row")

    if args.mutation_check:
        for claim in MUTATIONS:
            caught = None
            for index_, case in enumerate(cases):
                scenario(machine, case)
                case["claim"] = claim
                rig.reset()
                problems = verify(machine, rig.events, case)
                case["claim"] = None
                if problems:
                    caught = (index_, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{ADDR:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()
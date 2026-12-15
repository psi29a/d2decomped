# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004692f0 (release_callback_invoker) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python release_callback_invoker.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004692f0

FUN_004692f0 is the word-1 invoker of release-callback-dispatch.md: no arguments,
it reads DAT_007a6b14 — the release-side callback FUN_004694a0 installs from the
controls.md key table. Null returns at once; a stored pointer goes to
IsBadCodePtr (the import at 0x6cc34c), whose failure reports line 0x35d on the
fatal tail and exits, and a good pointer is tail-jumped into. The same shape with
DAT_007a7414 and constant 0x350 sits at FUN_004692b0 (press_callback_invoker).

The oracle writes the two globals per case — this one holds a marker address, the
sibling invoker's DAT_007a6f8c either 0 or a second marker so a confused-slot
mutant has a value to collide with — scripts IsBadCodePtr's answer through its
import slot, and gives each marker address a recording stub-slot handler, since
jumping into the STUB region lands in emu's own RET machinery. Observations are
the event log: the IsBadCodePtr argument, the report's line and text, exit's
code, and which marker address got jumped into. Fixed cases walk null, bad code
and a good pointer, plus a null release pointer next to a filled sibling; each
planted defect diverges on at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4692F0
RELEASE_GLOBAL = 0x7A6B14                   # DAT_007a6b14, the pointer this invoker reads
SIBLING_GLOBAL = 0x7A6F8C                   # DAT_007a6f8c, FUN_00469370's release-side pointer
ISBAD_IMPORT = "IsBadCodePtr"               # the import at 0x6cc34c, scripted per case
FORMATTER = 0x408090                        # FUN_00408090: the constant in, a site dword out
REPORT = 0x408A60                           # FUN_00408a60(text, site): the fatal report
EXIT = 0x681E09                             # FUN_00681e09(code): the game's exit path
TEXT = 0x6CC837                             # DAT_006cc837, the empty string
SITE_FAKE = 0x1234                          # what the hooked formatter hands back as a site
LINE_SELF = 0x35D                           # the constant this invoker pushes before reporting
LINE_SIBLING = 0x375                        # FUN_00469370's constant, a mutant value
EXIT_CODE = 0xFFFFFFFF                      # exit(-1), as an unsigned dword


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.events = []                    # ("isbad", ptr) / ("fmt", line) / ("report", text, site) / ("exit", code) / ("enter", target)
        self.exited = False
        self.scripted_bad = 0
        free = emu.STUB + 16 * (len(machine.slots) + 32)
        if free + 32 >= emu.RET_MAGIC:
            raise SystemExit("emu: no free stub slots for the markers")
        machine.hook(FORMATTER, self._fmt, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 1)
        machine.slots[free] = ("enter_1", lambda e: (self._enter(e), 0))
        machine.slots[free + 16] = ("enter_2", lambda e: (self._enter(e), 0))
        self.marker_a, self.marker_b = free, free + 16
        found = False
        for a, (name, _) in list(machine.slots.items()):
            if name == ISBAD_IMPORT:
                machine.slots[a] = ("isbad_cs", lambda e: (self._isbad(e), 1))
                found = True
        if not found:
            raise SystemExit(f"emu: no {ISBAD_IMPORT} import thunk to script")

    def _fmt(self, e):
        self.events.append(("fmt", e.arg(0)))
        return SITE_FAKE

    def _report(self, e):
        self.events.append(("report", e.arg(0), e.arg(1)))
        return 0

    def _exit(self, e):
        self.exited = True
        self.events.append(("exit", e.arg(0)))
        e.mu.emu_stop()
        return 0

    def _isbad(self, e):
        ptr = e.arg(0) & 0xFFFFFFFF
        self.events.append(("isbad", ptr))
        return self.scripted_bad

    def _enter(self, e):
        self.events.append(("enter", e.mu.reg_read(UC_X86_REG_EIP)))
        return 0


def build_ctx(world, release_marker, sibling_marker, bad):
    """A case: the two globals written fresh (the emulator reuses one machine)."""
    ctx = {"release": 0 if release_marker is None else release_marker & 0xFFFFFFFF,
           "sibling": 0 if sibling_marker is None else sibling_marker & 0xFFFFFFFF,
           "bad": bad}
    world.machine.w32(RELEASE_GLOBAL, ctx["release"])
    world.machine.w32(SIBLING_GLOBAL, ctx["sibling"])
    return ctx


def predict(ctx, mutation):
    """What a model of this invoker emits as its event log for one case; `mutation`
    bends the logic and must diverge on some fixed case."""
    if mutation == "reads_sibling_global":
        ptr = ctx["sibling"]
    else:
        ptr = ctx["release"]
    line = LINE_SIBLING if mutation == "sibling_constant_line" else LINE_SELF
    events = []
    if ptr != 0 or mutation == "skips_null_check":
        events.append(("isbad", ptr & 0xFFFFFFFF))
        failed = ctx["bad"] != 0
        if mutation == "bad_result_ignored":
            failed = False
        elif mutation == "check_result_ignored":
            failed = not failed
        if failed:
            events += [("fmt", line), ("report", TEXT, SITE_FAKE)]
            if mutation != "no_exit_after_report":
                events.append(("exit", EXIT_CODE))
        else:
            events.append(("enter", ptr & 0xFFFFFFFF))
    return events


def check_case(world, ctx, mutation=None):
    world.scripted_bad = ctx["bad"]
    want = predict(ctx, mutation)
    machine = world.machine
    world.events = []
    world.exited = False
    machine.call(ADDR, limit=200)
    halted = world.exited or machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    got = list(world.events)
    diffs = []
    if not halted:
        diffs.append("instruction cap: the run neither returned nor exited")
    if not world.exited:
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        sp_want = emu.STACK + emu.STACK_SIZE - 0x1000
        if sp != sp_want:
            diffs.append(f"ESP {sp:#x}, want {sp_want:#x}")
    if got != want:
        diffs.append(f"events: got {got}, model says {want}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: (release marker, sibling marker, IsBadCodePtr answer); each bend
# below must diverge from at least one of them.
FIXED_CASES = [
    (None, None, 0),        # nothing stored: returns without a check or a jump
    ("A", "B", 1),          # IsBadCodePtr reports bad code: line 0x35d, exit(-1)
    ("A", "B", 0),          # good code: the tail jump enters marker A
    (None, "B", 0),         # this slot empty while the sibling's is filled: still nothing
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("skips_null_check", "the null-pointer test is dropped"),
    ("check_result_ignored", "a stored pointer is jumped into whatever IsBadCodePtr answers"),
    ("bad_result_ignored", "a good answer is reported as bad code instead"),
    ("sibling_constant_line", "the report carries FUN_00469370's constant 0x375"),
    ("no_exit_after_report", "the report runs without the exit(-1) that follows"),
    ("reads_sibling_global", "DAT_007a6f8c is read instead of DAT_007a6b14"),
]


def marker_of(world, name):
    return world.marker_a if name == "A" else world.marker_b


def build_case(world, spec):
    release, sibling, bad = spec
    return build_ctx(world,
                     None if release is None else marker_of(world, release),
                     None if sibling is None else marker_of(world, sibling),
                     bad)


def random_case(rng):
    kind = rng.choice(("null", "bad", "good"))
    if kind == "null":
        return None, None if rng.random() < 0.5 else "B", 0
    release = "A" if rng.random() < 0.5 else "B"
    sibling = None if rng.random() < 0.5 else ("B" if release == "A" else "A")
    bad = rng.randrange(1, 0x7FFFFFFF)
    return release, sibling, 0 if kind == "good" else bad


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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, spec in enumerate(cases):
        ctx = build_case(world, spec)
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            ctx = build_case(world, spec)
            try:
                check_case(world, ctx, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()
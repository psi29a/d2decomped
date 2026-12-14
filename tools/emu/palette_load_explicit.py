# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004fb500 (palette_load_explicit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python palette_load_explicit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fb500

FUN_004fb500 (`0x4fb500..0x4fb58b`, one stack DAT path and one stack PL2 path,
`RET 0x8`) picks the palette files to load. With a null DAT path it formats
the Act 1 pair through wsprintfA's `"%s\\%s"` import slot — `DATA\GLOBAL`
joined to `palette\act1\pal.dat` and `palette\act1\pal.pl2` (the strings at
0x6dc7fc and 0x6d4124) into two 0x104-byte stack buffers — then passes the pair
on; with a DAT path it hands both stack words through untouched. Either way it
calls FUN_004fb1e0 (cdecl, self-cleaning `RET 8`, hook pops two), then
FUN_005055d0 (no args, plain RET) and returns 1 regardless of what the loader
answered.

## The oracle

wsprintfA runs for real through its import slot, so the default-path strings
are observed as formatted bytes; the loader and the colour pass are hooks that
record their arguments and calls. Fixed cases cover the Act 1 default with both
paths swapped-in view, an explicit pair and a single empty string; random cases
re-roll null versus explicit and the path texts.

`--mutation-check` flips one formula per defect: `default_not_taken`,
`act1_paths_swapped`, `load_args_swapped`, `colours_skipped` and
`returns_zero`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FB500            # the palette path picker itself
LOAD = 0x4FB1E0            # loads both files; cdecl RET 8, hook pops two words
COLOURS = 0x5055D0         # emblem colour init after the load; plain RET
DATA_DIR = b"DATA\\GLOBAL"     # the folder half of the default paths
ACT1_DAT = b"palette\\act1\\pal.dat"
ACT1_PL2 = b"palette\\act1\\pal.pl2"
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_004fb500 on game.exe with the loader and colour pass recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case
        self.dat_addr = 0          # the scripted input addresses of the last case
        self.pl2_addr = 0
        self.load_result = 0       # what the hooked loader answers

    def install(self):
        m = self.machine

        def load(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            dat_ptr, pl2_ptr = e.r32(esp + 4), e.r32(esp + 8)
            dat = e.cstr(dat_ptr).encode("ascii")
            pl2 = e.cstr(pl2_ptr).encode("ascii")
            self.events.append(("load", dat, pl2,
                                "input" if dat_ptr == self.dat_addr else "other",
                                "input" if pl2_ptr == self.pl2_addr else "other"))
            return self.load_result

        def colours(e):
            self.events.append(("colours",))
            return 0

        m.hook(LOAD, load, 2)
        m.hook(COLOURS, colours, 0)

    def run_case(self, case):
        """Write the inputs, call the function and hand back its events."""
        m = self.machine
        self.events.clear()
        dat, pl2 = 0, 0
        self.load_result = case.get("load_ret", 0)
        if case["dat"] is not None:
            dat = m.put(case["dat"] + b"\x00")
        if case["pl2"] is not None:
            pl2 = m.put(case["pl2"] + b"\x00")
        self.dat_addr, self.pl2_addr = dat, pl2
        ret = m.call(FUNC, dat, pl2, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return _u32(ret), list(self.events)


def model(case, mutation=None):
    """The expected (return value, events) pair, per the disassembly."""
    events = []
    use_default = case["dat"] in (0, None) and mutation != "default_not_taken"
    if use_default:
        dat, pl2 = DATA_DIR + b"\\" + ACT1_DAT, DATA_DIR + b"\\" + ACT1_PL2
        if mutation == "act1_paths_swapped":
            dat, pl2 = pl2, dat
        events.append(("load", dat, pl2, "other", "other"))
    else:
        events.append(("load", case["dat"], case["pl2"], "input", "input"))
    if mutation == "load_args_swapped" and case["dat"] not in (0, None):
        last = events[-1]
        events[-1] = ("load", last[2], last[1], last[4], last[3])
    if mutation != "colours_skipped":
        events.append(("colours",))
    want_ret = 0 if mutation == "returns_zero" else 1
    return want_ret, events


FIXED_CASES = [
    {"dat": None, "pl2": None},                                        # the Act 1 default pair
    {"dat": b"D:\\a\\pal.dat", "pl2": b"D:\\a\\pal.pl2"},              # an explicit distinct pair
    {"dat": b"", "pl2": b""},                                          # empty strings: non-null, passed through
    {"dat": b"E:\\b\\pal.dat", "pl2": b"E:\\b\\pal.pl2",
     "load_ret": 1},                                                   # a nonzero loader answer
]


def case_from(fixed, rng):
    if fixed is not None:
        return dict(fixed)
    def text():
        return bytes([rng.randrange(46, 123) for _ in range(rng.randrange(0, 25))])
    dat = None if rng.random() < 0.5 else text()
    pl2 = text()
    return {"dat": dat, "pl2": pl2}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number] if number < len(FIXED_CASES) else None, rng)
        want_ret, want_events = model(case, mutation)
        ret, events = rig.run_case(case)
        problems = []
        if ret != want_ret:
            problems.append(f"return {ret} != expected {want_ret}")
        if events != want_events:
            problems.append(f"events {events} != expected {want_events}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


MUTATIONS = [
    "default_not_taken",      # the null DAT path is passed through instead of formatted
    "act1_paths_swapped",     # the dat and pl2 halves trade places in the default pair
    "load_args_swapped",      # the two stack words reach the loader in the wrong order
    "colours_skipped",        # the emblem colour pass is never run after the load
    "returns_zero",           # the function's constant 1 becomes a 0
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
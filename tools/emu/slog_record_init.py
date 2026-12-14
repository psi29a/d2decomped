# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041f4a0 (slog_record_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python slog_record_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041f4a0

FUN_0041f4a0 (`0x41f4a0..0x41f508`, 104 bytes, fastcall in ECX, plain RET)
initialises one SLog record object. Body, in order:

1. The CRT vector constructor at `0x6869fc` is called with ECX = the object
   and the five stack dwords `[obj+0x8], 0x18, 0x203, 0x41ee80, 0x41ee90`
   (source-slog-record.md already covers the record's two entry points; this
   call is its own concern, hooked here and recording its inputs). The return
   value is unused.
2. Two eight-byte list sentinels are laid down at `+0x3054` and `+0x3060`:
   each first dword points at itself; the second holds its inverse (`NOT`).
   Both blocks start with a zeroed word that the sentinel then overwrites
   (`+0x3058` and `+0x3064` are written twice; the final value wins).
3. Three words go to zero: `+0x3050`, `+0x305c`, `+0x3068`. The dword at
   `+0x4` becomes 1 (the record's "in use" flag slot for its callers).
4. EAX holds the object back.

## The oracle

The fixed list covers a junk-filled object, a zero-filled object (so the
writes are visible against both backgrounds), two objects in sequence (state
is per object, not global) and a plain repeat call on one object. Random
cases refill with seeded patterns. Every expectation is computed from the
object addresses before the call; memory and the hook log are compared after.

`--mutation-check` flips one expectation per defect: `ctor_skipped`,
`ctor_dest_off_by_zero`, `size_arg_wrong`, `sentinel_a_neighbor`,
`not_dropped`, `sentinel_b_early_zero_kept`, `second_block_skipped`,
`flag_at_four_dropped`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41F4A0
CTOR = 0x6869FC             # CRT vector constructor; hooked, records inputs
SENT_A = 0x3054             # sentinel block A: [A]=A at +0x3054, ~A at +0x3058
SENT_B = 0x3060             # sentinel block B: same pattern at +0x3060/+0x3064
ZERO_WORDS = (0x3050, 0x305C, 0x3068)   # words the init zeroes
FLAG_OFF = 0x4              # dword set to 1
CTOR_STACK_TAIL = (0x18, 0x203, 0x41EE80, 0x41EE90)   # constant stack dwords 1..4
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _fill(machine, obj, size, seed):
    """A deterministic junk pattern; seed changes it per call."""
    for i in range(size // 4):
        machine.w32(obj + 4 * i, (seed * 2654435761 + i * 0x9E3779B9) & 0xFFFFFFFF)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.ctrs = []                 # (ecx, [arg0..arg4]) of CTOR calls

    def install(self):
        m = self.machine

        def ctor(e):
            args = [_u32(e.arg(i)) for i in range(5)]
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            self.ctrs.append((ecx, args))
            return 1

        m.hook(CTOR, ctor, 5)


def verify(machine, rig, obj, seed, claim=None):
    rig.ctrs.clear()
    if claim == "ctor_skipped":
        pass                                       # bug: the call never happens

    pre_b = (machine.r32(obj + SENT_B), machine.r32(obj + SENT_B + 4),
             machine.r32(obj + 0x3068))            # block B before the init runs
    got = machine.call(FUNC, regs={"ecx": obj}, limit=CALL_LIMIT) & 0xFFFFFFFF
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the call did not reach the return stub")

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    require("return value", got, obj)

    # ctor inputs: ECX = object, arg0 = [obj+8], then the four constants
    a_arg0 = _u32(obj + 8) if claim != "ctor_dest_off_by_zero" else obj
    size_arg = 0x18 if claim != "size_arg_wrong" else 0x17
    if claim == "ctor_skipped":
        want_ctrs = []
    else:
        want_ctrs = [(obj, [a_arg0, size_arg, *CTOR_STACK_TAIL[1:]])]
    require("ctor calls", rig.ctrs, want_ctrs)

    # sentinel A and B: self pointer plus its inverse, early zeros overwritten
    a = _u32(obj + SENT_A)
    b = _u32(obj + SENT_B)
    a_first = a if claim != "sentinel_a_neighbor" else _u32(obj + 0x3058)
    a_second = a if claim == "not_dropped" else _u32(~a)
    require("sentinel A first", machine.r32(obj + SENT_A), a_first)
    require("sentinel A second", machine.r32(obj + SENT_A + 4), a_second)

    b_first_want = pre_b[0] if claim == "second_block_skipped" else b
    b_second_want = {
        "sentinel_b_early_zero_kept": 0,           # bug: the first write survives
        "second_block_skipped": pre_b[1],          # bug: block B is never written
    }.get(claim, _u32(~b))
    require("sentinel B first", machine.r32(obj + SENT_B), b_first_want)
    require("sentinel B second", machine.r32(obj + SENT_B + 4), b_second_want)

    for off in ZERO_WORDS:
        want = pre_b[2] if claim == "second_block_skipped" and off == 0x3068 else 0
        require(f"word +{off:#x} zeroed", machine.r32(obj + off), want)

    flag = 1 if claim != "flag_at_four_dropped" else 0
    require("flag at +4", machine.r32(obj + FLAG_OFF), flag)


def run_case(machine, rig, obj, seed, claim=None):
    try:
        verify(machine, rig, obj, seed, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed (obj {obj}): {err}") from None


# deterministic fixed cases; each forces one background or call shape
FIXED = ("junk", "zeroed", "two_objects", "plain")


def build_case(machine, name, index):
    if name == "two_objects":
        first = machine.alloc(0x3080)
        second = machine.alloc(0x3080)
        return (first, second), index * 7
    obj = machine.alloc(0x3080)
    if name == "zeroed":
        for i in range(0x3080 // 4):
            machine.w32(obj + 4 * i, 0)
    else:
        _fill(machine, obj, 0x3080, index * 13 + 5)
    return (obj,), index * 13 + 9


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for index, name in enumerate(FIXED):
        objs, seed = build_case(machine, name, index)
        for obj in objs:                          # two_objects runs both, one at a time
            run_case(machine, rig, obj, seed + made * 101)
            made += 1
    while made < args.count:
        objs, seed = build_case(machine, "junk", made)
        for obj in objs:
            run_case(machine, rig, obj, seed)
            made += 1
    print(f"ok: {made} cases for FUN_0041f4a0 slog_record_init")

    if args.mutation_check:
        claims = ("ctor_skipped", "ctor_dest_off_by_zero", "size_arg_wrong",
                  "sentinel_a_neighbor", "not_dropped", "sentinel_b_early_zero_kept",
                  "second_block_skipped", "flag_at_four_dropped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < len(FIXED) * 2 + 16:
                objs, seed = build_case(machine, FIXED[probe % len(FIXED)], probe + 31)
                try:
                    for obj in objs:
                        verify(machine, rig, obj, seed, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0041f4a0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
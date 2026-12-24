# SPDX-License-Identifier: GPL-3.0-or-later
"""The cached wall-clock seconds of game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python wall_clock_seconds.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_00410a80

FUN_00410a80 takes no arguments and ends in a bare `RET` (132 bytes,
0x410a80..0x410b03): `GetTickCount` (the import slot at [0x6cc260]) gives
`now`; `qword_atomic_load_into` (FUN_004107d0) loads the qword at DAT_0x75e878
into the frame, its low half the cached epoch seconds and its high half the
tick when the pair was last baselined. While `now - hi` is at most 30000 the
pair stands and the answer is `floor((now - hi) * 0x10624DD3 / 2^38) + lo`.
Past that the refresh runs: `GetCurrentThread` ([0x6cc24c]), its handle into
`GetThreadPriority` ([0x6cc268]); a priority of 0x7fffffff skips the setter,
otherwise `GetCurrentThread` again and `SetThreadPriority` ([0x6cc264]) with
the handle and that priority; then the time call FUN_006850e6 (pushed 0, the
frame cleans the word) and `GetTickCount` a second time, and
`qword_atomic_store_from` (FUN_004107b0) baselines DAT_0x75e878 to {that
time, that tick}. The answer comes from the pair the entry loaded:
the same scale-plus-base formula on the pair as it stood at entry.

The oracle overwrites the four import slots with hooked scratch stubs answering
scripted per-case values and hooks FUN_006850e6 with 0 stack words (its caller
cleans the pushed word); the two atomic helpers run game.exe's own code. It
presets the cached qword, then checks the call trace with arguments, the
returned EAX, the final contents of the cache qword and the preserved EBX/ESI/
EDI across both paths. `--mutation-check` plants model defects and requires
each to be caught. Checks game.exe only; d2d owns its clock (wall-clock-seconds.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ESP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x410A80
SLOT_TICK = 0x6CC260           # the GetTickCount import slot
SLOT_GCT = 0x6CC24C            # GetCurrentThread
SLOT_GTP = 0x6CC268            # GetThreadPriority
SLOT_STP = 0x6CC264            # SetThreadPriority
TIME_CALL = 0x6850E6           # the time wrapper: one pushed word, its frame cleans it
CACHE = 0x75E878               # the cached pair: lo the epoch seconds, hi the baseline tick
STALE = 0x7530                 # refresh when now - hi goes past this many ticks
C_MAGIC = 0x10624DD3           # the scale of the seconds part
ERROR_PRIO = 0x7FFFFFFF        # the priority answer that skips the setter
HANDLE = 0xC0DE1234            # the scripted GetCurrentThread handle
MASK = 0xFFFFFFFF
EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5
EDI_KEEP = 0xD0D0D0D0


def model(case, mutation=None):
    """(call trace, EAX, the cache pair) the case leaves; the mutation is a defect."""
    lo, hi, now1, now2, prio, t = case
    m = mutation
    delta = (now1 - (lo if m == "half_swap" else hi)) & MASK
    base = hi if m == "half_swap" else lo
    stale = delta >= STALE if m == "stale_threshold_off" else delta > STALE
    trace = [("tick",)]
    pair = (lo, hi)
    if stale:
        trace += [("gct",), ("gtp", HANDLE)]
        if prio != ERROR_PRIO or m == "prio_error_sets_too":
            trace += [("gct",), ("stp", HANDLE, prio)]
        trace.append(("time",))
        pair = (t, now2)
        if m != "refresh_tick_dropped":
            trace.append(("tick",))
    if m == "store_skipped":
        pair = (lo, hi)
    res_delta, res_base = delta, base
    if stale and m == "result_from_new_pair":
        res_delta, res_base = (now1 - now2) & MASK, t
    if m == "base_dropped":
        res_base = 0
    ret = ((((res_delta * C_MAGIC) >> 32) >> 6) + res_base) & MASK
    return trace, ret, pair


MUTATIONS = (
    "stale_threshold_off",
    "result_from_new_pair",
    "prio_error_sets_too",
    "base_dropped",
    "half_swap",
    "store_skipped",
    "refresh_tick_dropped",
)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.now1 = self.now2 = 0
        self.prio = 0
        self.t = 0
        self.trace = []
        self.tick_used = 0
        for slot, attr, nstack in ((SLOT_TICK, "_on_tick", 0), (SLOT_GCT, "_on_gct", 0),
                                   (SLOT_GTP, "_on_gtp", 1), (SLOT_STP, "_on_stp", 2)):
            stub = self.machine.alloc(16)
            self.machine.hook(stub, getattr(self, attr), nstack)
            self.machine.w32(slot, stub)
        self.machine.hook(TIME_CALL, self._on_time, 0)

    def _on_tick(self, e):
        self.trace.append(("tick",))
        self.tick_used += 1
        return self.now1 if self.tick_used == 1 else self.now2

    def _on_gct(self, e):
        self.trace.append(("gct",))
        return HANDLE

    def _on_gtp(self, e):
        self.trace.append(("gtp", e.arg(0)))
        return self.prio

    def _on_stp(self, e):
        self.trace.append(("stp", e.arg(0), e.arg(1)))
        return 1

    def _on_time(self, e):
        self.trace.append(("time",))
        return self.t


def fixed_cases():
    return [
        # (lo, hi, now1, now2, prio, t)
        (0x65001234, 0x02000000, 0x02000100, 0xDEAEBEEF, 1, 0x77777777),      # fresh
        (0x65001234, 0x02000000, 0x02007530, 0xDEAEBEEF, 1, 0x77777777),      # fresh at the boundary
        (0x65001234, 0x02000000, 0x02007531, 0x02010000, 1, 0x65001987),      # stale first tick past
        (0x65001234, 0x02000000, 0x0F000000, 0x0F000001, ERROR_PRIO, 0x65001988),  # stale, priority error
        (0x65001234, 0xF0000000, 0x00000040, 0x00000041, 2, 0x65001989),      # stale across the tick wrap
    ]


def random_case(rng):
    lo = rng.randrange(1, 0x7FFF_FFFF)
    hi = rng.randrange(0x1_0000, 0xFFFF_FFF0)
    edge = rng.choice((STALE - 1, STALE, STALE + 1))
    if rng.random() < 0.5:
        now1 = (hi + edge + rng.randrange(-2, 3)) & MASK
    else:
        now1 = rng.randrange(0x1_0000)
    prio = rng.choice((0, 1, 2, 4, MASK - 1, ERROR_PRIO))
    now2 = (now1 + rng.randrange(1, 0x1000)) & MASK
    t = (lo + rng.randrange(1, 0x1_0000)) & MASK
    return (lo, hi, now1, now2, prio, t)


def describe(case):
    lo, hi, now1, now2, prio, t = case
    return (f"lo={lo:#x} hi={hi:#x} now={now1:#x}/{now2:#x} "
            f"prio={prio:#x} t={t:#x}")


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(random_case(rng))
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        lo, hi, now1, now2, prio, t = case
        rig.now1, rig.now2, rig.prio, rig.t = now1, now2, prio, t
        rig.tick_used = 0
        rig.trace = []
        rig.machine.w32(CACHE, lo)
        rig.machine.w32(CACHE + 4, hi)
        got_ret = rig.machine.call(FUNC, regs={"ebx": EBX_KEEP, "esi": ESI_KEEP,
                                               "edi": EDI_KEEP}, limit=100_000)
        want_trace, want_ret, want_pair = model(case, mutation)
        desc = f"case {number} {describe(case)}"
        if rig.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return f"{desc}: the call did not return"
        if tuple(rig.trace) != tuple(want_trace):
            return f"{desc}: calls {rig.trace!r}, model says {tuple(want_trace)!r}"[:400]
        if got_ret != want_ret:
            return f"{desc}: EAX {got_ret:#x}, model says {want_ret:#x}"
        got_pair = (rig.machine.r32(CACHE), rig.machine.r32(CACHE + 4))
        if got_pair != want_pair:
            return (f"{desc}: the cache holds ({got_pair[0]:#x}, {got_pair[1]:#x}), "
                    f"model says ({want_pair[0]:#x}, {want_pair[1]:#x})")
        for reg, name, keep in ((UC_X86_REG_EBX, "ebx", EBX_KEEP),
                                (UC_X86_REG_ESI, "esi", ESI_KEEP),
                                (UC_X86_REG_EDI, "edi", EDI_KEEP)):
            got = rig.machine.mu.reg_read(reg) & MASK
            if got != keep:
                return f"{desc}: the call left {name} at {got:#x}, want {keep:#x}"
        sp = rig.machine.mu.reg_read(UC_X86_REG_ESP)
        if sp != entry_sp:
            return f"{desc}: ESP {sp:#x}, the bare RET wants {entry_sp:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {5 + args.count} cases of the cached wall-clock seconds")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
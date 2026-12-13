# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005aeb60 (an approach step gated by a record roll and a range limit) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python strike_approach_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005aeb60

`FUN_005aeb60` (0x5aeb60..0x5aec9e) is a dispatch-table handler — its one static reference is the
data xref at 0x73c794, among the srvdofunc-family handlers in missiles.md. Param1 arrives in ECX,
param2 (the mover's record) in EDX; param1 is not dereferenced here, it only travels to the
callees. The function ends with an epilogue that restores ESP from EBP.

The gate: param2 must be non-null, [param2+4] signed >= 0 and strictly below the count at
[[DAT_00744304]+0xb6c]; the entry pointer is [[DAT_00744304]+0xb64] + idx*0x1a4 and must be
non-zero. Any failure returns 2 without calling anything.

The body, with each callee hooked so the flow is deterministic:

- target = FUN_00553540(param1, param2). The first call site pushes a third word (EDI) above the
  two arguments; the callee's `ret 8` ignores it and this function's frame epilogue restores ESP.
  FUN_00552fd0 runs right after with EDX = param2; when the first target is null its result
  replaces it and FUN_00553540 is called once more on that (the fallback goes in the second stack
  slot, so the recorded call tuple carries it). A still-null target skips straight to the final
  call.
- roll: [entry+0x38] when signed > 0 else 5; the value from FUN_0064a380(param2) must divide by
  it with zero remainder (truncating, signed) or the flow ends at the final call.
- range: FUN_006416d0(param2, target) signed <= [entry+0x3c] or the flow ends at the final call.
- coordinates from FUN_0045adf0 / FUN_0045ae20 (the x / y getters), called in order for param2
  then for the target; step = [entry+0x40] when signed >= 1 else 1. The x delta is +step / -step
  / 0 by comparing target.x with mover.x, likewise for y. Mover's coordinates are fetched once
  more at the tail (y then x) and the deltas are added to those fresh values before the move
  calls.
- FUN_00648ad0(route, mover.x + xdelta, mover.y + ydelta) with route = [param2+0x2c], then
  d2d_internal_move_route(route, param2, 0), then FUN_005ae1f0(param1, param2) — the srvdofunc-1
  frame step of missiles.md — whose result is the return value. Early gates return 2.

The oracle compares the recorded call tuples (in order, with their stack words or ECX/EDX for the
register calls) plus the final EAX against a Python simulation that consumes the same per-hook
return queues; any control-flow divergence exhausts a queue or mismatches a tuple. Five mutants
are claimed: a range gate that also exits on equality, a roll gate that ignores the remainder, an
index test that rejects zero as well, a flipped x-axis sign and a y-axis that negates on equality —
each caught against the real run on the default sweep.
"""
import argparse
import hashlib
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_EAX

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5AEB60

T3540, FD0, ROLL_H, DIST, GX, GY, RSET, MOVE, FRAME = (
    0x553540, 0x552FD0, 0x64A380, 0x6416D0, 0x45ADF0, 0x45AE20, 0x648AD0, 0x649970, 0x5AE1F0,
)

GLOB_SLOT = 0x744304           # DAT_00744304: the dword T346 dereferences for its table


class CaseFailure(Exception):
    pass


def s32(v):
    return v - (1 << 32) if v >= (1 << 31) else v


def trunc_mod(a, m):
    """x86 IDIV remainder semantics: the quotient truncates toward zero."""
    q = abs(a) // m
    if a < 0:
        q = -q
    return a - q * m


def simulate(case, mutation=None):
    """Expected (trace, eax). Queues in `case` feed both sides in call order."""
    trace = []
    queues = {k: list(v) for k, v in case["q"].items()}   # private copy; sweeps stay independent

    def pop(name):
        q = queues[name]
        if not q:
            raise CaseFailure(f"{name} queue exhausted (flow diverged)")
        return q.pop(0)

    p1, idx = case["p1"], case["idx"]
    e38, e3c = case["e38"], case["e3c"]
    p2 = case["p2_real"]

    def tail():
        trace.append(("frame", p1, p2))
        return s32(pop("frame"))

    if mutation == "idx_nonpos_exit" and idx <= 0:   # planted: zero rejected too
        return [], 2
    if case["p2"] is None or idx < 0 or idx >= case["count"]:
        return [], 2
    if case.get("entry_zero"):                       # base + idx*0x1a4 == 0
        return [], 2

    trace.append(("t3540", p1, p2))
    target = pop("t3540")
    trace.append(("fd0", p2))                        # runs on each path
    alt = pop("fd0")
    if target is None:
        if alt is None:
            return trace, tail()
        trace.append(("t3540", p1, alt))             # second site passes the fallback
        target = pop("t3540")
        if target is None:
            return trace, tail()

    mod = e38 if s32(e38) > 0 else 5
    trace.append(("roll", p2))
    rollv = pop("roll")
    if mutation != "roll_gate_always_pass" and trunc_mod(s32(rollv), mod) != 0:
        return trace, tail()

    trace.append(("dist", p2, target))
    d = s32(pop("dist"))
    exit_now = d >= s32(e3c) if mutation == "range_ge_exit" else d > s32(e3c)
    if exit_now:
        return trace, tail()

    step = case["step"] if s32(case["step"]) >= 1 else 1
    trace.append(("gx", p2)); ax = pop("gx")
    trace.append(("gy", p2)); ay = pop("gy")
    trace.append(("gx", target)); bx = pop("gx")
    trace.append(("gy", target)); by = pop("gy")
    xa, xb = s32(ax), s32(bx)
    ya, yb = s32(ay), s32(by)
    if mutation == "x_sign_flip":                    # planted: swap the x comparison result
        xd = -step if xb > xa else (step if xb < xa else 0)
    else:
        xd = step if xb > xa else (-step if xb < xa else 0)
    if mutation == "y_equal_negate" and yb == ya:   # planted: equality also negates
        yd = -step
    else:
        yd = step if yb > ya else (-step if yb < ya else 0)

    trace.append(("gy", p2)); ay2 = pop("gy")        # mover's y again at the tail
    trace.append(("gx", p2)); ax2 = pop("gx")        # then mover's x; deltas use these
    vx = (ax2 + xd) & 0xFFFFFFFF
    vy = (ay2 + yd) & 0xFFFFFFFF
    trace.append(("rset", case["route"], vx, vy))
    trace.append(("move", case["route"], p2, 0))
    return trace, tail()


NAMES = ("t3540", "fd0", "roll", "dist", "gx", "gy", "frame")


def make_cases(count):
    def base_q():
        return {n: [] for n in NAMES}

    def mk(p1=0x1234, p2=0x2000, route=0x3000, idx=0, count=4, e38=7, e3c=50, step=2,
           target=0x2100, alt=None, entry_zero=False, bx=None, by=None, rollv=None):
        """A case that walks through to the tail; `alt` makes the first lookup miss."""
        ax, ay = 10, 20
        bx = ax + 5 if bx is None else bx
        by = ay + 3 if by is None else by
        mod = e38 if s32(e38) > 0 else 5
        q = base_q()
        if alt is None:                              # target found first; fd0 unused
            q["t3540"] = [target]
            q["fd0"] = [0xBEEF]
        else:                                        # first lookup misses, fallback flows in
            q["t3540"] = [None, target]
            q["fd0"] = [alt]
        q["roll"] = [rollv if rollv is not None else 3 * mod]
        q["dist"] = [4]                              # comfortably inside unless a case says so
        q["gx"] = [ax, bx, ax]
        q["gy"] = [ay, by, ay]
        q["frame"] = [0x9999]
        return {"p1": p1, "p2": p2, "route": route, "idx": idx, "count": count,
                "e38": e38, "e3c": e3c, "step": step, "q": q}

    cases = []
    null_mover = {"p1": 0x1234, "p2": None, "idx": 0, "count": 4, "e38": 7, "e3c": 50,
                  "step": 2, "route": 0, "q": base_q()}
    cases.append(null_mover)                                          # null mover record
    cases.append(mk(idx=-1))                                         # negative index
    cases.append(mk(idx=9, count=4))                                 # index past count
    cases.append(mk(entry_zero=True))                                # zero entry pointer

    c = mk()                                                         # target found first
    cases.append(c)

    c = mk(alt=0x2100)                                               # fallback record flows in
    c["q"]["t3540"] = [None, 0x2300]                                 # and the retry hits
    cases.append(c)

    c = mk(target=None, alt=0x2100)                                  # retry returns null
    cases.append(c)                                                  # -> tail, no roll/dist

    c = mk(target=None)                                              # fallback result itself null
    c["q"]["t3540"] = [None]                                         # (no second t3540 call)
    c["q"]["fd0"] = [None]
    cases.append(c)

    cases.append(mk(rollv=3))                                        # roll remainder != 0
    cases.append(mk(e38=-2, rollv=3))                                # negative divisor -> 5; fails
    cases.append(mk(e38=-2, rollv=0))                                # ... divides by the 5

    c = mk(e3c=9); c["q"]["dist"] = [10]                             # one over the limit
    cases.append(c)
    c = mk(e3c=9); c["q"]["dist"] = [9]                              # exactly at the limit
    cases.append(c)
    c = mk(e3c=-5, rollv=0); c["q"]["dist"] = [-10]                  # signed inside a negative limit
    cases.append(c)

    cases.append(mk(step=0))                                         # step clamps to 1
    cases.append(mk(step=-4))                                        # negative step clamps
    cases.append(mk(bx=5, by=25))                                    # target left of, above mover
    cases.append(mk(bx=10, by=20))                                   # equal coordinates: no delta

    fixed_count = len(cases)                    # the hand cases always run, even at --count 1
    while len(cases) < max(count, fixed_count):
        n = len(cases)
        e38 = [7, -2, 0, 40][n % 4]
        cases.append(mk(idx=n % 3, bx=10 + (n % 7) - 3, by=20 + (n % 5) - 2,
                        e38=e38, step=(n % 5) - 1))
    return cases[:max(count, fixed_count)]


class Rig:
    NSTACK = {"t3540": 2, "fd0": 0, "roll": 1, "dist": 2, "gx": 0, "gy": 0,
              "rset": 3, "move": 3, "frame": 0}

    def __init__(self, exe):
        self.m = emu.Emu(exe)
        self.trace = []
        self.q = {}
        for addr, name in ((T3540, "t3540"), (FD0, "fd0"), (ROLL_H, "roll"), (DIST, "dist"),
                           (GX, "gx"), (GY, "gy"), (RSET, "rset"), (MOVE, "move"),
                           (FRAME, "frame")):
            self.m.hook(addr, getattr(self, f"on_{name}"), Rig.NSTACK[name])

    def _ret(self, name):
        q = self.q[name]
        if not q:
            raise CaseFailure(f"{name} hook called but no return queued")
        v = q.pop(0)
        return 0 if v is None else v & 0xFFFFFFFF   # a null answer reaches the callee as EAX 0

    def on_t3540(self, e):
        self.trace.append(("t3540", e.arg(0), e.arg(1)))
        return self._ret("t3540")

    def on_fd0(self, e):
        self.trace.append(("fd0", e.mu.reg_read(UC_X86_REG_EDX)))
        return self._ret("fd0")

    def on_roll(self, e):
        self.trace.append(("roll", e.arg(0)))
        return self._ret("roll")

    def on_dist(self, e):
        self.trace.append(("dist", e.arg(0), e.arg(1)))
        return self._ret("dist")

    def on_gx(self, e):
        self.trace.append(("gx", e.mu.reg_read(UC_X86_REG_ECX)))
        return self._ret("gx")

    def on_gy(self, e):
        self.trace.append(("gy", e.mu.reg_read(UC_X86_REG_ECX)))
        return self._ret("gy")

    def on_rset(self, e):
        self.trace.append(("rset", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_move(self, e):
        self.trace.append(("move", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_frame(self, e):
        self.trace.append(("frame", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self._ret("frame")

    def run(self, case):
        m = self.m
        self.trace = []
        self.q = {k: list(v) for k, v in case["q"].items()}
        table = m.alloc(0xC00)                       # zero-filled; +0xb64/+0xb6c written below
        entbase = 0
        if not case.get("entry_zero"):
            entbase = m.alloc(0x1A4 * (max(case["count"], 1) + 1))
            off = case["idx"] * 0x1A4 if 0 <= case["idx"] < case["count"] else 0
            m.w32(entbase + off + 0x38, case["e38"])
            m.w32(entbase + off + 0x3C, case["e3c"])
            m.w32(entbase + off + 0x40, case["step"])
        m.w32(table + 0xB64, entbase)
        m.w32(table + 0xB6C, case["count"])
        m.w32(GLOB_SLOT, table)
        p2 = 0
        if case["p2"] is not None:
            unit = m.alloc(0x60)
            m.w32(unit + 4, case["idx"])
            m.w32(unit + 0x2C, case["route"])
            p2 = unit
        case["p2_real"] = p2                         # the simulation records this pointer too
        m.call(FUNC, ecx=case["p1"], edx=p2)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("did not return cleanly")
        return list(self.trace), s32(m.mu.reg_read(UC_X86_REG_EAX))


def check(rig, case, mutation=None):
    # run first so the simulation can record the same unit pointer in its tuples
    got_trace, got_ret = rig.run(case)
    want_trace, want_ret = simulate(case, mutation=mutation)
    problems = []
    if len(got_trace) != len(want_trace):
        problems.append(f"trace length {len(got_trace)} != {len(want_trace)}")
    for i, (g, w) in enumerate(zip(got_trace, want_trace, strict=False)):
        if g != w:
            problems.append(f"call {i}: {g!r} != {w!r}")
    if got_ret != want_ret:
        problems.append(f"eax: {got_ret:#x} != {want_ret:#x}")
    if problems:
        raise CaseFailure(f"case idx={case['idx']} e3c={case['e3c']}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        import os
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    cases = make_cases(args.count)
    for case in cases:
        check(rig, case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} strike_approach_gate")

    if args.mutation_check:
        mutants = [
            ("range gate exits on equality too", "range_ge_exit"),
            ("roll gate ignores the remainder", "roll_gate_always_pass"),
            ("index test rejects zero as well", "idx_nonpos_exit"),
            ("flips the x-axis sign", "x_sign_flip"),
            ("negates the y delta on equal coordinates", "y_equal_negate"),
        ]
        for name, mutation in mutants:
            caught = False
            for case in cases:
                try:
                    check(rig, case, mutation=mutation)
                except CaseFailure as err:
                    print(f"mutant {name}: caught - {err}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {name} was not caught on any case")
        print("mutants ok")


if __name__ == "__main__":
    main()
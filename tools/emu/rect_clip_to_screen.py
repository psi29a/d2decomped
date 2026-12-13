# SPDX-License-Identifier: GPL-3.0-or-later
"""Clip a rectangle to the screen and say whether it stays visible.

Run: uv run python rect_clip_to_screen.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00511e80 006c8380

`FUN_00511e80` (0x511e80..0x511fac, `RET 0x8`) is a four-register helper: EAX the
rectangle, EDX the object the four edge getters read, ECX the incoming x origin, and
two stack words (the y origin, then the output pointer). It clips the rectangle
against the two screen bounds at [0x7c9138]/[0x7c913c], folds in the origin plus the
four getter answers, and either returns 1 with the output untouched (the rectangle
misses the screen) or writes four clipped coordinates and returns 0. The only CRT
contact in its body is the fatal `CALL 0x681e09` that runs when the computed last
coordinate is not positive — a post-computation invariant, not an input guard.

`FUN_006c8380` (0x6c8380..0x6c84ac) is the same routine emitted a second time: its
301 bytes differ from 0x511e80's only in the twenty bytes of the five `CALL rel32`
fields and the two pushed line numbers (0xab against 0xd1), which this oracle asserts
by comparing the two byte ranges. Both addresses share one model here, and each case
also fails when the abort arm is entered: the trap hook on 0x681e09 records the hit
instead of running the CRT exit, so "the abort arm is never reached" is checked, not
assumed.

The four callees are game-code getters that each return one dword of the object they
are handed (`[obj+4]`, `[obj+8]`, `[obj+0xc]`, `[obj+0x10]`). They run as recording
stand-ins, which is what makes the call order and the object argument observable.
No d2d counterpart is claimed: this is a game-side draw helper, and the doc names it
for what it does.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x511E80
FUNC_DUP = 0x6C8380
DUMP_LEN = 301

GET_EDGE = (0x6018C0, 0x6018F0, 0x601920, 0x601950)   # [obj+4], +8, +0xc, +0x10
CRT_EXIT = 0x681E09                                   # d2d_crt_exit wrapper, fatal arm
SCREEN_W = 0x7C9138                                   # the x bound, read at 0x511e99
SCREEN_H = 0x7C913C                                   # the y bound, read at 0x511f02

OUT_SIZE = 0x10
FILL = 0xCD
M32 = 0xFFFFFFFF

# Byte positions that differ between the two bodies: the operand bytes of the
# five CALL rel32 fields (0x12, 0x1b, 0x51, 0x9b, 0x111), the two moved CALLs on
# the fatal arm (0xfc and 0x107), and the one byte of the pushed line number
# (0xf6: PUSH 0xab at 0x511f75 against PUSH 0xd1 at 0x6c8475). Every other byte
# of the 301 is identical, which is the twin claim this oracle starts from.
TWIN_DIFF = {0x12, 0x13, 0x14, 0x1B, 0x1C, 0x1D, 0x51, 0x52, 0x53,
             0x9B, 0x9C, 0x9D, 0xF6, 0xFC, 0xFD, 0x107, 0x108,
             0x111, 0x112, 0x113}


def s32(x):
    x &= M32
    return x - 0x100000000 if x & 0x80000000 else x


def u32(x):
    return x & M32


class Case:
    """One case's inputs; the planted memory and the model read the same object."""

    def __init__(self, x0, y0, x1, y1, f, base, arg, screen):
        self.rect = (x0, y0, x1, y1)      # [rect]: x0, x1, y0, y1 as stored
        self.f = f                        # the four getter answers, in call order
        self.base = base                  # ECX: the incoming x origin
        self.arg = arg                    # [esp+8]: the y origin
        self.screen = screen              # (width bound, height bound)


def mk(x0, y0, x1, y1, f=(10, 2, 3, 4), base=20, arg=0, screen=(640, 480)):
    return Case(x0, y0, x1, y1, f, base, arg, screen)


# Fixed cases: one per branch shape, each also the forcing case of one mutant below.
FIXED = {
    "inside": mk(10, 20, 110, 120),
    "left_out": mk(-50, 20, 110, 120),
    "right_clip": mk(10, 20, 700, 120),
    "top_out": mk(10, -5, 110, 120),
    "bottom_clip": mk(10, 20, 110, 500),
    "bottom_span": mk(10, 20, 110, 480, f=(10, 490, 3, 4), base=500),
    "x_eq": mk(10, 20, 110, 120, f=(10, 2, 3, 4), base=20, arg=107),
    "h_below_y0": mk(10, 20, 110, 120, f=(10, 20, 3, 4)),
    "fail_x0": mk(200, 20, 100, 120),
    "fail_x_off": mk(10, 20, 110, 120, arg=110),
    "fail_x_sum": mk(10, 20, 110, 120, f=(0, 2, 3, 4)),
    "fail_y0": mk(10, 200, 110, 100),
    "fail_y_span": mk(10, 20, 110, 60, f=(10, 1, 3, 4), base=100),
    "fail_y_below": mk(10, 20, 110, 120, base=0),
    "y0_neg_below": mk(10, -30, 110, 120, base=-20),
}

SHAPES = list(FIXED)
SHAPE_FOR_MUTATION = {
    "x0_not_clamped": "left_out",
    "screen_bound_is_max": "right_clip",
    "off_bound_is_strict": "x_eq",
    "f3_f4_swapped": "h_below_y0",
    "bottom_span_drops_minus_one": "bottom_span",
    "out3_first_arm_uses_e": "inside",
    "out3_second_arm_drops_plus_one": "h_below_y0",
    "out_x_swapped": "inside",
    "fail_returns_zero": "fail_x0",
    "y0_not_clamped": "y0_neg_below",
}


def make_case(rng):
    """A random shape: mostly successful, with the bounds straddled on both sides."""
    x0, y0 = rng.randrange(-80, 300), rng.randrange(-80, 300)
    x1, y1 = x0 + rng.randrange(1, 200), y0 + rng.randrange(1, 200)
    f = (rng.randrange(0, 60), rng.randrange(1, 80), rng.randrange(0, 40),
         rng.randrange(-40, 40))
    base, arg = rng.randrange(-40, 260), rng.randrange(-40, 260)
    screen = (rng.choice([320, 640, 800]), rng.choice([200, 480, 600]))
    return Case(x0, y0, x1, y1, f, base, arg, screen)


class Model:
    """FUN_00511e80's own logic, branch by branch against the disassembly."""

    def __init__(self, mutation=None):
        self.m = mutation

    def _miss(self, trace):
        """The shared miss exit (0x511f9f): EAX 1 and no output write."""
        return (0 if self.m == "fail_returns_zero" else 1), None, trace

    def expected(self, case):
        m = self.m
        x0, y0, x1, y1 = case.rect
        f1, f2, f3, f4 = case.f
        gw, gh = case.screen
        trace = [("edge", 0, u32(f1)), ("edge", 1, u32(f2))]     # 0x511e90, 0x511e99
        # 0x511ea9..0x511eb3: EDX = max(x0, 0) through SETLE/SUB 1/AND
        lo_x = x0 if x0 > 0 else 0
        if m == "x0_not_clamped":
            lo_x = x0
        # 0x511eb5..0x511ec2: hi_x = min(x1, screen width), a signed JL
        hi_x = x1 if x1 < gw else gw
        if m == "screen_bound_is_max":
            hi_x = x1 if x1 > gw else gw
        if lo_x > hi_x:                           # 0x511ec5 JG -> 0x511f9f
            return self._miss(trace)
        trace.append(("edge", 2, u32(f3)))        # 0x511ecf
        span_x = case.arg + (f4 if m == "f3_f4_swapped" else f3)
        hi_ok = span_x > hi_x if m == "off_bound_is_strict" else span_x >= hi_x
        if hi_ok:                                 # 0x511ed9 JGE -> 0x511f9f
            return self._miss(trace)
        left = f1 + span_x                        # 0x511ee2..0x511ee5
        if left < lo_x:                           # 0x511ee7 JL -> 0x511f9f
            return self._miss(trace)
        lo_y = max(y0, 0) if m != "y0_not_clamped" else y0
        hi_y = y1 if y1 < gh else gh
        if lo_y > hi_y:                           # 0x511f12 JG -> 0x511f9f
            return self._miss(trace)
        trace.append(("edge", 3, u32(f4)))        # 0x511f19
        top = case.base + (f3 if m == "f3_f4_swapped" else f4)   # 0x511f1e ADD EDI,EAX
        if top < lo_y:                            # 0x511f20 JL -> 0x511f9f
            return self._miss(trace)
        span_y = top - f2                         # 0x511f2a SUB ECX,EDX
        if span_y > hi_y:                         # 0x511f2c JG -> 0x511f9f
            return self._miss(trace)
        low = 0 if top <= hi_y else top - hi_y - 1   # 0x511f40..0x511f52
        if m == "bottom_span_drops_minus_one" and top > hi_y:
            low = top - hi_y
        if span_y >= lo_y:                        # 0x511f58 JL -> second arm
            last = f2 - low if m != "out3_first_arm_uses_e" else top - low
        else:
            last = top - low - lo_y + 1
            if m == "out3_second_arm_drops_plus_one":
                last = top - low - lo_y
        if last <= 0:                             # 0x511f6f CMP/JG; else the CRT exit
            return "fatal", None, trace
        out = [lo_x, hi_x, low, last]
        if m == "out_x_swapped":
            out[0], out[1] = out[1], out[0]
        return 0, tuple(s32(v) for v in out), trace


class Rig:
    """Runs one case on game.exe with the four getters and the exit trap hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.obj = self.machine.alloc(0x20)
        self.rect = self.machine.alloc(0x20)
        self.out = self.machine.alloc(OUT_SIZE)
        for slot, addr in enumerate(GET_EDGE):
            self.machine.hook(addr, lambda e, i=slot: self.on_edge(e, i), 1)
        self.machine.hook(CRT_EXIT, self.on_crt_exit, 1)
        self.case = None
        self.trace = []
        self.exit_hits = 0

    def on_edge(self, e, index):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        arg = self.machine.r32(sp + 4)            # the stdcall word the getter pops
        if arg != self.obj:
            raise CaseFailure(f"edge getter {index} got {arg:#x}, not the object")
        self.trace.append(("edge", index, u32(self.case.f[index])))
        return self.case.f[index]

    def on_crt_exit(self, e):
        self.exit_hits += 1                       # never expected: the claim checks it
        return 0

    def plant(self, case):
        x0, y0, x1, y1 = case.rect
        for off, v in enumerate((x0, x1, y0, y1)):
            self.machine.w32(self.rect + 4 * off, v)
        for off, v in enumerate(case.f):
            self.machine.w32(self.obj + 4 + 4 * off, v)
        self.machine.w32(SCREEN_W, case.screen[0])
        self.machine.w32(SCREEN_H, case.screen[1])
        self.mu.mem_write(self.out, bytes([FILL]) * OUT_SIZE)

    def run(self, case, func=FUNC):
        self.case = case
        self.trace = []
        self.exit_hits = 0
        self.plant(case)
        self.machine.call(func, case.arg, self.out, ecx=case.base, edx=self.obj,
                          regs={"eax": self.rect}, limit=200_000)
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{func:#x}: did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"{func:#x}: stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        if self.exit_hits:
            raise CaseFailure(f"{func:#x}: the abort arm ran {self.exit_hits} time(s)")
        eax = mu.reg_read(UC_X86_REG_EAX)
        raw = self.mu.mem_read(self.out, OUT_SIZE)
        got = None
        if raw != bytes([FILL]) * OUT_SIZE:
            got = tuple(struct.unpack("<4i", raw))
        return eax, got, list(self.trace)


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None, func=FUNC):
    ret, out, trace = rig.run(case, func)
    want_ret, want_out, want_trace = Model(mutation).expected(case)
    if want_ret == "fatal":
        raise CaseFailure("the model's own case walks into the fatal arm")
    if ret != want_ret or out != want_out or trace != want_trace:
        raise CaseFailure(
            f"{func:#x} rect {case.rect} f {case.f} base {case.base:#x} arg {case.arg:#x}: "
            f"got ({ret}, {out}, {trace}) want ({want_ret}, {want_out}, {want_trace})")


def bytes_for(exe, addr, n):
    """The file bytes at a virtual address, from the PE headers (no Ghidra here)."""
    import pefile

    pe = pefile.PE(str(exe), fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    data = pe.get_memory_mapped_image()
    off = addr - base
    return bytes(data[off:off + n])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    body_a = bytes_for(exe, FUNC, DUMP_LEN)
    body_b = bytes_for(exe, FUNC_DUP, DUMP_LEN)
    diff = {i for i in range(DUMP_LEN) if body_a[i] != body_b[i]}
    if diff != TWIN_DIFF:
        raise SystemExit(f"the two bodies are not the same routine: diff at "
                         f"{sorted(hex(i) for i in diff ^ TWIN_DIFF)}")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    for name in SHAPES:                             # the fixed cases always run
        check_case(rig, FIXED[name], func=FUNC)
        check_case(rig, FIXED[name], func=FUNC_DUP)
    for _ in range(max(0, args.count - len(SHAPES))):
        case = make_case(rng)
        check_case(rig, case, func=FUNC)
        check_case(rig, case, func=FUNC_DUP)
    print(f"ok: {max(args.count, len(SHAPES))} cases for FUN_{FUNC:08x} rect_clip_to_screen "
          f"and its twin FUN_{FUNC_DUP:08x}")

    if args.mutation_check:
        mutants = [
            ("clamps x0 with the sign bit kept", "x0_not_clamped"),
            ("takes the far screen bound instead of the near one", "screen_bound_is_max"),
            ("needs the x origin strictly past the edge", "off_bound_is_strict"),
            ("adds the two getter answers in swapped places", "f3_f4_swapped"),
            ("computes the below-screen span without the -1", "bottom_span_drops_minus_one"),
            ("uses the y origin where the first arm uses the getter", "out3_first_arm_uses_e"),
            ("drops the +1 on the second arm's last coordinate",
             "out3_second_arm_drops_plus_one"),
            ("writes the two x coordinates swapped", "out_x_swapped"),
            ("returns 0 on the miss path", "fail_returns_zero"),
            ("clamps y0 with the sign bit kept", "y0_not_clamped"),
        ]
        for name, mutation in mutants:
            case = FIXED[SHAPE_FOR_MUTATION[mutation]]
            for func in (FUNC, FUNC_DUP):
                try:
                    check_case(rig, case, mutation, func)
                except CaseFailure as err:
                    print(f"mutant {name}: caught — {err}")
                else:
                    raise CaseFailure(f"mutant {name} was not caught at {func:#x}")
        print("mutants ok")


if __name__ == "__main__":
    main()

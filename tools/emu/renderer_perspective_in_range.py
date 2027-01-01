# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004f66e0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python renderer_perspective_in_range.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f66e0

`FUN_004f66e0` (`renderer_perspective_in_range`, 0x4f66e0..0x4f675f, 128 bytes,
`RET 8`, the callee cleaning its two stack arguments):

    PUSH EBP ; MOV EBP,ESP
    MOV EAX,[0x007c8cb0]                    ; the driver mode
    CMP EAX,4 / 5 / 7 / 6 ; JZ ok           ; 3D drivers only
      PUSH 0x74 ; CALL 0x00408090           ; assert_caller_address (cdecl)
      PUSH EAX ; PUSH 0x6cc837 ; CALL 0x00408a60   ; the fatal report (cdecl)
      ADD ESP,0xc ; PUSH -0x1 ; CALL 0x00681e09    ; the exit, which does not return
    ok: CMP dword ptr [0x0072da48],0 ; JNZ go     ; perspective on
      PUSH 0x75 ; JMP 0x004f66fe                  ; the same trio, line 0x75
    go: MOV EAX,[EBP + 0x8]                 ; arg 1
    SUB EAX,[0x007c977c]                    ; less the centre x
    JNS +2 ; NEG EAX                        ; |difference| (signed; NEG of
                                             ; 0x80000000 stays 0x80000000)
    CMP EAX,0x320000 ; JLE second
      XOR EAX,EAX ; POP EBP ; RET 0x8      ; out of range: 0
    second: MOV EAX,[EBP + 0xc]             ; arg 2
    SUB EAX,[0x007c9778]                    ; less the centre y
    JNS +2 ; NEG EAX
    XOR ECX,ECX ; CMP EAX,0x320000 ; SETLE CL ; MOV EAX,ECX
    POP EBP ; RET 0x8

So the driver mode `DAT_007c8cb0` must be 4, 5, 6 or 7 (the assert lines 0x74
and 0x75 say so through the trio above, and `0x681e09` does not return), and
`DAT_0072da48` (perspective on) must be non-zero. Then arg 1 must lie within
0x320000 of `DAT_007c977c` (the view's centre x, the `+0x60` slot's output,
video-drivers.md) on a signed compare, and the answer is whether arg 2 lies
within 0x320000 of `DAT_007c9778` the same way. The bounds are inclusive, and a
difference of exactly 0x80000000 keeps that value through the NEG, so it reads
as -2^31 signed and passes: a coordinate 2^31 away from the centre is "in
range". XrefsTo: 6 callers, `d2d_merc_label_set` at 0x452d9a, `FUN_00454f30`,
`FUN_00473a70`, `FUN_004c0810`, `FUN_004dc7b0` and the unit draw
`FUN_00471620` (game-calls.tsv, 2026-12-16).

The three helpers are hooked (`machine.hook`, 0 stack words: cdecl, the frame
cleans them). The assert hook records the line and answers 0, which becomes the
fatal report's second argument; the fatal hook records the report string and
that answer; the exit hook records -1 and raises a private exception so the
case ends where the real one does not return.

The observables of a case are the return (or the fatal trio's records), the
four globals after the call (the function writes none of them) and whether it
returned. The fixed cases put both coordinates in range, each out of range,
each exactly at the bound and one past it, on the negative side, at the 0x80000000
difference quirk, with each of the four modes and with modes 0, 3 and 8, and
with perspective off. `--mutation-check` plants one defect at a time in the
model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F66E0
MODE = 0x7C8CB0                   # the driver mode, DAT_007c8cb0
PERSP = 0x72DA48                  # perspective on, DAT_0072da48
CENTRE_X = 0x7C977C               # the view's centre x, DAT_007c977c
CENTRE_Y = 0x7C9778               # the view's centre y, DAT_007c9778
LIMIT = 0x320000                  # the reach, both coordinates
ASSERT = 0x408090                 # assert_caller_address (cdecl), pops 0
FATAL = 0x408A60                  # the fatal report (cdecl), pops 0
EXIT = 0x681E09                   # the exit, which does not return, pops 0
LINE_MODE = 0x74                  # the line the mode assert pushes
LINE_PERSP = 0x75                 # the line the perspective assert pushes
REPORT = 0x6CC837                 # the string the fatal arm pushes
EXIT_CODE = 0xFFFFFFFF            # PUSH -0x1
MODES_3D = (4, 5, 6, 7)           # the driver modes the assert accepts
CALL_LIMIT = 100000


class Exited(Exception):
    """The exit callee does not return: the case ends where the real one does."""


class Rig:
    """One emulator; each case refills the four globals and calls the function."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(ASSERT, self.on_assert, 0)
        self.machine.hook(FATAL, self.on_fatal, 0)
        self.machine.hook(EXIT, self.on_exit, 0)
        self.calls = None

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return 0

    def on_fatal(self, e):
        self.calls.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0)))
        raise Exited()

    def run(self, case):
        """(mode, persp, centre_x, centre_y, arg1, arg2): set the four globals,
        call FUN_004f66e0 with the two stack arguments and return what it did.
        The globals are read here, before the next case touches them again."""
        machine = self.machine
        mode, persp, centre_x, centre_y, arg1, arg2 = case
        machine.w32(MODE, mode)
        machine.w32(PERSP, persp)
        machine.w32(CENTRE_X, centre_x)
        machine.w32(CENTRE_Y, centre_y)
        self.calls = []
        returned = True
        answer = None
        try:
            answer = machine.call(FUNC, arg1, arg2, limit=CALL_LIMIT)
        except Exited:
            returned = False
        return {
            "returned": returned,
            "eax": answer,
            "calls": list(self.calls),
            "globals": (machine.r32(MODE), machine.r32(PERSP),
                        machine.r32(CENTRE_X), machine.r32(CENTRE_Y)),
        }


def fatal_calls(line, exit_code=EXIT_CODE):
    """The trio the assert path runs: the line, the report with the assert's
    answer (0 under the hook), then the exit."""
    return [("assert", line), ("fatal", REPORT, 0), ("exit", exit_code)]


def s32(value):
    """A dword as a signed 32-bit number."""
    return value - 0x100000000 if value >= 0x80000000 else value


def within(arg, centre, mutation):
    """The SUB / JNS / NEG difference and the 0x320000 compare of one axis.
    A difference of 0x80000000 keeps that value through the NEG and reads as
    -2^31 signed, so it passes the bound."""
    diff = (arg - centre) & 0xFFFFFFFF
    if mutation == "abs_dropped":
        return s32(diff) <= LIMIT               # the NEG is skipped
    magnitude = diff if diff < 0x80000000 else (0x100000000 - diff) & 0xFFFFFFFF
    if mutation == "unsigned_bound":
        return magnitude <= LIMIT               # the compare ran unsigned
    signed = s32(magnitude)
    if mutation == "bound_strict":
        return signed < LIMIT                   # JLE read as JL
    if mutation == "bound_plus_one":
        return signed <= LIMIT + 1
    return signed <= LIMIT


def model(case, mutation=None):
    """What FUN_004f66e0 should do, from the disassembly and the case only."""
    mode, persp, centre_x, centre_y, arg1, arg2 = case
    modes = MODES_3D
    if mutation == "mode_set_omits_6":
        modes = (4, 5, 7)
    elif mutation == "mode_set_extra_3":
        modes = (3, 4, 5, 6, 7)
    elif mutation == "mode_check_glide_only":
        modes = (4,)
    if mode not in modes:
        line = LINE_PERSP if mutation == "mode_line_is_75" else LINE_MODE
        code = 0 if mutation == "exit_code_zero" else EXIT_CODE
        return {"returned": False, "eax": None, "calls": fatal_calls(line, code),
                "globals": (mode, persp, centre_x, centre_y)}
    skip = mutation == "persp_check_skipped"
    off = (persp != 0) if mutation == "persp_inverted" else (persp == 0)
    if off and not skip:
        line = LINE_MODE if mutation == "persp_line_is_74" else LINE_PERSP
        code = 0 if mutation == "exit_code_zero" else EXIT_CODE
        return {"returned": False, "eax": None, "calls": fatal_calls(line, code),
                "globals": (mode, persp, centre_x, centre_y)}
    if mutation == "centres_swapped":
        first = within(arg1, centre_y, mutation)
        second = within(arg2, centre_x, mutation)
    else:
        first = within(arg1, centre_x, mutation)
        second = within(arg2, centre_y, mutation)
    if not first:
        answer = 0
    elif mutation == "second_test_dropped":
        answer = 1                              # the SETLE is skipped
    else:
        answer = 1 if second else 0
    if mutation == "return_flipped":
        answer = 1 - answer
    return {"returned": True, "eax": answer, "calls": [],
            "globals": (mode, persp, centre_x, centre_y)}


MUTATIONS = ("mode_set_omits_6", "mode_set_extra_3", "mode_check_glide_only",
             "mode_line_is_75", "persp_check_skipped", "persp_inverted",
             "persp_line_is_74", "bound_strict", "bound_plus_one",
             "centres_swapped", "abs_dropped", "unsigned_bound",
             "second_test_dropped", "return_flipped", "exit_code_zero")

OBSERVABLES = ("returned", "eax", "calls", "globals")


def fixed_cases():
    """Both coordinates in range at each of the four modes, each axis out of
    range on its own, each axis exactly at the bound and one past it, the
    negative side, the 0x80000000 difference quirk on both axes, the centres
    far apart (so a swap shows), a negative difference past the bound, and
    the fatal arms: modes 0, 3 and 8, perspective off at two modes."""
    cx, cy = 0x100000, 0x200000
    cases = [
        (4, 1, cx, cy, cx + 5, cy + 5),
        (5, 0xFFFFFFFF, cx, cy, cx + 5, cy + 5),
        (6, 7, cx, cy, cx + 5, cy + 5),
        (7, 1, cx, cy, cx + 5, cy + 5),
        (4, 1, cx, cy, cx + LIMIT, cy),          # x exactly at the bound
        (4, 1, cx, cy, cx, cy + LIMIT),          # y exactly at the bound
        (4, 1, cx, cy, cx - LIMIT, cy),          # x at the bound, negative side
        (4, 1, cx, cy, cx + LIMIT + 1, cy),      # x one past the bound
        (4, 1, cx, cy, cx, cy + LIMIT + 1),      # y one past the bound
        (4, 1, cx, cy, 0x1000, cy),              # x far below
        (4, 1, cx, cy, cx, 0x1000),              # y far below
        (4, 1, 0x100000, 0x500000, 0x100000 + LIMIT, 0x500000),  # swap shows
        (4, 1, 0x400000, 0x200000, 0x1000, 0x200000),  # x difference past the
        # bound on the negative side (0x3FF000 > 0x320000)
        (4, 1, 0, 0x80000000, 0x80000000, 0),    # both differences are
        # exactly 0x80000000: the NEG quirk, both in range
        (4, 1, 0, 0x80000000, 0x7FFFFFFF, 0x80000001),  # the largest positive
        # signed difference (0x7FFFFFFF, past the bound) against the quirk one
        (3, 1, cx, cy, cx, cy),                  # mode assert, line 0x74
        (0, 1, cx, cy, cx, cy),                  # mode assert
        (8, 1, cx, cy, cx, cy),                  # mode assert
        (0x80000000, 1, cx, cy, cx, cy),         # mode assert, signed extreme
        (4, 0, cx, cy, cx, cy),                  # perspective assert, 0x75
        (7, 0, cx, cy, cx, cy),                  # perspective assert
    ]
    return cases


def random_case(rng):
    """The four modes three times out of four and perspective on as often;
    the arguments at the centre, at the bounds, one past them, far away and at
    the signed extremes."""
    mode = rng.choice(MODES_3D) if rng.randrange(4) else rng.getrandbits(32)
    persp = (rng.getrandbits(32) | 1) if rng.randrange(4) else 0
    centre_x = rng.randrange(0x100000)
    centre_y = rng.randrange(0x100000)

    def coordinate(centre):
        pick = rng.randrange(7)
        if pick == 0:
            return centre
        if pick == 1:
            return (centre + LIMIT + rng.randint(0, 2)) & 0xFFFFFFFF
        if pick == 2:
            return (centre - LIMIT - rng.randint(0, 2)) & 0xFFFFFFFF
        if pick == 3:
            return rng.randrange(0x100000)
        if pick == 4:
            return rng.choice([0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF])
        return (centre + rng.randint(-0x400000, 0x400000)) & 0xFFFFFFFF

    return (mode, persp, centre_x, centre_y, coordinate(centre_x),
            coordinate(centre_y))


def describe(key, got, want):
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if want["returned"] and got["eax"] not in (0, 1):
            return (f"case {number} FUN_{FUNC:08x} answers {got['eax']!r}, "
                    f"which is not 0 or 1")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} renderer_perspective_in_range")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()

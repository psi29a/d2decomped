# SPDX-License-Identifier: GPL-3.0-or-later
"""The room-under-point lookup of game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python room_under_point.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_00465420

FUN_00465420 is the fastcall collision.md reads at its batch-12 section
("Finding the room under a point, near list first"): ECX an x and EDX a y,
a 0x204-byte frame and a plain `RET` (0x9c bytes, 0x465420..0x4654bc). The
x/y pair of zero answers 0 without any lookup. Otherwise, with the client
control unit DAT_0x7a6a70 set, `unit_room` (FUN_00620bb0, ret 4) takes that
unit and its room goes into `FUN_00463740` as a fastcall (ECX the room, EDX
the x, the y on the stack, ret 4); a nonzero answer comes back at once. A
missing control unit or an empty near list falls through to
`FUN_00619da0(act, x, y)` — DAT_0x7a0634 is the client act, three stack
words, ret 0xc — and a nonzero answer comes back too. With neither answer
the formatter FUN_00413a40 (bare `RET`, the caller pops) runs on the buffer
at EBP-0x204 with size 0x200, the format at 0x6d6a60 ("Unable to find room
for unit...") and five values (control unit, the room found so far or 0,
the act, x, y); then the internal-error trio reports line 0x13c and the
process exits -1.

The oracle hooks the four lookups and formatter plus the error trio with
scripted per-case values and presets the two global words. It checks the
call trace with arguments (the fastcall registers included), the returned
EAX — or, past a double miss, the fatal trace ending at exit(-1) through a
FatalAbort — and the preserved EBX/ESI/EDI. `--mutation-check` plants model
defects and requires each to be caught. Checks game.exe only; collision.md
records that d2d has no ported counterpart of this lookup order.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x465420
CTRL_WORD = 0x7A6A70           # the client control unit
ACT_WORD = 0x7A0634            # the client act
UNIT_ROOM = 0x620BB0           # unit_room, ret 4: one pushed word
NEAR_SEARCH = 0x463740         # fastcall (ECX room, EDX x) with the y on the stack, ret 4
ACT_SEARCH = 0x619DA0          # (act, x, y), three stack words, ret 0xc
FMT = 0x413A40                 # (buffer, size, format, five values): bare RET, caller pops
LINE_CALL = 0x408090           # line in, site answer out; the frame cleans the words
REPORT = 0x408A60              # (text, site) reporter, same cleanup
EXIT_THUNK = 0x681E09          # exit(code)
FMT_TEXT = 0x6D6A60            # "Unable to find room for unit...  hControlUnit:%8x ..."
LINE_ID = 0x13C
EMPTY_TEXT = 0x6CC837
BUF_SIZE = 0x200
# The formatter's buffer is EBP - 0x204; the frame puts EBP four bytes under
# the point machine.call leaves the entry ESP, minus the RET word it plants.
BUF = emu.STACK + emu.STACK_SIZE - 0x1000 - 8 - 0x204
MASK = 0xFFFFFFFF
EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5
EDI_KEEP = 0xD0D0D0D0


class FatalAbort(Exception):
    pass


def model(case, mutation=None):
    """(call trace, EAX or None on the fatal path); the mutation is a defect."""
    ctrl, act, x, y, room, near_ret, act_ret, site = case
    m = mutation
    null = x == 0 if m == "null_gate_off" else (x == 0 and y == 0)
    if null:
        return [], 0
    trace = []
    found_room = 0
    if ctrl:
        trace.append(("unit_room", (ctrl,)))
        found_room = room
        trace.append(("near_search", (room, x, y)))
        if near_ret and m != "near_hit_not_returned":
            return trace, near_ret
    trace.append(("act_search", (x, y, act) if m == "act_args_swapped" else (act, x, y)))
    if act_ret:
        return trace, act_ret
    size = 0x1FF if m == "fmt_size_wrong" else BUF_SIZE
    room_arg = found_room if m != "room_arg_zero" else 0
    trace.append(("fmt", (BUF, size, FMT_TEXT, ctrl, room_arg, act, x, y)))
    trace.append(("line", ((0x13D if m == "line_wrong" else LINE_ID),)))
    trace.append(("report", (EMPTY_TEXT, site)))
    trace.append(("exit", ((-2 if m == "exit_code_wrong" else -1),)))
    return trace, None


MUTATIONS = (
    "null_gate_off",
    "near_hit_not_returned",
    "act_args_swapped",
    "room_arg_zero",
    "fmt_size_wrong",
    "line_wrong",
    "exit_code_wrong",
)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.room = 0
        self.near_ret = 0
        self.act_ret = 0
        self.site = 0
        self.trace = []
        for addr, nstack in ((UNIT_ROOM, 1), (NEAR_SEARCH, 1), (ACT_SEARCH, 3),
                             (FMT, 0), (LINE_CALL, 0), (REPORT, 0), (EXIT_THUNK, 0)):
            self.machine.hook(addr, getattr(self, f"_on_{addr:08x}"), nstack)

    def _on_00620bb0(self, e):
        self.trace.append(("unit_room", (e.arg(0),)))
        return self.room

    def _on_00463740(self, e):
        self.trace.append(("near_search", (e.mu.reg_read(UC_X86_REG_ECX),
                                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0))))
        return self.near_ret

    def _on_00619da0(self, e):
        self.trace.append(("act_search", (e.arg(0), e.arg(1), e.arg(2))))
        return self.act_ret

    def _on_00413a40(self, e):
        self.trace.append(("fmt", tuple(e.arg(i) for i in range(8))))
        return 0

    def _on_00408090(self, e):
        self.trace.append(("line", (e.arg(0),)))
        return self.site

    def _on_00408a60(self, e):
        self.trace.append(("report", (e.arg(0), e.arg(1))))
        return 0

    def _on_00681e09(self, e):
        self.trace.append(("exit", (e.s32(e.mu.reg_read(UC_X86_REG_ESP) + 4),)))
        raise FatalAbort()


def fixed_cases():
    ctrl, act = 0x00AABB00, 0x00CCDD00
    room = 0x00334455
    return [
        # (ctrl, act, x, y, room, near_ret, act_ret, site)
        (ctrl, act, 0, 0, room, 0x1111, 0x2222, 0x3333),          # the zero pair: no lookup
        (0, act, 0x1234, 0x5678, room, 0, 0x4444, 0x3333),        # no control unit: the act answers
        (ctrl, act, 0, 0x9ABC, room, 0x5555, 0x2222, 0x3333),     # one zero side is not the pair
        (ctrl, act, 0x1234, 0x5678, room, 0x6666, 0x2222, 0x3333),  # near hit: it comes back
        (ctrl, act, 0x1234, 0x5678, room, 0, 0x7777, 0x3333),     # near miss: the act answers
        (ctrl, act, 0x1234, 0x5678, room, 0, 0, 0x9999),          # double miss: fatal
    ]


def random_case(rng):
    ctrl = rng.choice((0,) * 2 + (rng.randrange(0x1_0000, 0x1_0000_0000),))
    act = rng.randrange(0x1_0000, 0x1_0000_0000)
    x = rng.choice((0,) * 2 + (rng.randrange(1, 0x1_0000),))
    y = rng.randrange(1, 0x1_0000)
    room = rng.randrange(0x1_0000, 0x1_0000_0000)
    near_hit = rng.choice((False,) * 2 + (True,))
    act_hit = rng.choice((False,) * 3 + (True,))
    return (ctrl, act, x, y, room,
            rng.randrange(1, 0x1_0000) if near_hit else 0,
            rng.randrange(1, 0x1_0000) if act_hit else 0,
            rng.randrange(0x1_0000, 0x1_0000_0000))


def describe(case):
    ctrl, act, x, y = case[:4]
    return f"ctrl={ctrl:#x} act={act:#x} x={x:#x} y={y:#x}"


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(random_case(rng))
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        ctrl, act, x, y, room, near_ret, act_ret, site = case
        rig.room, rig.near_ret, rig.act_ret, rig.site = room, near_ret, act_ret, site
        rig.trace = []
        rig.machine.w32(CTRL_WORD, ctrl)
        rig.machine.w32(ACT_WORD, act)
        try:
            got_ret = rig.machine.call(FUNC, ecx=x, edx=y, limit=100_000,
                                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP,
                                             "edi": EDI_KEEP})
            halted = False
        except FatalAbort:
            got_ret, halted = None, True
        want_trace, want_ret = model(case, mutation)
        desc = f"case {number} {describe(case)}"
        if not halted and rig.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return f"{desc}: the call did not return"
        if [tuple(t) for t in rig.trace] != want_trace:
            return f"{desc}: calls {rig.trace!r}, model says {want_trace!r}"[:400]
        if got_ret != want_ret:
            return f"{desc}: EAX {got_ret:#x}, model says {want_ret!r}"
        if not halted:                      # the fatal path exits without restoring them
            for reg, name, keep in ((UC_X86_REG_EBX, "ebx", EBX_KEEP),
                                    (UC_X86_REG_ESI, "esi", ESI_KEEP),
                                    (UC_X86_REG_EDI, "edi", EDI_KEEP)):
                got = rig.machine.mu.reg_read(reg) & MASK
                if got != keep:
                    return f"{desc}: the call left {name} at {got:#x}, want {keep:#x}"
        if not halted and rig.machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp:
            return (f"{desc}: ESP {rig.machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                    f"the plain RET wants {entry_sp:#x}")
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
    print(f"ok: {6 + args.count} cases of the room-under-point lookup")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
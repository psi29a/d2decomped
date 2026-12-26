# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00496b10 (hostile_icon_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hostile_icon_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00496b10

FUN_00496b10 (`0x496b10..0x496bd8`, no stack arguments, plain RET) draws the
hostile-roster icon. It zeroes a 0x48 frame scratch (CRT fill at FUN_00681ef0),
then gates on FUN_0047a560 (`roster_any_hostile_to_local`, party.md): with no
hostile record it returns. With one, it probes UI flags through the checked
getter FUN_004538d0 (`DAT_007a27c0[index]`, indices below 0x26) in the order
0x19, 0xC, 0x18, 1, 4 and stops at the first set one; flag 0x17 is then probed
unconditionally and, when set, FUN_004b8a10 (`trade_state_open`: `DAT_007c0e7c`
1 or 2) must answer 1 for the call to continue. A set panel flag ends the call.
Only with no panel flag does it draw: the sprite handle at `DAT_007bef28`
(PANEL\hostilepic, apps/d2d/scene.hpp:203) goes into scratch+0x34, UI flag 0xA
selects y = 0x73 instead of 0x2D, and the driver relay FUN_004f6480 (slot +0x84,
video-drivers.md) receives the scratch, x = width(`DAT_0071146c`) − 0x3A, that y,
−1, 1 and 0. No global changes; EAX ends as whatever the last call left. The
only caller in game-calls.tsv is `panel_draw_order` (FUN_00456ee0).

## The oracle

The body runs for real against planted globals: the flag table at DAT_007a27c0
and the trade state at DAT_007c0e7c are written per case so both real helpers
execute, the width and sprite handle go to their fixed addresses, and three
callees get hooked — the CRT fill (unicorn leaves its STOSD.REP unrolled, the
hook fills in Python), the roster probe (answered from the case) and the draw
relay (recorded with its six stack arguments). The expected trace is a Python
simulation of the gate order; the scratch contents are compared byte for byte.

Fixed cases cover the plain draw, no hostile record, a hostile answer of 2, a
single panel flag (index 4), the trade gate closed and open, the y-selecting
flag 0xA and a set panel blocking the draw. Random cases re-roll every input.

`--mutation-check` flips one expectation per defect; some case catches each:
`fill_size_wrong`, `roster_gate_ignored`, `hostile_equals_one`,
`panel_flags_ignored`, `panel_probe_missed`, `trade_gate_skipped`,
`trade_gate_inverted`, `flag10_y_ignored`, `x_off_by_one`,
`sprite_slot_wrong`, `tail_five_wrong`.

d2d keeps the sprite in ClientScene (apps/d2d/scene.hpp:203) and draws it from
its panel order; only this function's gate chain is compared here.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x496B10
FILL = 0x681EF0                # the CRT zero fill of the scratch; hooked here
ROSTER = 0x47A560              # roster_any_hostile_to_local; answered per case
DRAW = 0x4F6480                # relays six words to driver slot +0x84; hooked
FLAGS_AT = 0x7A27C0            # the UI flag table FUN_004538d0 reads (real)
TRADE_AT = 0x7C0E7C            # trade_state_open's state word (real)
WIDTH_AT = 0x71146C
SPRITE_AT = 0x7BEF28           # PANEL\hostilepic handle, into scratch+0x34
FLAG_COUNT = 0x26
SCRATCH = 0x48

CALL_LIMIT = 2000

# No stack arguments: emu.call leaves the return word at BASE - 4 and the frame
# puts EBP one below that; plain RET comes back four bytes above entry.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4
SCRATCH_AT = BASE - 8 - SCRATCH

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB


class CaseFailure(Exception):
    pass


def dword(value):
    value &= 0xFFFFFFFF
    return bytes((value & 0xFF, (value >> 8) & 0xFF,
                  (value >> 16) & 0xFF, (value >> 24) & 0xFF))


def u32(value):
    return value & 0xFFFFFFFF


def expected(case, mutation=None):
    """(events, expected EAX, scratch contents); a claim bends one entry."""
    flags = case["flags"]
    hostile = u32(case["hostile"])
    width = u32(case["width"])

    events = []
    fill_n = 0x44 if mutation == "fill_size_wrong" else SCRATCH
    events.append(("fill", -SCRATCH, 0, fill_n))

    gate = hostile != 0
    if mutation == "roster_gate_ignored":
        gate = True
    if mutation == "hostile_equals_one":
        gate = hostile == 1
    events.append(("roster", hostile))
    if not gate:
        return events, hostile, bytes(SCRATCH)

    # the panel probes run in order and stop at the first set flag
    probes = [0x19, 0xC, 0x18, 1]
    if mutation != "panel_probe_missed":
        probes.append(4)
    any_panel = False
    for index in probes:
        if flags[index] and mutation != "panel_flags_ignored":
            any_panel = True
            break

    trade_state = case["trade_state"] & 0xFF
    trade_open = 1 if trade_state in (1, 2) else 0
    f23 = flags[0x17]
    blocked = bool(f23) and not trade_open
    if mutation == "trade_gate_skipped":
        blocked = False
    elif mutation == "trade_gate_inverted":
        blocked = bool(f23) and bool(trade_open)

    answer = f23
    if f23:
        answer = trade_open
    if blocked or any_panel:
        return events, answer, bytes(SCRATCH)

    # the draw path: flag 0xA moves the icon down, the sprite fills +0x34
    y = 0x73 if flags[0xA] and mutation != "flag10_y_ignored" else 0x2D
    x = width - (0x3B if mutation == "x_off_by_one" else 0x3A)
    tail5 = 2 if mutation == "tail_five_wrong" else 1
    events.append(("draw", -SCRATCH, u32(x), y, 0xFFFFFFFF, tail5, 0))

    scratch = bytearray(SCRATCH)
    slot = 0x30 if mutation == "sprite_slot_wrong" else 0x34
    scratch[slot:slot + 4] = dword(case["sprite_ptr"])
    return events, case["draw_ret"], bytes(scratch)


def prepare(machine, case):
    """Plant the flag table and the fixed globals for one case."""
    for index in range(FLAG_COUNT):
        machine.w32(FLAGS_AT + 4 * index, case["flags"][index])
    machine.w32(TRADE_AT, case["trade_state"])
    machine.w32(WIDTH_AT, case["width"])
    machine.w32(SPRITE_AT, case["sprite_ptr"])


def describe(case):
    flags = {hex(key): value for key, value in enumerate(case["flags"]) if value}
    return (f"hostile={case['hostile']} trade={case['trade_state']} "
            f"w={case['width']} flags={flags}")


class Rig:
    """Answers the roster probe and records the fill and the draw relay."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.hostile = 0
        self.draw_ret = 0

        machine.hook(FILL, self.on_fill, 0)
        machine.hook(ROSTER, self.on_roster, 0)
        machine.hook(DRAW, self.on_draw, 6)

    def reset(self, case):
        self.events = []
        self.hostile = u32(case["hostile"])
        self.draw_ret = u32(case["draw_ret"])

    def on_fill(self, m):
        dst, val, size = m.arg(0), m.arg(1), m.arg(2)
        # unicorn leaves the game's STOSD.REP unrolled; fill it in Python here
        m.mu.mem_write(dst, bytes((val & 0xFF,) * size))
        ebp = self.m.mu.reg_read(UC_X86_REG_EBP)
        self.events.append(("fill", u32(dst) - u32(ebp), val, size))
        return val & 0xFFFFFFFF

    def on_roster(self, m):
        self.events.append(("roster", self.hostile))
        return self.hostile

    def on_draw(self, m):
        words = tuple(m.arg(index) & 0xFFFFFFFF for index in range(6))
        ebp = u32(self.m.mu.reg_read(UC_X86_REG_EBP))
        self.events.append(("draw", words[0] - ebp, *words[1:]))
        return self.draw_ret


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    prepare(machine, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")

    want_events, want_eax, want_scratch = expected(case, mutation)
    eax = machine.call(FUNC, limit=CALL_LIMIT,
                       regs={"esi": ESI_KEEP, "edi": EDI_KEEP,
                             "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep & 0xFFFFFFFF:
            raise CaseFailure(f"{label}: kept {keep & 0xFFFFFFFF:#x} shows {got:#x}")
    if eax & 0xFFFFFFFF != want_eax & 0xFFFFFFFF:
        raise CaseFailure(f"{label}: EAX {eax:#x}, the model says {want_eax & 0xFFFFFFFF:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, the stub wants {EXIT_ESP:#x}")
    scratch = machine.read(SCRATCH_AT, SCRATCH)
    if scratch != want_scratch:
        raise CaseFailure(f"{label}: scratch does not match the model's bytes")


CLAIMS = (
    "fill_size_wrong",
    "roster_gate_ignored",
    "hostile_equals_one",
    "panel_flags_ignored",
    "panel_probe_missed",
    "trade_gate_skipped",
    "trade_gate_inverted",
    "flag10_y_ignored",
    "x_off_by_one",
    "sprite_slot_wrong",
    "tail_five_wrong",
)


def fixed_cases():
    """One per gate; the inputs are what each gate needs to bend."""
    def with_flags(pairs):
        flags = [0] * FLAG_COUNT
        for index, value in pairs:
            flags[index] = value
        return flags

    def base(hostile=1, trade_state=0, flags=None, **over):
        case = {"hostile": hostile,
                "flags": [0] * FLAG_COUNT if flags is None else flags,
                "trade_state": trade_state, "width": 800,
                "sprite_ptr": 0x2000BEEF, "draw_ret": 0xC0FFEE}
        case.update(over)
        return case

    return [
        base(),                                                # the plain draw
        base(hostile=0),                                       # nobody hostile: nothing drawn
        base(hostile=2),                                       # a nonzero answer that is not 1
        base(flags=with_flags(((4, 1),))),                     # the last probed panel flag alone
        base(trade_state=0, flags=with_flags(((0x17, 1),))),   # trade closed blocks
        base(trade_state=2, flags=with_flags(((0x17, 1),))),   # trade open lets it through
        base(flags=with_flags(((0xA, 1),))),                   # the y-selecting flag moves it
        base(flags=with_flags(((0x19, 1),))),                  # a set panel blocks the draw
    ]


def random_case(rng):
    flags = [0] * FLAG_COUNT
    for index in (0xA, 1, 4, 0xC, 0x17, 0x18, 0x19):
        if rng.randrange(2):
            flags[index] = rng.choice((1, 1, 0xDEADBEEF))
    return {
        "hostile": rng.choice((0, 1, 1, 2, 0x5A5A)),
        "flags": flags,
        "trade_state": rng.choice((0, 1, 2, 3)),
        "width": rng.choice((640, 800, 1024, 0x3A, 1, 0)),
        "sprite_ptr": rng.getrandbits(32) | 1,
        "draw_ret": rng.choice((0, 1, 0x5A5A)),
    }


def main():
    parser = argparse.ArgumentParser(description="the hostile-roster icon draw")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} hostile_icon_draw")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
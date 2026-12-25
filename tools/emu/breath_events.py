# SPDX-License-Identifier: GPL-3.0-or-later
"""What ends a breath, and what a think filed under it does, in stock game.exe 1.14d: a unit's events 0 and 1 (a mode's
action and end; a breath's re-run is its type 0, FUN_005cc4e0 / FUN_005cc3b0) and 2 (its think).

    export D2_MPQ_DIR=/path/to/data                                  # its bin/game.exe and the MPQs
    cd tools/emu && .venv/bin/python breath_events.py [--mutation-check]

Two claims, each run on game.exe's own code:

1. Taunt's do (FUN_005d8570, srvdofunc 71) touches no event but the think: over its whole run FUN_00540e60 is called
   once, for type 2 (0x5d8728), and FUN_005417d0 once, filing type 2 at the game's frame + 1 (0x5d8741), the put taken
   or not, a neutral one's refused (taunt_after.py's rig: the monster, its AI control and the callees hooked as it
   lists). A breathing monster's re-run (type 0) and its mode's end (type 1) stay filed, so its think comes due under
   the breath.
2. A mode's start (FUN_005a7c20, flag 0) clears the unit's events 0 and 1 (FUN_00553990 at 0x5a7de7: FUN_00540e60(0, 0)
   then (1, 0)), after the mode's own start function (the table 0x6e2260's first word, 0x5a7d67), whether that start
   took (1) or failed (0: the idle think FUN_005a73e0 files first). A breath's next run is one of those, so a think
   that sets a mode ends it. The exception is a unit that is dead (FUN_005541b0: mode 0 / 0xc) and fails to start a
   mode other than DT / DD: it returns at 0x5a7d99 with no clear.
Hooked (inputs and effects, not the claims): FUN_005a78a0 (the mode's table row, 0x6e2260 + 16 x mode, as it answers a
plain monster), each mode's start function (records and answers the case's), FUN_00639df0 (no state 0x36), FUN_005541b0
(the case's), the path and AI helpers FUN_005a68e0 / FUN_00648b90 / FUN_00648ad0 / FUN_006490e0 / FUN_005a63f0 /
FUN_005a4f50 / FUN_005a4350 / FUN_005a4360 / FUN_005533d0 / FUN_005a6380 / FUN_005a6b10 / FUN_00620210 / FUN_005a73e0 /
FUN_005a7b30 / FUN_005539b0 / FUN_00553f00 / FUN_00648cf0 / FUN_00648e70 / FUN_00649400 (no effect). FUN_00553990
runs for real; FUN_00540e60 records its call.
d2d's side: `set_mode` (ai.cpp: a mode's start ends the breath) and monster_update's breath block (a think due
under the breath runs); tests/game/test_breath_think.cpp.
--mutation-check patches game.exe four ways, each of which the checks must catch.
"""
import sys

import emu
import taunt_after

USAGE = "usage: breath_events.py [--mutation-check]"
TABLE = 0x6E2260                         # the mode table: start, event 0, event 1, flag (16 bytes a mode)   # NU (1) is left out: its start is the idle think FUN_005a73e0
MODES = {2: "WL", 4: "A1", 5: "A2", 6: "BL", 8: "S1", 14: "SQ"}
MUTATIONS = (                            # (address, byte, what it does)
    (0x5A7DE7, b"\x90" * 5, "the mode start's clear (FUN_00553990) removed"),
    (0x5539A2, b"\x00", "FUN_00553990 clears type 0 twice, not 1"),
    (0x5D8723, b"\x00", "Taunt's do drops type 0, not the think's 2"),
    (0x5D873C, b"\x01", "Taunt's do files type 1, not the think's 2"),
)


class ModeRig:
    """FUN_005a7c20 with its callees hooked once; one unit, one request record."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches and hook the callees."""
        self.e = e = emu.Emu()
        for at, data, _ in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        self.game, self.ctx, self.unit, self.path, self.data = (e.alloc(0x200) for _ in range(5))
        e.w32(self.unit, 1)                          # a monster
        e.w32(self.unit + 0x14, self.data)
        e.w32(self.unit + 0x2C, self.path)
        self.log, self.start_takes, self.dead = [], 1, False
        self.starts = {}
        for mode in range(16):
            start = e.r32(TABLE + 16 * mode)
            self.starts.setdefault(start, []).append(mode)
        for start in self.starts:
            e.hook(start, self.start(start), 0)
        quiet = {0x5A68E0: 0, 0x648B90: 2, 0x648AD0: 3, 0x6490E0: 2, 0x5A63F0: 3, 0x5A4F50: 0, 0x5A4350: 0, 0x5A4360: 0,
                 0x5533D0: 0, 0x5A6380: 0, 0x620210: 2, 0x5A7B30: 1, 0x648CF0: 2, 0x648E70: 2, 0x649400: 1, 0x5539B0: 0,
                 0x553F00: 0}
        for addr, nstack in quiet.items():
            e.hook(addr, lambda e: 0, nstack)
        e.hook(0x639DF0, lambda e: 0, 2)                              # never state 0x36
        e.hook(0x5541B0, lambda e: int(self.dead), 0)
        e.hook(0x5A6B10, lambda e: 0, 0)
        e.hook(0x5A78A0, self.row, 0)
        e.hook(0x5A73E0, lambda e: self.log.append(("idle",)) or 1, 0)
        e.hook(0x540E60, self.drop, 2)

    def start(self, address):
        """The start function at `address`: recorded, answering the case's (the mode's own: ctx word 0)."""
        def hook(e):
            self.log.append(("start", e.r32(self.ctx)))
            return self.start_takes
        return hook

    def row(self, e):
        """FUN_005a78a0(ECX unit, EDX mode): the mode table's row."""
        return TABLE + 16 * e.mu.reg_read(emu.UC_X86_REG_EDX)

    def drop(self, e):
        """FUN_00540e60(type, id): recorded."""
        self.log.append(("drop", e.arg(0), e.arg(1)))
        return 0

    def run(self, mode, takes=1, dead=False, old=2):
        """FUN_005a7c20 on a request for `mode`: the calls it made, in order, and its answer."""
        e = self.e
        self.log, self.start_takes, self.dead = [], takes, dead
        e.mu.mem_write(self.ctx, bytes(0x20))
        e.w32(self.ctx, mode)
        e.w32(self.ctx + 4, self.unit)
        e.w32(self.unit + 0x10, old)
        answer = e.call(0x5A7C20, self.game, self.ctx, 0, limit=100000)
        return self.log, answer


def check_modes(rig):
    """A mode's start: its start function, then events 0 and 1 cleared, whatever its answer; none for a dead unit's failure."""
    for mode in MODES:
        for old in (1, 2, 4):
            log, answer = rig.run(mode, 1, old=old)
            assert log == [("start", mode), ("drop", 0, 0), ("drop", 1, 0)], (mode, log)
            assert answer == 1, (mode, answer)
        log, answer = rig.run(mode, 0)                  # a start that fails: the idle think, then the same clear
        assert log == [("start", mode), ("idle",), ("drop", 0, 0), ("drop", 1, 0)], (mode, log)
        assert answer == 0, (mode, answer)
        log, answer = rig.run(mode, 0, dead=True)       # dead, and not asking for DT / DD: no clear
        assert log == [("start", mode)] and answer == 1, (mode, log, answer)
    return len(MODES) * 5


def check_taunt(rig):
    """Taunt's do on a few monsters: one drop of type 2 and one file of type 2, frame + 1, nothing else of the events."""
    cases = ((0, 0, 1, 5, 20, 0, 0, 0, 0), (0, 12, 3, 2, 10, 1, 4, 0, 0), (1, 0, 1, 7, 33, 1, 0, 0, 0),
             (0, 10, 4, 4, 1, 0, 0, 2, 0), (0, 11, 1, 9, 60, 0, 0, 0, 5), (0, 12, 9, 1, 12, 1, 0, 0, 0))
    for case in cases:
        rig.run(case)
        drops = [call for call in rig.calls if call[0] == "drop"]
        files = [call for call in rig.calls if call[0] == "file"]
        assert drops == [("drop", 2, 0)] and files == [("file", 2, taunt_after.FRAME + 1, 0, 0)], (case, rig.calls)
    return len(cases)


def check(patches=()):
    """Both claims on game.exe with `patches` applied: the number of cases run; an AssertionError on a failure."""
    taunt = taunt_after.Rig()
    for at, data, _ in patches:
        taunt.e.mu.mem_write(at, data)
        taunt.e.mu.ctl_remove_cache(at, at + len(data))
    return check_taunt(taunt) + check_modes(ModeRig(patches))


def main(args):
    """Run the checks; with --mutation-check, then each patch and see it caught."""
    if args not in ([], ["--mutation-check"]):
        sys.exit(USAGE)
    cases = check()
    print(f"ok: {cases} cases (Taunt's do touches only its think's event 2; a mode's start clears events 0 and 1)")
    for patch in MUTATIONS if args else ():
        try:
            check((patch,))
        except AssertionError:
            print(f"caught: {patch[2]}")
        else:
            sys.exit(f"NOT caught: {patch[2]}")


if __name__ == "__main__":
    main(sys.argv[1:])

# SPDX-License-Identifier: GPL-3.0-or-later
"""Six one-shot objects operated, by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2
    uv run python object_one_shots.py inc > ../../tests/game/object_one_shot_cases.inc   # the test's fixture
    uv run python object_one_shots.py [--mutation-check]

The trap object (OperateFn 30, FUN_00581cd0), Wirt's body (33, FUN_00583e70),
the secret door (18, FUN_00583ff0), the Sanctuary's portal (34, FUN_005846b0),
the armor stand (19, FUN_00584160) and the weapon rack (20, FUN_005841d0), each
with no object, in modes 0..2, over frame counts, levels and game frames.
Every call out is hooked, logged with its arguments and compared in order: the
blasts FUN_005dfa00, the drop FUN_00559a30 (its code at object +0xb8), the
stands' FUN_005594c0 / FUN_00559630, the mode FUN_00624690, the events
FUN_005417d0, the footprint FUN_00623830 and the warp FUN_0053aec0 /
FUN_0059baf0; the object's flags after.

`inc` prints the event-1 delay game.exe queues for each of the four that queue
one, by OperateFn and FrameCnt1: what d2d's object_op_ticks answers.
"""
# gaps-runs: 0x581cd0 0x583e70 0x583ff0 0x5846b0 0x584160 0x5841d0
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

OPERATE = {30: 0x581CD0, 33: 0x583E70, 18: 0x583FF0, 34: 0x5846B0, 19: 0x584160, 20: 0x5841D0}
QUEUE_EVENT_1 = (30, 33, 18, 34)
MUTANTS = ("mode_ignored", "delay_short", "drop_fails_still_opens", "warp_swapped", "stand_in_op")
LEG = 0x2067656C


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"object_one_shots: {what}")


class Game:
    """game.exe with a context {game, object, player, class} and every call out logged."""

    def __init__(self, exe=None):
        """Plant the structures and hook what the six call out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.object, self.player = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.ctx, self.record, self.room = e.alloc(0x20), e.alloc(0x200), e.alloc(0x10)
        for at, value in ((0, self.game), (4, self.object), (8, self.player), (0x10, 77)):
            e.w32(self.ctx + at, value)
        self.log, self.now = [], {}

        def regs(e):
            """(ECX, EDX)."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def record(e):
            """FUN_00640e90(class): the objects.txt record."""
            need(e.arg(0) == 77, "record of another class")
            return self.record

        def room(e):
            """FUN_00620bb0: the object's room (0 for no object)."""
            return self.room if e.arg(0) else 0

        def blast(e):
            """FUN_005dfa00(game, object, player, kind)."""
            need(regs(e)[0] == self.game and e.arg(0) == self.player, "blast args")
            self.log.append(("blast", e.arg(1)))
            return 0

        def drop(e):
            """FUN_00559a30(game, object, 2, ...): the drop of the code at object +0xb8."""
            need(regs(e) == (self.game, self.object) and (e.arg(0), e.arg(2), e.arg(3), e.arg(4)) == (2, 0, 0xFFFFFFFF, 0), "drop args")
            self.log.append(("drop", e.r32(self.object + 0xB8)))
            return self.now["drops"]

        def mode(e):
            """FUN_00624690(unit, mode)."""
            need(e.arg(0) == (self.object if self.now["mode"] is not None else 0), "mode of another unit")
            self.log.append(("mode", e.arg(1)))
            return 0

        def event(e):
            """FUN_005417d0(game, unit, type, frame, 0, 0)."""
            need(regs(e)[0] == self.game and (e.arg(2), e.arg(3)) == (0, 0), "event args")
            self.log.append(("event", e.arg(0), e.arg(1)))
            return 0

        def warp(e):
            """FUN_0053aec0(game, player, level, spot)."""
            need(regs(e) == (self.game, self.player), "warp args")
            self.log.append(("warp", e.arg(0), e.arg(1)))
            return 0

        def arrived(e):
            """FUN_0059baf0(game, level left)."""
            need(regs(e)[0] == self.game, "arrival args")
            self.log.append(("left", regs(e)[1]))
            return 0

        def stand(kind):
            """FUN_005594c0 / FUN_00559630(game, room, spot, -1, 0, 0)."""
            def hook(e):
                need(regs(e) == (self.game, self.room if self.now["mode"] is not None else 0), "stand args")
                need(struct.unpack("<ii", e.read(e.arg(0), 8)) == (31, 47) and (e.arg(1), e.arg(2), e.arg(3)) == (0xFFFFFFFF, 0, 0), "stand spot")
                self.log.append((kind,))
                return 0
            return hook

        e.hook(0x640E90, record, 1)
        e.hook(0x620BB0, room, 1)
        e.hook(0x61A1B0, lambda e: self.now["level"], 1)
        e.hook(0x620870, lambda e: e.mu.mem_write(e.arg(1), struct.pack("<ii", 31, 47)) or 0, 2)
        e.hook(0x5DFA00, blast, 2)
        e.hook(0x559A30, drop, 5)
        e.hook(0x624690, mode, 2)
        e.hook(0x5417D0, event, 4)
        e.hook(0x623830, lambda e: self.log.append(("footprint",)) or 0, 1)
        e.hook(0x53AEC0, warp, 2)
        e.hook(0x59BAF0, arrived, 0)
        e.hook(0x5594C0, stand("armor"), 4)
        e.hook(0x559630, stand("weapon"), 4)

    def operate(self, op, mode, frames=12, frame=100, level=1, drops=1):
        """OperateFn `op` on the object in `mode` (None: no object): (eax, calls, flags after)."""
        e = self.e
        self.now = {"mode": mode, "level": level, "drops": drops}
        self.log = []
        e.mu.mem_write(self.object, bytes(0x200))
        e.w32(self.object + 0xC4, 0xFFFFFFFF)
        if mode is not None:
            e.w32(self.object + 0x10, mode)
        e.w32(self.ctx + 4, self.object if mode is not None else 0)
        e.w32(self.record + 0xDC, frames << 8 | 0x7F)
        e.w32(self.game + 0xA8, frame)
        eax = e.call(OPERATE[op], ecx=self.ctx) & 0xFFFFFFFF
        return eax, self.log, e.r32(self.object + 0xC4)


def model(op, mode, frames=12, frame=100, level=1, drops=1, mutant=None):
    """The reading, line for line: (eax, calls, flags after)."""
    flags, calls = 0xFFFFFFFF, []
    queue = ("event", 1, frame + frames + (0 if mutant == "delay_short" else 1))
    fresh = mode is None or mode == 0 or mutant == "mode_ignored"
    if op == 30:
        if fresh:
            calls = [("blast", 0), ("blast", 1), ("mode", 1), queue]
        return 0, calls, flags
    if op == 33:
        if fresh:
            calls = [("drop", LEG)]
            if drops or mutant == "drop_fails_still_opens":
                calls += [("mode", 1), queue, ("event", 7, frame + 10)]
        return 1, calls, flags
    if op == 18:
        if fresh:
            calls = [("mode", 1), queue, ("footprint",)]
            if mode is not None:
                flags &= ~2
        return 1, calls, flags
    if op == 34:
        if fresh:
            return 0, [("mode", 1), queue], flags
        there = {74: 54, 54: 74}.get(level)
        if there is not None:
            if mutant == "warp_swapped":
                there = level
            calls = [("warp", there, 0xB if level == 54 else 0), ("left", level)]
        return 0, calls, flags
    if fresh:
        calls = [("armor" if op == 19 else "weapon",), ("mode", 1 if mutant == "stand_in_op" else 2)]
        if mode is not None:
            flags &= ~2
    return 1, calls, flags


def cases(op):
    """The inputs for one OperateFn. Wirt's body and the portal read their object, so never without one."""
    modes = (0, 1, 2) if op in (33, 34) else (None, 0, 1, 2)
    levels = (1, 54, 74) if op == 34 else (1,)
    for mode, frames, frame, level, drops in itertools.product(modes, (0, 1, 12, 255), (0, 100, 0x7FFF0000), levels, (0, 1) if op == 33 else (1,)):
        yield dict(mode=mode, frames=frames, frame=frame, level=level, drops=drops)


def check(exe=None, mutate=False):
    """game.exe against the reading on every case, then each mutant caught."""
    game = Game(exe)
    seen = [(op, case, game.operate(op, **case)) for op in OPERATE for case in cases(op)]
    wrong = [(op, case, got, model(op, **case)) for op, case, got in seen if got != model(op, **case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(seen)} one-shot object cases")
    if mutate:
        for mutant in MUTANTS:
            caught = sum(got != model(op, **case, mutant=mutant) for op, case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


def inc(exe=None):
    """Print the test's fixture: the frames from operating to event 1, by OperateFn and FrameCnt1."""
    game = Game(exe)
    print("// game.exe's operate functions (tools/emu/object_one_shots.py inc): OperateFn, FrameCnt1, event 1's frames on.")
    for op, frames in itertools.product(QUEUE_EVENT_1, (1, 2, 5, 12, 15, 25, 40, 255)):
        _eax, log, _flags = game.operate(op, 0, frames=frames, frame=1000)
        due = [entry[2] for entry in log if entry[:2] == ("event", 1)]
        need(len(due) == 1, f"OperateFn {op}: {log}")
        print(f"    {{ {op}, {frames}, {due[0] - 1000} }},")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args in ([], ["--mutation-check"]):
        check(exe, bool(args))
    elif args == ["inc"]:
        inc(exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

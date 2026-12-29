# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0056fcb0, a player's unit event 8 (an aura's or a periodic skill's pulse), as the oracle.

    D2_MPQ_DIR=/path/to/mpqs uv run python skill_aura_event.py [--mutation-check]

ECX the game, EDX the unit, then the event's skill and a second value (`ret 8`). FUN_0056cda0, which arms the next
pulse, runs for real. Hooked, arguments checked: the right skill's node, id and level (FUN_006201d0, FUN_00643ce0,
FUN_006442a0), dead (FUN_005541b0), the cast (FUN_0056f7f0), the event's removal and filing (FUN_00540e60,
FUN_005417d0), the perdelay calc (FUN_00646ca0), the state, its list and the list's stats 0x15e / 0x15f
(FUN_00639df0, FUN_006256b0, FUN_00625d00) and the unit's node of a skill (FUN_006439f0).

d2d's side of the frame it files is rules::aura_next_frame (tests/test_aura_next_frame.cpp).
"""
import itertools
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

EVENT, FILE = 0x56FCB0, 0x6DAB88
NEG = 0xFFFFFFFF
SKILL, STATE, AURA_FLAG, PERIODIC_FLAG = 3, 9, 0x20, 0x40


def check(what, got, want):
    """Raise unless got is want."""
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, want {want!r}")


class Game:
    """The event under Unicorn over a made-up Skills table, its callees hooked."""

    def __init__(self, exe=None):
        """Lay out the tables, the unit and the game."""
        e = self.e = emu.Emu(exe)
        data, self.rows = e.alloc(0x1000), e.alloc(8 * 0x23C)
        e.w32(0x744304, data)
        e.w32(data + 0xBA0, 8)
        e.w32(data + 0xB98, self.rows)
        e.w32(data + 0xC4, 32)
        self.unit, self.node, self.list, self.game = (e.alloc(0x200) for _ in range(4))
        self.case, self.log = {}, []

        def hooked(address, name, nstack, regs=(), answer=lambda *values: 0):
            """Log a callee as (name, registers..., stack...) and answer from the case."""
            def run(h):
                values = [h.mu.reg_read(r) for r in regs] + [h.arg(i) for i in range(nstack)]
                self.log.append((name, *values))
                return answer(*values) & NEG
            e.hook(address, run, nstack)

        fast = (UC_X86_REG_ECX, UC_X86_REG_EDX)
        hooked(0x6201D0, "right", 1, answer=lambda unit: self.node if self.case["node"] else 0)
        hooked(0x643CE0, "id", 3, answer=lambda *a: self.case["right id"])
        hooked(0x6442A0, "level", 3, answer=lambda *a: self.case["level"])
        hooked(0x5541B0, "dead", 0, (UC_X86_REG_ECX,), lambda unit: self.case["dead"])
        hooked(0x56F7F0, "cast", 5, fast)
        hooked(0x540E60, "drop", 2, fast)
        hooked(0x5417D0, "file", 4, fast)
        hooked(0x646CA0, "perdelay", 4, answer=lambda *a: self.case["perdelay"])
        hooked(0x639DF0, "has state", 2, answer=lambda *a: self.case["state"])
        hooked(0x6256B0, "state list", 2, answer=lambda *a: self.list if self.case["list"] else 0)
        hooked(0x625D00, "stat", 3, answer=lambda lst, stat, layer: self.case["held" if stat == 0x15E else "held level"])
        hooked(0x6439F0, "node of", 0, fast, lambda *a: self.node if self.case["owned"] else 0)

    def run(self, case):
        """One event; answers the log."""
        e = self.e
        self.case, self.log = case, []
        e.w32(self.game + 0xA8, case["frame"])
        e.mu.mem_write(self.rows, bytes(8 * 0x23C))
        for number in {SKILL, case["event"] if 0 < case["event"] < 8 else SKILL}:
            row = self.rows + number * 0x23C
            e.mu.mem_write(row + 4, bytes([(AURA_FLAG if case["aura"] else 0) | (PERIODIC_FLAG if case["periodic"] else 0)]))
            e.mu.mem_write(row + 0x80, int(case["row state"] & 0xFFFF).to_bytes(2, "little"))
            e.w32(row + 0x128, 0x1234)
        e.call(EVENT, case["event"] & NEG, 0, ecx=self.game, edx=self.unit, limit=20000)
        check("returned", e.mu.reg_read(UC_X86_REG_EIP), emu.RET_MAGIC)
        return self.log


def next_frame(frame, perdelay):
    """The frame FUN_0056cda0 files: the first after `frame` that is 1 more than a multiple of the period."""
    period = 5 if perdelay < 6 else perdelay
    return int((frame - 1 + period) / period) * period + 1


def model(game, case, bug=None):
    """The calls as this module reads them; `bug` breaks it for --mutation-check."""
    g, u = game.game, game.unit
    event, level = case["event"], case["level"]

    def arm(lvl, right):
        """FUN_0056cda0's calls after the cast."""
        out = [("cast", g, u, event if not right else case["right id"], lvl, 1, 0, 0)]
        skill = case["right id"] if right else event
        if not (case["aura"] or case["periodic"] and bug != "no periodic") or not 0 <= skill < 8:
            return out
        frame = next_frame(case["frame"], case["perdelay"]) + (1 if bug == "late" else 0)
        out.append(("perdelay", u, 0x1234, skill, lvl))
        out.append(("drop", g, u, 8, NEG if right else skill))
        out.append(("file", g, u, 8, frame, NEG if right else skill, 0 if right else lvl))
        return out

    if event == -1:
        out = [("right", u)]
        gone = [("drop", g, u, 8, NEG)]
        if not case["node"]:
            return out + gone
        out += [("id", game.node, FILE, 0xCBB), ("level", u, game.node, 1)]
        if case["right id"] != SKILL or not case["aura"]:
            return out + gone
        out.append(("dead", u))
        if case["dead"] and bug != "dead casts":
            return out + gone
        return out + arm(level, True)
    if event <= 0:
        return [("drop", g, u, 8, 0)] if bug == "zero drops" else []
    gone = [("drop", g, u, 8, event)]
    if event >= 8 or not 0 <= case["row state"] < 32:
        return gone
    out = [("has state", u, case["row state"])]
    if not case["state"]:
        return out + gone
    out.append(("state list", u, case["row state"]))
    if not case["list"]:
        return out + gone
    out += [("stat", game.list, 0x15F, 0), ("node of", u, event)]
    if not case["owned"]:
        return out + gone
    out.append(("stat", game.list, 0x15E, 0))
    if case["held"] != event and bug != "any holder":
        return out + gone
    return out + arm(case["held level"], False)


def cases(count=40000):
    """Every branch, then random frames and delays."""
    rng = random.Random(0x56FCB0)
    for i in range(count):
        event = rng.choice((-1, -1, -1, SKILL, SKILL, SKILL, 0, -2, 7, 8, 100))
        flag = lambda p=0.85: int(rng.random() < p)
        yield {"event": event, "node": flag(), "right id": SKILL if flag() else 5, "level": rng.randrange(1, 60),
               "dead": flag(0.2), "aura": flag(0.6), "periodic": flag(0.3), "row state": STATE if flag() else rng.choice((-1, 32)),
               "state": flag(), "list": flag(), "owned": flag(), "held": SKILL if flag() else 5,
               "held level": rng.randrange(1, 60), "frame": rng.randrange(0, 100000),
               "perdelay": rng.choice((-5, 0, 5, 6, 25, 50, rng.randrange(1, 500)))}


def run(game, bug=None):
    """Compare every case; answers how many ran and the (frame, perdelay, filed) of each filing."""
    done, filed = 0, []
    for case in cases():
        log = game.run(case)
        check(f"event {case}", log, model(game, case, bug))
        filed += [(case["frame"], case["perdelay"], entry[4]) for entry in log if entry[0] == "file"]
        done += 1
    return done, filed


if __name__ == "__main__":
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    game = Game(exe)
    if args in ([], ["--mutation-check"]):
        done, filed = run(game)
        print(f"ok: {done} FUN_0056fcb0 events, {len(filed)} filings")
        if args:
            for bug in ("late", "dead casts", "zero drops", "any holder", "no periodic"):
                try:
                    run(game, bug)
                except AssertionError:
                    print(f"caught: {bug}")
                else:
                    raise SystemExit(f"NOT caught: {bug}")
            print("mutation check ok")
    else:
        sys.exit(__doc__)

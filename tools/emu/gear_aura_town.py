# SPDX-License-Identifier: GPL-3.0-or-later
"""An item's aura (stat 151) armed as the gear loads and pulsing in a town, in stock game.exe 1.14d.

Run: cd tools/emu && uv run python gear_aura_town.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: 0055b800 005bf510 005bf5d0 0056fe40 0056f7f0 0056cd50 0056ce70 0061ab00

FUN_0055b800 (a unit's stat callback; ECX game, EDX unit, stack list, key, old, new) on stat 0x97 with FUN_005bf510 or
FUN_005bf5d0, and FUN_0056fe40 (unit event 9; ECX game, EDX unit, stack item id, skill), each run for real through
FUN_0056f7f0 (a skill's do) into the do function, FUN_005cf010's slot, which is recorded. Also real: FUN_0056cd50 and
FUN_0056ce70 (the next pulse's frame), FUN_0061ab00. Hooked: the event list (FUN_00540e60 drops, FUN_005417d0 arms:
recorded), the stat (FUN_00625480), the unit's death (FUN_005541b0), its room (FUN_00620bb0), the room's level
(FUN_0066bab0), a town's (FUN_006426a0), the calc FUN_00646ca0 (perdelay), the skill selected (FUN_00620250, its flags
FUN_006446a0, FUN_00620210), the refusal FUN_005809d0, the state off (FUN_00639db0, FUN_006256b0), the mana
FUN_0056bfe0. The claim, d2d's Fight::gear_aura_changed and gear_aura_pulse:
  - a sum above 0 drops the item's event and arms it at the next frame 1 past a multiple of perdelay (5 at least), and
    casts at once for an `immediate` row; 0 clears the aurastate and drops the event;
  - event 9 casts and arms the next while the unit lives and the sum is above 0, else it is dropped;
  - neither looks at the room for a unit with no skill selected, as one just loaded, nor for an InTown row, as every
    1.14d aura is: the cast goes out in a town too. Only a selected skill's own do with a row not InTown is refused
    there (or in no room), and the event is armed again all the same.
--mutation-check plants defects in the model.
"""
import argparse
import random
import sys

import emu

CALLBACK, EVENT = 0x55B800, 0x56FE40
TABLES, DO_TABLE, DO = 0x744304, 0x7322B0, 65
SKILL, SKILLS, STATE, STATES, ITEM = 3, 5, 2, 4, 0x77
MUTATIONS = ("no_town_cast", "no_immediate", "never_refused", "no_rearm", "frame", "dead_pulses", "keeps_event")


def due(frame, perdelay, mutation):
    """FUN_0056cd50's frame."""
    delay = max(perdelay, 5)
    return (frame + delay - 1) // delay * delay + (0 if mutation == "frame" else 1)


def model(case, mutation=None):
    """The calls game.exe makes."""
    log = []
    armed = ("arm", 9, due(case["frame"], case["perdelay"], mutation), ITEM, SKILL)
    town = case["town"] or not case["room"]
    refused = case["selected"] and not case["selected_flag"] and not case["in_town"] and town and mutation != "never_refused"
    if mutation == "no_town_cast" and town:
        refused = True

    def cast():
        if refused:
            if case["selected"]:
                log.append(("deselect",))
                if case["player"]:
                    log.append(("refusal",))
        else:
            log.append(("do", SKILL, case["level"]))

    if case["event"]:
        if (case["dead"] and mutation != "dead_pulses") or case["level"] <= 0:
            return [("drop", 9, ITEM)]
        cast()
        return log if mutation == "no_rearm" else [*log, ("drop", 9, ITEM), armed]
    if case["level"] == 0:
        return [("state", STATE, 0)] + ([] if mutation == "keeps_event" else [("drop", 9, ITEM)])
    log += [("drop", 9, ITEM), armed]
    if case["immediate"] and mutation != "no_immediate":
        cast()
    return log


class Rig:
    """The two entries over a made-up Skills row."""

    def __init__(self, exe):
        e = self.e = emu.Emu(exe)
        self.log, self.case = [], {}
        tables = e.alloc(0xE00)
        self.skills = e.alloc(0x23C * SKILLS)
        self.row = self.skills + 0x23C * SKILL
        for at, value in ((0xB98, self.skills), (0xBA0, SKILLS), (0xC4, STATES), (0xBC, e.alloc(0x3C * STATES)), (0xBCC, e.alloc(0x144 * 0x98)), (0xBD4, 0x98)):
            e.w32(tables + at, value)
        e.w32(TABLES, tables)
        self.game, self.unit, self.source = e.alloc(0x200), e.alloc(0x200), e.alloc(0x100)
        self.room = e.alloc(0x40)
        e.w32(self.source + 0xC, ITEM)
        self.node = e.alloc(0x40)
        e.hook(e.r32(DO_TABLE + 4 * DO), lambda m: self.note("do", m.arg(0), m.arg(1), answer=1), 2)
        e.hook(0x540E60, lambda m: self.note("drop", m.arg(0), m.arg(1)), 2)
        e.hook(0x5417D0, lambda m: self.note("arm", m.arg(0), m.arg(1), m.arg(2), m.arg(3)), 4)
        e.hook(0x625480, lambda m: self.case["level"] & 0xFFFFFFFF if m.arg(1) == 0x97 and m.arg(2) == SKILL else 0, 3)
        e.hook(0x5541B0, lambda m: self.case["dead"], 0)
        e.hook(0x620BB0, lambda m: self.room if self.case["room"] else 0, 1)
        e.hook(0x66BAB0, lambda m: 1, 0)
        e.hook(0x6426A0, lambda m: self.case["town"], 0)
        e.hook(0x646CA0, lambda m: self.case["perdelay"] if m.arg(1) == 0xDE1A else 0, 4)   # else: the skill's delay
        e.hook(0x620250, lambda m: self.node if self.case["selected"] else 0, 1)
        e.hook(0x6446A0, lambda m: self.case["selected_flag"], 1)
        e.hook(0x620210, lambda m: self.note("deselect"), 2)
        e.hook(0x5809D0, lambda m: self.note("refusal"), 5)
        e.hook(0x56BFE0, lambda m: 0, 2)                        # what the do costs: not this claim
        e.hook(0x639DB0, lambda m: self.note("state", m.arg(1), m.arg(2)), 3)
        e.hook(0x6256B0, lambda m: 0, 2)

    def note(self, *what, answer=0):
        self.log.append(what)
        return answer

    def run(self, case):
        """game.exe's calls for one case."""
        e = self.e
        self.case, self.log = case, []
        e.mu.mem_write(self.row, bytes(0x23C))
        e.mu.mem_write(self.row + 4, bytes((0x20, (0x80 if case["immediate"] else 0) | (1 if case["in_town"] else 0))))
        e.mu.mem_write(self.row + 0x2E, DO.to_bytes(2, "little"))
        e.mu.mem_write(self.row + 0x46, b"\xff\xff")            # no srvmissile
        e.mu.mem_write(self.row + 0x80, STATE.to_bytes(2, "little"))
        e.w32(self.row + 0x128, 0xDE1A)
        e.w32(self.game + 0xA8, case["frame"])
        e.w32(self.unit, 0 if case["player"] else 1)
        if case["event"]:
            e.call(EVENT, ITEM, SKILL, ecx=self.game, edx=self.unit, require_return=True)
        else:
            e.call(CALLBACK, self.source, 0x97 << 16 | SKILL, 0, case["level"], ecx=self.game, edx=self.unit, require_return=True)
        return self.log


def build(rng):
    """One case."""
    bit = lambda: rng.randrange(2)
    return {"event": bit(), "player": bit(), "level": rng.choice((0, 1, 5, 17)), "immediate": bit(), "in_town": bit(), "town": bit(), "room": int(rng.random() < 0.8),
            "selected": bit(), "selected_flag": bit(), "dead": int(rng.random() < 0.3), "frame": rng.randrange(1 << 20), "perdelay": rng.choice((0, 4, 5, 6, 50))}


def compare(rig, count, mutation=None):
    """How many cases differ between game.exe and the model."""
    rng, bad = random.Random(151), 0
    for _ in range(count):
        case = build(rng)
        got, want = rig.run(case), model(case, mutation)
        if got != want:
            bad += 1
            if mutation is None and bad <= 3:
                print(f"{case}\n  game {got}\n  model {want}")
    return bad


def main():
    """Compare, and with --mutation-check prove each mutant of the model is caught."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe")
    parser.add_argument("--count", type=int, default=6000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig(args.exe)
    if bad := compare(rig, args.count):
        sys.exit(f"FAIL: {bad} of {args.count} differ")
    print(f"ok: {args.count} cases through FUN_0055b800 / FUN_0056fe40 to the do function")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, 1000, name)
            print(f"mutant {name}: {'caught' if caught else 'NOT CAUGHT'} ({caught})")
            if not caught:
                sys.exit(1)


if __name__ == "__main__":
    main()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Charge's do (srvdofunc 67, FUN_005cf900) run in game.exe, one call per case: what it does to the sequence and the events.

    D2_MPQ_DIR=<folder with bin/game.exe> uv run python charge_do.py            # the cases, one line each
    D2_MPQ_DIR=... uv run python charge_do.py --cases-out ../../tests/charge_do_cases.inc
    D2_MPQ_DIR=... uv run python charge_do.py --mutation-check

A player (unit type 0) or a monster (1) in the Paladin's sequence 4 (8 RN rows with event 1, then A1 rows 1 4 5(3) 6(1)
8 10 12) at rate 256, its skill node's flags (bit 1 running, bit 2 its path ended: FUN_00580460 sets it when
FUN_00554ca0 returns 2), the target (node +0x18 / +0x1c) found or gone (FUN_00552f60), in reach or not (FUN_00622c40),
the game frames since the lap began (unit +0x44 >> 8), and a pick within 3 (FUN_0056bd10) there or not, in reach or not.
The unit's event queue is the one game.exe leaves: the lap's FUN_00553dc0 `since` frames ago, then the frame before's
do, both run natively.

Runs natively: FUN_005cf900, FUN_005cf8c0, the skill node's getters and setters (FUN_006444a0, FUN_006444d0,
FUN_006446a0, FUN_00644560, FUN_006445a0, FUN_00644660) and FUN_00553dc0 (the sequence jump). Hooked: FUN_00620250 (the
node), FUN_006633b0 / FUN_006633f0 (the sequence and its length), FUN_00552f60, FUN_00622c40 (its `extra` logged),
FUN_0056bd10, FUN_00571b70 (the move stopped), FUN_005541b0 (alive), FUN_00540e60 / FUN_005417d0 (the queue: cleared,
added to), the hit's FUN_006449f0, FUN_0057ec10, FUN_00646ca0, FUN_0056e0c0, FUN_00463900, FUN_005a4f50, FUN_0057d4f0,
FUN_00621e40, and FUN_0057dbf0 (the strike: on which unit).

Each line: the case, then what game.exe did: the node's flags after, the sequence's row after (now - unit +0x44 >> 8),
the next do event (frames on; 0 none, or bit 0x40 set: FUN_00580460 calls the do on an event 1 or 2 while it's clear),
the first end event (event 1, FUN_00581020), the move stopped, the strike (t the target, p the pick, - none), the node's
target after (2 kept, 1 the pick, 0 cleared), bit 0x40, the return, the extra its last FUN_00622c40 took.
`--mutation-check` checks the reading (`model`) catches each wrong one. tests/test_charge_do.cpp reads the frozen lines
and diffs rules::charge_do (components/rules/combat/charge.hpp).
"""
import argparse
import struct
import sys

import emu

NOW = 1000
CHARGE = 107                                # its Skills.txt row (zeroed here: what the hit reads from it is hooked)
SEQ = [(3, f, 1) for f in range(8)] + [(7, 1, 0), (7, 4, 0), (7, 5, 3), (7, 6, 1), (7, 8, 0), (7, 10, 0), (7, 12, 0)]
TARGET_ID, PICK_ID = 0x51, 0x77
MUTATIONS = ("no-restart", "restart-at-6", "pick-strikes", "end-now", "attack-no-x40", "monster-extra-0")


def model(case, mutation=None):
    """FUN_005cf900 as its decompile reads, in the summary `line` prints: (flags, position, next do, end, stop,
    strike, target, x40, ret), and the `extra` its last FUN_00622c40 took."""
    kind, flags, found, reach, since, pick, pick_reach = case
    lap_end = len(SEQ) - since
    if flags & 1:                                               # running (0x5cf99c)
        extra = 3 if kind == 1 and flags & 2 and found else 0   # 0x5cf9a7..0x5cf9b6: no target, no FUN_00622c40
        if found and reach:                                     # in reach: on to row 8, its row 7 event the next frame
            return (0, 8, 1, len(SEQ) - 8, 1, "-", 2, 0, 1), extra
        if not flags & 2:                                       # 0x5cface: 7 frames since the lap began, row 0 again
            limit = 6 if mutation == "restart-at-6" else 7
            if since >= limit and mutation != "no-restart":
                return (1, 0, 1, len(SEQ), 0, "-", 2, 0, 1), extra
            return (flags, since, 1, lap_end, 0, "-", 2, 0, 1), extra
        # The path ended (0x5cfa01): stop; a pick within 3 in reach is the target, with no do event left (the run
        # clears them all and queues one a frame on, 0x5cfaf4: this call's), so nothing strikes and the lap's end
        # ends the mode; none: the end next frame.
        if pick and pick_reach:
            return (0, since, 0, lap_end, 1, "p" if mutation == "pick-strikes" else "-", 1, 0, 1), 0
        return (0, since, 0, 0 if mutation == "end-now" else 1, 1, "-", 2, 0, 0), extra if not pick else 0
    # The attack (0x5cfb2f): row 7, bit 0x40 (no more do), the target or a pick within 3 gated by FUN_00622c40.
    x40 = 0 if mutation == "attack-no-x40" else 1
    extra = 3 if kind == 1 and mutation != "monster-extra-0" else 0
    struck = "t" if found else ("p" if pick else None)
    if struck is None:
        return (0, 7, 1 if not x40 else 0, 1, 1, "-", 0, x40, 0), 0
    gate = reach if found else pick_reach
    return (0, 7, 1 if not x40 else 0, len(SEQ) - 7, 1, struck if gate else "-", 0, x40, 1), extra


class World:
    def __init__(self):
        e = self.e = emu.Emu()
        self.game, self.unit, self.node = e.alloc(0x400), e.alloc(0x400), e.alloc(0x100)
        self.target, self.pick = e.alloc(0x100), e.alloc(0x100)
        e.w32(self.target, 0); e.w32(self.target + 0xc, TARGET_ID)
        e.w32(self.pick, 0); e.w32(self.pick + 0xc, PICK_ID)
        self.seq = e.alloc(6 * len(SEQ))
        for k, (mode, frame, ev) in enumerate(SEQ):
            e.mu.mem_write(self.seq + 6 * k, struct.pack("<HBBBB", 0, mode, frame, 0, ev))
        tables = e.alloc(0xc00)
        self.rows = e.alloc(0x23c * 400)
        e.w32(tables + 0xba0, 400); e.w32(tables + 0xb98, self.rows)
        e.w32(0x744304, tables)
        self.log = []
        log = self.log
        e.hook(0x620250, lambda x: self.node, 1)
        e.hook(0x6633b0, lambda x: self.seq, 1)
        e.hook(0x6633f0, lambda x: len(SEQ), 1)
        e.hook(0x552f60, lambda x: self.target if self.case[2] else 0, 1)
        e.hook(0x622c40, lambda x: (log.append(("reach", x.arg(1), x.arg(2))), int(self.case[3] if x.arg(1) == self.target else self.case[6]))[1], 3)
        e.hook(0x56bd10, lambda x: self.pick if self.case[5] else 0, 6)
        e.hook(0x571b70, lambda x: (log.append(("stop",)), 0)[1], 0)
        e.hook(0x5541b0, lambda x: 0, 0)
        e.hook(0x540e60, lambda x: (self.clear(x.arg(0), x.arg(1)), 0)[1], 2)
        e.hook(0x5417d0, lambda x: (self.queue.append((x.arg(0), x.arg(1), x.arg(2))), 0)[1], 4)
        for addr, nstack in ((0x6449f0, 4), (0x57ec10, 2), (0x646ca0, 4), (0x56e0c0, 2), (0x463900, 0), (0x5a4f50, 0),
                             (0x57d4f0, 2), (0x621e40, 3)):
            e.hook(addr, lambda x: 1, nstack)
        e.hook(0x57dbf0, lambda x: (log.append(("strike", x.arg(0))), 0)[1], 3)

    def clear(self, kind, param):
        """FUN_00540e60: every event of the type, with that param unless it's 0 (0x540e80)."""
        self.queue[:] = [entry for entry in self.queue if not (entry[0] == kind and (param == 0 or entry[2] == param))]

    def run(self, case):
        e = self.e
        kind, flags, found, reach, since, pick, pick_reach = self.case = case
        self.log.clear()
        # The unit's queue as the do is called, as game.exe left it: the lap began at row 0 `since` frames ago (its
        # own FUN_00553dc0: a do event per row with an event byte, the end), then last frame's do ran natively, the
        # run going on (flags 1, no target); what has fired by now is gone (the do event that called this one too).
        e.w32(self.unit, kind)
        e.w32(self.unit + 0x30, self.seq); e.w32(self.unit + 0x3c, 256); e.w32(self.unit + 0x34, len(SEQ) * 256)
        e.w32(self.unit + 0xc4, 0)
        self.queue = []
        e.w32(self.game + 0xa8, NOW - since)
        e.call(0x553dc0, 0, ecx=self.game, edx=self.unit)
        e.w32(self.game + 0xa8, NOW - 1)
        self.case = (kind, 1, 0, 0, since, 0, 0)
        e.call(0x644660, self.node, 1)
        e.call(0x5cf900, CHARGE, 1, ecx=self.game, edx=self.unit)
        self.case = case
        self.log.clear()
        self.queue = [entry for entry in self.queue if entry[1] > NOW]
        e.w32(self.game + 0xa8, NOW)
        e.call(0x644660, self.node, flags)
        e.call(0x644560, self.node, 0)
        e.call(0x6445a0, self.node, TARGET_ID)
        ret = e.call(0x5cf900, CHARGE, 1, ecx=self.game, edx=self.unit)
        struck = [entry[1] for entry in self.log if entry[0] == "strike"]
        extras = [entry[2] for entry in self.log if entry[0] == "reach"]
        return {
            "flags": e.call(0x6446a0, self.node),
            "frame": NOW - (e.r32(self.unit + 0x44) >> 8),
            "do": sorted(frame - NOW for ev, frame, param in self.queue if ev == 0 and param in (1, 2)),
            "end": sorted(frame - NOW for ev, frame, param in self.queue if ev == 1),
            "stop": int(any(entry[0] == "stop" for entry in self.log)),
            "strike": "-" if not struck else ("t" if struck[0] == self.target else "p"),
            "target": e.call(0x6444d0, self.node),
            "x40": e.r32(self.unit + 0xc4) >> 6 & 1,
            "ret": ret & 0xFFFFFFFF,
        }, (extras[-1] if extras else 0)


def cases():
    out = []
    for kind in (0, 1):
        for flags in (0, 1, 3):
            for found in (0, 1):
                for reach in (0, 1):
                    for since in (3, 6, 7):
                        for pick in (0, 1):
                            for pick_reach in (0, 1):
                                if (not found and reach) or (not pick and pick_reach):
                                    continue
                                if since != 3 and not (flags == 1 and not (found and reach)):
                                    continue
                                out.append((kind, flags, found, reach, since, pick, pick_reach))
    return out


def summary(result):
    """The fields a port answers to: the next do (while bit 0x40 is clear, FUN_00580460), the first end."""
    next_do = min(result["do"]) if result["do"] and not result["x40"] else 0
    target = 1 if result["target"] == PICK_ID else 0 if result["target"] == 0 else 2
    return (result["flags"], result["frame"], next_do, min(result["end"]) if result["end"] else -1, result["stop"],
            result["strike"], target, result["x40"], result["ret"])


def line(case, fields, extra):
    return " ".join(map(str, case)) + " | " + " ".join(map(str, fields)) + f" {extra}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases-out")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    world = World()
    got = [(case, world.run(case)) for case in cases()]
    lines = [line(case, summary(result), extra) for case, (result, extra) in got]
    if args.mutation_check:
        for mutation in MUTATIONS:
            if all(line(case, *model(case, mutation)) == text for (case, _), text in zip(got, lines, strict=True)):
                print(f"FAIL: mutation {mutation} not caught")
                return 1
        print(f"ok: {len(MUTATIONS)} mutations caught")
    bad = [(text, line(case, *model(case))) for (case, _), text in zip(got, lines, strict=True) if line(case, *model(case)) != text]
    for text, want in bad[:10]:
        print(f"model differs: game.exe {text}\n               model    {want}")
    if args.cases_out:
        with open(args.cases_out, "w") as out:
            out.write("// Stock game.exe 1.14d, FUN_005cf900; generated by tools/emu/charge_do.py --cases-out.\n")
            out.write("// { \"kind flags found reach since pick pick_reach\", \"flags position next_do end stop strike target x40 ret extra\" }\n")
            for text in lines:
                case, answer = text.split(" | ")
                out.write(f'    {{ "{case}", "{answer}" }},\n')
    else:
        print("\n".join(lines))
    print(f"ok: {len(lines)} cases, model {'matches' if not bad else f'differs on {len(bad)}'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

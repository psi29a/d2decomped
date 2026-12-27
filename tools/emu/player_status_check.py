# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00569d80 (player_status_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python player_status_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00569d80

1. FUN_00569d80 (0x569d80..0x569ec0, 317 bytes, `RET 4`) takes `ECX` a player
   record, `EDX` a status word and one stack word; it answers 0 when the status
   is fit and a reason code otherwise. `FUN_0056a090`, the read of a D2S header
   documented in d2s-header.md, calls it after the name check with the status
   word from the header's +0x24 and the record it holds, and hands the answer
   straight back (d2s-header.md "Read").
2. The status bit 0x20 has to agree with the record's word at +0x70: the bit
   set with that word clear answers 8, the bit clear with the word set answers
   9.
3. With the clock flag at 0x883d54 set, the vtable at 0x883d50 runs its +0x54
   entry to fill a FILETIME on the frame. The status bit 0x40 then compares the
   FILETIME at the stack word's +0x190 against it with `CompareFileTime`
   (the import slot 0x6cc390): a positive answer answers 25 when the record's
   +0x74 word is clear and carries on when it is set; any other road through
   the block (including when bit 0x40 skips the compare) answers 26 when that
   word is set and carries on when it is clear.
4. The status bit 4 splits the flags check. Clear, and `FUN_0053fd40` runs on
   the record: its word carrying bit 0x800 answers 12, and clear carries on.
   Set, and bit 8 of the status answers 10 with the call skipped, otherwise the
   call runs and its word carrying that bit carries on, else 11.
5. The status bits 8..12 give a level, weighed against the record's byte at
   +0x6d: below 2, a level under 4 answers 13 (under 5 while the 0x20 bit is
   set), and from 2 up, a level under 8 answers 14 (under 10 while that bit is
   set). The record's byte 0 answers 0 whatever the level.

## The oracle

The clock flag and its vtable are globals the oracle sets per case: the flag 0,
or a table of the oracle's whose +0x54 entry is a stub that writes a known
FILETIME and is recorded. The `CompareFileTime` import slot keeps its stub with
a handler of the oracle's that records the two pointers and the eight bytes at
the frame one, and answers a scripted signed value; `FUN_0053fd40` is hooked to
a scripted flags word. Each case compares the ordered events, the answer and
the three record fields the body reads, against a Python model. The fixed cases
cover a fit status, both sides of the 0x20 pair, the clock off, each of the
three flags answers, both time answers and both level answers. Eighteen planted
bugs are checked: the 0x20 pair dropped and its codes swapped, the clock block
dropped, the compare dropped and its sign flipped, the 0x40 bit dropped, the
+0x74 checks dropped and their codes swapped, the flags bit dropped, the 4 and
the 8 status bits dropped, the flags word called on the 10 road, the level mask
dropped and widened, the record byte ignored and its two cuts moved, and a fit
status answering 1.

`--inc FILE` writes tests/join_refusal_cases.inc: with the realm clock off, every
mix of status bits 4, 8 and 0x20, game and difficulty 0..3, and for each the
S->C 0xb4 reason for progression bytes 0..0x2f. The reason is the answer's dword
at 0x6e1208, the table FUN_0056b180 (0x56b3a7) turns the answer with.
"""
import argparse
import hashlib
import itertools
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x569D80
NAME = "player_status_check"

CLOCK_FLAG = 0x883D54       # non-zero runs the time block
CLOCK_TABLE = 0x883D50      # the vtable whose +0x54 entry fills a FILETIME
COMPARE_SLOT = 0x6CC390     # the CompareFileTime import slot
FLAGS_WORD = 0x53FD40       # the flags word the status bits 4 and 8 weigh
VTABLE_TIME = 0x54          # the entry of that vtable that fills the FILETIME
REASONS = 0x6E1208          # dwords: the refusal's reason on the wire, by answer
FLAG_BIT = 0x800
REC_LEVEL = 0x6D            # the record byte the level is weighed against
REC_PAIR = 0x70             # the record word the status bit 0x20 weighs
REC_TIME = 0x74             # the record word the compare weighs
FILE_TIME = 0x190           # the FILETIME inside the stack word
REC_SIZE = 0x200
PAIR_BIT, TIME_BIT, FOUR_BIT, EIGHT_BIT = 0x20, 0x40, 0x4, 0x8
LEVEL_MASK = 0x1F
LEVEL_CUTS = (4, 5, 8, 10)  # the level cuts of the two record-byte ranges
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def frame_time():
    """The FILETIME the body fills on its own frame."""
    return _u32(emu.STACK + emu.STACK_SIZE - 0x1000 - 12 - 8)


class Rig:
    """One emulator for many runs; the clock, the compare and the flags word
    are the oracle's, and the body runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.table = machine.alloc(0x60)
        self.clock_time = bytes(8)
        self.compare_answer = 0
        self.flags_word = 0

    def install(self):
        m = self.machine
        stub = emu.STUB + 16 * (len(m.slots) + 1)
        m.slots[stub] = ("clock", self.clock)
        m.w32(self.table + VTABLE_TIME, stub)
        m.slots[m.r32(COMPARE_SLOT)] = ("CompareFileTime", self.compare)
        m.hook(FLAGS_WORD, self.flags, 0)

    def clock(self, e):
        slot = _u32(e.mu.reg_read(UC_X86_REG_ECX))
        self.machine.mu.mem_write(slot, self.clock_time)
        self.trace.append(("clock", slot))
        return (0, 0)                     # thiscall, no stack word

    def compare(self, e):
        first, second = _u32(e.arg(0)), _u32(e.arg(1))
        self.trace.append(("compare", first, second,
                           bytes(self.machine.read(second, 8))))
        return (_u32(self.compare_answer), 2)   # stdcall, two FILETIME pointers

    def flags(self, e):
        self.trace.append(("flags", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return self.flags_word

    def run(self, cfg):
        m = self.machine
        del self.trace[:]
        self.clock_time = cfg["clock_time"]
        self.compare_answer = cfg["compare"]
        self.flags_word = cfg["flags_word"]
        ret = m.call(FUNC, cfg["pointer"], ecx=cfg["record"], edx=cfg["status"],
                     limit=CALL_LIMIT)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        # the body's RET 4 pops its one stack word, so the stack ends where the
        # call started it
        want = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty: {esp:08x} "
                             f"(want {want:08x})")
        return ret, list(self.trace)


def self_check(machine):
    """The import slot the oracle replaces really is CompareFileTime."""
    slot = machine.r32(COMPARE_SLOT)
    if machine.slots.get(slot, ("", None))[0] != "CompareFileTime":
        raise SystemExit(f"the slot at {COMPARE_SLOT:#x} is not CompareFileTime")


def build(machine, seed, table, **overrides):
    """A player record, a pointer with a FILETIME at +0x190, and a status."""
    rng = random.Random(seed)
    cfg = dict(status=rng.choice((0, PAIR_BIT, TIME_BIT, FOUR_BIT, EIGHT_BIT,
                                  PAIR_BIT | FOUR_BIT, 0x1234, rng.randint(0, 0xFFFF))),
               rec_pair=rng.choice((0, 0, 1, rng.randint(0, 0xFFFF))),
               rec_time=rng.choice((0, 0, 1, rng.randint(0, 0xFFFF))),
               rec_level=rng.choice((0, 0, 1, 2, 3, rng.randint(0, 0xFF))),
               flags_word=rng.choice((0, FLAG_BIT, FLAG_BIT | 1, 1)),
               compare=rng.choice((-1, 0, 1, 2)),
               clock_off=rng.choice((False, True)),
               clock_time=bytes(rng.randrange(256) for _ in range(8)))
    cfg.update(overrides)
    cfg["table"] = table

    cfg["record"] = machine.alloc(REC_SIZE)
    machine.mu.mem_write(cfg["record"] + REC_LEVEL, bytes([cfg["rec_level"] & 0xFF]))
    machine.w32(cfg["record"] + REC_PAIR, cfg["rec_pair"])
    machine.w32(cfg["record"] + REC_TIME, cfg["rec_time"])
    cfg["pointer"] = machine.alloc(REC_SIZE)
    machine.w32(cfg["pointer"] + FILE_TIME, rng.randint(0, 0xFFFFFFFF))
    machine.w32(CLOCK_FLAG, 0 if cfg["clock_off"] else 1)
    machine.w32(CLOCK_TABLE, 0 if cfg["clock_off"] else table)
    return cfg


def model(cfg, claim=None):
    """The events and the answer the run should give; a claim plants one wrong
    rule the real code has to break."""
    events = []
    status = cfg["status"]
    pair = bool(status & PAIR_BIT)
    if claim == "level_mask_dropped":
        level = 0
    elif claim == "level_word_dropped":
        level = status >> 8
    else:
        level = (status >> 8) & LEVEL_MASK
    cuts = (3, 5, 8, 10) if claim == "level_cuts_moved" else LEVEL_CUTS

    if cfg["rec_pair"] == 0:
        if pair and claim != "pair_dropped":
            return events, (9 if claim == "pair_codes_swapped" else 8)
    elif not pair and claim != "pair_dropped":
        return events, (8 if claim == "pair_codes_swapped" else 9)

    if not cfg["clock_off"] and claim != "clock_dropped":
        events.append(("clock", frame_time()))
        asked = True if claim == "time_bit_dropped" else bool(status & TIME_BIT)
        if asked:
            events.append(("compare", _u32(cfg["pointer"] + FILE_TIME), frame_time(),
                           cfg["clock_time"]))
            answer = 0 if claim == "compare_dropped" else cfg["compare"]
            if claim == "compare_sign_flipped":
                answer = -answer
        else:
            answer = 0
        if answer > 0:
            if cfg["rec_time"] == 0 and claim != "time_checks_dropped":
                return events, (26 if claim == "time_codes_swapped" else 25)
        elif cfg["rec_time"] != 0 and claim != "time_checks_dropped":
            return events, (25 if claim == "time_codes_swapped" else 26)

    four = bool(status & FOUR_BIT)
    if claim == "four_bit_dropped":
        four = False
    bit = 0 if claim in ("flags_bit_dropped", "flags_word_dropped") \
        else cfg["flags_word"] & FLAG_BIT
    if not four:
        if claim != "flags_word_dropped":
            events.append(("flags", cfg["record"]))
        if bit:
            return events, 12
    else:
        eight = 0 if claim == "eight_bit_dropped" else status & EIGHT_BIT
        if eight:
            if claim == "flags_called_on_ten":
                events.append(("flags", cfg["record"]))
            return events, 10
        if claim != "flags_word_dropped":
            events.append(("flags", cfg["record"]))
        if not bit:
            return events, 11

    byte = 0 if claim == "level_byte_dropped" else cfg["rec_level"]
    if byte < 2:
        if byte != 0 and ((pair and level < cuts[1]) or level < cuts[0]):
            return events, 13
    elif (pair and level < cuts[3]) or level < cuts[2]:
        return events, 14
    return events, (1 if claim == "fit_answers_one" else 0)


def verify(rig, cfg, machine, claim=None):
    want_events, want_code = model(cfg, claim)
    code, got = rig.run(cfg)
    if got != want_events:
        raise CaseFailure(f"events {got!r} want {want_events!r}")
    if code != want_code:
        raise CaseFailure(f"the answer {code:#x} want {want_code:#x}")
    if machine.read(cfg["record"] + REC_LEVEL, 1) != bytes([cfg["rec_level"] & 0xFF]):
        raise CaseFailure(f"the record byte at +{REC_LEVEL:#x} moved")
    for offset, want in ((REC_PAIR, cfg["rec_pair"]), (REC_TIME, cfg["rec_time"])):
        got_field = machine.r32(cfg["record"] + offset)
        if got_field != want:
            raise CaseFailure(f"the record at +{offset:#x}: {got_field:#x} "
                              f"want {want:#x}")


FIXED = (
    ("fit", dict(status=0, rec_pair=0, rec_time=0, rec_level=0, clock_off=True)),
    ("pair_bit_set", dict(status=PAIR_BIT, rec_pair=1, rec_time=0, rec_level=0,
                          clock_off=True)),
    ("pair_bit_missing", dict(status=PAIR_BIT, rec_pair=0, rec_time=0, rec_level=0,
                              clock_off=True)),
    ("pair_word_set", dict(status=0, rec_pair=1, rec_time=0, rec_level=0, clock_off=True)),
    ("clock_off_with_time_bit", dict(status=TIME_BIT, rec_pair=0, rec_time=0,
                                     rec_level=0, clock_off=True)),
    ("time_bit_no_clock", dict(status=TIME_BIT | FOUR_BIT, rec_pair=0, rec_time=1,
                               rec_level=0, clock_off=True)),
    ("clock_plain", dict(status=PAIR_BIT, rec_pair=1, rec_time=0, rec_level=0)),
    ("time_newer", dict(status=TIME_BIT | FOUR_BIT, rec_pair=0, rec_time=0,
                        rec_level=0, compare=1)),
    ("time_newer_word_set", dict(status=TIME_BIT | FOUR_BIT, rec_pair=0, rec_time=1,
                                 rec_level=0, compare=1)),
    ("time_older", dict(status=TIME_BIT | FOUR_BIT, rec_pair=0, rec_time=1,
                        rec_level=0, compare=-1)),
    ("flags_four_clear", dict(status=0, rec_pair=0, rec_time=0, rec_level=0,
                              clock_off=True, flags_word=FLAG_BIT)),
    ("flags_four_set_bit", dict(status=FOUR_BIT, rec_pair=0, rec_time=0, rec_level=0,
                                clock_off=True, flags_word=0)),
    ("flags_eight", dict(status=FOUR_BIT | EIGHT_BIT, rec_pair=0, rec_time=0,
                         rec_level=0, clock_off=True, flags_word=0)),
    ("level_low_byte", dict(status=0x0100, rec_pair=0, rec_time=0, rec_level=1,
                            clock_off=True)),
    ("level_high_byte", dict(status=0x2300, rec_pair=0, rec_time=0, rec_level=2,
                             clock_off=True, flags_word=0)),
    ("level_pair_cut", dict(status=PAIR_BIT | 0x0400, rec_pair=1, rec_time=0,
                            rec_level=1, clock_off=True)),
    ("level_cut_four", dict(status=0x0300, rec_pair=0, rec_time=0, rec_level=1,
                            clock_off=True, flags_word=0)),
)


def write_cases(machine, path):
    """Game.exe's refusal reasons for each status, game and progression byte."""
    record, pointer = machine.alloc(REC_SIZE), machine.alloc(REC_SIZE)
    flags = [0]
    machine.hook(FLAGS_WORD, lambda e: flags[0], 0)
    machine.w32(CLOCK_FLAG, 0)
    lines = ["// Stock game.exe 1.14d, FUN_00569d80; tools/emu/player_status_check.py --inc.",
             "// status bits, expansion game, hardcore game, difficulty, S->C 0xb4's reason by progression byte (0: let in)"]
    for bits, pair, hardcore, difficulty in itertools.product(range(8), range(2), range(2), range(4)):
        status = (bits & 1) * FOUR_BIT | (bits >> 1 & 1) * EIGHT_BIT | (bits >> 2) * PAIR_BIT
        machine.w32(record + REC_PAIR, pair)
        machine.mu.mem_write(record + REC_LEVEL, bytes([difficulty]))
        flags[0] = FLAG_BIT * hardcore
        reasons = []
        for progression in range(0x30):
            answer = machine.call(FUNC, pointer, ecx=record, edx=status | progression << 8, limit=CALL_LIMIT)
            reasons.append(machine.r32(REASONS + 4 * answer))
        lines.append(f"{{ {status:#x}u, {pair}, {hardcore}, {difficulty}, {{ {', '.join(map(str, reasons))} }} }},")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(lines) - 2} rows of {0x30} written to {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", type=Path, metavar="FILE", help="write the C++ test's cases")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    self_check(machine)
    rig = Rig(machine)
    if args.inc:
        write_cases(machine, args.inc)
        return
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, rig.table, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made, rig.table)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("pair_dropped", "pair_codes_swapped", "clock_dropped",
                  "compare_dropped", "compare_sign_flipped", "time_bit_dropped",
                  "time_checks_dropped", "time_codes_swapped", "flags_bit_dropped",
                  "four_bit_dropped", "eight_bit_dropped", "flags_called_on_ten",
                  "flags_word_dropped", "level_mask_dropped", "level_word_dropped",
                  "level_byte_dropped", "level_cuts_moved", "fit_answers_one")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, rig.table, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe, rig.table)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
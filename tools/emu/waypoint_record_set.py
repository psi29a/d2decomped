# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00660ec0 (waypoint_record_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python waypoint_record_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00660ec0

Two stack words, plain RET 8: the waypoint record and a bit number. The
count at 0x746424 must read 0x70; entry n of the table at 0x746428 is a
dword whose low word is a word-slot index and whose high word is an OR
mask (act1-end.md:733: "Bit table 0x746428 = {u16 word, u16 mask}[0x70]
(count at 0x746424)"). The body ORs the mask into record's word slot and
returns; a null record, a count other than 0x70 or a bit number of 0x70
or more each take the internal-error path (lines 0xed, 0xee and 0xf1)
through FUN_00408090, FUN_00408a60 with the empty string at 0x6cc837 and
the fatal exit FUN_00681e09(-1), which stock game.exe never returns from.
Stock only ever reaches entry 0x6f; the table's entry 0x70 is set here too
so one mutation can be shown to matter. quest_waypoint_activate.py hooks
this function as its "set" callee and claims nothing of its inside, and
act_hop_landing.py hooks it away as well, so this is its first claim.

Mutants, each on the model side only: the null-record gate ignored; the
count gate ignored; the bit-number bound inclusive; a mask assigned where
the code ORs it into bits already set; the table read one entry off; the
entry's two words swapped. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x660EC0
M32 = 0xFFFFFFFF

COUNT_VAR = 0x746424                  # the table's entry count; must read 0x70
TABLE = 0x746428                      # {u16 slot, u16 mask} per bit number
ENTRIES = 0x70                        # stock gates every bit number below this
STRING = 0x6CC837                     # the empty string the diagnostic gets
ASSERT_RETURN = 0xCAFEBABE            # what the FUN_00408090 hook hands back
FATAL_STATUS = (-1) & M32             # what the exit hook records from its argument
REC = 0x2A100000                      # the record this oracle scripts itself in main()
BUFFER = 32                           # room for any word slot the table names


class Rig:
    """Hooks the three diagnostic callees; records their arguments."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(0x408090, self.assert_address, 0)
        machine.hook(0x408A60, self.report, 0)
        machine.hook(0x681E09, self.fatal, 1)

    def assert_address(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return ASSERT_RETURN

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def fatal(self, machine):
        """The exit stock never returns from: stop the emulation right here."""
        self.calls.append(("fatal", machine.arg(0)))
        machine.mu.emu_stop()
        return 0


def pattern(index):
    """A record's starting bytes: no word repeats itself or another."""
    return bytes(((i * 31 + index * 7 + (i >> 3)) & 0x7F) | 0x80 for i in range(BUFFER))


def expect(case, null_skips=False, count_ignored=False, bound_inclusive=False,
           or_assigns=False, entry_off_by_one=False, words_swap=False):
    """The (calls, record bytes) a case must leave; each flag is one mutant's bend."""
    calls = []
    record = bytearray(case["start"])
    entries = {n: case["entries"].get(n, stock_value(n)) for n in range(ENTRIES + 2)}
    number = case["number"] & 0xFFFF
    if case["record"] == 0 and not null_skips:
        return ([("assert", 0xED), ("report", STRING, ASSERT_RETURN),
                 ("fatal", FATAL_STATUS)], record)
    if case["count"] != 0x70 and not count_ignored:
        return ([("assert", 0xEE), ("report", STRING, ASSERT_RETURN),
                 ("fatal", FATAL_STATUS)], record)
    last = ENTRIES if bound_inclusive else ENTRIES - 1
    if number > last:
        return ([("assert", 0xF1), ("report", STRING, ASSERT_RETURN),
                 ("fatal", FATAL_STATUS)], record)
    index = number + 1 if entry_off_by_one else number
    slot, mask = entries[index]
    if words_swap:
        slot, mask = mask, slot
    word = case["record"] + 2 * slot
    value = int.from_bytes(emu_read(case, word, 2), "little")
    written = mask if or_assigns else value | mask
    record[2 * slot:2 * slot + 2] = written.to_bytes(2, "little")
    return (calls, bytes(record))


def emu_read(case, word_address, size):
    """The two bytes currently at a record word address in the scripted buffer."""
    offset = word_address - case["record"]
    return case["start"][offset:offset + size] if 0 <= offset else b"\x00\x00"


def scenario(machine, case):
    """Write the count variable, every table entry and the record itself."""
    machine.w32(COUNT_VAR, case["count"])
    for number in range(ENTRIES + 1):
        slot, mask = case["entries"].get(number, stock_value(number))
        machine.mu.mem_write(TABLE + 4 * number, (slot | mask << 16).to_bytes(4, "little"))
    if case["record"]:
        machine.mu.mem_write(case["record"], case["start"])


def stock_value(number):
    """The image's entry for one bit number: word 1 + n/16, mask 1 << (n%16)."""
    return (1 + number // 16, 1 << number % 16)


FIXED_CASES = [
    # A stock bit: entry (2, 8), so word slot 2 takes mask 0x0100 and nothing else moves.
    {"record": REC, "count": 0x70, "number": 48, "entries": {}, "start": pattern(1)},
    # Bit 0 on a record whose words all carry other bits: an assign would erase them.
    {"record": REC, "count": 0x70, "number": 0, "entries": {}, "start": pattern(2)},
    # A null record asserts line 0xed even with the count valid.
    {"record": 0, "count": 0x70, "number": 5, "entries": {}, "start": pattern(3)},
    # The record-null gate comes first: a wrong count behind it still asserts 0xed.
    {"record": 0, "count": 0x6F, "number": 5, "entries": {}, "start": pattern(4)},
    # A valid record with the wrong count asserts line 0xee.
    {"record": REC, "count": 0x6F, "number": 9, "entries": {}, "start": pattern(5)},
    # The caller's index carries garbage above bit 15; only the word counts.
    {"record": REC, "count": 0x70, "number": 0xAB30, "entries": {}, "start": pattern(6)},
    # Bit number 0x70 is past the stock bound and asserts line 0xf1; entry 0x70 is set
    # here so the inclusive-bound mutation has a deterministic result to diverge to.
    {"record": REC, "count": 0x70, "number": 0x70,
     "entries": {0x70: (3, 0x800)}, "start": pattern(7)},
    # Entries around 10 differ from it, so reading one entry off changes the word slot.
    {"record": REC, "count": 0x70, "number": 10,
     "entries": {9: (7, 0x200), 10: (2, 8), 11: (6, 0x400)}, "start": pattern(8)},
    # Entry 47's words swapped would take mask 9 as a slot number 0x100 wide.
    {"record": REC, "count": 0x70, "number": 47, "entries": {47: (9, 0x0100)},
     "start": pattern(9)},
]


def make_case(rng):
    """A scripted world: any record or null, a count at the boundary or off it, a bit
    number up to the table plus one, and custom entries where they help."""
    record = REC if rng.random() < 0.8 else 0
    count = rng.choice((0x70, 0x70, 0x6F, 0x71, M32, rng.randrange(1 << 16)))
    number = rng.choice((rng.randrange(ENTRIES), rng.randrange(ENTRIES + 1),
                         rng.randrange(1 << 16)))
    entries = {}
    for _ in range(rng.randrange(0, 3)):
        spot = rng.randrange(-1, ENTRIES + 2)
        if 0 <= spot:
            entries[spot] = (rng.choice((0, 1, 9, rng.randrange(BUFFER // 2))),
                             rng.choice((0x8000, 3, rng.getrandbits(16))))
    return {"record": record, "count": count, "number": number, "entries": entries,
            "start": bytes(rng.randrange(256) for _ in range(BUFFER))}


def verify(machine, rig, case, bend=None):
    """Run the real function and diff the recorded calls and record against the model;
    `bend` is one mutant's defect in the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    rig.calls.clear()
    scenario(machine, case)
    machine.call(ADDR, case["record"], case["number"], limit=5_000)
    stopped = machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC
    want_calls, want_record = expect(case, **(bend or {}))
    problems = []
    if rig.calls != want_calls:
        problems.append(f"calls {rig.calls}, the model says {want_calls}")
    got = machine.read(case["record"], BUFFER) if case["record"] else b""
    if case["record"] and got != want_record:
        diff = [i for i in range(BUFFER) if got[i] != want_record[i]]
        problems.append(f"record differs at {diff[:6]}")
    if stopped and not any(call[0] == "fatal" for call in rig.calls):
        problems.append("stopped without the fatal exit")
    if not stopped:
        if (machine.mu.reg_read(UC_X86_REG_ESP) & M32) != entry_stack:
            problems.append("stack not back at its entry through a plain RET 8")
    return problems


MUTATION_BENDS = {
    "null_record_tolerated": {"null_skips": True},
    "count_check_ignored": {"count_ignored": True},
    "bound_inclusive": {"bound_inclusive": True},
    "mask_assigned_not_orred": {"or_assigns": True},
    "table_read_one_entry_off": {"entry_off_by_one": True},
    "entry_words_swapped": {"words_swap": True},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = [dict(fixed) for fixed in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        problems = verify(machine, rig, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} waypoint_record_set")

    if args.mutation_check:
        for name, bend in MUTATION_BENDS.items():
            caught = None
            for index, case in enumerate(cases):
                problems = verify(machine, rig, case, bend)
                if problems:
                    caught = (index, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {name} not caught")
            print(f"caught FUN_{ADDR:08x}.{name} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()
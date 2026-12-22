# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's state_words_clear FUN_00639ee0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python state_words_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00639ee0

    00639ee0  PUSH EBP
    00639ee1  MOV EBP,ESP
    00639ee3  MOV EAX,[EBP + 0x8]          ; one stack word, the unit
    00639ee6  PUSH EAX
    00639ee7  CALL 0x00625be0              ; the unit's state words; its exits are `RET 4` and `RET 0xc`
    00639eec  MOV ECX,EAX
    00639eee  TEST ECX,ECX
    00639ef0  JZ 0x00639f1a                ; nothing there: no fill at all
    00639ef2  MOV EDX,[0x00744304]         ; the data tables
    00639ef8  MOV EAX,[EDX + 0xc4]         ; their state count
    00639efe  ADD EAX,0x1f
    00639f01  CDQ                          ; the sign of that sum ...
    00639f02  AND EDX,0x1f                 ; ... masked to 31, added back and shifted down
    00639f05  ADD EAX,EDX
    00639f07  SAR EAX,0x5
    00639f0a  ADD EAX,EAX                  ; then multiplied by four: a byte count
    00639f0c  ADD EAX,EAX
    00639f0e  PUSH EAX                     ; three words for the fill: how many, nothing and where
    00639f0f  PUSH 0x0
    00639f11  PUSH ECX
    00639f12  CALL 0x00681ef0              ; which reads [ESP + 4], [ESP + 8] and [ESP + 0xc]
    00639f17  ADD ESP,0xc                  ; ... so the caller drops them and it pops nothing
    00639f1a  POP EBP
    00639f1b  RET 0x4

(`Disasm 00639EE0..00639F60`, 49 instructions, read on 2026-12-21; this entry ends at the `RET 0x4`
of 0x639f1b and a sibling that walks the same words starts at 0x639f20.) names.tsv:3543 and
unnamed-frontier.md:421 carry this name; `XrefsTo 00639ee0` on 2026-12-21 lists one call site,
0x55327e in FUN_00553220.

The state getter is hooked with the word it pops and answers a block this case plants or nothing; the
fill is hooked reading the three words its caller leaves for it. Those two calls are the claim here,
together with the byte count game.exe computes rather than the bytes they would write, since a hooked
fill writes none. The data tables global points at a block whose `+0xc4` holds a drawn count, so that
count's rounding is checked on every case, and the unit block, the state block, the tables block and
the stack around the entry `ESP` are compared whole afterwards. Observables: the two logs, those three
blocks, seven registers and `ESP`. Fixed cases walk counts of zero, one, 31, 32, -1, -31, -32, a large
positive count and a getter that answers nothing; random cases draw those. `--mutation-check` plants
one defect at a time in the model: `getter_not_called`, `null_test_inverted`, `null_block_still_filled`,
`fill_call_skipped`, `unit_word_dropped`, `destination_is_the_unit`, `fill_is_one`,
`destination_and_fill_swapped`, `count_read_one_offset_up`, `count_read_one_offset_down`,
`rounding_dropped`, `sign_mask_dropped`, `shift_by_four`, `size_not_multiplied`, `state_block_touched`,
`tables_window_touched`, `stack_above_written`, `eax_left_as_it_came`, `ecx_clobbered`, `edx_clobbered`,
`ebx_clobbered`, `esi_clobbered`, `edi_clobbered`, `ebp_not_restored`, `saved_ebp_missing` and
`esp_off_by_four`.

d2d has no counterpart of this clear compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x639EE0                          # state_words_clear: one stack word, cleaned by its RET 4
STATE_GETTER = 0x625BE0                  # the unit's state words; it pops its own word (RET 4)
FILL = 0x681EF0                          # reads three words and leaves the caller to drop them
GETTER_RETURNS_TO = 0x639EEC             # the word that call leaves under the saved EBP
FILL_RETURNS_TO = 0x639F17               # and the one the fill's call leaves
TABLES_GLOBAL = 0x744304                 # the data tables pointer this function reads
COUNT_OFF = 0xC4                         # the state count inside those tables

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the return word and one argument
ESP_AFTER_RET = ENTRY_ESP + 8            # RET 4 pops the return word and that argument
STACK_DEPTH = 0x20
UNIT = emu.HEAP + 0x50000                # the unit this function is handed
STATE_BLOCK = emu.HEAP + 0x60000         # what the state getter answers
TABLES = emu.HEAP + 0x70000              # the data tables block whose +0xc4 holds a count
BLOCK_SIZE = 0x100
TABLES_SIZE = 0x100
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read signed, which is how the CDQ and the SAR below read it."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def incoming_of(seed):
    """The registers a caller leaves behind; this function saves only EBP."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


class Case:
    """The count in those tables, the seed and whether the getter answers a block."""

    def __init__(self, count=32, seed=1, answers=True):
        self.count = mask(count)
        self.seed = seed
        self.answers = answers

    def __repr__(self):
        block = "a block" if self.answers else "nothing"
        return f"count {signed(self.count)} seed {self.seed} getter answers {block}"


def fixed_cases():
    """Counts of zero, one, 31, 32 and -1, the two counts around a rounding step, a large positive
    count and a getter that answers nothing."""
    return (Case(0, 1), Case(1, 2), Case(31, 3), Case(32, 4), Case(mask(-1), 5),
            Case(mask(-31), 6), Case(mask(-32), 7), Case(0x7FFFFFFF, 8), Case(32, 9, answers=False))


def random_case(rng):
    """A count near the rounding steps and a seed of its own."""
    count = rng.choice((0, 1, 31, 32, 33, mask(-1), mask(-31), mask(-32), MASK32, rng.getrandbits(32)))
    return Case(count, rng.getrandbits(24), rng.random() > 0.15)


def count_read(case, mutation=None):
    """The word from those tables that this implementation takes as the state count."""
    if mutation == "count_read_one_offset_up":
        return mask(case.count + 1)                      # one dword further into the tables
    if mutation == "count_read_one_offset_down":
        return mask(case.count - 1)
    return case.count


def byte_count(case, mutation=None):
    """The byte count game.exe computes: that sum rounded up to a dword and multiplied by four."""
    total = signed(count_read(case, mutation)) + 31
    sign = 0x1F if signed(total) < 0 else 0               # CDQ then AND EDX,0x1f
    if mutation == "sign_mask_dropped":
        sign = 0
    words = (signed(count_read(case, mutation)) if mutation == "rounding_dropped" else signed(total + sign))
    shift = 4 if mutation == "shift_by_four" else 5
    size = mask(words >> shift)                            # the SAR of that sum ...
    return mask(size * (1 if mutation == "size_not_multiplied" else 4))   # ... then times four


def sign_mask_of(count):
    """What CDQ leaves and `AND EDX,0x1f` keeps: 31 for a sum below nothing and nothing above it,
    which is the word left in EDX when a fill follows."""
    return 0x1F if signed(signed(count) + 31) < 0 else 0


def blocks_answered(case, mutation=None):
    """Whether the state getter answered a block on this run as this model reads it."""
    return (not case.answers) if mutation == "null_test_inverted" else case.answers


def fill_runs(case, mutation=None):
    """Whether that fill is called: only when a block was answered, unless a defect drops the test."""
    if mutation == "fill_call_skipped":
        return False
    return blocks_answered(case, mutation) or mutation == "null_block_still_filled"


def events_for(case, mutation=None):
    """The two calls: the getter with that unit, then the fill with the block, nothing and that count."""
    events = ()
    if mutation != "getter_not_called":
        unit = UNIT if mutation != "unit_word_dropped" else 0
        events += (("state_words", mask(unit)),)
    if not fill_runs(case, mutation):
        return events

    destination = STATE_BLOCK if blocks_answered(case, mutation) else 0
    fill = 1 if mutation == "fill_is_one" else 0
    if mutation == "destination_is_the_unit":
        destination = UNIT
    size = byte_count(case, mutation)
    if mutation == "destination_and_fill_swapped":
        events += (("fill", mask(fill), mask(destination), size),)
    else:
        events += (("fill", mask(destination), mask(fill), size),)
    return events


def answer_of(case):
    """What that fill answers, a word of its own so no register can pass for an untouched one."""
    return mask(0x681EF0 + (case.seed & 0xFF))


def model(case, mutation=None):
    """The observables for that count."""
    incoming = incoming_of(case.seed)
    registers = dict(incoming)
    if mutation == "eax_left_as_it_came":
        registers["eax"] = incoming["eax"]               # a port that keeps its own word instead
    elif fill_runs(case, mutation) and mutation != "getter_not_called":
        registers["eax"] = answer_of(case)               # the fill's own answer is what this returns
    else:
        registers["eax"] = STATE_BLOCK if case.answers else 0

    # The block's pointer stays in ECX from the test onward, and EDX keeps that masked sign word.
    if mutation != "ecx_clobbered":
        registers["ecx"] = STATE_BLOCK if case.answers else 0
    if fill_runs(case, mutation):
        registers["edx"] = sign_mask_of(case.count)
    for name in ("edx", "ebx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0x11000000 + (case.seed & 0xFFFF)
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4

    state_block = pattern(BLOCK_SIZE, mask(case.seed + STATE_BLOCK))
    if mutation == "state_block_touched":
        state_block = b"\x00" * 8 + state_block[8:]
    tables = bytearray(pattern(TABLES_SIZE, mask(case.seed + TABLES)))
    tables[COUNT_OFF: COUNT_OFF + 4] = case.count.to_bytes(4, "little")
    if mutation == "tables_window_touched":
        tables[0] = 0x7A

    # Below the entry ESP: the saved EBP at the top, then each call's own pushes and return word.
    below = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    calls_getter = mutation != "getter_not_called"
    if calls_getter:
        slot = STACK_DEPTH - 8
        below[slot: slot + 4] = UNIT.to_bytes(4, "little")           # the unit word it is handed
        below[slot - 4: slot] = GETTER_RETURNS_TO.to_bytes(4, "little")
    if fill_runs(case, mutation):
        size = byte_count(case, mutation)
        destination = STATE_BLOCK if blocks_answered(case, mutation) else 0
        value = 1 if mutation == "fill_is_one" else 0
        slot = STACK_DEPTH - 8
        below[slot: slot + 4] = size.to_bytes(4, "little")           # how many, then nothing ...
        below[slot - 4: slot] = value.to_bytes(4, "little")
        below[slot - 8: slot - 4] = destination.to_bytes(4, "little")   # ... then where
        below[slot - 12: slot - 8] = FILL_RETURNS_TO.to_bytes(4, "little")
    saved = STACK_DEPTH - 4
    below[saved: saved + 4] = (0 if mutation == "saved_ebp_missing" else
                               incoming_of(case.seed)["ebp"]).to_bytes(4, "little")
    above = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")            # the harness's return word ...
    above[4:8] = UNIT.to_bytes(4, "little")                     # ... then that one argument
    if mutation == "stack_above_written":
        above[STACK_DEPTH - 4: STACK_DEPTH] = b"\x00\x00\x00\x00"

    return {"events": events_for(case, mutation), "state_block": state_block, "tables": bytes(tables),
            "below": bytes(below), "above": bytes(above), "registers": registers,
            "esp": ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0)}


MUTATIONS = ("getter_not_called", "null_test_inverted", "null_block_still_filled",
             "fill_call_skipped", "unit_word_dropped", "destination_is_the_unit", "fill_is_one",
             "destination_and_fill_swapped", "count_read_one_offset_up", "count_read_one_offset_down",
             "rounding_dropped", "sign_mask_dropped", "shift_by_four", "size_not_multiplied",
             "state_block_touched", "tables_window_touched", "stack_above_written",
             "eax_left_as_it_came", "ecx_clobbered", "edx_clobbered", "ebx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_not_restored", "saved_ebp_missing",
             "esp_off_by_four")


class Rig:
    """One emulator; both callees hooked and the blocks replanted for every case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        self.answer = 0
        machine.hook(STATE_GETTER, lambda current: self.on_state_words(current), 1)
        machine.hook(FILL, lambda current: self.on_fill(current), 0)

    def on_state_words(self, machine):
        """The unit it was given, then the block this case answers."""
        self.events += (("state_words", mask(machine.arg(0))),)
        return self.answer

    def on_fill(self, machine):
        """The three words left for it: where, with what and how many."""
        self.events += (("fill", mask(machine.arg(0)), mask(machine.arg(1)), mask(machine.arg(2))),)
        return self.fill_answer

    def run(self, case):
        """Plant the blocks for that count, then call."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.answer = STATE_BLOCK if case.answers else 0
        self.fill_answer = answer_of(case)
        mu.mem_write(UNIT, pattern(BLOCK_SIZE, mask(case.seed)))
        mu.mem_write(STATE_BLOCK, pattern(BLOCK_SIZE, mask(case.seed + STATE_BLOCK)))
        tables = bytearray(pattern(TABLES_SIZE, mask(case.seed + TABLES)))
        tables[COUNT_OFF: COUNT_OFF + 4] = case.count.to_bytes(4, "little")
        mu.mem_write(TABLES, bytes(tables))
        machine.w32(TABLES_GLOBAL, TABLES)               # the tables pointer this function reads
        mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, mask(case.seed)))
        mu.mem_write(ENTRY_ESP, pattern(STACK_DEPTH, mask(case.seed)))

        machine.call(FUNC, UNIT, limit=CALL_LIMIT, regs=incoming_of(case.seed))   # EAX is read below
        return {"events": self.events, "state_block": bytes(mu.mem_read(STATE_BLOCK, BLOCK_SIZE)),
                "tables": bytes(mu.mem_read(TABLES, TABLES_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_DEPTH)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        if got["events"] != want["events"]:
            return (f"case {number} FUN_{FUNC:08x} {case!r} events: got={got['events']!r} "
                    f"want={want['events']!r}")
        for key in ("state_block", "tables", "below", "above", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} state_words_clear "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004A9A00 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python picker_row_add.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004A9A00

`picker_row_add` (the gap map's 133 bytes at 0x4a9a00, last instruction
RET 0x8 at 0x4a9a82; EAX an x coordinate, EDX a y coordinate, ESI the skill
record the caller holds, two stack words: a direction word and a panel-first
word):

    EDI := EAX
    [MOVZX byte [0x7c06c0]] * 4 + 0x7c0300] := EDI   ; x table slot of the picker's
                                                   ; count (skills.md's picker state block)
    MOVZX ECX, byte [0x7c06c0]
    PUSH 0x23d ; PUSH 0x6da474 ; PUSH ESI           ; line 573 and a string, the record
    [ECX*4 + 0x7c03f0] := EDX                       ; y table slot
    CALL FUN_00643ce0                               ; the tooltip handle; runs hooked
    MOVZX ECX, byte [0x7c06c0]
    PUSH 0
    [ECX*4 + 0x7c04e0] := EAX                       ; the handle's slot
    MOVZX EDX, byte [0x7c06c0]
    PUSH 0 ; PUSH 0
    EAX := &([EDX*4 + 0x7c05d0])                    ; the item id slot beside it
    PUSH EAX ; PUSH ESI
    CALL FUN_00643b00                               ; the record accessor (skills.md),
                                                   ; hooked here, its answer unused
    ECX := [EBP+0xc]                                ; the panel-first word
    byte [0x7c06c0] += 1                            ; the picker's count grows
    dword [0x7c06c1] := ECX                         ; the panel-first flag (a dword!)
    [EBP+8] == 0 -> EAX := EDI - 0x30, RET 0x8      ; the column step: minus 48
    else          -> EAX := EDI + 0x30, RET 0x8     ; or plus 48 (skills.md: "Column X
                                                   ; step for the picker is +/-48")

Its one caller per XrefsTo on 2026-12-24 is an unconditional call from
FUN_004AA3A0 at 0x4aa5b6, the picker's row loop (skills.md). The tables are
the picker state block skills.md describes: x at 0x7c0300, y at 0x7c03f0,
the handles at 0x7c04e0, the item ids at 0x7c05d0, the count byte at
0x7c06c0 and the panel-first flag behind it (a dword store at 0x7c06c1).

Hook rationale: FUN_00643CE0 builds the tooltip handle from the record with
the line word 0x23d (spellsel.cpp line 573, skills.md) and FUN_00643B00 is
the record accessor cited above it; both are hooked so each case scripts the
handle and logs every argument word. The function itself writes only the four
table cells at its own count index, the count byte and the panel-first dword,
so the observables are those cells (plus canaries at untouched indices), the
event log and the return value. Fixed cases run the plus and minus arms with
distinct direction and panel words, three different start counts and a null
record; random cases draw them all. Every mutant is caught by a fixed case,
so `--count 1` proves the same as the full run. The mutants:
x_store_base_off_by_4, count_increment_before_stores, handle_not_stored,
flag_from_direction_word, count_not_incremented, sign_inverted,
direction_flag_ignored, record_fill_ptr_at_handle_base,
tooltip_line_word_off_by_one, panel_flag_not_stored.

Re-check: Ghidra headless `Disasm 0x4A9A00 0x4A9A86`, `XrefsTo 0x4A9A00`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A9A00                  # picker_row_add
X_TABLE = 0x7C0300               # the picker's x table
Y_TABLE = 0x7C03F0               # its y table
HANDLE_TABLE = 0x7C04E0          # the tooltip handle slots
ITEM_TABLE = 0x7C05D0            # the item id slots beside them
STATE_WORD = 0x7C06C0            # the count byte; the panel-first dword at +1
TOOLTIP = 0x643CE0               # the tooltip handle builder, hooked here
RECORD_FILL = 0x643B00           # the record accessor (skills.md), hooked here
LINE_WORD = 0x23D                # spellsel.cpp line 573
MISC_STRING = 0x6DA474           # its second word, passed through

# The canary values planted at indices 0..5 before every call; the case's own
# stores must overwrite exactly one index of each table.
CELLS = range(6)
X_JUNK = {i: 0x1000 + i for i in CELLS}
Y_JUNK = {i: 0x2000 + i for i in CELLS}
H_JUNK = {i: 0x3000 + i for i in CELLS}
STATE_JUNK = bytes((0x00, 0xA5, 0xA5, 0xA5))  # bytes at +1..+4 before the store
STATE_CANARY = 0x5A                             # untouched byte at +5

CALL_LIMIT = 20000

MUTATIONS = ("x_store_base_off_by_4", "count_increment_before_stores",
             "handle_not_stored", "flag_from_direction_word",
             "count_not_incremented", "sign_inverted", "direction_flag_ignored",
             "record_fill_ptr_at_handle_base", "tooltip_line_word_off_by_one",
             "panel_flag_not_stored")

OBSERVABLES = ("events", "memory", "ret")


def observed_addresses():
    """The cells the run reports: three table windows and the state word."""
    addresses = []
    for index in CELLS:
        addresses.append(X_TABLE + 4 * index)
        addresses.append(Y_TABLE + 4 * index)
        addresses.append(HANDLE_TABLE + 4 * index)
    addresses.extend((STATE_WORD, STATE_WORD + 1, STATE_WORD + 2))
    return tuple(addresses)


OBSERVED = observed_addresses()


class Rig:
    """One emulator; each case plants the canary tables and calls with the
    case's registers. The two helpers are hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.handle_value = 0
        machine = self.machine
        # both callees pop their own pushed words: no ADD ESP follows either
        # call, and FUN_00643B00 takes five (node plus four out slots)
        machine.hook(TOOLTIP, self.on_tooltip, 3)
        machine.hook(RECORD_FILL, self.on_record_fill, 5)

    def on_tooltip(self, c):
        """The tooltip handle builder: log the record and both constant words,
        answer the scripted handle."""
        record = c.arg(0) & MASK
        first = c.arg(1) & MASK
        line = c.arg(2) & MASK
        self.events.append(("tooltip", record, first, line))
        return self.handle_value

    def on_record_fill(self, c):
        """The record accessor: log the record, the slot pointer and the three
        null words; answer 0 (the function ignores the answer)."""
        record = c.arg(0) & MASK
        slot = c.arg(1) & MASK
        second = c.arg(2) & MASK
        third = c.arg(3) & MASK
        fourth = c.arg(4) & MASK
        self.events.append(("record_fill", record, slot, second, third, fourth))
        return 0

    def setup(self, case):
        machine = self.machine
        self.events = []
        for index in CELLS:
            machine.w32(X_TABLE + 4 * index, X_JUNK[index])
            machine.w32(Y_TABLE + 4 * index, Y_JUNK[index])
            machine.w32(HANDLE_TABLE + 4 * index, H_JUNK[index])
        initial = (bytes((case.get("count0", 0) & 0xFF,)) + STATE_JUNK
                   + bytes((STATE_CANARY,)))
        machine.mu.mem_write(STATE_WORD, initial)
        self.handle_value = case.get("handle", 0) & MASK

    def run(self, case):
        """Call FUN_004A9A00 with the case's registers and two stack words and
        check it returns cleanly; its answer is the return value."""
        machine = self.machine
        eax = machine.call(FUNC, case.get("direction", 0) & MASK,
                           case.get("panel_first", 0) & MASK,
                           edx=case["y"] & MASK, regs={"eax": case["x"] & MASK,
                                                       "esi": case.get("record", 0) & MASK},
                           limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return eax & MASK

    def memory(self):
        return {address: self.machine.r32(address) for address in OBSERVED}


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    count0 = case.get("count0", 0) & 0xFF
    # every read of the count sees count0 + 1 when the increment moved first
    index = (count0 + 1) if mutation == "count_increment_before_stores" else count0

    record = case.get("record", 0) & MASK
    line = LINE_WORD + 1 if mutation == "tooltip_line_word_off_by_one" else LINE_WORD
    events.append(("tooltip", record, MISC_STRING, line))
    handle = case.get("handle", 0) & MASK

    x_base = X_TABLE + (4 if mutation == "x_store_base_off_by_4" else 0)
    fill_base = HANDLE_TABLE if mutation == "record_fill_ptr_at_handle_base" else ITEM_TABLE
    events.append(("record_fill", record, fill_base + 4 * index, 0, 0, 0))

    # the cells: canaries except where this case's stores land
    memory = {}
    for cell in CELLS:
        memory[X_TABLE + 4 * cell] = X_JUNK[cell]
        memory[Y_TABLE + 4 * cell] = Y_JUNK[cell]
        memory[HANDLE_TABLE + 4 * cell] = H_JUNK[cell]
    x_address = x_base + 4 * index
    if x_address in memory:
        memory[x_address] = case["x"] & MASK
    else:                                   # the off-by-4 base can leave the window
        pass
    memory[Y_TABLE + 4 * index] = case["y"] & MASK
    if mutation != "handle_not_stored":
        memory[HANDLE_TABLE + 4 * index] = handle

    # the state word: the count byte, then the panel-first dword at +1
    final_count = count0 if mutation == "count_not_incremented" else (count0 + 1) & 0xFF
    if mutation == "panel_flag_not_stored":
        flag_bytes = STATE_JUNK
    elif mutation == "flag_from_direction_word":
        flag_bytes = (case.get("direction", 0) & MASK).to_bytes(4, "little")
    else:
        flag_bytes = (case.get("panel_first", 0) & MASK).to_bytes(4, "little")
    state_bytes = bytes((final_count,)) + flag_bytes + bytes((STATE_CANARY,))
    for offset in range(3):
        memory[STATE_WORD + offset] = int.from_bytes(state_bytes[offset:offset + 4], "little")

    # the column step: plus 48 on a nonzero direction word, minus otherwise
    x_value = case["x"] & MASK
    direction = case.get("direction", 0) & MASK
    plus_arm = (direction != 0) if mutation != "direction_flag_ignored" else False
    if mutation == "sign_inverted":
        plus_arm = not plus_arm
    ret = (x_value + 0x30) & MASK if plus_arm else (x_value - 0x30) & MASK
    return {"events": events, "memory": memory, "ret": ret}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    return [
        {"count0": 0, "x": 80, "y": 100, "record": 0x200010,      # plus arm from index 0
         "direction": 1, "panel_first": 3, "handle": 0xBEEF01},
        {"count0": 2, "x": 128, "y": 200, "record": 0x200020,     # minus arm; the
         "direction": 0, "panel_first": 7, "handle": 0xCAFE02},   # panel word differs
        {"count0": 1, "x": 64, "y": 72, "record": 0,              # from index 1 with a
         "direction": 2, "panel_first": 9, "handle": 0xD0D003},   # null record
        {"count0": 5, "x": 0, "y": 0, "record": 0x200040,         # x at zero wraps the
         "direction": 0xFFFFFFFE, "panel_first": 0x123456, "handle": 0xE0E004},
        {"count0": 4, "x": 96, "y": 120, "record": 0x200050,     # panel flag uses all
         "direction": 1, "panel_first": 0x89ABCDEF, "handle": 0xF0F005},  # four bytes
    ]


def random_case(rng):
    """A random start count, coordinates, record, words and handle."""
    return {"count0": rng.randrange(0, 4),
            "x": rng.choice((rng.getrandbits(32), rng.getrandbits(16))),
            "y": rng.getrandbits(32),
            "record": rng.choice((0, rng.randrange(0x20000000, 0x30000000))),
            "direction": rng.choice((0, 1, rng.getrandbits(32))),
            "panel_first": rng.getrandbits(32),
            "handle": rng.getrandbits(32)}


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got_ret = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X} {brief(case)}: {err}"
        got = {"events": list(rig.events), "memory": rig.memory(), "ret": got_ret}
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} picker_row_add")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
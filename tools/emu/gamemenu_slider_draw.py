# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's game-menu slider draw, FUN_0047e9a0.

Run: cd tools/emu; .venv/bin/python -u gamemenu_slider_draw.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0047e9a0

Read from the disassembly (0x47e9a0..0x47ea60, RET 4) and from
cel-descriptor-draw.md, which documents `FUN_004f6480` as the renderer's own
cel slot and `0x681ef0` as the CRT memset: one stack word gates the whole
function, and with it zero nothing happens and EAX comes back as it went in.
Otherwise the slider count is 8 while `[0x7bc978]` reads 0 and 7 when it does
not (0x47e9b9..0x47e9c2), and for each index below that count a 0x48-byte
descriptor goes to the slot. A slider whose word at `[0x7bc8f8 + i*4]` reads 1
clears the descriptor at EBP - 0x48 and stores the value at `[0x7bc918 + i*4]`
plus one (0x47e9e0..0x47e9fc); any other reading clears the one at EBP - 0x90
and stores that value unchanged (0x47ea04..0x47ea26). Both put `[0x7bc964]`,
the slider cel of the menu, at descriptor +0x34, and both then call the slot
with (that descriptor, the index's own cel from `[0x7bc898 + i*4]`, the word
from `[0x7bc8b8 + i*4]`, -1, 5 and 0) at 0x47ea46. EBP is ENTRY_ESP - 4 inside
the body, so the two descriptors are fixed addresses; ESI, EDI and EBX come
back as they went in, and EAX carries whatever the last slot answered. The
`TEST EDI,EDI / JLE` at 0x47e9ca cannot fire, both counts being positive. Its
caller is FUN_0047f710, from three sites (XrefsTo, measured today: 0x47f790,
0x47f80e and 0x47f875).

Twelve planted defects are caught by --mutation-check: the_gate_is_ignored,
the_count_comes_from_the_other_word, the_mode_test_is_inverted,
the_value_keeps_its_offset, the_shared_cel_is_not_written,
the_shared_cel_moves_up_four_bytes, the_index_cel_comes_from_the_menu_field,
the_extra_word_comes_from_the_mode_array, the_clear_stops_one_byte_short,
the_last_slider_is_dropped, the_indices_start_at_one and
the_negative_one_becomes_zero. Each run reads back the whole descriptor the
slot was handed, so a field the memset should have zeroed shows, and checks
the registers, where RET 4 leaves ESP and that EAX answers as the model says.

Re-check with "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x47e9a0 0x47ea60 and XrefsTo 0x47e9a0.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x47E9A0
NAME = "gamemenu_slider_draw"
MEMSET = 0x681EF0                           # the CRT memset the descriptor is cleared with
CEL_SLOT = 0x4F6480                         # the renderer's cel slot, six words
CELS = 0x7BC898                             # one cel pointer per slider
EXTRA = 0x7BC8B8                            # one word per slider, the slot's third
MODES = 0x7BC8F8                            # one word per slider; 1 takes the other branch
VALUES = 0x7BC918                           # one value per slider
MENU_CEL = 0x7BC964                         # the cel the descriptor carries at +0x34
COUNT_WORD = 0x7BC978                       # 0 gives eight sliders, anything else seven
SLOTS = 16                                  # entries the rig writes in each array
DESC_SIZE = 0x48                            # what a descriptor holds
CEL_FIELD = 0x34                            # where the menu cel lands in it
SLOT_RETURN = 0x51510000                    # what FUN_004f6480 answers in the oracle
GATE_OFF = 0                                # the one stack word, at [EBP + 8]
ENTRY_EBX = 0x2B000000                      # registers the run must restore
ENTRY_ESI = 0x5E000000
ENTRY_EDI = 0x6F000000
ENTRY_EBP = 0x7FFE0000
ENTRY_EAX = 0x1A000000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                     # the return word plus the one stack word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4           # RET 4 pops the return and that word
FRAME_EBP = ENTRY_ESP - 4                   # what PUSH EBP leaves in EBP (0x47e9a1)
DESC_LOW = FRAME_EBP - 0x48                 # the descriptor of a slider reading 1
DESC_HIGH = FRAME_EBP - 0x90                # the descriptor of any other
CALL_LIMIT = 20000

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "the_gate_is_ignored",
    "the_count_comes_from_the_other_word",
    "the_mode_test_is_inverted",
    "the_value_keeps_its_offset",
    "the_shared_cel_is_not_written",
    "the_shared_cel_moves_up_four_bytes",
    "the_index_cel_comes_from_the_menu_field",
    "the_extra_word_comes_from_the_mode_array",
    "the_clear_stops_one_byte_short",
    "the_last_slider_is_dropped",
    "the_indices_start_at_one",
    "the_negative_one_becomes_zero",
)


class CaseFailure(Exception):
    pass


class Rig:
    """One emulator running the entry with the memset and the slot hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(MEMSET, self.on_memset, 0)      # the caller pops its three words
        machine.hook(CEL_SLOT, self.on_slot, 6)

    def on_memset(self, current):
        """FUN_00681ef0: where, with what byte, how many."""
        dst = current.arg(0)
        value = current.arg(1) & 0xFF
        count = current.arg(2)
        self.events.append(("clear", dst, value, count))
        if 0 < count <= DESC_SIZE * 4:
            self.machine.mu.mem_write(dst, bytes([value]) * count)
        return 0

    def on_slot(self, current):
        """FUN_004f6480: the six words and the descriptor as it stands."""
        words = tuple(current.arg(index) for index in range(6))
        self.events.append(("slot", words, bytes(self.machine.read(words[0], DESC_SIZE))))
        return SLOT_RETURN


class Case:
    """One call: a gate, the count word and what each slider holds."""

    def __init__(self, gate=1, count_word=0, modes=None, values=None,
                 cells=None, extras=None, menu_cel=0x0C0FFEE0):
        self.gate = gate & 0xFFFFFFFF
        self.count_word = count_word & 0xFFFFFFFF
        self.modes = list(modes if modes is not None else [0] * SLOTS)
        self.values = list(values if values is not None else range(SLOTS))
        self.cells = list(cells if cells is not None else
                         [0x20000000 + 0x1000 * index for index in range(SLOTS)])
        self.extras = list(extras if extras is not None else
                           [0x30000000 + 0x10 * index for index in range(SLOTS)])
        self.menu_cel = menu_cel & 0xFFFFFFFF

    def arm(self, machine):
        """Write the slider arrays and the two words the function reads."""
        for base, values in ((CELS, self.cells), (EXTRA, self.extras),
                             (MODES, self.modes), (VALUES, self.values)):
            for index, value in enumerate(values):
                machine.w32(base + 4 * index, value)
        machine.w32(MENU_CEL, self.menu_cel)
        machine.w32(COUNT_WORD, self.count_word)

    def sliders(self, claim=None):
        """How many sliders the run draws."""
        count = 8 if self.count_word == 0 else 7
        if claim == "the_count_comes_from_the_other_word":
            count = 7 if self.count_word == 0 else 8
        if claim == "the_last_slider_is_dropped":
            count -= 1
        return count


def descriptor_of(case, index, claim=None):
    """The 0x48 bytes one slider hands the slot, and where its clear goes."""
    uses_low = (case.modes[index] == 1)          # the CMP at 0x47e9d2 falls through on 1
    if claim == "the_mode_test_is_inverted":
        uses_low = case.modes[index] != 1
    value = case.values[index] + (1 if uses_low else 0)
    if claim == "the_value_keeps_its_offset":
        value = case.values[index]
    data = bytearray(DESC_SIZE)
    for offset in range(4):
        data[offset] = (value >> (8 * offset)) & 0xFF
    cel_field = CEL_FIELD
    if claim == "the_shared_cel_moves_up_four_bytes":
        cel_field += 4
    if claim != "the_shared_cel_is_not_written":
        for offset in range(4):
            data[cel_field + offset] = (case.menu_cel >> (8 * offset)) & 0xFF
    if claim == "the_index_cel_comes_from_the_menu_field":
        cel = case.menu_cel
    else:
        cel = case.cells[index]
    if claim == "the_extra_word_comes_from_the_mode_array":
        extra = case.modes[index]
    else:
        extra = case.extras[index]
    address = DESC_LOW if uses_low else DESC_HIGH
    words = [address, cel, extra, 0xFFFFFFFF, 5, 0]
    if claim == "the_negative_one_becomes_zero":
        words[3] = 0
    return bytes(data), words, address


def model(case, claim=None):
    """What one call leaves: the events, and EAX at the RET."""
    if case.gate == 0 and claim != "the_gate_is_ignored":
        return [], ENTRY_EAX

    events = []
    first = 1 if claim == "the_indices_start_at_one" else 0
    for step in range(case.sliders(claim)):
        index = first + step
        data, words, address = descriptor_of(case, index, claim)
        count = DESC_SIZE - 1 if claim == "the_clear_stops_one_byte_short" else DESC_SIZE
        events.append(("clear", address, 0, count))
        events.append(("slot", (address,) + tuple(words[1:]), data))

    got_eax = ENTRY_EAX if case.gate == 0 and claim != "the_gate_is_ignored" \
        else SLOT_RETURN
    return events, got_eax


def verify(machine, rig, case, claim=None):
    """One real call against the model, or against a bent one when claimed."""
    case.arm(machine)
    want_events, want_eax = model(case, claim)
    rig.events = []
    machine.call(FUNC, case.gate, limit=CALL_LIMIT,
                 regs={"eax": ENTRY_EAX, "ebx": ENTRY_EBX, "esi": ENTRY_ESI,
                       "edi": ENTRY_EDI, "ebp": ENTRY_EBP})
    diffs = []
    if len(rig.events) != len(want_events):
        diffs.append(f"the run made {len(rig.events)} calls, the model wants "
                     f"{len(want_events)}")
    for position, (got, want) in enumerate(zip(rig.events, want_events)):
        if got[0] == "clear":
            if tuple(got[1:]) != tuple(want[1:]):
                diffs.append(f"call {position} clears {got[1]:#x} with {got[3]} bytes of "
                             f"{got[2]}, the model wants {want[1]:#x}, {want[3]} of "
                             f"{want[2]}")
        elif got != want:
            if got[1] == want[1]:
                found = next((index for index in range(DESC_SIZE)
                              if got[2][index] != want[2][index]), None)
                diffs.append(f"call {position} hands the slot descriptor +{found:#x} at "
                             f"{got[2][found]:#x}, the model wants {want[2][found]:#x}")
            else:
                diffs.append(f"call {position} is the slot with {[hex(w) for w in got[1]]}, "
                             f"the model wants the descriptor with {[hex(w) for w in want[1]]}")
    got = machine.mu.reg_read(UC_X86_REG_EAX)
    if got != want_eax:
        diffs.append(f"EAX is {got:#x}, the model wants {want_eax:#x}")
    for name, register, keep in (("EBX", UC_X86_REG_EBX, ENTRY_EBX),
                                 ("ESI", UC_X86_REG_ESI, ENTRY_ESI),
                                 ("EDI", UC_X86_REG_EDI, ENTRY_EDI),
                                 ("EBP", UC_X86_REG_EBP, ENTRY_EBP)):
        got = machine.mu.reg_read(register)
        if got != keep:
            diffs.append(f"{name} is {got:#x}, the model wants {keep:#x}")
    got = machine.mu.reg_read(UC_X86_REG_ESP)
    if got != ESP_AFTER_RET:
        diffs.append(f"ESP is {got:#x}, RET 4 leaves it at {ESP_AFTER_RET:#x}")
    got = machine.mu.reg_read(UC_X86_REG_EIP)
    if got != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {got:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:4]))


def fixed_cases():
    """The cases that pin each part of the reading; no emulator needed to build one."""
    return [
        Case(gate=0),                                                # the gate closed
        Case(gate=1, modes=[1] * SLOTS),                             # every slider on one branch
        Case(gate=1, modes=[2] + [1] + [3] * (SLOTS - 2)),           # both branches at once
        Case(gate=1, count_word=1),                                  # seven sliders
        Case(gate=1, values=[7] * SLOTS, menu_cel=0),                # a zero shared cel
        Case(gate=1, values=[-1 & 0xFFFFFFFF] * SLOTS),              # values whose +1 wraps
    ]


def random_cases(rng, count):
    """Calls with other gates, counts, modes, values and pointers."""
    cases = []
    for _ in range(count):
        cases.append(Case(
            gate=rng.choice([0, rng.randrange(1, 4), rng.getrandbits(32)]),
            count_word=rng.choice([0, 0, rng.getrandbits(32)]),
            modes=[rng.choice([0, 1, 1, 2, rng.getrandbits(32)]) for _ in range(SLOTS)],
            values=[rng.getrandbits(32) for _ in range(SLOTS)],
            cells=[0x20000000 + 0x100 * rng.randrange(1, 64) for _ in range(SLOTS)],
            extras=[rng.getrandbits(32) for _ in range(SLOTS)],
            menu_cel=rng.choice([0, rng.getrandbits(32)])))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"gate {case.gate:#x}, count word {case.count_word:#x}, "
            f"modes {case.modes[:4]}, values {case.values[:4]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed),
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
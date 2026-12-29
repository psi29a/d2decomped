# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's inventory trade exit FUN_00487c20 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python inv_mode_leave_trade.py --exe /path/to/game.exe
--mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00487c20

    00487c20  CMP dword ptr [0x007bcbf0],0x5 ; only this mode goes on
    00487c27  JNZ 0x00487c5e
    00487c29  XOR EAX,EAX
    00487c2b  MOV [0x007bc9e4],EAX           ; four slots, 0x14 apart
    00487c30  MOV [0x007bc9f8],EAX
    00487c35  MOV [0x007bca0c],EAX
    00487c3a  MOV [0x007bca20],EAX
10→    00487c3f  MOV dword ptr [0x007bcbf0],0x1 ; mode normal
    00487c49  CALL 0x00463dd0                ; no word: `MOV EAX,[0x007a6a70] / RET` of its own
    00487c4e  MOV EAX,dword ptr [EAX + 0x60] ; the cursor item block behind that answer
    00487c51  PUSH EAX
    00487c52  CALL 0x0063c1e0                ; both its exits are `RET 0x4`
    00487c57  MOV ECX,EAX                    ; what that answers: [block + 0x20] behind a magic
    00487c59  JMP 0x00468070                 ; a tail call, so this function keeps no answer of its own
20→    00487c5e  RET                            ; any other mode: nothing at all

(`Disasm 00487C20..00487CA0`, 27 instructions, read on 2026-12-21; the sibling above it,
FUN_00487be0 `inv_mode_normal`, carries these same four clears and the same three callees but ends
`CALL 0x468070 / MOV EAX,1 / RET`, and a third entry at 0x487c60 sets that mode to 6.) names.tsv:1088
and unnamed-frontier.md:135 carry this name; `XrefsTo 00487c20` on 2026-12-21 lists four call sites,
three in FUN_004b2650 (0x4b265f, 0x4b2689, 0x4b26d7) and one at 0x4b2f29.

The claim is that whole body and its guard, so all three callees run for real: nothing is hooked and
every answer lands in memory where the model can predict it. The word at 0x7a6a70 points at a planted
object whose +0x60 holds a planted block or nothing; that block's first dword is the magic 0x1020304
FUN_0063c1e0 looks for or is not, and its +0x20 is the word it answers. The tail target stores what it
was given at 0x7a6abc plus three constants of its own at 0x7a6adc, 0x7a6ae0 and 0x7a6af0, the last one
1 for a null answer and 4 otherwise. Observables: the four slots with their neighbours, the mode word
with its neighbours, that object and the block whole, the word read at 0x7a6a70, the tail target's four
words with their neighbours, both stack windows either side of the entry `ESP`, seven registers and
`ESP`. Fixed cases walk the trade mode with a magic block, with nothing behind that word, with a block
whose first dword is not the magic and with an item word that is nothing, then four modes it refuses.
`--mutation-check` plants one defect at a time in the model: `guard_dropped`,
`guard_compare_wrong_value`, `first_slot_skipped`, `slot_step_off_by_four`,
`slots_written_with_the_mode_word`, `mode_store_skipped`, `mode_left_at_the_trade_value`,
`cursor_word_one_offset_up`, `cursor_word_one_offset_down`, `pushed_word_is_the_player`,
`player_object_written`, `getter_magic_ignored`, `tail_callee_skipped`, `tail_call_answer_discarded`,
`tail_item_not_stored`, `tail_constant_off_by_one`, `tail_flag_inverted`, `tail_flag_word_one_slot_up`,
`return_address_wrong`, `eax_left_as_it_came`, `ecx_clobbered`, `edx_clobbered`, `ebx_clobbered`,
`esi_clobbered`, `edi_clobbered`, `ebp_not_restored` and `esp_off_by_four`.

d2d has no counterpart of this exit compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x487C20                          # the trade exit: no argument, no frame, a bare RET either way
MODE_GLOBAL = 0x7BCBF0                   # the inventory mode this function guards on and stores
MODE_TRADE = 5
MODE_NORMAL = 1
SLOT_ADDRESSES = (0x7BC9E4, 0x7BC9F8, 0x7BCA0C, 0x7BCA20)
PLAYER_WORD = 0x7A6A70                   # what FUN_00463dd0 answers, on a bare RET of its own
CURSOR_OFF = 0x60                        # the cursor item block behind that answer
GETTER_MAGIC = 0x01020304                # the first dword FUN_0063c1e0 looks for
TAIL_ITEM_OFF = 0x7A6ABC                 # the word it is given in ECX, then its three constants
TAIL_MODE_OFF = 0x7A6ADC
TAIL_KEEP_OFF = 0x7A6AE0
TAIL_FLAG_OFF = 0x7A6AF0
TAIL_NULL_FLAG = 1
TAIL_ITEM_FLAG = 4
CURSOR_RETURNS_TO = 0x487C57             # the word its call leaves under the pushed block

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word; this function takes no argument
ESP_AFTER_RET = SP_INIT                  # a bare RET puts it back where it was
STACK_DEPTH = 0x20
OBJECT = emu.HEAP + 0x50000              # the object FUN_00463dd0 answers
BLOCK = emu.HEAP + 0x60000               # the cursor item block that word holds
BLOCK_SIZE = 0x100
SLOTS_WINDOW = 0x7BC9C0                  # all four slots and the bytes around them
SLOTS_SIZE = 0x80
MODE_WINDOW = 0x7BCBE0                   # the mode word and its neighbours
MODE_SIZE = 0x40
READ_WINDOW = 0x7A6A60                   # the word at 0x7a6a70 and its neighbours
READ_SIZE = 0x20
TAIL_WINDOW = 0x7A6AA0                   # the four words it writes and their neighbours
TAIL_SIZE = 0x60
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def word_pattern(size, seed):
    """Dwords that are addresses of their own inside the heap region: a read through any of them
    lands on mapped memory, and none of them is a block this oracle plants."""
    words = bytearray()
    for index in range(size // 4):
        words += (emu.HEAP + 0x1000 + index * 4 + (seed & 0xFF) * 8).to_bytes(4, "little")
    return bytes(words)


def mask(value):
    return value & MASK32


def signed(value):
    """That word read signed."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def incoming_of(seed):
    """The registers a caller leaves behind; this function saves none of them."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


class Case:
    """The mode this function guards on, and the block behind its object's word."""

    def __init__(self, mode=MODE_TRADE, seed=1, cursor=BLOCK, magic=True, item=0x0A1B2C3D):
        self.mode = mask(mode)
        self.seed = seed
        self.cursor = cursor
        self.magic = magic
        self.item = item

    def __repr__(self):
        block = "nothing" if self.cursor is None else f"{signed(self.cursor):#x}"
        return (f"mode {signed(self.mode)} seed {self.seed} cursor {block} "
                f"magic {self.magic} item {self.item:#x}")


def fixed_cases():
    """The trade mode with a magic block, with nothing behind that word, with a block whose first
    dword is not the magic and with an item word that is nothing; then four modes it refuses."""
    return (Case(MODE_TRADE, 1), Case(MODE_TRADE, 2, cursor=None, magic=False),
            Case(MODE_TRADE, 3, magic=False, item=0x0F0F0F0F), Case(MODE_TRADE, 4, item=0),
            Case(4, 5), Case(6, 6, cursor=None, magic=False), Case(MODE_NORMAL, 7), Case(0, 8))


def random_case(rng):
    """A mode near the one it guards on and a block that may not be there."""
    mode = rng.choice((0, 1, 4, 5, 6, 0x13, MODE_TRADE - 1, rng.getrandbits(32)))
    cursor = BLOCK if rng.random() > 0.25 else None
    return Case(mode, rng.getrandbits(24), cursor, rng.random() > 0.4, rng.getrandbits(32))


def object_bytes(case):
    """The planted object: addresses of its own everywhere and that block at the word read here."""
    body = bytearray(word_pattern(BLOCK_SIZE, mask(case.seed)))
    body[CURSOR_OFF: CURSOR_OFF + 4] = (0 if case.cursor is None else case.cursor).to_bytes(4, "little")
    return bytes(body)


def block_bytes(case):
    """The planted block: its first dword the magic when this case says so, and that item word."""
    body = bytearray(word_pattern(BLOCK_SIZE, mask(case.seed + BLOCK)))
    if case.magic:
        body[0:4] = GETTER_MAGIC.to_bytes(4, "little")
    body[0x20: 0x24] = case.item.to_bytes(4, "little")
    return bytes(body)


def word_at(body, offset):
    """The dword at that offset of a block this oracle builds."""
    assert len(body[offset: offset + 4]) == 4
    return int.from_bytes(body[offset: offset + 4], "little")


def cursor_read(case, mutation=None):
    """The block this implementation reads for the cursor item; one dword off lands on an address of
    its own rather than on a block it planted."""
    offsets = {"cursor_word_one_offset_up": CURSOR_OFF + 4, "cursor_word_one_offset_down": CURSOR_OFF - 4}
    return word_at(object_bytes(case), offsets.get(mutation, CURSOR_OFF))


def getter_answer(block, case, mutation=None):
    """What FUN_0063c1e0 answers for that block: nothing for one it was not handed or one whose first
    dword is not its magic, else the word at its +0x20."""
    if block != BLOCK:
        return 0                                        # a block nobody planted reads as nothing
    if case.magic or mutation == "getter_magic_ignored":
        return word_at(block_bytes(case), 0x20)
    return 0


def trades(case, mutation=None):
    """Whether that mode test passes as this implementation reads it."""
    if mutation == "guard_dropped":
        return True
    if mutation == "guard_compare_wrong_value":
        return case.mode != MODE_TRADE                 # the word it compares against instead
    return case.mode == MODE_TRADE


def model(case, mutation=None):
    """The observables for that mode."""
    incoming = incoming_of(case.seed)
    registers = dict(incoming)
    goes = trades(case, mutation)
    block = cursor_read(case, mutation)
    answer = getter_answer(block, case, mutation)

    if goes:
        if mutation == "tail_call_answer_discarded":
            registers["eax"] = 1                               # an ending copied from inv_mode_normal
        elif mutation == "eax_left_as_it_came":
            registers["eax"] = incoming["eax"]                 # the caller's word kept instead
        else:
            registers["eax"] = 0                               # what that tail target leaves itself
        registers["ecx"] = answer
        if mutation == "ebp_not_restored":
            registers["ebp"] = ENTRY_ESP - 0xC                 # a port that leaves its own frame there
    for name in REGISTERS:
        if mutation == name + "_clobbered":
            registers[name] = 0x11000000 + (case.seed & 0xFFFF)

    slots = bytearray(word_pattern(SLOTS_SIZE, mask(case.seed)))
    for index, address in enumerate(SLOT_ADDRESSES if goes else ()):
        if mutation == "first_slot_skipped" and index == 0:
            continue
        slot = address - SLOTS_WINDOW + (4 if mutation == "slot_step_off_by_four" else 0)
        value = MODE_NORMAL if mutation == "slots_written_with_the_mode_word" else 0
        slots[slot: slot + 4] = value.to_bytes(4, "little")

    mode_window = bytearray(word_pattern(MODE_SIZE, mask(case.seed + MODE_GLOBAL)))
    stored = case.mode                                        # what the slot holds before this call
    if goes and mutation != "mode_store_skipped":
        stored = case.mode if mutation == "mode_left_at_the_trade_value" else MODE_NORMAL
    mode_window[MODE_GLOBAL - MODE_WINDOW: MODE_GLOBAL - MODE_WINDOW + 4] = stored.to_bytes(4, "little")

    read_window = bytearray(word_pattern(READ_SIZE, mask(case.seed + PLAYER_WORD)))
    read_window[PLAYER_WORD - READ_WINDOW: PLAYER_WORD - READ_WINDOW + 4] = OBJECT.to_bytes(4, "little")

    tail = bytearray(word_pattern(TAIL_SIZE, mask(case.seed + TAIL_ITEM_OFF)))
    if goes and mutation != "tail_callee_skipped":
        flag = 4 if answer else 1
        if mutation == "tail_flag_inverted":
            flag = 1 if answer else 4
        written = ((TAIL_ITEM_OFF, None if mutation == "tail_item_not_stored" else answer),
                   (TAIL_MODE_OFF, 4 if mutation == "tail_constant_off_by_one" else 5),
                   (TAIL_KEEP_OFF, 0),
                   (TAIL_FLAG_OFF + (4 if mutation == "tail_flag_word_one_slot_up" else 0), flag))
        for address, value in written:
            if value is not None:                       # that word keeps what it held
                tail[address - TAIL_WINDOW: address - TAIL_WINDOW + 4] = value.to_bytes(4, "little")

    objects = bytearray(object_bytes(case))
    if mutation == "player_object_written":
        objects[CURSOR_OFF: CURSOR_OFF + 4] = (0).to_bytes(4, "little")

    below = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    if goes:
        pushed = OBJECT if mutation == "pushed_word_is_the_player" else block
        below[STACK_DEPTH - 4: STACK_DEPTH] = pushed.to_bytes(4, "little")             # its PUSH EAX
        return_word = FUNC if mutation == "return_address_wrong" else CURSOR_RETURNS_TO
        below[STACK_DEPTH - 8: STACK_DEPTH - 4] = return_word.to_bytes(4, "little")    # that call's own
        below[STACK_DEPTH - 12: STACK_DEPTH - 8] = incoming["ebp"].to_bytes(4, "little")

    above = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")            # the harness's return word, then dropped

    return {"registers": registers, "esp": ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0),
            "slots": bytes(slots), "mode": bytes(mode_window), "read": bytes(read_window),
            "objects": bytes(objects), "blocks": block_bytes(case), "tail": bytes(tail),
            "below": bytes(below), "above": bytes(above)}


MUTATIONS = ("guard_dropped", "guard_compare_wrong_value", "first_slot_skipped",
             "slot_step_off_by_four", "slots_written_with_the_mode_word", "mode_store_skipped",
             "mode_left_at_the_trade_value", "cursor_word_one_offset_up", "cursor_word_one_offset_down",
             "pushed_word_is_the_player", "player_object_written", "getter_magic_ignored",
             "tail_callee_skipped", "tail_call_answer_discarded", "tail_item_not_stored",
             "tail_constant_off_by_one", "tail_flag_inverted", "tail_flag_word_one_slot_up",
             "return_address_wrong", "eax_left_as_it_came", "ecx_clobbered", "edx_clobbered",
             "ebx_clobbered", "esi_clobbered", "edi_clobbered", "ebp_not_restored",
             "esp_off_by_four")


class Rig:
    """One emulator; every callee runs for real and the blocks are replanted for each case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, case):
        """Plant the blocks for that case, then call with nothing but a return word behind it."""
        machine = self.machine
        mu = machine.mu
        mode_window = bytearray(word_pattern(MODE_SIZE, mask(case.seed + MODE_GLOBAL)))
        mode_window[MODE_GLOBAL - MODE_WINDOW: MODE_GLOBAL - MODE_WINDOW + 4] = \
            case.mode.to_bytes(4, "little")
        mu.mem_write(OBJECT, object_bytes(case))
        mu.mem_write(BLOCK, block_bytes(case))
        mu.mem_write(SLOTS_WINDOW, word_pattern(SLOTS_SIZE, mask(case.seed)))
        mu.mem_write(MODE_WINDOW, bytes(mode_window))
        mu.mem_write(READ_WINDOW, word_pattern(READ_SIZE, mask(case.seed + PLAYER_WORD)))
        machine.w32(PLAYER_WORD, OBJECT)                        # the word FUN_00463dd0 answers
        mu.mem_write(TAIL_WINDOW, word_pattern(TAIL_SIZE, mask(case.seed + TAIL_ITEM_OFF)))
        mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, mask(case.seed)))
        mu.mem_write(ENTRY_ESP, pattern(STACK_DEPTH, mask(case.seed)))

        machine.call(FUNC, limit=CALL_LIMIT, regs=incoming_of(case.seed))   # EAX is read below
        return {"registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "slots": bytes(mu.mem_read(SLOTS_WINDOW, SLOTS_SIZE)),
                "mode": bytes(mu.mem_read(MODE_WINDOW, MODE_SIZE)),
                "read": bytes(mu.mem_read(READ_WINDOW, READ_SIZE)),
                "objects": bytes(mu.mem_read(OBJECT, BLOCK_SIZE)),
                "blocks": bytes(mu.mem_read(BLOCK, BLOCK_SIZE)),
                "tail": bytes(mu.mem_read(TAIL_WINDOW, TAIL_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_DEPTH))}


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
        for key in ("slots", "mode", "read", "objects", "blocks", "tail", "below", "above",
                    "registers", "esp"):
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} inv_mode_leave_trade "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()
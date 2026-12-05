# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045c430 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_flags_c8_toggle.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045c430

0x45c430..0x45c452 (35 bytes, 13 instructions), disassembled 2026-12-05:

    PUSH EBP; MOV EBP,ESP
    TEST ECX,ECX; JZ done
    CMP dword ptr [EBP+8],0; JZ clear
    OR  dword ptr [ECX+0xc8],EDX; POP EBP; RET 4
    clear:
    NOT EDX; AND dword ptr [ECX+0xc8],EDX
    done:
    POP EBP; RET 4

`ECX` is a unit, `EDX` a mask and the one stack argument is `set` (argument on the
stack, cleaned by the function, `ret 4`). For a non-null unit the dword at +0xc8
(the field `unit_flags_any` `FUN_00463720` tests) is ORed with the mask when `set`
is nonzero and ANDed with its complement when `set` is 0; a null unit writes
nothing and runs the `done` arm with no memory access. `ECX` is read as a pointer
or not at all, and no instruction reads the dword before writing it.

Watched memory is a 0x200-byte page holding the unit (the whole page is compared
as bytes, so a write outside +0xc8 shows up), the 0x40 bytes below the entry ESP
(the `PUSH EBP` leaves the incoming EBP at -4 and the rest keeps its sentinel)
and the 0x40 bytes above it (its first dword is the argument word the caller
pushed, the rest keeps its sentinel). The registers kept are EBP (restored from the
`PUSH EBP` / `POP EBP` pair), ESI and EDI (not touched) and EAX, which no
instruction writes, so it comes back as it went in. Both arms end on the same
`POP EBP; RET 4`, which pops the saved EBP and the argument word: the ESP the
call leaves is the entry ESP + 8, on either arm and for the null unit.

`--mutation-check` plants one defect at a time in the model. `d2d` has no
counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45C430
OFFSET = 0xC8                  # the unit's flag dword
SIBLING = 0xC4                 # unit_flags_c4_toggle's offset, planted as a decoy
PAGE = 0x200
WORDS = PAGE // 4
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8        # emu.call pushes RET_MAGIC and the one stack argument
ESP_AFTER_RET = ENTRY_ESP + 8  # POP EBP and RET 4: the argument word too
WINDOW = 0x40
BELOW = WINDOW // 4
ABOVE = WINDOW // 4 - 1
BLANK = struct.pack("<%dI" % BELOW, *([SENTINEL] * BELOW))
SAVED_EBP = 0x44444444        # the incoming EBP, pushed and popped
SAVED_ESI = 0x22222222        # the incoming ESI, not touched
SAVED_EDI = 0x55555555        # the incoming EDI, not touched
IN_EAX = 0x12345678           # the incoming EAX, no instruction writes it
# the two sides of the TEST ECX / CMP [ebp+8] and the ends of the dword
FLAGS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
MASKS = (0, 1, 0x80, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x5A5A5A5A)


class Rig:
    """One emulator with the unit's page and the frame's window around it."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.unit = self.machine.alloc(PAGE)

    def page_image(self, unit, initial):
        """The page as it is written before the call: sentinels, the flag dword."""
        words = [SENTINEL] * WORDS
        if unit:
            words[OFFSET // 4] = initial
        return struct.pack("<%dI" % WORDS, *words)

    def run(self, unit, initial, mask, flag):
        """Call the traced function once; return what it wrote and left behind."""
        machine = self.machine
        machine.mu.mem_write(self.unit, self.page_image(unit, initial))
        machine.mu.mem_write(ENTRY_ESP - WINDOW, BLANK)
        machine.mu.mem_write(ENTRY_ESP + 4, BLANK[:4 * ABOVE])
        machine.call(FUNC, flag, ecx=unit, edx=mask,
                     regs=dict(ebp=SAVED_EBP, esi=SAVED_ESI, edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        return {
            "page": machine.read(self.unit, PAGE),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "stack": tuple(machine.r32(ENTRY_ESP - WINDOW + 4 * i) for i in range(BELOW)),
            "above": tuple(machine.r32(ENTRY_ESP + 4 + 4 * i) for i in range(ABOVE)),
        }


def fixed_cases():
    """(the unit, the flag dword it starts with, the mask, the set word). The set
    word takes each arm with 0 and 1 and reaches the ends of the dword on the
    nonzero side, the mask covers 0, the low bit, the sign bit and the top, and
    the flag dword starts at 0, at the ends and at a value the mask does not
    cover; a null unit is run beside them."""
    cases = []
    units = (0, None)          # None stands for the mapped page, filled in below
    inits = (0, 1, 0x80, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    for flag in FLAGS:
        for mask in MASKS:
            for initial in inits:
                cases.append((units[0], initial, mask, flag))
                cases.append((units[1], initial, mask, flag))
    return cases


def random_case(rng):
    """A null or a mapped unit; the set word 0 half of the time so both arms are
    reached, and the ends of the dword on either side."""
    unit = None if rng.getrandbits(2) else 0
    flag = 0 if rng.getrandbits(1) == 0 else rng.choice(FLAGS[1:])
    if rng.getrandbits(4) == 0:
        flag = rng.getrandbits(32)
    mask = rng.choice(MASKS)
    if rng.getrandbits(4) == 0:
        mask = rng.getrandbits(32)
    initial = rng.choice((0, 1, 0x80, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF))
    if rng.getrandbits(4) == 0:
        initial = rng.getrandbits(32)
    return (unit, initial, mask, flag)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case's inputs."""
    unit, initial, mask, flag = case
    mapped = unit is None
    set_arm = flag != 0
    if mutation == "set_test_inverted":
        set_arm = flag == 0                        # bug: the CMP read the other way
    elif mutation == "set_test_signed":
        set_arm = 0 < flag < 0x80000000            # bug: a sign test, not a zero test
    offset = OFFSET
    if mutation == "offset_sibling":
        offset = SIBLING                           # bug: the sibling's +0xc4
    elif mutation == "offset_off_by_four":
        offset = OFFSET + 4                        # bug: the next dword
    used_mask = mask
    if mutation == "mask_from_set":
        used_mask = flag                           # bug: the argument, not EDX
    elif mutation == "mask_zeroed":
        used_mask = 0                              # bug: the mask dropped
    word = 0 if mutation == "initial_word_ignored" else initial
    written = mapped
    if mutation == "store_dropped":
        written = False                            # bug: no write at all
    elif mutation == "or_store_dropped" and set_arm:
        written = False                            # bug: the OR arm keeps the word
    value = word
    if written:
        if set_arm:
            value = word | used_mask
        elif mutation == "clear_not_inverted":
            value = word & used_mask               # bug: AND with the mask itself
        else:
            value = word & (~used_mask & 0xFFFFFFFF)
    words = [SENTINEL] * WORDS
    if mapped:
        words[OFFSET // 4] = initial
    page = bytearray(struct.pack("<%dI" % WORDS, *words))
    if written:
        struct.pack_into("<I", page, offset, value)
        if mutation == "wide_store":
            struct.pack_into("<I", page, offset + 4, value)   # bug: two dwords written
    stack = [SENTINEL] * BELOW
    if mutation != "ebp_not_pushed":
        stack[BELOW - 1] = SAVED_EBP               # the PUSH EBP of the frame
    above = [SENTINEL] * ABOVE
    above[0] = flag                            # the argument word the caller pushed
    if mutation == "above_frame_written":
        above[1] = value if written else initial   # bug: a word above the argument
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_plain":
        esp = ESP_AFTER_RET - 4                    # bug: the ret 4 read as a plain RET
    elif mutation == "esp_ret_cleans_two":
        esp = ESP_AFTER_RET + 4                    # bug: the argument word read as two
    elif mutation == "esp_pops_frame":
        esp = ESP_AFTER_RET - 8                    # bug: the POP EBP taken twice
    return {
        "page": bytes(page),
        "esp": esp,
        "eax": 0 if mutation == "returned_zero" else IN_EAX,
        "ebp": 0 if mutation == "ebp_not_restored" else SAVED_EBP,
        "esi": SAVED_ESI,
        "edi": SAVED_EDI,
        "stack": tuple(stack),
        "above": tuple(above),
    }


MUTATIONS = (
    "set_test_inverted", "set_test_signed", "store_dropped", "or_store_dropped",
    "clear_not_inverted", "mask_from_set", "mask_zeroed", "initial_word_ignored",
    "offset_sibling", "offset_off_by_four", "wide_store", "returned_zero",
    "ebp_not_restored", "ebp_not_pushed", "esp_ret_plain", "esp_ret_cleans_two",
    "esp_pops_frame", "above_frame_written",
)

KEYS = ("page", "esp", "eax", "ebp", "esi", "edi", "stack", "above")


def check(seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        unit = RIG.unit if case[0] is None else 0
        got = RIG.run(unit, case[1], case[2], case[3])
        want = model((case[0], case[1], case[2], case[3]), mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def short(value):
    """A page image is too long to print: show the dwords that differ from the
    sentinel, and the words of a stack window the same way."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    if isinstance(value, tuple) and len(value) > 8:
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(value) if w != SENTINEL)
    return value


RIG = None


def main():
    global RIG
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    RIG = Rig(str(exe))
    difference = check(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} unit_flags_c8_toggle")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0046ba90, FUN_0046bb10 and FUN_0046bb90 on game.exe 1.14d, against a
model written from their disassembly.

Run: cd tools/emu && .venv/bin/python missile_at_unit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0046ba90
# gaps-runs: FUN_0046bb10
# gaps-runs: FUN_0046bb90

A client missile from a unit's two position words. One row of `SPECS` per traced
function: its address, its names.tsv name and the missile id it puts in `EDX`. The
bodies are the same shape and differ in that `EDX` constant, so the four call sites
are kept as offsets from the first instruction; a row whose body differed would show
up as a site the hooks do not record. `FUN_0046ba90` (0x46ba90..0x46bb08),
`FUN_0046bb10` (0x46bb10..0x46bb88) and `FUN_0046bb90` (0x46bb90..0x46bc08) are
120 bytes and 52 instructions each, disassembled 2026-12-05:

    PUSH EBX; PUSH ESI; PUSH EDI
    ESI = ECX                     ; the unit
    CALL 0x463de0                 ; client_player_b, a plain RET, answer -> EBX
    EAX = [ESI]                   ; the unit's type
    ; the type test runs twice, once per position word, and takes the same arms
    type == 2, or type > 3 and type <= 5:      ; that is the types 2, 4 and 5
        EDI = [[ESI + 0x2c] + 0x10]            ; the word path_get_y reads
        EAX = [[ESI + 0x2c] + 0xc]             ; the word path_get_x reads
    otherwise (0, 1, 3 and anything above 5, signed):
        EDI = [ESI + 0x2c]
        EDI == 0, EDI = 0, else EDI = 0x648900(EDI)   ; path_get_y, pops 1
        ESI = [ESI + 0x2c]
        ESI == 0, EAX = 0, else EAX = 0x6488c0(ESI)   ; path_get_x, pops 1
    PUSH 1; PUSH 0; PUSH EDI; PUSH EAX
    EDX = the row's missile id    ; 0x15b, 0x161 and 0x16b for the three rows
    ECX = EBX                     ; the client player, not the unit
    CALL 0x4cdb40                 ; the missile maker, ret 0x10
    POP EDI; POP ESI; POP EBX; RET

The unit is in `ECX` and nothing else is passed in. The four pushed words go to
the missile maker, which pops them (ret 0x10), so the caller cleans nothing: ESP
is back at the entry ESP after that call, and the three `POP`s and the `RET` leave
it at entry ESP + 4. Watched memory is the 0x30 bytes from `entry ESP - 0x20` to
`entry ESP + 0x10`, planted as a sentinel pattern: the three saved registers come
back at entry ESP - 4 (`EBX`), - 8 (`ESI`) and - 0xc (`EDI`), and the four pushes
of the missile call are still below them, so the window holds the missile call's
return address at entry ESP - 0x20, then its four words in the order the callee
receives them (`EAX` the +0xc word, `EDI` the +0x10 word, 0 and 1) at - 0x1c,
- 0x18, - 0x14 and - 0x10. The entry ESP holds `RET_MAGIC` and the words above it
keep the sentinel. The unit block (0x40 bytes, the type at +0, the data pointer at
+0x2c) and the data block (0x20 bytes, the two position words at +0xc and +0x10)
are read back after the call, so a write into either shows. The registers kept are
`EBX`, `ESI` and `EDI`, which the `POP`s restore, `EBP`, which nothing touches,
and `EAX`, the answer of the missile maker. Four callees are hooked: `0x463de0`
with the 0 stack words it pops, `0x648900` and `0x6488c0` with the 1 each pops and
`0x4cdb40` with the 4 it pops; each answers one word of the case, distinct from
the others, and records the return address it is entered with with the pointer, the
arguments and `ECX`/`EDX` it is entered with. `--mutation-check` plants one defect
at a time in the model, and one of those defects is the missile id of another
row, so a copy-paste of the wrong constant shows. `d2d` has no counterpart of
these three functions.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
# (address, names.tsv name, the missile id the row puts in EDX)
SPECS = ((0x46BA90, "client_missile_at_unit_15b", 0x15B),
         (0x46BB10, "client_missile_at_unit_161", 0x161),
         (0x46BB90, "client_missile_at_unit_16b", 0x16B),)
CALL_OFFSETS = (0x05, 0x25, 0x51, 0x6F)   # the four CALLs, from the first instruction
I_PLAYER, I_PATH_Y, I_PATH_X, I_MISSILE = range(4)
MISSILE_ID = {spec[0]: spec[2] for spec in SPECS}
DATA_TYPES = (2, 4, 5)            # the type test's data-block arm, signed
TYPES = (0, 1, 2, 3, 4, 5, 6, 0x7FFFFFFF, 0x80000000)
UNIT_BYTES = 0x40
DATA_BYTES = 0x20
UNIT_TYPE = 0
UNIT_DATA = 0x2C
DATA_Y = 0x10                     # the word EDI takes on the data-block arm
DATA_X = 0x0C                     # the word EAX takes on the data-block arm
PLAYER = 0x463DE0                 # client_player_b: a plain RET
PATH_GET_Y = 0x648900             # the word at path +6, pops 1
PATH_GET_X = 0x6488C0             # the word at path +2, pops 1
MISSILE_MAKER = 0x4CDB40          # ECX the unit, EDX the missile id, ret 0x10
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4           # no stack word: the entry ESP holds RET_MAGIC
FRAME_LOW = ENTRY_ESP - 0x20
FRAME_WORDS = 0x30 // 4
I_SITE = (0x20 - 0x20) // 4       # entry ESP - 0x20: the missile call's return address
I_ARG0 = (0x20 - 0x1C) // 4       # the word EAX pushes, the +0xc word
I_ARG1 = (0x20 - 0x18) // 4       # the word EDI pushes, the +0x10 word
I_ARG2 = (0x20 - 0x14) // 4       # the pushed 0
I_ARG3 = (0x20 - 0x10) // 4       # the pushed 1
I_EDI = (0x20 - 0x0C) // 4
I_ESI = (0x20 - 8) // 4
I_EBX = (0x20 - 4) // 4
I_RET = 0x20 // 4
SAVED_EBP = 0x44444444
SAVED_EBX = 0x33333333
SAVED_ESI = 0x22222222
SAVED_EDI = 0x55555555
IN_EDX = 0x88888888               # ECX carries the unit block, not this
IN_EAX = 0x12345678


def sites_of(address):
    """The return address of each of the four calls, from the row's first
    instruction."""
    return tuple(address + offset + 5 for offset in CALL_OFFSETS)


def sibling_id(address):
    """Another row's missile id, so a copy-paste of the wrong constant shows."""
    for other, _name, missile in SPECS:
        if other != address:
            return missile
    raise AssertionError(f"only one row, {address:08x}")


def fixed_cases():
    """The type over the small domain the two tests split on, each with a data
    block and, on the arm that does not read one, with a null data pointer; the
    signed ends of the dword range are in the domain. Enumerated before the random
    cases."""
    cases = []
    for number, kind in enumerate(TYPES):
        for null in (False, True):
            if null and kind in DATA_TYPES:
                continue          # that arm reads the data block, so it needs one
            cases.append((kind, null, 0x11110000 + number, 0x22220000 + number,
                          0x33330000 + number, 0x44440000 + number,
                          0x55550000 + number, 0x66660000 + number))
    return tuple(cases)


def random_case(rng):
    """A type from the small domain or from anywhere in the dword range, and a
    null data block a time in eight where that arm is reached, so both arms of
    both tests are reached."""
    kind = rng.choice(TYPES) if rng.getrandbits(2) else rng.getrandbits(32)
    null = kind not in DATA_TYPES and rng.getrandbits(3) == 0
    return (kind, null, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32))


def unit_image(kind, data):
    """A unit block as the case plants it: the type at +0, the data pointer at
    +0x2c and the sentinel elsewhere."""
    words = UNIT_BYTES // 4
    image = bytearray(struct.pack("<%dI" % words, *[SENTINEL] * words))
    image[UNIT_TYPE:UNIT_TYPE + 4] = struct.pack("<I", kind)
    image[UNIT_DATA:UNIT_DATA + 4] = struct.pack("<I", data)
    return bytes(image)


def data_image(word_x, word_y):
    """A data block as the case plants it: the two position words and the sentinel
    elsewhere."""
    words = DATA_BYTES // 4
    image = bytearray(struct.pack("<%dI" % words, *[SENTINEL] * words))
    image[DATA_X:DATA_X + 4] = struct.pack("<I", word_x)
    image[DATA_Y:DATA_Y + 4] = struct.pack("<I", word_y)
    return bytes(image)


def written(image, offset):
    """A mutant that writes a block: the image with one word changed."""
    return image[:offset] + struct.pack("<I", 0xDEADBEEF) + image[offset + 4:]


class Rig:
    """One emulator with the unit block, the data block and the sentinel frame
    planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.unit = self.machine.alloc(UNIT_BYTES, zero=False)
        self.data = self.machine.alloc(DATA_BYTES, zero=False)
        self.events = ()
        self.answers = ()
        self.machine.hook(PLAYER, self.on_player, 0)
        self.machine.hook(PATH_GET_Y, self.on_path_y, 1)
        self.machine.hook(PATH_GET_X, self.on_path_x, 1)
        self.machine.hook(MISSILE_MAKER, self.on_missile, 4)

    def on_player(self, e):
        """0x463de0: the return address it is entered with, then the case's word."""
        self.events += (("player", e.r32(e.mu.reg_read(UC_X86_REG_ESP))),)
        return self.answers[0]

    def on_path_y(self, e):
        """0x648900: the site and the path pointer it is entered with."""
        self.events += (("path_y", e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                         e.arg(0)),)
        return self.answers[1]

    def on_path_x(self, e):
        """0x6488c0: the site and the path pointer it is entered with."""
        self.events += (("path_x", e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                         e.arg(0)),)
        return self.answers[2]

    def on_missile(self, e):
        """0x4cdb40: the site, ECX, EDX and the four words it is entered with."""
        self.events += (("missile", e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                         e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EDX),
                         e.arg(0), e.arg(1), e.arg(2), e.arg(3)),)
        return self.answers[3]

    def run(self, address, case):
        """Plant the blocks and the frame, call the traced function once and return
        what it wrote and left behind."""
        machine = self.machine
        machine.mu.mem_write(self.unit, unit_image(case[0],
                                                   0 if case[1] else self.data))
        machine.mu.mem_write(self.data, data_image(case[2], case[3]))
        frame = [SENTINEL] * FRAME_WORDS
        frame[I_RET] = emu.RET_MAGIC
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS, *frame))
        self.events = ()
        self.answers = case[4:]          # the player, path_get_y, path_get_x, the maker
        machine.call(address, ecx=self.unit, edx=IN_EDX,
                     regs=dict(ebp=SAVED_EBP, ebx=SAVED_EBX, esi=SAVED_ESI,
                               edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "blocks": (machine.read(self.unit, UNIT_BYTES),
                       machine.read(self.data, DATA_BYTES)),
            "events": self.events,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


def plan(address, unit, data, case, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    kind, null, word_x, word_y, player, answer_y, answer_x, missile = case
    sites = sites_of(address)
    data_arm = kind in DATA_TYPES
    if mutation == "data_arm_sibling":
        data_arm = not data_arm                            # bug: the arms swapped
    elif mutation == "type_three_in_data":
        data_arm = data_arm or kind == 3                   # bug: the type 3 in that arm
    elif mutation == "type_six_in_data":
        data_arm = data_arm or kind == 6                   # bug: the type 6 in that arm
    if data_arm:
        arg1, arg0 = word_y, word_x                        # EDI takes +0x10, EAX +0xc
        if mutation == "words_swapped":
            arg1, arg0 = word_x, word_y                    # bug: the two words exchanged
        elif mutation == "word_offset_sibling":
            arg1 = SENTINEL                                # bug: the word at +0x8
        used = ()
    elif null:
        arg1 = arg0 = 0
        if mutation == "null_answer_one":
            arg1 = arg0 = 1                                # bug: 1 for a null block
        used = ()
    else:
        arg1, arg0 = answer_y, answer_x
        if mutation == "answer_from_sibling":
            arg1, arg0 = answer_x, answer_y                # bug: the other getter's word
        used = (("path_y", sites[I_PATH_Y], data), ("path_x", sites[I_PATH_X], data))
    if mutation == "null_call_predicted":
        used = (("path_y", sites[I_PATH_Y], 0), ("path_x", sites[I_PATH_X], 0))
    events = [("player", sites[I_PLAYER])] + list(used)
    ecx = unit if mutation == "player_from_unit" else player   # bug: the unit, not the player
    events.append(("missile", sites[I_MISSILE], ecx, MISSILE_ID[address],
                   arg0, arg1,
                   1 if mutation == "word_two_one" else 0,
                   0 if mutation == "word_three_zero" else 1))
    if mutation == "missile_id_sibling":
        head = events[-1]
        events[-1] = ("missile", head[1], head[2], sibling_id(address),
                      head[4], head[5], head[6],
                      head[7])                             # bug: the other row's id
    elif mutation == "arg_order_swapped":
        head = events[-1]
        events[-1] = ("missile", head[1], head[2], head[3], head[5], head[4],
                      head[6], head[7])                    # bug: the words exchanged
    elif mutation == "missile_site_sibling":
        head = events[-1]
        events[-1] = ("missile", sites[I_PATH_X], head[2], head[3], head[4],
                      head[5], head[6], head[7])
    if mutation == "missile_call_dropped":
        events = events[:-1]
    eax = missile
    if mutation == "returned_zero":
        eax = 0
    elif mutation == "returned_incoming":
        eax = IN_EAX
    elif mutation == "returned_first_word":
        eax = arg0
    frame = [SENTINEL] * FRAME_WORDS
    frame[I_SITE] = sites[I_MISSILE]
    frame[I_ARG0], frame[I_ARG1] = arg0, arg1
    frame[I_ARG2], frame[I_ARG3] = 0, 1
    frame[I_EDI], frame[I_ESI], frame[I_EBX] = SAVED_EDI, SAVED_ESI, SAVED_EBX
    frame[I_RET] = emu.RET_MAGIC
    if mutation == "site_sibling":
        frame[I_SITE] = sites[I_PATH_X]
    elif mutation == "pushed_word_wrong":
        frame[I_ARG3] = 2
    elif mutation == "pushed_word_dropped":
        frame[I_ARG1] = SENTINEL
    elif mutation == "push_order_swapped":
        frame[I_ARG0], frame[I_ARG1] = arg1, arg0
    elif mutation == "saved_word_dropped":
        frame[I_ESI] = SENTINEL
    elif mutation == "frame_word_written":
        frame[0] = kind
    esp = ENTRY_ESP + 4
    if mutation == "esp_plain":
        esp = ENTRY_ESP
    elif mutation == "esp_cleans":
        esp = ENTRY_ESP + 4 * 4
    blocks = (unit_image(kind, 0 if null else data), data_image(word_x, word_y))
    if mutation == "unit_written":
        blocks = (written(blocks[0], UNIT_DATA), blocks[1])
    elif mutation == "data_written":
        blocks = (blocks[0], written(blocks[1], DATA_Y))
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *frame),
        "blocks": blocks,
        "events": tuple(events),
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_kept" else SAVED_EBP,
        "ebx": 0 if mutation == "ebx_not_kept" else SAVED_EBX,
        "esi": 0 if mutation == "esi_not_kept" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_kept" else SAVED_EDI,
    }


MUTATIONS = (
    "data_arm_sibling", "type_three_in_data", "type_six_in_data",
    "words_swapped", "word_offset_sibling", "null_call_predicted",
    "null_answer_one", "answer_from_sibling", "player_from_unit",
    "missile_id_sibling", "arg_order_swapped", "word_two_one",
    "word_three_zero", "missile_call_dropped", "missile_site_sibling",
    "site_sibling", "pushed_word_wrong", "pushed_word_dropped",
    "push_order_swapped", "saved_word_dropped", "frame_word_written",
    "unit_written", "data_written", "returned_zero", "returned_incoming",
    "returned_first_word", "esp_plain", "esp_cleans", "ebp_not_kept",
    "ebx_not_kept", "esi_not_kept", "edi_not_kept",
)
KEYS = ("frame", "blocks", "events", "esp", "eax", "ebp", "ebx", "esi", "edi")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones over the rows; return a message on the
    first difference between the run and the model, else None."""
    rng = random.Random(seed)
    for address, name, _missile in SPECS:
        cases = list(fixed_cases())
        while len(cases) < count:
            cases.append(random_case(rng))
        for number, case in enumerate(cases):
            got = rig.run(address, case)
            want = plan(address, rig.unit, rig.data, case, mutation)
            for key in KEYS:
                if got[key] != want[key]:
                    return (f"case {number} {name} FUN_{address:08x} "
                            f"inputs={case!r} {key}: got={short(got[key])!r} "
                            f"want={short(want[key])!r}")
            if got["eip"] != emu.RET_MAGIC:
                return (f"case {number} {name} FUN_{address:08x} did not "
                        f"return: eip={got['eip']:08x}")
    return None


def short(value):
    """An image is too long to print: show the dwords that differ from the
    sentinel."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    if isinstance(value, tuple) and value and isinstance(value[0], bytes):
        return tuple(short(part) for part in value)
    return value


def main():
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    per_function = max(args.count, len(fixed_cases()))
    print(f"ok: {per_function} cases for each of "
          f"{', '.join(name for _, name, _missile in SPECS)} "
          f"({per_function * len(SPECS)} executions)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
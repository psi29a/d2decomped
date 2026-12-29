# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045DBE0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python walk_verify_unpack.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045dbe0

`FUN_0045DBE0` (0x45dbe0..0x45dc4b, 108 bytes) is the bitstream unpacker of the
S->C 0x96 walk-verify packet.  EAX carries the source bytes and ESI the
destination; the function takes no stack word and ends in a plain `RET`.  It is
the third of the three pre-pass unpackers net-packets.md:46 lists ("A pre-pass
unpacks 0x18, 0x95, 0x96 (`FUN_0045d900`, `FUN_0045da90`, `FUN_0045dbe0`)") and
the sibling of `life_mana_position_unpack` (FUN_0045D900), which this file's
model copies.

    0045dbe0  PUSH EBP
    0045dbe1  MOV EBP,ESP
    0045dbe3  SUB ESP,0x14                   ; 20 bytes of BitReader state
    0045dbe6  PUSH 0x9                       ; nine source bytes
    0045dbe8  PUSH EAX                       ; the source
    0045dbe9  LEA ECX,[EBP - 0x14]
    0045dbec  PUSH ECX
    0045dbed  CALL 0x00410e40                ; bitreader_init(state, source, 9)
    0045dbf2  PUSH 0x8
    0045dbf4  LEA EDX,[EBP - 0x14]
    0045dbf7  PUSH EDX
    0045dbf8  CALL 0x00411020                ; bits_read(state, 8)
    0045dbfd  MOV byte ptr [ESI],AL          ; the id at +0
    0045dbff  PUSH 0xf
    0045dc01  LEA EAX,[EBP - 0x14]
    0045dc04  PUSH EAX
    0045dc05  CALL 0x00411020                ; bits_read(state, 15)
    0045dc0a  PUSH 0x10
    0045dc0c  LEA ECX,[EBP - 0x14]
    0045dc0f  PUSH ECX
    0045dc10  MOV word ptr [ESI + 0x1],AX    ; stamina at +1
    0045dc14  CALL 0x00411020                ; bits_read(state, 16)
    0045dc19  PUSH 0x10
    0045dc1b  LEA EDX,[EBP - 0x14]
    0045dc1e  PUSH EDX
    0045dc1f  MOV word ptr [ESI + 0x3],AX    ; x at +3
    0045dc23  CALL 0x00411020                ; bits_read(state, 16)
    0045dc28  MOV word ptr [ESI + 0x5],AX    ; y at +5
    0045dc2c  PUSH 0x8
    0045dc2e  LEA EAX,[EBP - 0x14]
    0045dc31  PUSH EAX
    0045dc32  CALL 0x00411020                ; bits_read(state, 8)
    0045dc37  PUSH 0x8
    0045dc39  LEA ECX,[EBP - 0x14]
    0045dc3c  PUSH ECX
    0045dc3d  MOV byte ptr [ESI + 0x7],AL    ; dx at +7
    0045dc40  CALL 0x00411020                ; bits_read(state, 8)
    0045dc45  MOV byte ptr [ESI + 0x8],AL    ; dy at +8
    0045dc48  MOV ESP,EBP
    0045dc4a  POP EBP
    0045dc4b  RET

The six fields are 8 id, 15 stamina, 16 x, 16 y, 8 dx and 8 dy: 72 bits, which
is the nine bytes the reader is initialised over, so the past-the-end clamp of
`bits_read` (FUN_00410F60, reached through the FUN_00411020 thunk) has no work
to do on a well-formed packet.  The thunk is `PUSH EBP` / `MOV EBP,ESP` /
`POP EBP` / `JMP 0x410f60`, and those three instructions leave 7 in ECX and EDX,
which is what a caller sees after the last read.  net-packets.md:411 documents the same layout on
the server side ("0x96 walk verify | 9 | `FUN_0053c3f0` | 8 id, 15 stamina, 16 x,
16 y, 8 dx, 8 dy") and net-packets.md:973 describes the handler `FUN_0045DC50`
that unpacks with this function and then moves the client's player.
s2c_names.hpp:48 names the id "walk verify".

`XrefsTo 0x45dbe0` on 2026-12-22 lists two call sites: `FUN_0045DC50` at
`0x45dc5c`, the 0x96 handler, and `FUN_0045F7B0` at `0x45f8c4`, the client
dispatcher `net_drain` reaches (names.tsv 0044c6e0).

## The oracle

The model replays bit-buffer.md's reader over nine source bytes and applies the
store map above.  Fixed cases cover an all-zero source, an all-ones source and
one with six distinct field values; random cases re-roll whole-byte sources,
edge-heavy draws and packed random fields.  `--mutation-check` plants eleven
defects one at a time and requires each of them to be caught: a swapped x/y or
dx/dy pair, the stamina moved to +2, big-endian words, a destination shifted by
one, the id read at 16 bits or stored as a word, the stamina read at 14 bits, x
read at 15, the last field dropped, a fresh reader per field and a reader
initialised over eight bytes.  d2d carries the server builder only
(`components/net/d2gs/scmd.cpp`, `walk_verify`) and no counterpart of this
unpacker.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, \
    UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP, \
    UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45DBE0
NAME = "walk_verify_unpack"
FIELDS = ("id", "stamina", "x", "y", "dx", "dy")
WIDTHS = (8, 15, 16, 16, 8, 8)                # the bits each read asks for
OFFSETS = (0x0, 0x1, 0x3, 0x5, 0x7, 0x8)      # where each field lands at ESI
SIZES = (1, 2, 2, 2, 1, 1)                    # the store widths of those fields
SOURCE_BYTES = 9                              # the width bitreader_init is given
REGION = 0x40                                 # the bytes written around each region
POISON = 0xA7                                 # the fill byte, with no zero in it
LIMIT = 2000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000
ESP_AFTER_RET = SP_TOP                        # a plain RET leaves ESP where it entered
SRC = emu.HEAP + 0x100000
DST = emu.HEAP + 0x200000
THUNK_FRAME = 7                         # PUSH EBP / MOV EBP,ESP / POP EBP leaves 7 in ECX and EDX
JUNK = {"eax": 0x1A1A0000, "ebx": 0x2B2B0000, "ecx": 0x3C3C0000,
        "edx": 0x4D4D0000, "edi": 0x6E6E0000}
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
KEYS = ("source", "destination", "registers", "esp")


def bitreader(src, total_bits):
    """bitreader_init (FUN_00410E40) over `total_bits` bits of source."""
    return dict(buf=src, index=0, bit=0, total=total_bits, flag=0)


def bits_read(state, count):
    """bits_read (FUN_00410F60 through the FUN_00411020 thunk), bit-buffer.md."""
    past = state["index"] * 8 + state["bit"] + count - state["total"]
    if past > 0:                       # floored at 0 by the jns; a nonzero sets the flag
        state["flag"] = 1
        count -= past
    if count <= 0:
        return 0
    result = 0
    done = 0
    while done < count:
        take = min(count - done, 8 - state["bit"])
        byte = state["buf"][state["index"]]
        chunk = ((byte & (0xFF << state["bit"])) >> state["bit"]) & ((1 << take) - 1)
        result |= chunk << done        # every width here is below 32, the fold never runs
        done += take
        state["bit"] += take
        if state["bit"] == 8:          # a byte used up moves the pointer and the index on
            state["bit"] = 0
            state["index"] += 1
    return result


def pack(fields, width=SOURCE_BYTES):
    """Build a source from field values, LSB-first in stream order."""
    value = 0
    pos = 0
    for field, bits in zip(fields, WIDTHS, strict=True):
        value |= (field & ((1 << bits) - 1)) << pos
        pos += bits
    return value.to_bytes(16, "little")[:width]


def fixed_cases():
    """(the source bytes, a label)."""
    return [
        (pack((0, 0, 0, 0, 0, 0)), "an all-zero source"),
        (b"\xFF" * SOURCE_BYTES, "an all-ones source, saturated fields"),
        (pack((0x5A, 0x2492, 0x5B13, 0xC2A5, 0xC3, 0x39)), "six distinct field values"),
        (pack((0xFF, 0x7FFF, 0xFFFF, 0xFFFF, 0xFF, 0xFF)), "each field at its own maximum"),
        (pack((1, 1, 1, 1, 1, 1)), "each field at one"),
        (b"\x00" * 8 + b"\xFF", "a source one byte short of the reader's width"),
    ]


def random_case(rng):
    """(the source bytes, a label)."""
    draw = rng.random()
    if draw < 0.5:
        return bytes(rng.randrange(256) for _ in range(SOURCE_BYTES)), "random bytes"
    if draw < 0.75:
        return (bytes(rng.choice((0x00, 0xFF, rng.randrange(256)))
                      for _ in range(SOURCE_BYTES)), "edge-heavy bytes")
    fields = tuple(rng.randrange(1 << bits) for bits in WIDTHS)
    return pack(fields), "packed random fields"


def model(src, mutation=None):
    """What FUN_0045DBE0 should write, from its disassembly.  The expectation is
    built from the source bytes alone."""
    total = SOURCE_BYTES * 8
    if mutation == "reader_width_eight":
        total = (SOURCE_BYTES - 1) * 8
    state = bitreader(src, total)
    values = []
    for index, bits in enumerate(WIDTHS):
        width = bits
        if index == 0 and mutation == "id_width_sixteen":
            width = 16
        elif index == 1 and mutation == "stamina_width_fourteen":
            width = 14
        elif index == 2 and mutation == "x_width_fifteen":
            width = 15
        if mutation == "reader_reset_per_field":
            state = bitreader(src, total)
        values.append(bits_read(state, width))
    if mutation == "dy_dropped":
        values[-1] = 0

    offsets = list(OFFSETS)
    sizes = list(SIZES)
    if mutation == "x_y_swap":
        offsets[2], offsets[3] = offsets[3], offsets[2]
    if mutation == "dx_dy_swap":
        offsets[4], offsets[5] = offsets[5], offsets[4]
    if mutation == "stamina_at_two":
        offsets[1] = 0x2
    if mutation == "dst_offset_by_one":
        offsets = [off + 1 for off in offsets]
    if mutation == "id_stored_as_a_word":
        offsets[1] = 2                  # the id word covers the stamina's low byte

    out = bytearray([POISON]) * REGION
    for index in range(len(WIDTHS)):
        if mutation == "dy_dropped" and index == 5:
            continue
        value = values[index] & ((1 << (8 * sizes[index])) - 1)
        big = mutation == "words_big_endian" and sizes[index] == 2
        out[offsets[index]:offsets[index] + sizes[index]] = \
            value.to_bytes(sizes[index], "big" if big else "little")
    return bytes(out), values


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, dict):
        for name in want:
            if got[name] != want[name]:
                return f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}"
        return "the registers differ but no field does"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator; every case rewrites the two regions and calls the function."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, src):
        machine = self.machine
        machine.mu.mem_write(SRC, src + bytes([POISON]) * (REGION - len(src)))
        machine.mu.mem_write(DST, bytes([POISON]) * REGION)
        machine.call(FUNC, regs=dict(JUNK, eax=SRC, esi=DST), limit=LIMIT)
        return {
            "source": machine.read(SRC, REGION),
            "destination": machine.read(DST, REGION),
            "registers": {name: machine.mu.reg_read(REGISTER[name])
                          for name in REGISTERS},
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, (src, label) in enumerate(cases):
        got = rig.run(src)
        want, values = model(src, mutation)
        if got["destination"] != want:
            return (f"case {number} ({label}) FUN_{FUNC:08x} destination: "
                    f"{describe('destination', got['destination'], want)}")
        if got["source"] != src + bytes([POISON]) * (REGION - len(src)):
            return f"case {number} ({label}) FUN_{FUNC:08x} source was written"
        expected = dict(JUNK, eax=values[-1], ecx=THUNK_FRAME, edx=THUNK_FRAME,
                        esi=DST, ebp=0)
        if got["registers"] != expected:
            return (f"case {number} ({label}) FUN_{FUNC:08x} registers: "
                    f"{describe('registers', got['registers'], expected)}")
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} ({label}) FUN_{FUNC:08x} esp: "
                    f"got=0x{got['esp']:x} want=0x{ESP_AFTER_RET:x}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} ({label}) FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


MUTATIONS = (
    "x_y_swap", "dx_dy_swap", "stamina_at_two", "words_big_endian",
    "dst_offset_by_one", "id_width_sixteen", "stamina_width_fourteen",
    "x_width_fifteen", "id_stored_as_a_word", "dy_dropped",
    "reader_reset_per_field", "reader_width_eight",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"  caught: {mutation}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} ({NAME})")


if __name__ == "__main__":
    main()
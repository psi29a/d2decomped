# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045da90 (pkt_0x95_life_mana_position_unpack) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python pkt_0x95_life_mana_position_unpack.py --exe /path/to/game.exe \
        --mutation-check

# gaps-runs: 0045da90

FUN_0045da90 unpacks S->C packet 0x95, the one s2c_names.hpp names "life, mana,
position" and net-packets.md lists at 13 bytes with 8 id, 15 life, 15 mana, 15
stamina, 16 x, 16 y, 8 dx, 8 dy. EAX carries the packet's first bytes and ESI the
destination; `Disasm.java 0045da90..0045db19` on 2026-12-22 reads it as its sibling
FUN_0045d900 (packet 0x18) with two fields fewer: a BitReader over the source is
initialised for 13 bytes (`PUSH 0xd`, so 104 bits against the 101 this reads and so
never past its end), then `FUN_00411020` runs eight times at those widths. Each read's
answer lands raw at its offset — u8 id at +0, u16 LE life/mana/stamina/x/y at
+1/+3/+5/+7/+9 and u8 dx/dy at +0xb/+0xc — the store of one field running after the
next group's pushes have gone out, which spares EAX for the field being stored.

Both callers ignore whatever EAX holds afterwards: the dispatcher `FUN_0045f7b0` runs
it as a pre-pass at 0x45f8b8 into a stack buffer (net-packets.md "Dispatch"), and the
id's own table handler `FUN_0045db20` — the row for 0x95 in the twelve-byte-per-id
table at `0x7114d0`, `DumpBytes.java 00711bcc` — calls it at 0x45db2c and then reads
that buffer's words.

The oracle writes a source region and a poisoned destination, runs the real function
and compares both regions whole, with the two registers the code leaves behind:
EAX's last field and the stack pointer a bare `RET` puts back. Fixed cases: an all-zero source, an all-ones source, ten packed distinct
field values and one with every field at its widest. Twelve bends of
`--mutation-check` each move one decision: `the_reader_covers_twelve_bytes`,
`the_id_is_sixteen_bits_wide`, `the_fifteen_bit_fields_are_fourteen`,
`life_and_mana_trade_places`, `x_and_y_trade_places`, `the_trailing_bytes_trade_places`,
`the_words_go_out_big_endian`, `the_destination_starts_one_byte_later`,
`each_store_takes_the_field_read_after_it`, `the_reader_starts_again_before_each_field`,
`the_bits_within_a_byte_are_taken_from_the_top` and `the_last_byte_is_not_written`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45DA90

SRC_BYTES = 13                 # the PUSH 0xd of bitreader_init: 104 bits of source
WIDTHS = (8, 15, 15, 15, 16, 16, 8, 8)          # id life mana stamina x y dx dy
OFFSETS = (0x0, 0x1, 0x3, 0x5, 0x7, 0x9, 0xB, 0xC)
SIZES = (1, 2, 2, 2, 2, 2, 1, 1)                # the store widths of those fields
POISON = 0xA7                                    # fill around and beyond both regions
REGION = 0x40

ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000     # a bare RET from machine.call's stack


class CaseFailure(Exception):
    pass


def bits_read(state, count, top_down=False):
    """bits_read (FUN_00410f60 through the FUN_00411020 thunk), bit-buffer.md's steps."""
    past = state["index"] * 8 + state["bit"] + count - state["total"]
    if past > 0:
        count -= past                            # floored at zero by the jns, and it sets a flag
    if count <= 0:
        return 0
    result = 0
    done = 0
    while done < count:
        take = min(count - done, 8 - state["bit"])
        byte = state["buf"][state["index"]]
        if top_down:
            chunk = (byte >> (8 - state["bit"] - take)) & ((1 << take) - 1)
        else:
            chunk = ((byte & (0xFF << state["bit"])) >> state["bit"]) & ((1 << take) - 1)
        result |= chunk << done
        done += take
        state["bit"] += take
        if state["bit"] == 8:
            state["bit"] = 0
            state["index"] += 1
    return result


def model(src, bend=None):
    """What the real function leaves in its destination, from one source."""
    state = {"buf": src, "index": 0, "bit": 0, "total": (12 if bend == "the_reader_covers_twelve_bytes"
                                                      else SRC_BYTES) * 8}
    widths = list(WIDTHS)
    offsets = list(OFFSETS)
    sizes = list(SIZES)
    values = []

    for index in range(len(widths)):
        if bend == "the_reader_starts_again_before_each_field":
            state = {"buf": src, "index": 0, "bit": 0, "total": state["total"]}
        width = widths[index]
        if index == 0 and bend == "the_id_is_sixteen_bits_wide":
            width = 16
        elif width == 15 and bend == "the_fifteen_bit_fields_are_fourteen":
            width = 14
        values.append(bits_read(state, width, top_down=bend == "the_bits_within_a_byte_are_taken_from_the_top"))

    if bend == "life_and_mana_trade_places":
        offsets[1], offsets[2] = offsets[2], offsets[1]
    if bend == "x_and_y_trade_places":
        offsets[4], offsets[5] = offsets[5], offsets[4]
    if bend == "the_trailing_bytes_trade_places":
        offsets[6], offsets[7] = offsets[7], offsets[6]
    if bend == "the_destination_starts_one_byte_later":
        offsets = [offset + 1 for offset in offsets]

    out = bytearray([POISON]) * REGION
    for index, (offset, size) in enumerate(zip(offsets, sizes)):
        value = values[index + 1] if bend == "each_store_takes_the_field_read_after_it" and index + 1 < len(values) \
            else values[index]
        if index == len(sizes) - 1 and bend == "the_last_byte_is_not_written":
            continue
        raw = value & ((1 << (8 * size)) - 1)
        out[offset:offset + size] = raw.to_bytes(size, "big" if bend == "the_words_go_out_big_endian" else "little")
    return bytes(out)


def _pack(fields):
    """A source built from field values, LSB-first in stream order."""
    value = 0
    position = 0
    for field, width in zip(fields, WIDTHS):
        value |= (field & ((1 << width) - 1)) << position
        position += width
    return value.to_bytes(REGION, "little")[:SRC_BYTES]


DISTINCT = (0x5A, 0x2492, 0x5B13, 0x1764, 0xAF13, 0xC2A5, 0xC3, 0x39)
WIDEST = ((1 << width) - 1 for width in WIDTHS)
FIXED = [
    (_pack(tuple(0 for _ in WIDTHS)), "an all-zero source"),
    (b"\xFF" * SRC_BYTES, "an all-ones source"),
    (_pack(DISTINCT), "eight distinct field values"),
    (_pack(tuple(WIDEST)), "every field at its widest"),
]

MUTATIONS = {
    "the_reader_covers_twelve_bytes": "the reader is told the source is one byte shorter",
    "the_id_is_sixteen_bits_wide": "the id field takes sixteen bits",
    "the_fifteen_bit_fields_are_fourteen": "the three fifteen-bit fields take fourteen",
    "life_and_mana_trade_places": "life and mana are stored in each other's place",
    "x_and_y_trade_places": "x and y are stored in each other's place",
    "the_trailing_bytes_trade_places": "the two correction bytes trade places",
    "the_words_go_out_big_endian": "the five words are stored big-endian",
    "the_destination_starts_one_byte_later": "every field lands one byte further on",
    "each_store_takes_the_field_read_after_it": "each store takes the value read next",
    "the_reader_starts_again_before_each_field": "a fresh reader re-reads the stream head per field",
    "the_bits_within_a_byte_are_taken_from_the_top": "bits come out of a byte from its top down",
    "the_last_byte_is_not_written": "the final correction byte is left alone",
}

for name in MUTATIONS:                        # a bend must diverge on some fixed case
    if not any(model(src, bend=name) != model(src) for src, _ in FIXED):
        raise CaseFailure(f"the fixed cases do not catch {name}")


def random_case(rng):
    draw = rng.random()
    if draw < 0.5:
        return bytes(rng.randrange(256) for _ in range(SRC_BYTES))
    if draw < 0.75:
        return bytes(rng.choice((0x00, 0xFF, rng.randrange(256))) for _ in range(SRC_BYTES))
    fields = tuple(rng.randrange(1 << width) for width in WIDTHS)
    return _pack(fields)


def verify(machine, src_bytes, bend=None):
    """Write the source and poison around it, run the real code, compare both regions."""
    src_addr = machine.alloc(REGION)
    dst_addr = machine.alloc(REGION)
    before = bytes(src_bytes) + bytes([POISON]) * (REGION - SRC_BYTES) + bytes([POISON]) * REGION
    machine.mu.mem_write(src_addr, before[:REGION])
    machine.mu.mem_write(dst_addr, before[REGION:])

    want = bytearray(before)
    want[REGION:REGION + SRC_BYTES] = model(src_bytes, bend=bend)

    def expected_at(address):
        offset = address - src_addr if address < dst_addr else REGION + address - dst_addr
        return int.from_bytes(want[offset:offset + 4], "little")

    machine.call(FUNC, regs={"eax": src_addr, "esi": dst_addr}, limit=2000)

    diffs = []
    for index in range(REGION // 4):
        for base in (src_addr, dst_addr):
            address = base + 4 * index
            got = machine.r32(address)
            if got != expected_at(address):
                diffs.append(f"the word at {address:#010x} is {got:#010x}, want {expected_at(address):#010x}")

    registers = {"eax": machine.mu.reg_read(UC_X86_REG_EAX), "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
    values = []
    state = {"buf": src_bytes, "index": 0, "bit": 0, "total": SRC_BYTES * 8}
    for width in WIDTHS:
        values.append(bits_read(state, width))
    word = 0xFFFF_FFFF
    for name, value in (("eax", values[-1]), ("esp", ESP_AFTER_RET)):
        if registers[name] & word != value & word:
            diffs.append(f"{name.upper()} came back {registers[name]:#010x}, want {value:#010x}")
    return diffs


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    cases = [(src, label) for src, label in FIXED]
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append((random_case(rng), "a drawn source"))

    for index, (src_bytes, label) in enumerate(cases):
        diffs = verify(machine, src_bytes)
        if diffs:
            raise SystemExit(f"case {index} ({label}): {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} pkt_0x95_life_mana_position_unpack "
          f"({len(FIXED)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, (src_bytes, label) in enumerate(cases):
            diffs = verify(machine, src_bytes, bend=name)
            if diffs:
                caught_at = f"case {index} ({label}, {reason}): {diffs[0]}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:190]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()
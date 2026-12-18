# SPDX-License-Identifier: GPL-3.0-or-later
r"""life_mana_position_unpack against game.exe (FUN_0045d900).

    cd tools/emu && .venv/bin/python life_mana_position_unpack.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045d900

FUN_0045d900 (0x45d900..0x45d9a5, no stack words, plain RET) is the bitstream
unpacker of S->C packet id 0x18, which net-packets.md:46 lists among "A pre-pass
unpacks 0x18, 0x95, 0x96 (FUN_0045d900, FUN_0045da90, FUN_0045dbe0)" in the
client's dispatcher and net-packets.md "Life, mana, stamina and the own player's
position" documents as: 8 id, 15 life, 15 mana, 15 stamina, 7 hpregen (stat 74),
7 manarecovery (stat 26), 16 x, 16 y, 8 dx, 8 dy. s2c_names.hpp names the id
"life, mana, position"; the server builder is FUN_0053c230 (ported).

EAX carries the packet's first bytes, ESI the 15-byte destination; both callers
ignore whatever EAX holds after the call. The function inits a BitReader over
the source with bitreader_init (FUN_00410e40, names.tsv: buffer, bits = bytes*8)
and then reads the ten fields through the bits_read thunk FUN_00411020 at the
widths above - 115 bits of a 120-bit stream, so the overflow path never runs
here. Each value lands raw at its offset: u8 id at +0, u16 LE life/mana/stamina
at +1/+3/+5, u8 hpregen/manarecovery at +7/+8, u16 LE x/y at +9/+11, u8 dx/dy
at +13/+14. The dispatcher FUN_0045f7b0 (called by net_drain) runs this as a
pre-pass for id 0x18 and the table handler FUN_0045d9b0 unpacks again and hands
the fields to the own player's unit: stats 6/8/10 take value << 8, stats 0x4a
and 0x1a take the two regen bytes (net-packets.md line 409).

## Oracle

The model replays bit-buffer.md's reader (past-the-end clamp, chunks of one byte
or less taken LSB-first and accumulated by the bits read so far) plus the store
map above; every width here is below 32, so the shift-fold never runs. Fixed
cases: an all-zero source, an all-ones source and one with ten distinct field
values packed LSB-first; a module self-check proves each planted defect diverges
on those cases. Random cases re-roll whole-byte sources plus edge-heavy draws
and packed random fields. Eight defects - `x_y_swap`, `life_mana_swap`,
`hp_mp_regen_swap`, `words_big_endian`, `dst_offset_by_one`,
`id_width_sixteen`, `stamina_width_fourteen` and `reader_reset_per_field` - are
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45D900            # life_mana_position_unpack: EAX source bytes, ESI destination
WIDTHS = (8, 15, 15, 15, 7, 7, 16, 16, 8, 8)     # id life mana stamina hpregen manarec x y dx dy
OFFSETS = (0x0, 0x1, 0x3, 0x5, 0x7, 0x8, 0x9, 0xB, 0xD, 0xE)
SIZES = (1, 2, 2, 2, 1, 1, 2, 2, 1, 1)           # the store widths of those fields
POISON = 0xA7                                    # fill byte around both scratch regions
LIMIT = 2000
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000   # plain RET answer, constant


class CaseFailure(Exception):
    pass


def bitreader(src, total_bits=15 * 8):
    """bitreader_init (FUN_00410e40) over 15 source bytes."""
    return dict(buf=src, index=0, bit=0, total=total_bits, flag=0)


def bits_read(state, count):
    """bits_read (FUN_00410f60 via the FUN_00411020 thunk), bit-buffer.md steps 1-4."""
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
        result |= chunk << done        # every width here is below 32, the x86 fold never runs
        done += take
        state["bit"] += take
        if state["bit"] == 8:          # a byte used up moves the pointer and the index on
            state["bit"] = 0
            state["index"] += 1
    return result


def model_unpack(src, claim=None):
    """The faithful unpack of one 15-byte packet; the claims plant defects."""
    out = bytearray([POISON]) * 16
    state = bitreader(src)
    values = []
    for i in range(len(WIDTHS)):
        if claim == "reader_reset_per_field":
            state = bitreader(src)     # a fresh reader per field re-reads the stream head
        width = WIDTHS[i]
        if i == 0 and claim == "id_width_sixteen":
            width = 16
        if i == 3 and claim == "stamina_width_fourteen":
            width = 14
        values.append(bits_read(state, width))

    offsets = list(OFFSETS)
    swapped = {("x_y_swap", 6, 7), ("life_mana_swap", 1, 2), ("hp_mp_regen_swap", 4, 5)}
    for name, a, b in swapped:
        if claim == name:
            offsets[a], offsets[b] = offsets[b], offsets[a]
    if claim == "dst_offset_by_one":
        offsets = [off + 1 for off in offsets]

    for i in range(len(WIDTHS)):
        value = values[i] & ((1 << (8 * SIZES[i])) - 1)
        if claim == "words_big_endian" and SIZES[i] == 2:
            out[offsets[i]:offsets[i] + 2] = value.to_bytes(2, "big")
        else:
            out[offsets[i]:offsets[i] + SIZES[i]] = value.to_bytes(SIZES[i], "little")
    return bytes(out)


def _pack(fields):
    """Build a source from field values, LSB-first in stream order (independent of the model)."""
    value = 0
    pos = 0
    for field, width in zip(fields, WIDTHS):
        value |= (field & ((1 << width) - 1)) << pos
        pos += width
    return value.to_bytes(16, "little")[:15]


_DISTINCT = (0x5A, 0x2492, 0x5B13, 0x1764, 0x2D, 0x6E, 0xAF13, 0xC2A5, 0xC3, 0x39)
FIXED = [
    ("all_zero_source", _pack(tuple([0] * len(WIDTHS))), "all-zero source"),
    ("all_ones_source", b"\xFF" * 15, "all-ones source, saturated fields"),
    ("distinct_fields", _pack(_DISTINCT), "ten distinct field values"),
]

CLAIMS = ("x_y_swap", "life_mana_swap", "hp_mp_regen_swap", "words_big_endian",
          "dst_offset_by_one", "id_width_sixteen", "stamina_width_fourteen",
          "reader_reset_per_field")

for _claim in CLAIMS:                                   # self-check: a fixed case must diverge
    if not any(model_unpack(src, claim=_claim) != model_unpack(src) for _, src, _ in FIXED):
        raise AssertionError(f"the fixed cases do not catch {_claim}")


def random_case(rng):
    draw = rng.random()
    if draw < 0.5:
        src = bytes(rng.randrange(256) for _ in range(15))
        label = "random bytes"
    elif draw < 0.75:
        src = bytes(rng.choice((0x00, 0xFF, rng.randrange(256))) for _ in range(15))
        label = "edge-heavy bytes"
    else:
        fields = tuple(rng.randrange(1 << width) for width in WIDTHS)
        src = _pack(fields)
        label = "packed random fields"
    return dict(src=src, label=label)


def verify(machine, cfg, claim=None):
    """Write the source and poison around it, run the real code, compare every word."""
    src_addr = machine.alloc(0x40)
    dst_addr = machine.alloc(0x40)
    init = bytearray(cfg["src"]) + bytearray([POISON]) * (0x40 - 15)   # source region: data then poison
    init += bytearray([POISON]) * 0x40                                 # destination region: all poison
    machine.mu.mem_write(src_addr, bytes(init[:0x40]))
    machine.mu.mem_write(dst_addr, bytes(init[0x40:]))

    want = bytearray(init)
    want[0x40:0x50] = model_unpack(cfg["src"], claim=claim)            # byte 15 stays poison for the baseline

    def expected_word(addr):
        # want holds the source region first, then the destination region
        off = addr - src_addr if addr < dst_addr else 0x40 + addr - dst_addr
        return int.from_bytes(want[off:off + 4], "little")

    machine.call(FUNC, regs={"eax": src_addr, "esi": dst_addr}, limit=LIMIT)

    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != ESP_AFTER_RET:
        raise CaseFailure(f"ESP {esp:#x}, expected {ESP_AFTER_RET:#x}")
    for i in range(16):
        for base in (src_addr, dst_addr):
            addr = base + 4 * i
            got = machine.r32(addr)
            want_word = expected_word(addr)
            if got != want_word:
                region = "source" if base == src_addr else "destination"
                raise CaseFailure(
                    f"{region} [{addr:#x}] is {got:#010x}, expected {want_word:#010x}")


def run_case(machine, cfg, claim=None):
    try:
        verify(machine, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed ({cfg['label']}): {err}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe under the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _, src, label = FIXED[number]
                cfg = dict(src=src, label=label)
            else:
                cfg = random_case(rng)
            try:
                verify(machine, cfg, claim=claim)
            except CaseFailure as err:
                return f"case {number} ({cfg['label']}): {err}"
        return None

    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x} life_mana_position_unpack")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()
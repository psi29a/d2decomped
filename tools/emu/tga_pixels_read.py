# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6c5210 TGA pixel decoder of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python tga_pixels_read.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006c5210

`FUN_006c5210` (0x6c5210..0x6c5480, `RET 0x8`) decodes TGA pixels: EAX the destination byte budget, EDX
the 18-byte header record (image type at +2, width word +0xc, height word +0xe, depth byte +0x10,
descriptor byte +0x11), ECX the source pixels, stack S1 the source byte count and stack S2 the
destination base. `tga_header_ok` (`FUN_006c50d0`) admits only types 1, 2, 9 and 10 before this runs; its
callers are `FUN_006c54d0` and `FUN_006c5730`. Measured at the disassembly:

    q8 = ((depth + 7) + sign-adjustment) >> 3        ; bytes a pixel, rounded up; depth 0 faults
    total = q8 * height * width (wrapped); the budget clamps to it signedly (JL at 0x6c524c)
    descriptor bit 4 flips each row's direction, bit 5 the rows' order; both feed the per-pixel stride
    (+-q8) and the row step added when the width-word counter reaches zero, and set where the
    destination starts inside its block (0x6c5251..0x6c52af)

A type outside 1..10 fails with 0; types 3..8 land on the same failure through the byte table at
0x6c5490 ([0, 0, 2, ...]) indexing a three-entry jump table at 0x6c5484. Types 1 and 2 copy raw: with S1
below the clamped budget that fails (JL at 0x6c52d5); otherwise either storm_mem_copy (`FUN_0041d2a0`)
takes the whole lot when bit 4 is clear and bit 5 set, or a row loop copies `budget / q8` pixels (signed
IDIV truncated towards zero; a pixel wider than four bytes is stepped over without copying), each row's
counter starting at the width word and adding the row step when it reaches zero. Types 9 and 10 run-length
decode from the source: a byte at 0x80 or above is a run of (b & 0x7f) + 1 copies of the next pixel, which
the cursor then skips; a byte below it is b + 1 literal pixels copied and stepped over. A count clamps to
the remaining budget signedly (CMP/JL at 0x6c539e and 0x6c5405); a token whose end passes the source
(base + S1) fails; the cursor test against that limit is unsigned (JNC at 0x6c5386). Both cases answer 1
when they finish and 0 on the failures above.

## The oracle

The one callee, storm_mem_copy, is hooked and performs the copy itself, so no file or Storm state is
touched. A case plants the header, the source block (its size in S1) and the destination base behind a
pattern fill; what is observed is the returned word, the event log and the whole destination block
afterwards. Depth 0 would fault on the division and a negative budget never reaches its loop's zero, so
both stay out of the cases. Named cases cover both failing table entries, each descriptor-bit combination
on a raw type, an empty budget, a short source, a run token, a literal token, a token past the end, a run
truncated by the budget and a pixel wider than four bytes; random builds vary all of it.
`--mutation-check` plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x6C5210
MEMCOPY = 0x41D2A0            # storm_mem_copy(dst, src, size), cdecl: the body's only callee
TYPE_TABLE = [0, 0, 2, 2, 2, 2, 2, 2, 1, 1]   # the ten bytes at 0x6c5490, read from game.exe
NAME = "tga_pixels_read"

HEADER_BYTES = 0x12
FILL = 0x100                  # the source block's slack around the planted pixels
PATTERN = 0xA5
SRC_FILL = 0x5A
DST_BLOCK = 0x800
CALL_LIMIT = 100000


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


class CaseFailure(Exception):
    """A case whose events, writes or end state are not what the model says."""


class CaseOut(Exception):
    """A build whose loop runs away or leaves the planted blocks; the builder redraws instead."""


def tdiv(numerator, denominator):
    """The x86 signed division: truncated towards zero, remainder dropped."""
    sign = -1 if (numerator < 0) != (denominator < 0) else 1
    return sign * (abs(numerator) // abs(denominator))


def mk_header(image_type=2, width=4, height=3, depth=24, descriptor=0):
    header = bytearray(HEADER_BYTES)
    header[2] = image_type & 0xFF
    header[0xc] = width & 0xFF
    header[0xd] = (width >> 8) & 0xFF
    header[0xe] = height & 0xFF
    header[0xf] = (height >> 8) & 0xFF
    header[0x10] = depth & 0xFF
    header[0x11] = descriptor & 0xFF
    return header


def model(spec, claim=None):
    """The events and the destination block as the disassembly says."""
    header = spec["header"]
    width = header[0xc] | (header[0xd] << 8)
    height = header[0xe] | (header[0xf] << 8)
    depth = header[0x10]
    descriptor = header[0x11]

    shifted = wrap(depth + 7)
    adjustment = 7 if shifted < 0 else 0          # CDQ / AND 7; only a negative sum reaches it
    q8 = (shifted + adjustment) >> 3              # SAR 3, which Python's >> matches
    total = wrap(wrap(q8 * height) * width)
    budget = wrap(spec["budget"])
    clamped = budget if budget < total else total

    bit4 = (descriptor >> 4) & 1
    bit5 = (descriptor >> 5) & 1
    stride = q8 if claim == "stride_always_positive" else (-q8 if bit4 else q8)
    row_step = wrap(wrap(q8 - stride) * width) if bit5 else -wrap(wrap(stride + q8) * width)
    if claim == "row_step_negated":
        row_step = -row_step

    dest = spec["dest"]
    if bit4 and claim != "dest_init_skips_mirror":
        dest = wrap(dest + wrap((width - 1) * q8))
    if (not bit5) and claim != "dest_init_skips_height":
        dest = wrap(dest + wrap(wrap((height - 1) * q8) * width))

    events = []
    block = bytearray(spec["block"])
    source_base = spec["source_base"]
    block_src = spec["block_src"]
    source = spec["source"]

    def read(address, count):
        start = address - source_base
        return bytes(block_src[(start + index) % len(block_src)] for index in range(count))

    def put(address, data):
        for offset, value in enumerate(data):
            spot = wrap(address + offset)
            index = spot - spec["block_base"]
            if not 0 <= index < len(block):
                raise CaseOut(f"a write at {spot:#x} leaves the block")
            block[index] = value

    counter = [width]

    def row_finish():
        """One pixel's stride and its width-word counter, as both loops run it."""
        nonlocal dest
        dest = wrap(dest + stride)
        counter[0] -= 1
        if claim == "row_counter_never_resets":
            return
        if counter[0] == 0:
            counter[0] = width
            dest = wrap(dest + row_step)

    image_type = header[2]
    if (image_type - 1) & 0xFFFFFFFF > 9 and claim != "type_gate_off":   # unsigned at 0x6c52b8
        return events, bytes(block), 0
    kind = TYPE_TABLE[(image_type - 1) % 10] if claim == "type_gate_off" else TYPE_TABLE[image_type - 1]
    if kind == 2:                                              # types 3..8 fail through the table
        if claim != "middle_types_decode":
            return events, bytes(block), 0
        kind = 1

    if kind == 0:                                              # raw types 1 and 2
        if spec["source_size"] < clamped and claim != "short_source_ignored":
            return events, bytes(block), 0
        if (not bit4) and bit5 and claim != "memcopy_never":   # the plain-copy branch at 0x6c52e4
            events.append(("memcopy", dest, source, wrap(clamped)))
            put(dest, read(source, max(clamped, 0)))
            return events, bytes(block), 1
        if q8 == 0:
            raise CaseOut("the division by zero the header keeps out")
        count = tdiv(clamped, q8)
        cursor = source
        while count != 0:                                      # the machine loops until EAX reaches zero
            count -= 1
            if abs(count) > CALL_LIMIT:
                raise CaseOut("a negative budget never reaches zero")
            if q8 <= 4 or claim == "wide_pixels_copied":       # a pixel over four bytes is stepped over
                put(dest, read(cursor, min(q8, 4) if claim == "wide_pixels_copied" else q8))
            row_finish()
            cursor = wrap(cursor + q8)
        return events, bytes(block), 1

    count_left = tdiv(clamped, q8) if q8 else (_ for _ in ()).throw(CaseOut("division by zero"))
    if claim == "budget_zero_writes":
        count_left += 1
    if count_left == 0:
        return events, bytes(block), 1
    limit = wrap(source + spec["source_size"])
    cursor = source
    tokens = 0
    while True:                                                # the token loop of types 9 and 10
        tokens += 1
        if tokens > CALL_LIMIT:
            raise CaseOut("the token loop never ends")
        if (cursor & 0xFFFFFFFF) >= (limit & 0xFFFFFFFF):      # unsigned, JNC at 0x6c5386
            return events, bytes(block), 1
        token = read(cursor, 1)[0]
        cursor = wrap(cursor + 1)
        literal = token < 0x80
        if claim == "run_bit_inverted":
            literal = not literal
        count = (token + 1) if literal else ((token & 0x7F) + 1)
        if claim == "count_without_plus_one":
            count = max(count - 1, 0)
        if count >= count_left and claim != "clamp_never":     # the signed minimum at 0x6c539e
            count = count_left
        count_left -= count
        end = wrap(cursor + count * q8) if literal else wrap(cursor + q8)
        if ((end & 0xFFFFFFFF) > (limit & 0xFFFFFFFF)) and claim != "token_limit_ignored":
            return events, bytes(block), 0                     # the JA at 0x6c53ad / 0x6c5417
        step = count
        while step != 0:                                       # one token's copies
            step -= 1
            if abs(step) > CALL_LIMIT:
                raise CaseOut("a negative count never reaches zero")
            if q8 <= 4 or claim == "wide_pixels_copied":
                put(dest, read(cursor, min(q8, 4) if claim == "wide_pixels_copied" else q8))
            row_finish()
            if literal:
                cursor = wrap(cursor + q8)
        cursor = end
        if count_left == 0 and claim != "budget_zero_writes":
            return events, bytes(block), 1


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []

        def on_memcopy(current):
            """storm_mem_copy: the three words recorded and the copy done here."""
            dst = wrap(current.arg(0))
            src = wrap(current.arg(1))
            size = wrap(current.arg(2))
            self.events.append(("memcopy", dst, src, size))
            current.mu.mem_write(dst & 0xFFFFFFFF, bytes(current.mu.mem_read(src & 0xFFFFFFFF, max(size, 0))))
            return dst

        machine.hook(MEMCOPY, on_memcopy, 3)

    def place(self, spec):
        """Plant the blocks and point the case at them; the model reads through these addresses."""
        machine = self.machine
        header_block = machine.alloc(HEADER_BYTES)
        source_block = machine.alloc(len(spec["source_data"]) + 2 * FILL)
        dest_base = machine.alloc(DST_BLOCK)
        for offset, value in enumerate(spec["header"]):
            machine.mu.mem_write(header_block + offset, bytes([value]))
        machine.mu.mem_write(source_block, bytes(SRC_FILL for _ in range(len(spec["source_data"]) + 2 * FILL)))
        machine.mu.mem_write(source_block + FILL, spec["source_data"])
        machine.mu.mem_write(dest_base, bytes(PATTERN for _ in range(DST_BLOCK)))
        spec["header_address"] = header_block
        spec["source_base"] = source_block
        spec["source"] = source_block + FILL
        spec["block_base"] = dest_base
        spec["dest"] = dest_base + FILL
        spec["block_src"] = bytes(SRC_FILL for _ in range(FILL)) + spec["source_data"] + \
            bytes(SRC_FILL for _ in range(FILL))

    def run(self, spec):
        """Call the body and read the destination block back."""
        machine = self.machine
        self.events = []
        answer = machine.call(FUNC, spec["source_size"], spec["dest"], ecx=spec["source"],
                              edx=spec["header_address"], regs={"eax": spec["budget"]}, limit=CALL_LIMIT)
        return self.events, bytes(machine.mu.mem_read(spec["block_base"], DST_BLOCK)), wrap(answer)


def prepare(spec):
    """The shared fields; place() replaces the placeholder pointers with real addresses."""
    spec.setdefault("source_data", b"")
    spec.setdefault("budget", 64)
    spec.setdefault("source_size", len(spec["source_data"]))
    spec["block"] = bytearray(PATTERN for _ in range(DST_BLOCK))
    spec["source_base"] = 0
    spec["block_base"] = 0
    spec["dest"] = FILL
    spec["source"] = FILL
    spec["block_src"] = bytes(SRC_FILL for _ in range(FILL)) + spec["source_data"] + \
        bytes(SRC_FILL for _ in range(FILL))
    return spec


def build(rig, seed):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    while True:
        image_type = rng.choice((1, 2, 5, 9, 10, 0, 11))
        source_size = rng.randrange(0, 0x60)
        spec = {"header": mk_header(image_type, rng.choice((0, 1, 2, 3, 5, 12)), rng.choice((0, 1, 3, 8)),
                                    rng.choice((8, 16, 24, 32, 40)), rng.choice((0, 0x10, 0x20, 0x30))),
                "source_data": bytes(rng.randrange(0, 0x100) for _ in range(source_size + rng.randrange(0, 8))),
                "source_size": source_size,
                "budget": rng.choice((0, 8, 24, 64, 96, 160, 0x400))}
        prepare(spec)
        try:
            model(spec)
        except CaseOut:
            continue
        return spec


NAMED_CASES = (
    ("type zero fails the table gate", {"header": mk_header(0), "source_size": 32, "budget": 64}),
    ("the middle types fail too", {"header": mk_header(5), "source_size": 32, "budget": 64}),
    ("a raw image copies its rows bottom-up", {"header": mk_header(1, 3, 2), "source_size": 32, "budget": 64}),
    ("bit five alone copies straight through",
     {"header": mk_header(2, 3, 2, descriptor=0x20), "source_size": 32, "budget": 64}),
    ("bit four mirrors each row", {"header": mk_header(1, 3, 2, descriptor=0x10), "source_size": 32, "budget": 64}),
    ("both bits leave the rows stacked",
     {"header": mk_header(2, 2, 3, descriptor=0x30), "source_size": 32, "budget": 64}),
    ("an empty budget finishes without writing",
     {"header": mk_header(9, 2, 2), "source_size": 16, "budget": 0}),
    ("a short source fails the raw copy", {"header": mk_header(1, 4, 4), "source_size": 8, "budget": 96}),
    ("a run token repeats one pixel and skips it",
     {"header": mk_header(9, 2, 2),
      "source_data": bytes([0x81, 0xAA, 0xBB, 0xCC, 0x02, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66,
                            0x77, 0x88, 0x99]),
      "source_size": 14, "budget": 96}),
    ("literal tokens copy and advance",
     {"header": mk_header(10, 2, 2),
      "source_data": bytes([0x03]) + bytes(range(0x20, 0x2C)),
      "source_size": 13, "budget": 96}),
    ("a token past the end fails",
     {"header": mk_header(9, 2, 2), "source_data": bytes([0x7F, 0x11]), "source_size": 2, "budget": 64}),
    ("a run longer than the budget truncates",
     {"header": mk_header(9, 2, 2), "source_data": bytes([0xFF, 0x11, 0x22]), "source_size": 3, "budget": 24}),
    ("wide pixels are stepped over without copying",
     {"header": mk_header(1, 2, 2, depth=40), "source_size": 64, "budget": 64}),
)

CLAIMS = ("middle_types_decode", "type_gate_off", "memcopy_never", "stride_always_positive",
          "dest_init_skips_mirror", "dest_init_skips_height", "short_source_ignored", "wide_pixels_copied",
          "run_bit_inverted", "count_without_plus_one", "clamp_never", "token_limit_ignored",
          "row_step_negated", "row_counter_never_resets", "budget_zero_writes")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the destination block", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except (CaseFailure, CaseOut) as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except (CaseFailure, CaseOut) as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except (CaseFailure, CaseOut):
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

if __name__ == "__main__":
    main()
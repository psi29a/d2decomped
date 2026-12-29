# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's WAV header parse, FUN_00516760.

Run: cd tools/emu; .venv/bin/python -u wav_header_parse.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00516760

Read from the disassembly (0x516760..0x516830, RET 4) and from
src-frontier.md's row for this address: ECX a buffer starting "RIFF" at +0
and "WAVE" at +8, EDX a pointer to a dword budget of scannable bytes, and one
stack word the caller's WAVEFORMATEX record. The budget must read 0x20 or more
(0x516769) and then loses 12 for the header before either id is compared
(0x516777), so a bad magic still spends those twelve. Both ids are compared as
dwords (0x46464952 "RIFF", 0x45564157 "WAVE") and a miss answers 0.

Chunk walking is FUN_005166d0, run here for real rather than hooked: it needs
a budget of 8 or more, charges 8 per chunk header, compares the four bytes at
the cursor with the tag in EBX, and on a match answers the byte after that
header plus writes the size field at +4 out through its stack argument; else it
charges the chunk's size and carries on while 8 or more are left (its
0x5166da..0x5166fe). The fmt pass starts at buffer + 0xc, needs a size of
0x10 or more, takes its bytes out of the budget and copies 18 bytes into the
caller's record: two words, two dwords, two more words and then zero at +0x10,
which is cbSize. The data pass starts where the fmt chunk ended -- EAX still
holds that byte at 0x5167f5 -- answers its pointer as this function's own, and
leaves the budget holding the data chunk's size rather than what is left of it
(0x516811). Every stop before that assigns 0 to EAX. ESI comes back as it went
in though the body keeps EDX in it. XrefsTo on 2026-12-23 lists three call
sites: FUN_004df630 at 0x4df66e, FUN_00514e10 at 0x514e50 and FUN_005155d0 at
0x515618.

Fifteen planted defects are caught by --mutation-check:
the_short_buffer_check_is_dropped, the_header_does_not_consume_its_twelve,
the_riff_id_is_not_checked, the_wave_id_is_not_checked,
the_fmt_size_minimum_drops_its_four_bytes,
the_fmt_data_is_not_taken_out_of_the_count, the_record_cbsize_is_left_alone,
the_record_second_word_is_not_copied, the_data_size_check_is_dropped,
the_count_holds_the_remainder_not_the_size, the_walk_charges_no_header,
the_walk_answers_its_header_not_its_data,
the_walk_needs_more_than_eight_bytes_to_continue,
the_walk_reads_the_size_from_the_tag_field and eax_at_return_is_zero. The rig
writes the record with a pattern first and keeps three more words beside the
budget, so a copy that lands nowhere or a budget left holding the wrong number
still shows.

Re-check with "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x516760 0x516830, Disasm 0x5166d0 0x516760 and XrefsTo 0x516760.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x516760
WALK = 0x5166D0
NAME = "wav_header_parse"
RIFF = b"RIFF"
WAVE = b"WAVE"
TAG_FMT = 0x20746D66                                   # "fmt " as EBX is loaded with it
TAG_DATA = 0x61746164                                  # "data"
RECORD_BYTES = 0x12                                    # the WAVEFORMATEX it fills in
MIN_COUNT = 0x20                                       # the budget test at 0x516769
HEADER_COST = 12                                       # what the header takes off the budget
CHUNK_HEAD = 8                                         # an id and a size field
MIN_FMT = 0x10                                         # the fmt size test at 0x5167af
IMAGE_PAD = 0x400                                      # zero bytes past the buffer, read as data
OBJ_BLOCK = 16                                         # what the rig gives the budget object
OBJ_PRE = 0xC0FFEE                                     # words beside it that must not move
OUT_BLOCK = 32                                         # what the rig gives the record
OUT_PRE = 0x5A
CALL_LIMIT = 40000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1008        # where the call leaves ESP on entry
FINAL_ESP = ENTRY_ESP + 8                              # and where RET 4 leaves it again
SLOT = ENTRY_ESP - 8                                   # its frame's [EBP-4], an out local
IN_EAX = 0x11111111                                    # registers the call brings in and none of
IN_EBX = 0x22222222                                    # which it reads but ESI, which it puts back
IN_ESI = 0x33333333
IN_EDI = 0x44444444

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "the_short_buffer_check_is_dropped",
    "the_header_does_not_consume_its_twelve",
    "the_riff_id_is_not_checked",
    "the_wave_id_is_not_checked",
    "the_fmt_size_minimum_drops_its_four_bytes",
    "the_fmt_data_is_not_taken_out_of_the_count",
    "the_record_cbsize_is_left_alone",
    "the_record_second_word_is_not_copied",
    "the_data_size_check_is_dropped",
    "the_count_holds_the_remainder_not_the_size",
    "the_walk_charges_no_header",
    "the_walk_answers_its_header_not_its_data",
    "the_walk_needs_more_than_eight_bytes_to_continue",
    "the_walk_reads_the_size_from_the_tag_field",
    "eax_at_return_is_zero",
)


class CaseFailure(Exception):
    pass


def dword(image, index):
    """The four bytes game.exe reads as a dword at an offset from the buffer."""
    if index < 0 or index + 4 > len(image):
        raise CaseFailure(f"the dword at {index} leaves the rig's image")
    return int.from_bytes(image[index:index + 4], "little")


def build_image(chunks, riff=RIFF, wave=WAVE):
    """A RIFF/WAVE buffer: the 12-byte header, then each chunk as given."""
    out = bytearray(riff)
    out += (0).to_bytes(4, "little")                   # the size field nothing reads
    out += wave
    for tag, size, payload in chunks:
        out += tag + size.to_bytes(4, "little") + payload
    return bytes(out)


def walk(image, budget, start, tag, claim=None):
    """One FUN_005166d0 pass: (data offset and size, or None) and the budget left."""
    if budget < CHUNK_HEAD and claim != "the_walk_charges_no_header":
        return None, budget                            # its 0x5166d3 test
    index = start
    while True:
        charged = 0 if claim == "the_walk_charges_no_header" else CHUNK_HEAD
        budget -= charged                              # the header it steps over
        size = (dword(image, index) if claim == "the_walk_reads_the_size_from_the_tag_field"
                else dword(image, index + 4))
        answer = index if claim == "the_walk_answers_its_header_not_its_data" else index + CHUNK_HEAD
        if dword(image, index) == tag:
            return (answer, size), budget              # its 0x5166ed compare and its write
        if budget < size:
            return None, budget                        # its 0x5166f1 compare
        budget -= size
        index += CHUNK_HEAD + size                      # its ADD EAX,EDI past the data
        again = (budget > CHUNK_HEAD if claim == "the_walk_needs_more_than_eight_bytes_to_continue"
                 else budget >= CHUNK_HEAD)             # its CMP 8 / JNC
        if again:
            continue
        return None, budget


class Case:
    """One call: a RIFF buffer, a budget object and the caller's record."""

    def __init__(self, machine, chunks, count=0x400, riff=RIFF, wave=WAVE):
        self.chunks = list(chunks)
        self.riff = riff
        self.wave = wave
        self.count = count                             # the dword at EDX
        image = build_image(self.chunks, riff, wave) + bytes(IMAGE_PAD)
        self.image_at = machine.alloc(len(image))
        self.obj = machine.alloc(OBJ_BLOCK)
        self.out = machine.alloc(OUT_BLOCK)

    def arm(self, machine):
        """Write the buffer, the budget with its neighbours and the record's pattern."""
        machine.mu.mem_write(self.image_at, self.image_after())
        machine.mu.mem_write(self.obj, self.count.to_bytes(4, "little"))
        for offset in range(4, OBJ_BLOCK, 4):
            machine.w32(self.obj + offset, OBJ_PRE)
        machine.mu.mem_write(self.out, bytes([OUT_PRE]) * OUT_BLOCK)

    def image_after(self):
        """The buffer the model reads: the same bytes for every claim."""
        return build_image(self.chunks, self.riff, self.wave) + bytes(IMAGE_PAD)


def record_model(case, source, claim=None):
    """The 18 bytes the copy at 0x5167c5..0x5167ef leaves in the caller's record."""
    image = case.image_after()
    out = bytearray(bytes([OUT_PRE]) * RECORD_BYTES)
    for offset, width in ((0, 2), (2, 2), (4, 4), (8, 4), (12, 2), (14, 2)):
        if claim == "the_record_second_word_is_not_copied" and offset == 2:
            continue
        out[offset:offset + width] = image[source + offset:source + offset + width]
    if claim != "the_record_cbsize_is_left_alone":
        out[0x10:0x12] = (0).to_bytes(2, "little")
    return bytes(out)


def model(case, claim=None):
    """What one call leaves: EAX, the budget word and the caller's record."""
    image = case.image_after()
    budget = case.count
    untouched_record = bytes([OUT_PRE]) * RECORD_BYTES
    if budget < MIN_COUNT and claim != "the_short_buffer_check_is_dropped":
        return 0, budget, untouched_record               # the budget keeps its value
    if claim != "the_header_does_not_consume_its_twelve":
        budget -= HEADER_COST                          # spent before either id is compared

    want_riff = case.riff == RIFF or claim == "the_riff_id_is_not_checked"
    want_wave = case.wave == WAVE or claim == "the_wave_id_is_not_checked"
    if not (want_riff and want_wave):
        return 0, budget, untouched_record

    found, budget = walk(image, budget, CHUNK_HEAD + 4, TAG_FMT, claim)
    if found is None:
        return 0, budget, untouched_record
    source, fmt_size = found
    floor = MIN_FMT - 4 if claim == "the_fmt_size_minimum_drops_its_four_bytes" else MIN_FMT
    if fmt_size < floor:
        return 0, budget, untouched_record
    if budget < fmt_size and claim != "the_fmt_data_is_not_taken_out_of_the_count":
        return 0, budget, untouched_record              # its compare at 0x5167b8
    budget -= fmt_size                                 # the chunk's bytes leave the budget

    record = record_model(case, source, claim)
    found, budget = walk(image, budget, source + fmt_size, TAG_DATA, claim)
    if found is None:
        return 0, budget, record                        # the copy already landed
    data, data_size = found
    if budget < data_size and claim != "the_data_size_check_is_dropped":
        return 0, budget, record
    held = (budget - data_size) if claim == "the_count_holds_the_remainder_not_the_size" \
        else data_size
    answer = 0 if claim == "eax_at_return_is_zero" else case.image_at + data
    return answer, held, record                        # and EAX is the data chunk's pointer


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent one when claimed."""
    case.arm(machine)
    want_answer, want_count, want_record = model(case, claim)
    machine.call(FUNC, case.out, ecx=case.image_at, edx=case.obj, limit=CALL_LIMIT,
                 regs={"eax": IN_EAX, "ebx": IN_EBX, "esi": IN_ESI, "edi": IN_EDI})
    mu = machine.mu
    diffs = []
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_answer:
        diffs.append(f"EAX is {got:#x}, the model wants {want_answer:#x}")
    got = machine.r32(case.obj)
    if got != (want_count & 0xFFFFFFFF):
        diffs.append(f"the budget reads {got:#x}, the model wants {want_count & 0xFFFFFFFF:#x}")
    for offset in range(4, OBJ_BLOCK, 4):
        got = machine.r32(case.obj + offset)
        if got != OBJ_PRE:
            diffs.append(f"the word beside the budget at +{offset} is {got:#x}, "
                         f"{OBJ_PRE:#x} went in there")
    got = bytes(machine.read(case.out, RECORD_BYTES))
    for index in range(RECORD_BYTES):
        if got[index] != want_record[index]:
            diffs.append(f"the record byte +{index} is {got[index]:#04x}, the model wants "
                         f"{want_record[index]:#04x}")
            break
    got = mu.reg_read(UC_X86_REG_ESI)
    if got != IN_ESI:
        diffs.append(f"ESI is {got:#x}, the call put {IN_ESI:#x} in it")
    got = mu.reg_read(UC_X86_REG_ESP)
    if got != FINAL_ESP:
        diffs.append(f"ESP is {got:#x}, RET 4 leaves it at {FINAL_ESP:#x}")
    got = mu.reg_read(UC_X86_REG_EIP)
    if got != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {got:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:6]))


def chunk(tag, size, payload):
    """One chunk as game.exe reads it: an id, a size and that many bytes."""
    return (tag, size, payload)


FMT_PAYLOAD = bytes(range(18))                         # 18 bytes, a WAVEFORMATEX's width
DATA_PAYLOAD = bytes((index * 7 + 3) & 0xFF for index in range(24))
NOISE = bytes((index * 5 + 1) & 0xFF for index in range(9))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    fmt = chunk(b"fmt ", 18, FMT_PAYLOAD)
    small_fmt = chunk(b"fmt ", 12, NOISE)
    data = chunk(b"data", len(DATA_PAYLOAD), DATA_PAYLOAD)
    return [
        Case(machine, [fmt, data], count=0x50),                    # a whole file, and it answers
        Case(machine, [fmt, data], count=0x200),                   # room to spare
        Case(machine, [fmt, chunk(b"LIST", len(NOISE), NOISE), data], count=0x100),
        Case(machine, [chunk(b"fact", 12, NOISE), fmt, data], count=0x100),
        Case(machine, [fmt, data], count=0x1F),                    # the budget is too small
        Case(machine, [fmt, data], count=0x24),                    # 12 plus the two headers
        Case(machine, [small_fmt, data], count=0x80),              # a fmt chunk under 0x10
        Case(machine, [fmt, data], count=0x1C),                    # the budget runs out on fmt
        Case(machine, [fmt, data], count=0x40),                    # too little left for the data
        Case(machine, [fmt, chunk(b"LIST", 0, b"")], count=54),    # the walk lands on exactly 8
        Case(machine, [chunk(b"fmt ", 18, FMT_PAYLOAD), chunk(b"DATA", len(NOISE), NOISE)],
             count=0x80),                                         # no chunk named data
        Case(machine, [fmt, chunk(b"data", 4, DATA_PAYLOAD[:4])], count=0x18),
        Case(machine, [fmt, data], count=0x80, riff=b"RIFF"),      # the ids as they are
        Case(machine, [fmt, data], count=0x80, riff=b"EXTI"),      # a wrong RIFF id
        Case(machine, [fmt, data], count=0x80, wave=b"WAVX"),      # a wrong WAVE id
    ]


def random_cases(rng, machine, count):
    """Buffers with other chunk lists, declared sizes and budgets."""
    cases = []
    for _ in range(count):
        chunks = [chunk(b"fmt ", rng.choice([0x10, 18, 20, 40]), bytes(rng.randrange(256)
                   for _ in range(40)))]
        if rng.randrange(2):
            chunks.append(chunk(b"LIST", rng.randrange(0, 20), NOISE[:rng.randrange(0, 9)]))
        if rng.randrange(8):
            chunks = chunks[:1]                             # no data chunk at all
        else:
            chunks.append(chunk(b"data", rng.choice([len(DATA_PAYLOAD), 4, 0x30]),
                                DATA_PAYLOAD))
        cases.append(Case(machine, chunks, count=rng.randrange(0x20, 0x300)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    tags = " ".join(tag.decode("latin-1").strip() or "?" for tag, _, _ in case.chunks)
    return f"budget {case.count:#x}, chunks: {tags}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261223)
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
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, case)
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
                    verify(machine, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
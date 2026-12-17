# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00450950 (gamedata_record_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gamedata_record_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00450950

FUN_00450950 (`0x450950..0x450d1d`) copies one 0x1df4-byte USGAMEDATA record over
another. ECX holds the destination, one stack word holds the source and the call ends
with `RET 0x4`, so the caller cleans and EAX hands the destination back. XrefsTo on
0x450950 returns one unconditional call and nothing else (measured 2026-12-14):
`FUN_00450d90` at `00450e28`, the record-array grow that allocates a new array of
`count * 0x1df4` blocks under the Storm tag `.?AUSGAMEDATA@@` (`0x70f56c`), copies the
surviving records across with this function and then unlinks and frees the old array.
net-join.md:516 already lists the function among the orphans of that family.

What the function does, read from its disassembly on 2026-12-14:

- The four link dwords at `+0x4`, `+0x8`, `+0xc` and `+0x10` are zeroed with one
  `XOR EAX,EAX` reused across the four stores. The dword at `+0x14` and the one at
  `+0x0` keep whatever the destination held.
- From `+0x18` to `+0x1df4` the source is copied through, in the widths the record
  uses: dwords, the word at `+0x28`, the word at `+0x78`, the five bytes at `+0x6a`.
  Three bytes the record does not carry stay put in the destination: `+0x6f` and the
  pair `+0x7a`/`+0x7b`. Six `MOVSD.REP` runs of 0x80 dwords sit at
  `+0x1120`, `+0x1320`, `+0x1520`, `+0x1720`, `+0x1920` and `+0x1b24`, runs of 8,
  10, 0x10 and 0x12 dwords, and one 0x1000-byte block at `+0xf0` through the CRT
  `memcpy` at `0x6829c0`.
- The copy ends with `MOV EAX,EBX` after the epilogue's stores, so the answer is the
  destination pointer the call arrived with.

The oracle checks the call and the two blocks: the destination's bytes against a model
of the segment list above, the guard bytes the allocation keeps past `+0x1df4`, the
source record left as it was, the one `memcpy` the function makes with its three words,
EAX and `ESP` after `RET 0x4`. `--mutation-check` plants one defect at a time in the
model: a link dword it would leave or clear wrongly, a segment it would drop, shorten
or shift, a `memcpy` it would aim or length differently, an answer or an `ESP` it
would leave somewhere else, and a write past the end of the record.
"""

from __future__ import annotations

import argparse
import hashlib
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x450950
MEMCPY = 0x6829C0                    # the CRT copy at +0xf0: game-functions.tsv 006829c0
RECORD = 0x1DF4                      # one USGAMEDATA record, the stride FUN_00450d90 uses
GUARD = 0x40                         # bytes past the record this oracle keeps watch on
LINK_ZERO = 0x04                     # the first link dword the function clears
LINK_DWORDS = 4                      # +0x4, +0x8, +0xc and +0x10
KEEP_SLOT = 0x14                     # the dword the function leaves alone
BLOCK = 0xF0                         # the block that goes out through memcpy
BLOCK_SIZE = 0x1000
CALL_LIMIT = 400_000
MUTANT_CASES = 200

# (offset, size) of each run the function copies verbatim, in the order the
# disassembly reaches them. Three bytes sit between the runs and stay put: +0x6f
# after the five bytes at +0x6a, and +0x7a..+0x7b after the word at +0x78.
SEGMENTS = (
    (0x18, 0x10),        # the four dwords at +0x18
    (0x28, 0x22),        # the word at +0x28 then the dwords up to +0x4a
    (0x4A, 0x20),        # the eight-dword run at +0x4a
    (0x6A, 0x05),        # the five bytes at +0x6a
    (0x70, 0x0A),        # the two dwords at +0x70 then the word at +0x78
    (0x7C, 0x74),        # the dwords from +0x7c to +0xf0
    (BLOCK, BLOCK_SIZE),  # the block memcpy carries
    (0x10F0, 0x30),      # the two dwords then the ten-dword run at +0x10f8
    (0x1120, 0x200),
    (0x1320, 0x200),
    (0x1520, 0x200),
    (0x1720, 0x200),
    (0x1920, 0x200),
    (0x1B20, 0x204),     # the dword at +0x1b20 then the run at +0x1b24
    (0x1D24, 0x4C),      # three dwords then the 0x10-dword run at +0x1d30
    (0x1D70, 0x48),      # the 0x12-dword run at +0x1d70
    (0x1DB8, 0x3C),      # the fifteen dwords to the end of the record
)

CLAIMS = (
    "links_not_zeroed",
    "link_count_short",
    "link_slot_cleared",
    "head_dword_dropped",
    "tail_dword_dropped",
    "padding_byte_copied",
    "gap_at_7a_copied",
    "word_at_28_dropped",
    "run_count_short",
    "run_source_shifted",
    "run_dropped",
    "small_run_short",
    "memcpy_dropped",
    "memcpy_len_short",
    "memcpy_target_off",
    "memcpy_source_off",
    "copy_from_stale_dst",
    "return_word_zero",
    "return_word_is_source",
    "esp_delta_four",
    "guard_overrun",
)


class CaseFailure(Exception):
    """One case disagrees with the model."""


class Model:
    """The destination a record copy leaves behind, one planted defect at a time."""

    def __init__(self, cfg, claim=None):
        self.cfg = cfg
        self.claim = claim
        self.log = []
        self.out = bytearray(cfg["dst_before"])
        self.answer = cfg["dst"]
        self.esp_delta = 0

    def segment(self, index):
        """One run as (offset, size, source offset), with any planted defect applied."""
        offset, size = SEGMENTS[index]
        claim = self.claim
        if index == 0 and claim == "head_dword_dropped":
            return offset + 4, size - 4, offset + 4
        if index == 1 and claim == "word_at_28_dropped":
            return 0x2A, 0x20, 0x2A
        if index == 3 and claim == "padding_byte_copied":
            return offset, size + 1, offset
        if index == 4 and claim == "gap_at_7a_copied":
            return offset, size + 2, offset
        if index == 8 and claim == "run_count_short":
            return offset, size - 4, offset
        if index == 9 and claim == "run_source_shifted":
            return offset, size, offset + 4
        if index == 11 and claim == "run_dropped":
            return offset, 0, offset
        if index == 14 and claim == "small_run_short":
            return offset, size - 8, offset
        if index == len(SEGMENTS) - 1 and claim == "tail_dword_dropped":
            return offset, size - 4, offset
        return offset, size, offset

    def run(self):
        cfg = self.cfg
        claim = self.claim
        source = cfg["dst_before"] if claim == "copy_from_stale_dst" else cfg["src_bytes"]
        if claim != "links_not_zeroed":
            count = LINK_DWORDS - 1 if claim == "link_count_short" else LINK_DWORDS
            self.out[LINK_ZERO:LINK_ZERO + count * 4] = bytes(count * 4)
        if claim == "link_slot_cleared":
            self.out[KEEP_SLOT:KEEP_SLOT + 4] = bytes(4)
        if claim == "guard_overrun":
            self.out[RECORD:RECORD + 4] = cfg["src_bytes"][RECORD - 4:RECORD]
        for index in range(len(SEGMENTS)):
            offset, size, from_offset = self.segment(index)
            if size <= 0:
                continue
            if offset == BLOCK:
                length = size - 4 if claim == "memcpy_len_short" else size
                target = BLOCK + 4 if claim == "memcpy_target_off" else BLOCK
                reader = BLOCK - 4 if claim == "memcpy_source_off" else BLOCK
                if claim != "memcpy_dropped":
                    self.log.append(("memcpy", cfg["dst"] + target, cfg["src"] + reader, length))
                    self.out[target:target + length] = source[reader:reader + length]
                continue
            self.out[offset:offset + size] = source[from_offset:from_offset + size]
        if claim == "return_word_zero":
            self.answer = 0
        elif claim == "return_word_is_source":
            self.answer = cfg["src"]
        elif claim == "esp_delta_four":
            self.esp_delta = 4


class Rig:
    """One emulator per case; the CRT memcpy records the words it is handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.cfg = None
        self.source = self.machine.alloc(RECORD + GUARD)
        self.destination = self.machine.alloc(RECORD + GUARD)
        self.machine.hook(MEMCPY, self.on_memcpy, 0)     # cdecl: the caller cleans with ADD ESP,0xc

    def on_memcpy(self, machine):
        target = machine.arg(0)
        reader = machine.arg(1)
        length = machine.arg(2)
        self.log.append(("memcpy", target, reader, length))
        machine.mu.mem_write(target, machine.read(reader, length))
        return target


def make_case(rig, rng):
    """One case's inputs: the two records and the destination's prior bytes."""
    machine = rig.machine
    source = bytearray(rng.getrandbits(8) for _ in range(RECORD + GUARD))
    prior = bytearray(rng.getrandbits(8) for _ in range(RECORD + GUARD))
    machine.mu.mem_write(rig.source, bytes(source))
    machine.mu.mem_write(rig.destination, bytes(prior))
    return {"src": rig.source, "dst": rig.destination,
            "src_bytes": bytes(source), "dst_before": bytes(prior)}


def verify(rig, cfg, stack_top, claim=None):
    """One case: run the function, then compare the answer, the log and the blocks."""
    want = Model(cfg, claim)
    want.run()
    rig.cfg = cfg
    rig.log = []
    machine = rig.machine
    answer = machine.call(FUNC, cfg["src"], ecx=cfg["dst"], limit=CALL_LIMIT)
    if machine.mu.reg_read(U.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return within the budget")
    esp = machine.mu.reg_read(U.UC_X86_REG_ESP)
    if esp != stack_top + want.esp_delta:
        raise CaseFailure(f"ESP is {esp:08x} (want {stack_top + want.esp_delta:08x})")
    if answer != want.answer:
        raise CaseFailure(f"EAX is {answer:08x} (want {want.answer:08x})")
    if rig.log != want.log:
        index = next((k for k in range(max(len(rig.log), len(want.log)))
                      if rig.log[k:k + 1] != want.log[k:k + 1]), 0)
        raise CaseFailure(f"the callee log differs at entry {index}:\n"
                          f"  got  {rig.log[index] if index < len(rig.log) else 'nothing'}\n"
                          f"  want {want.log[index] if index < len(want.log) else 'nothing'}")
    after = machine.read(cfg["dst"], RECORD + GUARD)
    if after != bytes(want.out):
        offset = next((k for k in range(RECORD + GUARD) if after[k] != want.out[k]), 0)
        raise CaseFailure(f"the destination block differs at +{offset:#x}: "
                          f"got {after[offset]:02x} (want {want.out[offset]:02x})")
    kept = machine.read(cfg["src"], RECORD + GUARD)
    if kept != cfg["src_bytes"]:
        offset = next((k for k in range(RECORD + GUARD) if kept[k] != cfg["src_bytes"][k]), 0)
        raise CaseFailure(f"the source record differs at +{offset:#x}")
    return None


def sweep(rig, seed, count, claim=None):
    stack_top = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(count):
        cfg = make_case(rig, random.Random(seed + number))
        try:
            verify(rig, cfg, stack_top, claim)
        except CaseFailure as error:
            return f"case {number} (seed {seed + number}): {error}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = sweep(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of the record copy FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = sweep(rig, args.seed + 9000, MUTANT_CASES, claim)
            if not caught:
                raise SystemExit(f"mutant FUN_{FUNC:08x}.{claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()

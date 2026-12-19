# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_006b38a0 (locked_surface_row_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python locked_surface_row_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b38a0

FUN_006b38a0 takes two objects — ECX the destination, EDX the source — and a
fragment count at [EBP+8], and ends in `RET 4`. The five call sites
`XrefsTo 0x6b38a0` measured on 2026-12-19 (video-drivers.md lines 527/551/596/
626) reach it from the sprite texture cache, the debug font, both subtile bind
paths and two consecutive calls in FUN_006b9bd0; each gates it on a bit of
DAT_0x96f3a8 against the constant at 0x6ce290. The body:

* A 0x78-byte descriptor for the source sits above [EBP-0x88] with its size
  word 0x7C written at [EBP-0x8C]; the CRT memset (0x681ef0, hooked here)
  zeroes the buffer and the source's table slot +0x64 is called with
  (obj, 0, &desc, 0x21, 0), five stack words it pops itself. The stub writes
  a fragment size at desc+0x10 and the locked data pointer at desc+0x24 and
  answers an HRESULT. A nonzero answer runs FUN_006b20e0 (hooked) with "Failed
  to lock source surface" (0x6fb14c, game-strings.tsv line 4585) in ECX and the
  code in EDX; this function does not read that result.
* On a zero answer the destination object gets the same treatment against
  [EBP-0x108], its failure message "Failed to lock dest surface" (0x6fb130,
  line 4584). When both locks answer zero the unsigned minimum of the two
  fragment sizes is taken and, while a countdown from [EBP+8] runs out, each
  iteration copies that many bytes from the source data pointer to the
  destination data pointer through the real memmove (0x6829c0), then advances
  the destination by its own size and the source by its own. A zero count skips
  the loop; a failed lock skips the blocks that follow but still runs the two unlocks.
* Both objects are released through their table slot +0x80 with (obj, 0),
  source first. EAX answers whatever the destination's unlock returns — the
  last call of each path — ECX keeps the address read from the source's +0x80
  word and EDX the pointer stored at the destination object's word zero.

The oracle plants two fake objects whose word zero points at a table holding
one shared lock stub and one shared unlock stub, so both sides are served by
the same handler and the trace says which object each call touched; the
memmove runs for real, so the copied bytes land in the planted data patterns
and the comparison reads them back. Six fixed cases cover both gates' outcomes
(source fails before the destination is locked, destination fails after its
lock ran), a zero-count draw and draws with fragment sizes on each side;
`--count` adds random draws of the same pools. Each run compares the exact call
log, both descriptor frame images, the two saved object words, both data areas
and the final registers against an instruction-level transcription; ten planted
model defects are each caught by that run at the default count and at `--count 1`.
"""

import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
    UC_X86_REG_EIP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6B38A0
MEMSET = 0x681EF0                    # the CRT memset; its caller pops the three words itself
ERR = 0x6B20E0                       # the shared error reporter; takes no stack word here
COPY = 0x6829C0                      # memmove: left unhooked, it runs for real

STR_SOURCE = 0x6FB14C                # "Failed to lock source surface" (game-strings.tsv line 4585)
STR_DEST = 0x6FB130                  # "Failed to lock dest surface" (line 4584)
LOCK_SLOT = 0x64                     # the table slot both objects answer with
UNLOCK_SLOT = 0x80                   # the release slot
FLAGS_WORD = 0x21                    # the flag word of each lock call

STALE_WORD = 0xC3C3_C3C3             # what the frame and the data areas hold before a call
EBX_IN = 0x0BAD_BEEF
ESI_IN = 0xDEAD_BEEF
EDI_IN = 0xFEED_FACE
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # the harness's return-address slot
EBP_IN = BASE - 12                             # EBP once the prologue has run
OFF_B_HDR = -0x8C                     # the source descriptor: size word, buffer at +4
OFF_A_HDR = -0x108                    # the destination descriptor, same shape
DESC_AREA = 0x7C                      # one header word plus the 0x78-byte buffer
SIZE_FIELD = 0x10                     # desc+0x10: the fragment size the lock writes
DATA_FIELD = 0x24                     # desc+0x24: the locked data pointer it writes
HDR_WORD = 0x7C                       # what the function itself writes above each buffer

DATA_N = 0x100                         # each planted data area; copies stay inside it
ERR_RET = 0xD2D0_FACE                  # what the reporter stub answers with
FRAMES_STALE_FROM = -0x138             # the frame words below this are stale before a call

MUTATIONS = (
    "min_takes_source",               # the copy length comes from the source's size when it is larger
    "fragment_advance_swapped",       # the destination advances by the source's step and vice versa
    "copy_direction_wrong",           # the model claims the copy runs destination to source
    "copy_count_off_one",             # one fragment fewer than the count word asks for
    "loop_ignores_zero_gate",         # a zero count still copies one fragment
    "header_word_not_written",        # a size word keeps the stale pattern instead of 0x7c
    "memset_skipped",                 # the destination buffer keeps its stale words
    "unlock_order_swapped",           # the destination is released before the source
    "dest_fail_unlocks_skipped",      # a failed destination lock skips both unlocks too
    "final_eax_from_source_unlock",   # EAX answers the source's unlock instead of the destination's
)


Case = namedtuple("Case", ("index", "count", "sizes", "hr_src", "hr_dst", "hr_unlocked",
                           "dest_obj", "src_obj", "tab", "lock_addr", "unlock_addr",
                           "src_data", "dst_data"))


def pattern(seed, length):
    """A deterministic byte run; two seeds give visibly different areas."""
    return bytes((seed * 31 + i * 13) & 0xFF for i in range(length))


def pack(word):
    return struct.pack("<I", word & 0xFFFF_FFFF)


def src_pattern(case):
    return pattern(0x51 + case.index, DATA_N)


def dst_pattern(case):
    return pattern(0xA7 + case.index, DATA_N)


def build_case(machine, lock_addr, unlock_addr, index, count, sizes, hr_src, hr_dst, hr_unlocked):
    """One case: the two fake objects over one shared table layout and both data areas."""
    table = machine.alloc(4 * (UNLOCK_SLOT // 4 + 1))
    machine.w32(table + LOCK_SLOT, lock_addr)
    machine.w32(table + UNLOCK_SLOT, unlock_addr)
    src_obj = machine.alloc(4)
    dest_obj = machine.alloc(4)
    machine.w32(src_obj, table)                     # both objects point at the same table
    machine.w32(dest_obj, table)
    src_data = machine.alloc(DATA_N)
    dst_data = machine.alloc(DATA_N)
    machine.mu.mem_write(src_data, pattern(0x51 + index, DATA_N))
    machine.mu.mem_write(dst_data, pattern(0xA7 + index, DATA_N))
    return Case(index, count, sizes, hr_src, hr_dst, hr_unlocked,
                dest_obj, src_obj, table, lock_addr, unlock_addr, src_data, dst_data)


def frame_image(header_written, size_field, data_ptr, skip_memset=False):
    """The expected words of one descriptor region: header word, buffer and the two fields."""
    img = bytearray(pack(STALE_WORD) * (DESC_AREA // 4))
    if not skip_memset:
        img[4:] = bytes(DESC_AREA - 4)              # the memset's zero run over the buffer
    if header_written:
        img[0:4] = pack(HDR_WORD)
    if size_field is not None:
        img[SIZE_FIELD:SIZE_FIELD + 4] = pack(size_field)
        img[DATA_FIELD:DATA_FIELD + 4] = pack(data_ptr)
    return bytes(img)


def simulate(case, mutation=None):
    """A transcription of the instructions against a copy of the planted memory."""
    src_locked = case.hr_src == 0
    dst_locked = src_locked and case.hr_dst == 0
    stale_header = mutation == "header_word_not_written"

    events = [("memset", -0x88, 0, 0x78)]                       # the source descriptor's buffer
    frames = {EBP_IN + OFF_B_HDR: frame_image(not stale_header, case.sizes[0], case.src_data)}
    events.append(("lock", "source", case.src_obj, 0, OFF_B_HDR, FLAGS_WORD, 0))
    if not src_locked:
        events.append(("err", STR_SOURCE, case.hr_src))         # the tail runs its unlocks next
    else:
        skip_second = mutation == "memset_skipped"
        frames[EBP_IN + OFF_A_HDR] = frame_image(
            not stale_header, case.sizes[1], case.dst_data, skip_memset=skip_second)
        if not skip_second:
            events.append(("memset", -0x104, 0, 0x78))
        events.append(("lock", "dest", case.dest_obj, 0, OFF_A_HDR, FLAGS_WORD, 0))
        if not dst_locked:
            events.append(("err", STR_DEST, case.hr_dst))

    src_area = bytearray(src_pattern(case))
    dst_area = bytearray(dst_pattern(case))
    if dst_locked:
        size_src, size_dst = case.sizes
        length = size_src if mutation == "min_takes_source" else min(size_src, size_dst)
        step_dst, step_src = (size_dst, size_src) if mutation != "fragment_advance_swapped" \
            else (size_src, size_dst)
        count = case.count
        if mutation == "copy_count_off_one":
            count = max(count - 1, 0)
        elif mutation == "loop_ignores_zero_gate" and count == 0:
            count = 1
        for k in range(count):
            off_src, off_dst = k * step_src, k * step_dst
            if mutation == "copy_direction_wrong":
                # the claim turns the pointers around: the source area takes the copies
                src_area[off_src:off_src + length] = dst_pattern(case)[off_dst:off_dst + length]
            else:
                dst_area[off_dst:off_dst + length] = src_pattern(case)[off_src:off_src + length]

    releases = [("unlock", "source", case.src_obj, 0), ("unlock", "dest", case.dest_obj, 0)]
    if mutation == "unlock_order_swapped":
        releases.reverse()
    skip_releases = mutation == "dest_fail_unlocks_skipped" and src_locked and not dst_locked
    events.extend([] if skip_releases else releases)

    registers = {"eax": case.hr_unlocked[0] if mutation == "final_eax_from_source_unlock"
                  else case.hr_unlocked[1],             # the destination's unlock answers last
                 "ecx": case.unlock_addr,               # what the source's +0x80 word holds
                 "edx": case.tab,                       # [dest_obj]
                 "esp": BASE, "ebp": 0,
                 "ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN}
    return {"events": events, "frames": frames, "src_area": bytes(src_area),
            "dst_area": bytes(dst_area), "registers": registers}


class Rig:
    """Runs cases against the real code with the lock, unlock and reporter stubs scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.events = []
        self.lock_addr = machine.alloc(8)
        self.unlock_addr = machine.alloc(8)
        machine.hook(MEMSET, self.on_memset, 0)         # the caller adds ESP itself
        machine.hook(ERR, self.on_err, 0)
        machine.hook(self.lock_addr, self.on_lock, 5)   # the callee pops its five words
        machine.hook(self.unlock_addr, self.on_unlock, 2)

    def on_memset(self, e):
        """The CRT memset: record where it lands and zero the run."""
        dst, value, count = e.arg(0), e.arg(1), e.arg(2)
        self.events.append(("memset", dst - EBP_IN, value, count))
        if count:
            self.machine.mu.mem_write(dst, bytes([value & 0xFF]) * count)
        return 0

    def on_err(self, e):
        """FUN_006b20e0: record the message pointer and the code; its result is not read here."""
        self.events.append(("err", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return ERR_RET

    def on_lock(self, e):
        """The table slot +0x64: name the object, plant the descriptor fields, answer."""
        obj = e.arg(0)
        source = obj == self.case.src_obj
        desc = e.arg(2)
        self.events.append(("lock", "source" if source else "dest", obj,
                            e.arg(1), desc - EBP_IN, e.arg(3), e.arg(4)))
        size, data = (self.case.sizes[0], self.case.src_data) if source \
            else (self.case.sizes[1], self.case.dst_data)
        self.machine.w32(desc + SIZE_FIELD, size)
        self.machine.w32(desc + DATA_FIELD, data)
        return self.case.hr_src if source else self.case.hr_dst

    def on_unlock(self, e):
        """The table slot +0x80: name the object and answer its scripted result."""
        obj = e.arg(0)
        self.events.append(("unlock", "source" if obj == self.case.src_obj else "dest",
                            obj, e.arg(1)))
        return self.case.hr_unlocked[0] if obj == self.case.src_obj else self.case.hr_unlocked[1]


def check(number, machine, rig, case, mutation):
    """Plant the stale frame and the patterns, run the real code and demand agreement."""
    for addr in range(BASE + FRAMES_STALE_FROM, BASE, 4):
        machine.w32(addr, STALE_WORD)
    machine.mu.mem_write(case.src_data, src_pattern(case))
    machine.mu.mem_write(case.dst_data, dst_pattern(case))
    want = simulate(case, mutation)
    rig.case = case
    rig.events = []
    machine.call(ADDR, case.count, ecx=case.dest_obj, edx=case.src_obj,
                 regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN}, limit=CALL_LIMIT)
    if list(rig.events) != want["events"]:
        raise SystemExit(f"case {number}: call log {list(rig.events)}, want {want['events']}")
    for addr, image in sorted(want["frames"].items()):
        got = machine.read(addr, len(image))
        if got != image:
            raise SystemExit(f"case {number}: descriptor at {addr:#x} is {got.hex()}, "
                             f"want {image.hex()}")
    for name, addr in (("src", case.src_data), ("dst", case.dst_data)):
        got = machine.read(addr, DATA_N)
        if got != want[name + "_area"]:
            raise SystemExit(f"case {number}: the {name} data area differs")
    for offset, holder in ((-4, case.dest_obj), (-8, case.src_obj)):
        got = machine.r32(EBP_IN + offset)
        if got != holder:
            raise SystemExit(f"case {number}: [EBP{offset:+#x}] is {got:#x}, want {holder:#x}")
    for name, register, expected in (("eax", UC_X86_REG_EAX, want["registers"]["eax"]),
                                     ("ecx", UC_X86_REG_ECX, want["registers"]["ecx"]),
                                     ("edx", UC_X86_REG_EDX, want["registers"]["edx"]),
                                     ("esp", UC_X86_REG_ESP, BASE),
                                     ("ebp", UC_X86_REG_EBP, 0),
                                     ("ebx", UC_X86_REG_EBX, EBX_IN),
                                     ("esi", UC_X86_REG_ESI, ESI_IN),
                                     ("edi", UC_X86_REG_EDI, EDI_IN)):
        got = machine.mu.reg_read(register)
        if got != expected:
            raise SystemExit(f"case {number}: final {name.upper()} is {got:#x}, want {expected:#x}")
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"case {number}: eip is {eip:#x}, not the return magic")


HR_POOL = (0x8765_EF10, 0xC001_DEAD, 0x8000_0007, 0x4000_0001)
UNLOCK_POOL = (0x1122_3344, 0xAABB_CCDD, 0xD2D0_FACE, 0)


def fixed_cases(machine, lock_addr, unlock_addr):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        build_case(machine, lock_addr, unlock_addr, 0, 3, (8, 4),          # source bigger, both locks run
                   0, 0, (0x1122_3344, 0xAABB_CCDD)),
        build_case(machine, lock_addr, unlock_addr, 1, 0, (4, 8),          # a zero count skips the loop
                   0, 0, (0xD2D0_FACE, 0x1122_3344)),
        build_case(machine, lock_addr, unlock_addr, 2, 5, (8, 8),          # the source gate fails first
                   HR_POOL[0], 0, (0xAABB_CCDD, 0xD2D0_FACE)),
        build_case(machine, lock_addr, unlock_addr, 3, 2, (4, 16),         # the destination gate fails
                   0, HR_POOL[1], (0x1122_3344, 0xAABB_CCDD)),
        build_case(machine, lock_addr, unlock_addr, 4, 2, (4, 4),          # equal sizes interleave alike
                   0, 0, (0xD2D0_FACE, 0x1122_3344)),
        build_case(machine, lock_addr, unlock_addr, 5, 6, (16, 2),         # the count runs past both steps
                   0, 0, (0xAABB_CCDD, 0x1122_3344)),
    ]


def random_case(machine, lock_addr, unlock_addr, rng, index):
    """A random draw from the same pools."""
    sizes = (rng.choice((1, 2, 4, 8, 16)), rng.choice((1, 2, 4, 8, 16)))
    return build_case(machine, lock_addr, unlock_addr, index, rng.randrange(0, 7), sizes,
                      0 if rng.randrange(4) else rng.choice(HR_POOL),
                      0 if rng.randrange(4) else rng.choice(HR_POOL),
                      (rng.choice(UNLOCK_POOL), rng.choice(UNLOCK_POOL)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases run regardless)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases(machine, rig.lock_addr, rig.unlock_addr)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(machine, rig.lock_addr, rig.unlock_addr, rng, len(cases)))

    for number, case in enumerate(cases):
        check(number, machine, rig, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (locked_surface_row_copy)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, machine, rig, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()
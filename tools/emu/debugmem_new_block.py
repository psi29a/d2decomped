# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004117f0 (debugmem_new_block) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python debugmem_new_block.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004117f0

FUN_004117f0 (`0x4117f0..0x411905`, RET 0x18: six stack arguments plus the
old name buffer in EDI) is the new-block maker `chat-ignorelist.md` step 4
describes. It reserves a region (VirtualAlloc(NULL, arg6, MEM_RESERVE, 1)),
commits pages at its base (VirtualAlloc(base, arg5, MEM_COMMIT, PAGE_READWRITE);
either failing answers the fatal path FUN_00411620 with EAX = arg1, ECX = EDI
and EDX = 8), then fills the header: +0 the old bucket head read from
`DAT_007768b8[arg3*4]`, +4 the hash (arg2), +8 the bucket index, +0xc the tag
(base >> 16 in the low half, 0x6f6d 'mo' in the high half), +0x10 = 1, +0x1c/+0x20
the first free byte (base plus arg4-independent length of EDI's name through
FUN_00413750 (strlen) plus 100, rounded up to four; the name itself copied to
+0x60 through FUN_0041d2a0 when EDI is non-zero, a lone zero byte otherwise),
+0x24 = 0, +0x28 arg4, +0x2c arg5 (committed size), +0x30 arg6 (reserved
size), +0x38..+0x58 zeroed, +0x5c the file-name pointer (arg1). The block
becomes the new head of its bucket and comes back in EAX.

## The oracle

The VirtualAlloc pair is answered through its IAT slot: a fixed 64 KB-aligned
fake block pre-filled with junk (so an unwritten field shows), per-case
failure switches for the reserve and the commit, and the recorded argument
quad of each call. FUN_00413750, FUN_0041d2a0 and the fatal helper are hooked
and their calls recorded; the old name buffer is planted per case with a
non-JUNK first byte so "nothing copied" stays visible.

Fixed cases: a plain block with a name, an empty name (EDI 0), a name whose
length leaves the free offset unaligned, a failing reserve and a failing
commit. Random cases re-roll the name length, bucket, hash, sizes and the
failure switches.

`--mutation-check` flips one expectation per defect; some case catches each:
`hash_not_stored`, `next_link_missing`, `head_not_relinked`,
`tag_mo_half_missing`, `first_free_unrounded`, `second_free_offset`,
`sizes_swapped`, `file_pointer_missing`, `name_not_copied`,
`zeroed_tail_missing`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4117F0
IAT_VIRTUAL_ALLOC = 0x6CC21C    # the IAT cell of VirtualAlloc, patched per case
FATAL = 0x411620                # reports then ExitProcess; here it only records and ends the run
STRLEN = 0x413750               # CRT strlen: one stack argument, plain RET
COPY = 0x41D2A0                 # memmove-style copy (dst, src, size)
HEAD_TABLE = 0x7768B8           # the bucket chain head, b*4 apart

JUNK = 0xA5A5C3C3
OLD_HEAD = 0x0BADEC0D           # distinct from JUNK and any fake block base
CALL_LIMIT = 4000

# emu.call pushes the return word plus the six arguments below BASE; RET 0x18
# pops the return word and the six stack words on the way out.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4 * 7
EXIT_ESP = ENTRY_SP + 4 + 0x18

ESI_KEEP = 0xE51E51E5
EBX_KEEP = 0xEB3EB3EB


class CaseFailure(Exception):
    pass


def round_up_four(value):
    return value + (-(value) & 3)


def expected_events(case, block_at):
    """The full trace; the claims never bend it, only the field checks."""
    events = [("va", 0, case["reserve_total"], 0x2000, 1)]
    if not case["reserve_ok"]:
        events.append(("fatal", case["file_ptr"], case["edi"], 8))
        return events
    events.append(("va", block_at, case["commit_size"], 0x1000, 4))
    if not case["commit_ok"]:
        events.append(("fatal", case["file_ptr"], case["edi"], 8))
        return events
    if case["name"] is not None:
        length = len(case["name"])
        events.append(("len", case["edi"]))
        events.append(("copy", block_at + 0x60, case["edi"], length + 1))
    return events


def expected_block(case, block_at):
    """Every header word the game writes; anything else keeps junk."""
    name = case["name"]
    if name is None:
        free_raw = 100
    else:
        free_raw = len(name) + 100
    copied = (name + b"\0") if name is not None else b"\0"
    free_at = block_at + round_up_four(free_raw)
    words = {
        0x00: OLD_HEAD,
        0x04: case["hash"],
        0x08: case["bucket"],
        0x0c: ((block_at >> 16) & 0xFFFF) | (0x6F6D << 16),
        0x10: 1,
        0x14: JUNK,               # never written here
        0x18: JUNK,               # never written here
        0x1c: free_at,
        0x20: free_at,
        0x24: 0,
        0x28: case["arg4"],
        0x2c: case["commit_size"],
        0x30: case["reserve_total"],
        0x34: JUNK,               # never written here
    }
    for offset in range(0x38, 0x5c, 4):
        words[offset] = 0
    words[0x5c] = case["file_ptr"]
    return words, copied


def junk_pattern(size):
    dwords = size // 4
    return JUNK.to_bytes(4, "little") * dwords


def prepare(machine, rig, case):
    """Re-junk the fake block, plant the old name and preset the bucket cell."""
    machine.mu.mem_write(rig.block_at, junk_pattern(rig.block_size))
    if case["name"] is not None:
        machine.mu.mem_write(case["edi"], case["name"] + b"\0")
    machine.w32(HEAD_TABLE + case["bucket"] * 4, OLD_HEAD)


def describe(case):
    name = "-" if case["name"] is None else case["name"].decode("latin-1")
    return (f"b={case['bucket']} h={case['hash']:#x} name={name!r} "
            f"ok={case['reserve_ok']}/{case['commit_ok']}")


class Rig:
    """Answers VirtualAlloc, the length helper and the copy; records calls."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.reserve_ret = 0
        self.commit_ret = 0
        raw = machine.alloc(0x10010)
        self.block_at = (raw + 0xFFFF) & ~0xFFFF     # blocks are 64 KB apart
        self.block_size = 0x100
        self.file_area = machine.put(b"game.exe")

        machine.hook(FATAL, self.on_fatal, 0)
        machine.hook(STRLEN, self.on_strlen, 1)
        machine.hook(COPY, self.on_copy, 3)

        va_slot = machine.r32(IAT_VIRTUAL_ALLOC)
        machine.slots[va_slot] = ("VirtualAlloc", self.on_virtual_alloc)

    def reset(self, case):
        self.events = []
        self.reserve_ret = case["reserve_ret"]
        self.commit_ret = case["commit_ret"]

    def on_virtual_alloc(self, m):
        address, size, kind, protect = (m.arg(0), m.arg(1), m.arg(2), m.arg(3))
        self.events.append(("va", address & 0xFFFFFFFF, size, kind, protect))
        if address == 0:
            return self.reserve_ret, 4
        return self.commit_ret, 4

    def on_fatal(self, m):
        eax = m.mu.reg_read(emu.UC_X86_REG_EAX) & 0xFFFFFFFF
        ecx = m.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        self.events.append(("fatal", eax, ecx, edx))
        # The real helper never returns; end the run instead of walking on.
        self.m.w32(m.mu.reg_read(UC_X86_REG_ESP), emu.RET_MAGIC)
        return 0

    def on_strlen(self, m):
        start = m.arg(0)
        length = 0
        while m.read(start + length, 1) != b"\0":
            length += 1
        self.events.append(("len", start))
        return length

    def on_copy(self, m):
        dst, src, size = m.arg(0), m.arg(1), m.arg(2)
        self.events.append(("copy", dst, src, size))
        self.m.mu.mem_write(dst, self.m.read(src, size))
        return dst


def fixed_cases(machine_area_seed=0):
    """The branch runs; names, buckets and failures vary per case."""
    cases = []

    def base(name, bucket, **over):
        case = {
            "name": name,
            "bucket": bucket,
            "hash": 0x11223344 + bucket,
            "arg4": 0x40 + bucket,
            "commit_size": 0x1000 + bucket * 0x100,
            "reserve_total": 0x10000 + bucket * 0x1000,
            "reserve_ok": True,
            "commit_ok": True,
            "reserve_ret": None,     # filled from the switch at build time
            "commit_ret": None,
        }
        case.update(over)
        return case

    cases.append(base(b"abc.txt", 5))                    # a plain block with a name
    cases.append(base(None, 255))                        # no old name: EDI 0
    cases.append(base(b"longname.rs", 77))               # an unaligned free offset
    cases.append(base(b"x.cpp", 1, reserve_ok=False,     # the reserve fails
                      commit_ok=False))
    cases.append(base(b"y.cpp", 2, commit_ok=False))     # the commit fails
    return cases


def random_case(rng):
    length = rng.randrange(0, 40)
    name = bytearray(rng.randrange(1, 256) for _ in range(length))
    if name:
        name[0] = rng.choice([b for b in range(1, 256) if b != (JUNK & 0xFF)])
    bucket = rng.randrange(256)
    empty = length == 0 or rng.randrange(8) == 0
    commit_size = rng.choice((0x1000, 0x2000, 0x4000)) + bucket
    reserve_total = 0x10000 * (2 + rng.randrange(4)) + bucket
    case = {
        "name": None if empty else bytes(name),
        "bucket": bucket,
        "hash": rng.getrandbits(32) or JUNK ^ 1,
        "arg4": rng.getrandbits(32),
        "commit_size": commit_size,
        "reserve_total": reserve_total,
        "reserve_ok": rng.randrange(16) != 0,
        "commit_ok": True,
        "reserve_ret": None,
        "commit_ret": None,
    }
    if not case["reserve_ok"]:
        case["commit_ok"] = True           # the commit is never reached
    elif rng.randrange(16) == 0:
        case["commit_ok"] = False
    while case["hash"] == JUNK or case["arg4"] == JUNK:
        case["hash"], case["arg4"] = rng.getrandbits(32), rng.getrandbits(32)
    return case


def build(machine, rig, case):
    """One planted block and name per call; stable across mutation reruns."""
    if "edi" not in case:
        case["edi"] = 0 if case["name"] is None else machine.alloc(64)
        case["reserve_ret"] = rig.block_at if case["reserve_ok"] else 0
        case["commit_ret"] = rig.block_at if case["commit_ok"] else 0
        case.setdefault("file_ptr", rig.file_area)
    prepare(machine, rig, case)


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    build(machine, rig, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    block_at = rig.block_at
    success = case["reserve_ok"] and case["commit_ok"]

    want_events = expected_events(case, block_at)

    eax = machine.call(
        FUNC, case["file_ptr"], case["hash"], case["bucket"], case["arg4"],
        case["commit_size"], case["reserve_total"],
        limit=CALL_LIMIT, regs={"edi": case["edi"], "esi": ESI_KEEP,
                                "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")

    if not success:
        # The fatal helper ends the run before the epilogue restores anything.
        return
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")

    if eax != block_at:
        raise CaseFailure(f"{label}: EAX {eax:#x}, the model wants the block {block_at:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, the stub wants {EXIT_ESP:#x}")

    words, copied = expected_block(case, block_at)
    if mutation == "hash_not_stored":
        words[0x04] = JUNK
    if mutation == "next_link_missing":
        words[0x00] = JUNK
    if mutation == "tag_mo_half_missing":
        words[0x0C] = (block_at >> 16) & 0xFFFF
    if mutation == "first_free_unrounded":
        raw = (100 if case["name"] is None else len(case["name"]) + 100)
        words[0x1C] = block_at + raw
    if mutation == "second_free_offset":
        words[0x20] = words[0x1C] - 4
    if mutation == "sizes_swapped":
        words[0x2C], words[0x30] = case["reserve_total"], case["commit_size"]
    if mutation == "file_pointer_missing":
        words[0x5C] = JUNK
    if mutation == "name_not_copied":
        copied = junk_pattern(len(copied) + 4)[:len(copied)]
    if mutation == "zeroed_tail_missing":
        for offset in range(0x38, 0x5C, 4):
            words[offset] = JUNK

    for offset, want in sorted(words.items()):
        got = machine.r32(block_at + offset)
        if got != want & 0xFFFFFFFF:
            raise CaseFailure(f"{label}: block+{offset:#x} holds {got:#x}, "
                              f"model says {want & 0xFFFFFFFF:#x}")
    copy_got = bytes(machine.read(block_at + 0x60, len(copied)))
    if copy_got != copied:
        raise CaseFailure(f"{label}: the name copy reads {copy_got!r}, "
                          f"model says {copied!r}")

    head_cell = machine.r32(HEAD_TABLE + case["bucket"] * 4)
    want_cell = OLD_HEAD if mutation == "head_not_relinked" else block_at
    if head_cell != want_cell & 0xFFFFFFFF:
        raise CaseFailure(f"{label}: bucket cell holds {head_cell:#x}, "
                          f"model says {want_cell & 0xFFFFFFFF:#x}")


CLAIMS = (
    "hash_not_stored",
    "next_link_missing",
    "head_not_relinked",
    "tag_mo_half_missing",
    "first_free_unrounded",
    "second_free_offset",
    "sizes_swapped",
    "file_pointer_missing",
    "name_not_copied",
    "zeroed_tail_missing",
)


def main():
    parser = argparse.ArgumentParser(description="the debug-memory new block")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} debugmem_new_block")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
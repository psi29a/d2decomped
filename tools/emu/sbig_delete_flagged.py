# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00423820 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_delete_flagged.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00423820

`FUN_00423820` clears a number and frees it when asked to: `ECX` the pointer, a
flags dword on the stack, `RET 4` (`0x423820..0x423848`, 43 bytes). It is the
`slink_delete` (`FUN_00420880`, source-list.md) shape on a big number, with the
same tag:

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI ; MOV ESI,ECX
    CALL 0x00421d80                        ; the clear, a plain RET
    TEST byte ptr [EBP + 0x8],0x1 ; JZ 0x00423844
    TEST ESI,ESI ; JZ 0x00423844
    PUSH 0x0 ; PUSH -0x1 ; PUSH 0x6cc824 ; PUSH ESI
    CALL 0x00412650                        ; SMemFree(pointer, "delete", -1, 0)
    MOV EAX,ESI ; POP ESI ; POP EBP ; RET 0x4

The clear `FUN_00421d80` runs on both sides of the tests, with `ECX` the pointer
even when it is 0. `SMemFree` (`FUN_00412650`, chat-ignorelist.md, `RET 0x10`)
runs only with bit 0 of the flags set and the pointer non-null; its four words
are the pointer, `0x6cc824` (the string "delete"), `-1` and `0`. The pointer
comes back in EAX on both paths, and this function stores nothing: the two
callees are hooked, so the block keeps its bytes. XrefsTo: 0 callers
(2026-12-05).

Both callees are hooked and answer a fresh random value per case; those answers
are dead here, `MOV EAX,ESI` at 0x423844 reloads EAX on both paths. The
observables of a case are the ordered hook events (the `ECX` the clear receives,
the four words the free receives), EAX, ESP, the four saved registers and the
whole block with its guard behind it. The fixed cases take both sides of the two
tests (the flags bit against 0 and 1, the pointer against 0), the flags 0, 1, 2,
3, 0x7fffffff, 0x80000000, 0x80000001, 0xfffffffe and 0xffffffff, a null pointer
with the bit set, and a pointer of 1 that no call dereferences. `--mutation-check`
plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x423820
CLEAR = 0x421D80                 # the clear, plain RET
FREE = 0x412650                  # SMemFree(ptr, file, line, flags), RET 0x10
FREE_TAG = 0x6CC824              # the string "delete"
BLOCK = 0x40
GUARD = 0x100                    # bytes behind the block that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator with the clear and SMemFree hooked; each case refills the
    block and re-rolls the two answers."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        if self.machine.cstr(FREE_TAG) != "delete":
            raise SystemExit(f"0x{FREE_TAG:x} is not \"delete\"")
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.blocks = [machine.alloc(BLOCK + GUARD) for _ in range(2)]
        machine.hook(CLEAR, self.clear, 0)
        machine.hook(FREE, self.free, 4)

    def clear(self, machine):
        self.events.append(("clear", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.answers["clear"]

    def free(self, machine):
        self.events.append(("free", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return self.answers["free"]

    def run(self, block, pointer, flags, entry_eax, entry_ebx, entry_esi,
            entry_edi, entry_ebp, seed):
        """Call FUN_00423820; return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = []
        self.answers = {"clear": self.rng.getrandbits(32),
                        "free": self.rng.getrandbits(32)}
        mu.mem_write(block, pattern(BLOCK + GUARD, seed & 0x7F))
        machine.call(FUNC, flags, limit=CALL_LIMIT, ecx=pointer,
                     regs={"eax": entry_eax, "ebx": entry_ebx, "esi": entry_esi,
                           "edi": entry_edi, "ebp": entry_ebp})
        return {
            "events": tuple(self.events),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "saved": (mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EBX),
                      mu.reg_read(UC_X86_REG_EDI)),
            "block": bytes(machine.read(block, BLOCK + GUARD)),
        }


def fixed_cases(blocks):
    """(block, pointer, flags, eax, ebx, esi, edi, ebp, seed): the block is the
    memory this oracle watches, the pointer is what ECX carries.  Both sides of
    the flags bit and of the null test, the ends of the flags range, a null
    pointer and a pointer of 1 that no call dereferences."""
    a, b = blocks
    return [
        (a, a, 0, 0, 0, 0, 0, 0, 0),              # the bit clear: only the clear
        (a, a, 1, 0xDEADBEEF, 1, 1, 1, 1, 1),     # the bit set: the free runs
        (a, a, 2, 0, 0, 0, 0, 2, 2),              # bit 1 alone does not free
        (a, a, 3, 0, 0, 0, 0, 3, 3),              # both low bits
        (b, b, 0x7FFFFFFF, 0, 0, 0, 0, 4, 4),     # the top of the positive half
        (b, b, 0x80000000, 0, 0, 0, 0, 5, 5),     # the sign bit alone
        (b, b, 0x80000001, 0, 0, 0, 0, 6, 6),     # the sign bit and the bit 0
        (b, b, 0xFFFFFFFE, 0, 0, 0, 0, 7, 7),     # the largest without bit 0
        (b, b, 0xFFFFFFFF, 0, 0, 0, 0, 8, 8),     # the largest, with bit 0
        (a, 0, 1, 0, 0, 0, 0, 9, 9),              # a null pointer: no free
        (b, 0, 0, 0, 0, 0, 0, 10, 10),            # a null pointer, no bit
        (a, 1, 1, 0, 0, 0, 0, 11, 11),            # non-null, never dereferenced
        (b, 0, 1, 0, 0, 0, 0, 13, 13),            # null pointer with the bit set
        (a, a, 0x100, 0x1234, 0x5678, 0x9ABC, 0xDEF0, 0x12, 12),  # registers kept
    ]


def random_case(rng, blocks):
    block = rng.choice(blocks)
    return (block, rng.choice([block, block, block, 0, 1]),
            rng.choice([0, 1, 2, 3, 0x7FFFFFFF, 0x80000000, 0x80000001,
                        0xFFFFFFFE, 0xFFFFFFFF, rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(8))


def model(case, answers, mutation=None):
    """What FUN_00423820 should do, from the disassembly only.  The expected
    values are built from the case and the two hook answers, never from the hook
    log."""
    (block, pointer, flags, entry_eax, entry_ebx, entry_esi, entry_edi,
     entry_ebp, seed) = case
    events = []
    if mutation != "clear_event_dropped":
        events.append(("clear",
                       0 if mutation == "clear_ecx_is_zero" else pointer))
    bit = bool(flags & 1)                          # TEST byte ptr [EBP + 0x8],0x1
    if mutation == "bit_test_inverted":
        bit = not bit
    elif mutation == "bit_test_is_bit_one":
        bit = bool(flags & 2)                      # bug: the second bit
    elif mutation == "bit_test_high_byte":
        bit = bool((flags >> 24) & 1)              # bug: the top byte
    elif mutation == "bit_test_dropped":
        bit = True
    frees = bit and pointer != 0                   # TEST ESI,ESI ; JZ 0x423844
    if mutation == "null_test_dropped":
        frees = bit
    if frees and mutation != "free_event_dropped":
        pointer, tag, line, word = pointer, FREE_TAG, MASK, 0
        if mutation == "free_tag_is_handler":
            tag = 0x708434                         # bug: the handler record's tag
        elif mutation == "free_line_is_minus_two":
            line = 0xFFFFFFFE                      # bug: -2 as the sibling sends
        elif mutation == "free_flags_is_one":
            word = 1
        elif mutation == "free_args_swapped":
            tag, swapped = pointer, tag
            pointer = swapped
        events.append(("free", pointer, tag, line, word))
    returned = pointer                             # MOV EAX,ESI
    if mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_entry_eax":
        returned = entry_eax                       # bug: the caller's EAX
    elif mutation == "returns_clear_answer":
        returned = answers["clear"]                # bug: the dead EAX is kept
    elif mutation == "returns_flags":
        returned = flags
    elif mutation == "returns_clear_pointer":
        returned = block                           # bug: the watched block
    if mutation == "esi_not_restored":
        saved = (0, entry_ebx, entry_edi)
    elif mutation == "ebx_not_saved":
        saved = (entry_esi, 0, entry_edi)
    elif mutation == "edi_not_saved":
        saved = (entry_esi, entry_ebx, 0)
    else:
        saved = (entry_esi, entry_ebx, entry_edi)
    ebp = 0 if mutation == "ebp_not_restored" else entry_ebp
    block_bytes = (b"\0" * (BLOCK + GUARD) if mutation == "block_written"
                   else pattern(BLOCK + GUARD, seed & 0x7F))
    return {
        "events": tuple(events),
        "returned": returned,
        "esp": SP_INIT - (4 if mutation == "frame_not_popped" else 0),
        "ebp": ebp,
        "saved": saved,
        "block": block_bytes,
    }


MUTATIONS = (
    "clear_event_dropped", "clear_ecx_is_zero", "bit_test_inverted",
    "bit_test_is_bit_one", "bit_test_high_byte", "bit_test_dropped",
    "null_test_dropped", "free_event_dropped", "free_tag_is_handler",
    "free_line_is_minus_two", "free_flags_is_one", "free_args_swapped",
    "returns_zero", "returns_entry_eax", "returns_clear_answer",
    "returns_flags", "returns_clear_pointer", "block_written", "esi_not_restored", "ebx_not_saved",
    "edi_not_saved", "ebp_not_restored", "frame_not_popped",
)

OBSERVABLES = ("events", "returned", "esp", "ebp", "saved", "block")


def describe(key, got, want):
    if key == "block":
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases(rig.blocks)
    while len(cases) < count:
        cases.append(random_case(rng, rig.blocks))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, rig.answers, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_delete_flagged")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()

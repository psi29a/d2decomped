# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0046bc70 of game.exe 1.14d, the writer of the countdown's unit id, against
a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python countdown_unit_id_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0046bc70

`FUN_0046bc70` (`0x46bc70..0x46bc85`, 22 bytes, `DumpBytes 0x46bc70 0x46bc86
0x16`, 2026-12-08):

    0046bc70  TEST ECX,ECX                  ; 85 c9
    0046bc72  JNZ 0x0046bc7d                ; 75 09
    0046bc74  OR EAX,0xffffffff             ; 83 c8 ff
    0046bc77  MOV [0x007129d4],EAX          ; a3 d4 29 71 00
    0046bc7c  RET                           ; c3
    0046bc7d  MOV EAX,dword ptr [ECX + 0xc] ; 8b 41 0c
    0046bc80  MOV [0x007129d4],EAX          ; a3 d4 29 71 00
    0046bc85  RET                           ; c3

A unit pointer in `ECX` and nothing else: no stack word and a plain `RET`, so
the frame is the return word alone. With `ECX` 0 the `OR` leaves `EAX` at
`0xffffffff` whatever it held, and with a pointer the dword at `+0xc` of it (the
unit `id`, structs.tsv; the same word `client_unit_find` (`0x463990`) matches on)
lands in `EAX`. Both arms store that dword at `0x7129d4`, the word
`countdown_draw` (`FUN_0046c060`, unnamed-frontier.md) loads into `ECX` for
`client_unit_find` and that `FUN_0046bf90` sets to `0xffffffff`. No callee, no
read of the unit beyond `+0xc`, no clamp. XrefsTo (2026-12-08) lists one
reference, `0x4ad38c`, an unconditional call in no function.

Nothing is hooked: the function calls no other game.exe function. Watched memory
is the 0x40 bytes below the entry ESP and the 0x40 bytes at and above it (the
return word `emu.RET_MAGIC`), the 0x40 bytes at `0x7129b4` around the stored
word (its own dword and its neighbours, planted with a pattern plus a case's
incoming value), two 0x40-byte unit blocks with their own `+0xc` word, a heap
buffer nothing may touch, the seven registers, `ESP` after the `RET` and
`EIP == emu.RET_MAGIC`.

The fixed cases take `ECX` 0 with `EAX` on 0, 1, 0x5a5a5a5a, 0x7fffffff,
0x80000000 and 0xffffffff (both sides of the test, inclusive, and the incoming
`EAX` on the values the `OR` covers), and two unit blocks whose `+0xc` words are
0, 1, 0x12345678, 0x5a5a5a5a, 0x7fffffff and 0x80000000, the block passed
alternating so the read is the pointer's and not a fixed address. The random
cases draw the block from the two or the null pointer, the id from that domain
or anywhere in the dword range, and the incoming `EAX` and the stored word from
anywhere too.

`--mutation-check` plants one defect at a time in the model: the stored word
(`null_arm_is_incoming_eax`, `null_arm_is_zero`, `null_arm_is_one`,
`unit_arm_is_minus_one`, `unit_arm_is_pointer`, `unit_arm_or_incoming_eax`,
`unit_id_at_plus_8`, `unit_id_is_zero`), the store itself (`store_dropped`,
`store_at_minus_4`, `store_at_plus_4`, `unit_id_cleared`), the registers
(`eax_is_incoming`, `ecx_is_zero`, `ebx_is_zero`, `edx_is_zero`, `esi_not_kept`,
`edi_not_kept`, `ebp_not_kept`) and the stack and `ESP` (`stack_below_written`,
`stack_above_written`, `heap_written`, `esp_off_by_four`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x46BC70
NAME = "countdown_unit_id_set"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("85c9750983c8ffa3d4297100c38b410ca3d4297100c3")
UNIT_ID_OFFSET = 0xC
GLOBAL = 0x7129D4                    # the stored word; the window watches 0x20 bytes either side
GLOBAL_BASE = GLOBAL - 0x20
GLOBAL_SPAN = 0x40
GLOBAL_INDEX = 0x20
WINDOW = 0x40                        # the watched stack region below, and at, the entry ESP
UNIT_SPAN = 0x40                     # one planted unit block
SCRATCH = 0x80
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4              # the return word only: the function takes no stack word
ESP_AFTER_RET = ENTRY_ESP + 4        # its plain RET is over that return word
# (block, id of block a, id of block b, eax in, the word already at 0x7129d4):
# the null pointer and the two blocks, the id on 0, 1, the sign edges and two
# mid values, the incoming EAX on the values the OR arm covers
FIXED = (
    (None, 0, 0, 0, 0xFFFFFFFF),
    (None, 0, 0, 1, 0),
    (None, 0, 0, 0x5A5A5A5A, 0x1234),
    ("a", 0x12345678, 0x5A5A5A5A, 0x7FFFFFFF, 0xFFFFFFFF),
    ("b", 0x5A5A5A5A, 0, 0x80000000, 0x00000001),
    ("a", 0, 0x7FFFFFFF, 0, 0x7FFFFFFF),
    ("b", 0xFFFFFFFF, 0x80000000, 0xFFFFFFFF, 0x5A5A5A5A),
    ("a", 0x80000000, 0x12345678, 0x12345678, 0x80000000),
    ("b", 0x7FFFFFFF, 1, 0x00000000, 0x00000000),
    ("a", 1, 0x5A5A5A5A, 0x00000001, 0xFFFFFFFF),
    ("b", 0x5A5A5A5A, 0x7FFFFFFF, 0x7FFFFFFF, 0x12345678),
)
REGISTERS = ("eax", "ebx", "edx", "esi", "edi", "ebp")   # ECX goes in as the unit pointer
BLOCKS = {"a": 0, "b": 1}


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator; each case re-rolls the frame, the two unit blocks, the word
    at 0x7129d4 and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.mutation = mutation
        self.unit = {"a": machine.alloc(UNIT_SPAN), "b": machine.alloc(UNIT_SPAN)}
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """(block, id a, id b, eax in, word in): plant the state, call the function
        with the pointer in ECX, and return what it did and left behind."""
        (which, id_a, id_b, eax_in, word_in) = case
        machine = self.machine
        mu = machine.mu
        seed = case_seed(case)
        ecx = 0 if which is None else self.unit[which]
        machine.mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        machine.mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.mu.mem_write(GLOBAL_BASE, pattern(GLOBAL_SPAN, seed & 0x7F))
        machine.w32(GLOBAL, word_in)
        for address in self.unit.values():
            machine.mu.mem_write(address, pattern(UNIT_SPAN, seed ^ 0x11))
        machine.w32(self.unit["a"] + UNIT_ID_OFFSET, id_a)
        machine.w32(self.unit["b"] + UNIT_ID_OFFSET, id_b)
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, seed & 0x7F))
        incoming = incoming_of(which, id_a, id_b, eax_in, seed)
        machine.call(FUNC, ecx=ecx, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "global": bytes(machine.read(GLOBAL_BASE, GLOBAL_SPAN)),
            "unit_a": bytes(machine.read(self.unit["a"], UNIT_SPAN)),
            "unit_b": bytes(machine.read(self.unit["b"], UNIT_SPAN)),
            "below": bytes(machine.read(ENTRY_ESP - WINDOW, WINDOW)),
            "above": bytes(machine.read(ENTRY_ESP, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def case_seed(case):
    """A seed that differs from case to case, so the sentinel patterns differ."""
    (_, _, _, eax_in, word_in) = case
    return (eax_in ^ word_in ^ (BLOCKS.get(case[0], 2) * 0x9E)) & 0x7F


def incoming_of(which, id_a, id_b, eax_in, seed):
    """The registers the case hands the function: a nonzero EBP for the frame, one
    distinct value per register, and the EAX the OR arm discards."""
    index = BLOCKS.get(which, 2)
    return {"eax": eax_in, "ebx": 0x0C000000 + index + seed,
            "edx": 0x60000000 + index + seed, "esi": 0x40000000 + index + seed,
            "edi": 0x10000000 + index + seed, "ebp": (0x7FFE0000 + index + seed) | 1}


def fixed_cases():
    """The enumerated domain, one seed each so the patterns differ."""
    return list(FIXED)


def random_case(rng):
    """A random pointer and id: the null pointer a quarter of the time, the two
    blocks otherwise, the id from the edge domain now and then, and the incoming
    EAX and the stored word from anywhere in the dword range."""
    which = None if rng.randrange(4) == 0 else rng.choice(("a", "b"))
    id_a = (rng.choice((0, 1, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000))
            if rng.randrange(3) == 0 else rng.getrandbits(32))
    id_b = (rng.choice((0, 1, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000))
            if rng.randrange(3) == 0 else rng.getrandbits(32))
    return (which, id_a, id_b, rng.getrandbits(32), rng.getrandbits(32))


def stored_of(case):
    """The disassembly's stored word, from the case inputs only: 0xffffffff with a
    null pointer (the OR covers the incoming EAX), else the id at the block's
    +0xc."""
    (which, id_a, id_b, _, _) = case
    if which is None:
        return MASK
    return id_a if which == "a" else id_b


def planted(case, mutation):
    """The 0x40 bytes around 0x7129d4 the call should leave: the pattern with the
    case's incoming word, then the stored word where the function writes it."""
    (_, _, _, _, word_in) = case
    seed = case_seed(case)
    block = bytearray(pattern(GLOBAL_SPAN, seed & 0x7F))
    block[GLOBAL_INDEX:GLOBAL_INDEX + 4] = dword(word_in)
    index = GLOBAL_INDEX
    if mutation == "store_at_minus_4":
        index = GLOBAL_INDEX - 4
    elif mutation == "store_at_plus_4":
        index = GLOBAL_INDEX + 4
    elif mutation == "store_dropped":
        index = None
    if index is not None:
        block[index:index + 4] = dword(stored_of(case))
    return bytes(block)


def unit_block(case, name, mutation):
    """The 0x40 bytes of one unit block the call should leave: the pattern with the
    case's id at +0xc, the block only read."""
    (_, id_a, id_b, _, _) = case
    seed = case_seed(case)
    block = bytearray(pattern(UNIT_SPAN, seed ^ 0x11))
    block[UNIT_ID_OFFSET:UNIT_ID_OFFSET + 4] = dword(id_a if name == "a" else id_b)
    if mutation == "unit_id_cleared" and case[0] == name:
        block[UNIT_ID_OFFSET:UNIT_ID_OFFSET + 4] = dword(0)
    return bytes(block)


def model(case, mutation=None, pointers=None):
    """What the function should do, from the disassembly and the case inputs only;
    a mutation is a defect planted in this expectation."""
    (which, _, _, eax_in, _) = case
    pointers = pointers or {}
    stored = stored_of(case)
    if which is None:
        if mutation == "null_arm_is_incoming_eax":
            stored = eax_in
        elif mutation == "null_arm_is_zero":
            stored = 0
        elif mutation == "null_arm_is_one":
            stored = 1
    else:
        if mutation == "unit_arm_is_minus_one":
            stored = MASK
        elif mutation == "unit_arm_is_pointer":
            stored = pointers[which]
        elif mutation == "unit_arm_or_incoming_eax":
            stored = (stored | eax_in) & MASK
        elif mutation == "unit_id_at_plus_8":
            stored = int.from_bytes(pattern(UNIT_SPAN, case_seed(case) ^ 0x11)[8:12], "little")
        elif mutation == "unit_id_is_zero":
            stored = 0
    below = pattern(WINDOW, case_seed(case))
    if mutation == "stack_below_written":
        below = below[:12] + dword(stored) + below[16:]
    above = bytearray(pattern(WINDOW, (case_seed(case) + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)                    # the return word
    if mutation == "stack_above_written":
        above[8:12] = dword(stored)
    scratch = pattern(SCRATCH, case_seed(case) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    kept = {"eax": stored, "ecx": pointer_of(case, pointers), "ebx": None,
            "edx": None, "esi": None, "edi": None, "ebp": None}
    incoming = incoming_of(which, case[1], case[2], eax_in, case_seed(case))
    for name in ("ebx", "edx", "esi", "edi", "ebp"):
        kept[name] = incoming[name]
    if mutation == "eax_is_incoming":
        kept["eax"] = eax_in
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "ebx_is_zero":
        kept["ebx"] = 0
    elif mutation == "edx_is_zero":
        kept["edx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0x7A061C
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4                 # a RET 0x4 would also pop a word
    return {
        "eax": kept["eax"] & MASK,
        "ebx": kept["ebx"],
        "ecx": kept["ecx"],
        "edx": kept["edx"],
        "esi": kept["esi"],
        "edi": kept["edi"],
        "ebp": kept["ebp"],
        "global": planted(case, mutation),
        "unit_a": unit_block(case, "a", mutation),
        "unit_b": unit_block(case, "b", mutation),
        "below": below,
        "above": bytes(above),
        "scratch": scratch,
        "esp": esp,
    }


def pointer_of(case, pointers):
    """The ECX the case passes, which the function does not write."""
    return pointers.get(case[0], 0)


OBSERVABLES = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "global",
               "unit_a", "unit_b", "below", "above", "scratch", "esp")

MUTATIONS = ("null_arm_is_incoming_eax", "null_arm_is_zero", "null_arm_is_one",
             "unit_arm_is_minus_one", "unit_arm_is_pointer",
             "unit_arm_or_incoming_eax", "unit_id_at_plus_8", "unit_id_is_zero",
             "store_dropped", "store_at_minus_4", "store_at_plus_4",
             "unit_id_cleared", "eax_is_incoming", "ecx_is_zero", "ebx_is_zero",
             "edx_is_zero", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "stack_below_written", "stack_above_written", "heap_written",
             "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "scratch", "global", "unit_a", "unit_b"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation, rig.unit)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004760c0 (view_offset_pair_get) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python view_offset_pair_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004760c0

`FUN_004760c0` (19 bytes, 0x4760c0..0x4760d2, the row's size 20 including the
padding up to 0x4760e0) copies two dwords of a record out. The listing below is
`Disasm 0x4760c0 0x4760e0` of 2026-12-22.

    004760c0  55                PUSH EBP
    004760c1  8b ec             MOV EBP,ESP
    004760c3  8b 41 24          MOV EAX,dword ptr [ECX + 0x24]
    004760c6  89 02             MOV dword ptr [EDX],EAX        ; the first output, through EDX
    004760c8  8b 49 28          MOV ECX,dword ptr [ECX + 0x28]
    004760cb  8b 55 08          MOV EDX,dword ptr [EBP + 0x8]  ; the stack word becomes the output
    004760ce  89 0a             MOV dword ptr [EDX],ECX        ; the second field, through it
    004760d0  5d                POP EBP
    004760d1  c2 04 00          RET 0x4

ECX is the record and EDX the first output pointer; the one stack word is the second
output pointer. The record is not written, and EAX ends up holding the first field
because nothing overwrites it after the store: an observable of this function that
a caller could see.

`view_create` (`FUN_00476b10`, names.tsv) allocates the record with its rect at +4
and three dwords at +0x2c..+0x34 from `DAT_007b953c`/`0x7b9540`/`0x7b9544`, so
these two fields are not part of that initialisation; the sibling dispatch
`view_pair_sum_dispatch` (`FUN_004760e0`, frontier-ring.md:229) adds an offset to
the same pair, which is how the pair is used. Which code fills +0x24/+0x28 was not
traced for this row.

`XrefsTo 0x4760c0` on 2026-12-22 lists three call sites: `FUN_004b1c80` at
0x4b1cf6 (npc-menu.md:346, the NPC's feet on screen), `speech_text_update`
(`FUN_004a0e70`, names.tsv) at 0x4a0eaa and `FUN_00453330` at 0x453382. In
`FUN_004b1c80` ECX is `[0x7a0640]`, the stored view pointer of game-boot-init.md,
and the two outputs are stack locals whose differences feed the coordinate maths
that follows."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x4760C0
NAME = "view_offset_pair_get"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("558bec" "8b4124" "8902" "8b4928" "8b5508" "890a" "5dc20400")
FIELD_FIRST = 0x24
FIELD_SECOND = 0x28
SENTINEL = 0xDEADBEEF

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
# machine.call lays the return word under the arguments: one stack word means it sits
# at SP_INIT - 8, with that word itself at SP_INIT - 4.
ENTRY_ESP = SP_INIT - 8              # the return word of this call
ARG_ESP = SP_INIT - 4                # the output pointer this call passes
ESP_AFTER_RET = ENTRY_ESP + 8        # RET 4 cleans the stack word and pops the return word


def pattern(size, seed):
    """A block with no zero byte, so a missing write shows up as a sentinel."""
    rng = random.Random(seed)
    out = bytearray()
    while len(out) < size:
        out += struct.pack("<I", rng.getrandbits(32) | 0x01000000)
    return bytes(out[:size])


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator; each case fills a record with a pattern, points the two output
    slots at sentinels and calls the function with one stack word."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.record = machine.alloc(RECORD_SIZE)
        self.out_first = machine.alloc(8)               # two slots, each with slack after it
        self.out_second = machine.alloc(8)

    def run(self, first_in, second_in, eax_in):
        """Set the state, call the entry and read back what it left behind."""
        machine = self.machine
        body = bytearray(pattern(RECORD_SIZE, eax_in & 0x7FFFFFFF))
        struct.pack_into("<I", body, FIELD_FIRST, first_in)
        struct.pack_into("<I", body, FIELD_SECOND, second_in)
        machine.mu.mem_write(self.record, bytes(body))
        sentinel = pattern(8, (eax_in ^ 0x5A5A) & 0x7FFFFFFF)
        machine.mu.mem_write(self.out_first, sentinel)
        machine.mu.mem_write(self.out_second, sentinel)
        answer = machine.call(FUNC, self.out_second, ecx=self.record, edx=self.out_first,
                              regs={"eax": eax_in}, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET 0x4 did not unwind to a real return")
        return {
            "record_after": bytes(machine.read(self.record, RECORD_SIZE)),
            "out_first": bytes(machine.read(self.out_first, 8)),
            "out_second": bytes(machine.read(self.out_second, 8)),
            "eax": answer & 0xFFFFFFFF,
            "edx": machine.mu.reg_read(UC_X86_REG_EDX),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


RECORD_SIZE = 0x40


def field_at(record_body, pos):
    """The dword the record holds at a slot, with its length checked first."""
    if len(record_body) - pos < 4:
        raise ValueError(f"the slot at +{pos:#x} would run past the record")
    return struct.unpack("<I", record_body[pos:pos + 4])[0]


def model(first_in, second_in, eax_in, record_body, out_first_before, out_second_before,
          edx_out, mutation=None):
    """What the function should do from the disassembly and the case inputs only."""
    first_pos = FIELD_FIRST
    second_pos = FIELD_SECOND
    if mutation == "offsets_off_by_four_down":
        first_pos -= 4
        second_pos -= 4
    elif mutation == "offsets_off_by_four_up":
        first_pos += 4
        second_pos += 4
    first = field_at(record_body, first_pos)
    second = field_at(record_body, second_pos)
    if mutation == "fields_swapped":
        first, second = second, first

    out_first = bytearray(out_first_before)
    out_second = bytearray(out_second_before)
    write_first = not mutation or mutation != "first_write_missing"
    write_second = not mutation or mutation != "second_write_missing"
    if write_first:
        struct.pack_into("<I", out_first, 0, first)
    if write_second:
        # the stack word becomes the output pointer, so a mutant that keeps using EDX
        # writes the second field over the first one
        target = out_first if mutation == "both_writes_through_edx" else out_second
        struct.pack_into("<I", target, 0, second)

    eax = first
    if mutation == "eax_is_the_second_field":
        eax = second
    elif mutation == "eax_cleared":
        eax = 0
    elif mutation == "eax_keeps_its_input":
        eax = eax_in

    record_after = bytearray(record_body)
    if mutation == "record_first_slot_zeroed":
        struct.pack_into("<I", record_after, FIELD_FIRST, 0)
    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "ret_leaves_the_stack_word":
        esp -= 4
    elif mutation == "esp_off_by_four_more":
        esp += 4
    return {
        "record_after": bytes(record_after),
        "out_first": bytes(out_first),
        "out_second": bytes(out_second),
        "eax": eax & 0xFFFFFFFF,
        "edx": edx_out & 0xFFFFFFFF,
        "stack": stack,
        "esp": esp,
    }


OBSERVABLES = ("record_after", "out_first", "out_second", "eax", "edx", "stack", "esp")

MUTATIONS = ("fields_swapped", "offsets_off_by_four_down", "offsets_off_by_four_up",
             "both_writes_through_edx", "first_write_missing", "second_write_missing",
             "eax_is_the_second_field", "eax_cleared", "eax_keeps_its_input",
             "record_first_slot_zeroed", "entry_word_missing", "ret_leaves_the_stack_word",
             "esp_off_by_four_more")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def fixed_cases():
    """Distinct fields at both slots, one field zero and the two outputs adjacent."""
    return [
        (0x11223344, 0xAABBCCDD),
        (0x00000000, 0x7FFFFFFF),
        (0xDEADBEEF, 0x00000000),
        (-1, -2),
    ]


def random_case(rng):
    """Signed and unsigned fields apart, including zero and values that look like
    the sentinel."""
    first = rng.choice([rng.getrandbits(32), 0, SENTINEL, rng.getrandbits(16)])
    second = rng.choice([rng.getrandbits(32), 0, SENTINEL ^ 1, -rng.randrange(0x8000)])
    return first & 0xFFFFFFFF, second & 0xFFFFFFFF


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig = Rig(exe)
    cases = [(a & 0xFFFFFFFF, b & 0xFFFFFFFF) for a, b in fixed_cases()]
    cases += [random_case(rng) for _ in range(max(count, 0))]
    for index, (first_in, second_in) in enumerate(cases):
        eax_in = rng.getrandbits(32)
        body = bytearray(pattern(RECORD_SIZE, eax_in & 0x7FFFFFFF))
        struct.pack_into("<I", body, FIELD_FIRST, first_in)
        struct.pack_into("<I", body, FIELD_SECOND, second_in)
        out_first_before = pattern(8, (eax_in ^ 0x5A5A) & 0x7FFFFFFF)
        out_second_before = pattern(8, (eax_in ^ 0x5A5A) & 0x7FFFFFFF)
        got = rig.run(first_in, second_in, eax_in)
        want = model(first_in, second_in, eax_in, bytes(body), out_first_before,
                     out_second_before, rig.out_second, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {index} FUN_{FUNC:08x} inputs={(first_in, second_in, eax_in)} "
                        f"{key}: {describe(key, got[key], want[key])}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
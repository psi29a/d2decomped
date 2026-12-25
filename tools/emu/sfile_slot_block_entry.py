# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004155b0 (sfile_slot_block_entry) of game.exe 1.14d against a model
transcribed from its disassembly and the storm-file.md reading.

Run: cd tools/emu && .venv/bin/python sfile_slot_block_entry.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004155b0

`FUN_004155b0` is twenty-three bytes at 0x4155b0..0x4155c6 (`Disasm 0x4155b0 0x4155c8`,
2026-12-23), `8b 91 40 01 00 00 c1 e0 04 8b 44 02 0c 6b c0 2c 03 81 3c 01 00 00 c3`:

    004155b0  mov edx,[ecx+0x140]      ; the archive's 16-byte hash-slot table
    004155b6  shl eax,4               ; EAX = the hash slot index
    004155b9  mov eax,[edx+eax+0xc]   ; the slot's block offset word at +0xc
    004155bd  imul eax,eax,0x2c       ; one entry of the 0x2c-byte block table
    004155c0  add eax,[ecx+0x13c]     ; plus the archive's block-table base
    004155c6  ret

storm-file.md reads it as "returns archive +0x13c + 0x2c × the u32 at +0xc of the slot's
16-byte entry (table at archive +0x140), the slot's block entry" — the pointer arithmetic
of an MPQ hash lookup landing on a file's block table. Note EDX: the body overwrites it
with the table pointer, so EDX leaves as that pointer regardless of what came in.

Two call sites (XrefsTo, 2026-12-23): `0x4174ea` inside storm_verify_signature
(FUN_004172f0, names.tsv) and `0x4180d4` inside FUN_00417f10 — both after a hash lookup
that returns the slot index.

This oracle runs the stock body natively: no callee to hook. Each case allocates an
archive struct and a slot table, seeds the +0x13c base word, the +0x140 table pointer,
the slot's +0xc entry word and neighbouring words (+0x8 of the entry, +0x138 of the
archive) with different values so a wrong offset or multiplier shows, then checks EAX,
ECX, EDX (the table pointer), the other registers, ESP and the untouched base word.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x4155B0                        # table pointer out EDX; base + entry*0x2c into EAX
NAME = "sfile_slot_block_entry"
BASE = 0x13C                           # the archive's block-table base word
TABLE = 0x140                          # the archive's hash-slot table pointer word
ENTRY_C = 0xC                          # the slot's block-offset word
ENTRY_8 = 0x8                          # a neighbouring word inside the same entry
BASE_138 = 0x138                       # a neighbouring word inside the archive

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("8b9140010000c1e0048b44020c6bc02c03813c0100 00c3".replace(" ", ""))

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # no argument of its own; EAX is the slot, ECX the archive
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops only the return word

MASK = 0xFFFFFFFF

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: each case allocates its archive struct and slot
    table, seeds the words and runs the stock body natively."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")

    def arm(self, slot, words):
        """Allocate this case's archive struct and slot table, seed the four words and
        the slot's two entry words; every other byte stays zero."""
        machine = self.machine
        archive = machine.alloc(0x200)
        table = machine.alloc(0x100)
        entry_at_c, entry_at_8, base, base_at_138 = words
        machine.w32(archive + BASE, base)
        machine.w32(archive + BASE_138, base_at_138)
        machine.w32(archive + TABLE, table)
        machine.w32(table + slot * 16 + ENTRY_C, entry_at_c)
        machine.w32(table + slot * 16 + ENTRY_8, entry_at_8)
        return archive, table

    def run(self, preset, slot, archive):
        machine = self.machine
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        regs["EAX"] = slot & MASK              # the index arrives in EAX
        regs["ECX"] = archive & MASK           # and the archive in ECX
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        return out


# (slot index, entry at +0xc, entry at +0x8, base at +0x13c, base at +0x138): the fixed
# cases keep the neighbours different from the words the body reads, one slot is large
# enough to wrap the ×0x2c, and one carries a -1-shaped entry like a free hash slot.
FIXED = ((0, 0x0000_0005, 0x0000_DEAD, 0x0088_3B00, 0x0088_3C40),
         (1, 0xFFFF_FFDB, 0x0000_0002, 0x00A0_B1C0, 0x0000_0001),
         (3, 0x1F00_D0C0, 0xBEEF_F00D, 0xDEAD_C0DE, 0x0088_273C),
         (7, 0x0000_0000, 0x0000_0001, 0x5A5A_1234, 0xFFFF_FFFF))


def fixed_presets():
    return [{"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": 0x3333_0003,
             "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234},
            {"eax": 0xDEAD_BEEF, "ebx": 0xCAFE_BABE, "ecx": 0xFEED_FACE,
             "edx": 0x0041_55B0, "esi": 0xFEE1_DEAD, "edi": 0xBADC_0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFE_FEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) for name in REGISTERS} for _ in range(6)]


def model(preset, slot, words, table, archive, mutation=None):
    """What the body should hand back from its twenty-three bytes and the case inputs
    alone: EDX becomes the table pointer, EAX the base plus 0x2c times the entry. Every
    word this case did not seed reads as zero."""
    entry_at_c, entry_at_8, base, base_at_138 = words
    answer = (entry_at_c * 0x2C + base) & MASK

    if mutation == "entry_offset_8":                        # as if +0x8 held the offset word
        answer = (entry_at_8 * 0x2C + base) & MASK
    elif mutation == "entry_word_not_read":                 # as if the entry word were dropped
        answer = base & MASK
    elif mutation == "multiplier_2b":                       # as if an entry were 0x2b bytes
        answer = (entry_at_c * 0x2B + base) & MASK
    elif mutation == "multiplier_missing":                  # as if the stride never applied
        answer = (entry_at_c + base) & MASK
    elif mutation == "base_at_138":                         # as if +0x138 held the base
        answer = (entry_at_c * 0x2C + base_at_138) & MASK
    elif mutation == "result_is_entry":                     # as if the base were never added
        answer = (entry_at_c * 0x2C) & MASK
    elif mutation == "result_is_shifted_index":             # as if EAX left as slot << 4
        answer = (slot << 4) & MASK

    registers = {"eax": answer & MASK, "ebx": preset["ebx"] & MASK,
                 "ecx": archive & MASK, "edx": table & MASK,
                 "esi": preset["esi"] & MASK, "edi": preset["edi"] & MASK,
                 "ebp": preset["ebp"] & MASK}

    if mutation == "edx_kept_from_preset":                  # as if EDX survived untouched
        registers["edx"] = preset["edx"] & MASK
    elif mutation == "ecx_zeroed":                          # as if the archive were dropped
        registers["ecx"] = 0
    elif mutation == "registers_dropped":                   # as if the body cleared them
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_zeroed":
        registers["ebx"] = 0
    elif mutation == "esi_clobbered":                       # as if the answer landed there too
        registers["esi"] = answer & MASK
    elif mutation == "edi_clobbered":
        registers["edi"] = (entry_at_c * 0x2C) & MASK
    elif mutation == "ebp_not_restored":                    # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                     # as if the RET cleaned one word less
        esp -= 4
    elif mutation == "esp_long_by_four":                    # as if the RET cleaned one word more
        esp += 4

    return {"base": base & MASK, **registers, "esp": esp}


OBSERVABLES = REGISTERS + ("base", "esp")

MUTATIONS = ("entry_offset_8", "entry_word_not_read", "multiplier_2b", "multiplier_missing",
             "base_at_138", "result_is_entry", "result_is_shifted_index", "edx_kept_from_preset",
             "ecx_zeroed", "registers_dropped", "ebx_zeroed", "esi_clobbered",
             "edi_clobbered", "ebp_not_restored", "esp_short_by_four", "esp_long_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases with their seeded words then random ones and compare against
    the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
    cases = list(FIXED)                                     # the fixed cases keep their order
    while len(cases) < max(count, 8):
        cases.append((rng.getrandbits(4), rng.getrandbits(32), rng.getrandbits(32),
                      rng.getrandbits(32), rng.getrandbits(32)))
    for case_index in range(max(count, 8)):
        slot, entry_at_c, entry_at_8, base, base_at_138 = cases[case_index]
        preset = presets[case_index]
        words = (entry_at_c, entry_at_8, base, base_at_138)
        archive, table = rig.arm(slot, words)
        got = rig.run(preset, slot, archive)
        got["base"] = rig.machine.r32(archive + BASE)
        want = model(preset, slot, words, table, archive, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} slot={slot} "
                    f"entry=0x{entry_at_c:08x} base=0x{base:08x} {key}: {difference}")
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
    fixed = len(FIXED)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"the base plus 0x2c times the slot's entry word", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()
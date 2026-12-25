# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00547f50 of game.exe 1.14d, the nineteen-byte query that answers a
player's waypoint record for one difficulty, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python player_waypoint_data.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00547f50

`FUN_00547f50` (`0x547f50..0x547f63`, 19 bytes, Disasm 0x547f50..0x547f80 on
2026-12-22):

    00547f50  PUSH ESI                            ; 56
    00547f51  PUSH EDX                            ; 52
    00547f52  MOV ESI,ECX                         ; 8b f1
    00547f54  CALL 0x006221a0                     ; e8 47 a2 0d 00   player_data
    00547f59  MOVZX ECX,byte ptr [ESI + 0x6d]     ; 0f b6 4e 6d
    00547f5d  MOV EAX,dword ptr [EAX + ECX*4 + 0x1c] ; 8b 44 88 1c
    00547f61  POP ESI                             ; 5e
    00547f62  RET                                ; c3

then `cc` padding up to 0x547f70. The callee is player_data (names.tsv — "ECX
unit: null asserts 0xfb4, type != 0 asserts 0xfb6 ... else unit +0x14"): its
disassembly on 2026-12-22 shows it takes the pushed word as the unit and answers
its `+0x14`, so the EDX the caller carries in becomes the base. act_hop_landing.py
records "the unit's +0x14 is the player data". The incoming ECX object then
supplies the difficulty: act1-end.md:729 reads "Player waypoint data = pcdata +
0x1c + difficulty(game+0x6d)*4", and this function indexes exactly that — the
byte at ECX+0x6d times four plus 0x1c off the player data. The two pushes and
the pop of ESI balance, and player_data's RET 4 consumes the pushed EDX word as
its argument, so the call leaves the stack where it found it; act_hop_landing.py
hooks it with nstack 0 for the same reason.

The callers per XrefsTo (2026-12-22): 0x5496b8 in FUN_00549570 and 0x584fea in
FUN_00584f60 — act1-end.md:846 titles that one "Travel: FUN_00584f60(ECX = game,
EDX = player, objId, dest)" and its :867 test `bit(FUN_00547f50(player),
idx(dest))` — plus three sites in FUN_00579d60 (the symbol Ghidra carries for
it, d2d_rules_imbue_item): 0x57a6ae, 0x57a733 and 0x57a7b6. None of the three
has a names.tsv row, so they stay described by address; act1-end.md's bitfield
section names the record's helpers FUN_00660e50 (test), FUN_00660ec0 (set) and
FUN_00660e00 (level to index).

The observables of a case: EAX on the way out — the word at the indexed record
slot, whatever the pattern around it holds — the registers with ECX left as the
zero-extended difficulty byte and EDX as the unit passed in, a heap buffer
nothing may touch, the caller's return word at the entry `ESP`, and `ESP` and
`EIP`.

The fixed cases place their record words at several difficulties including 255,
over a per-case pattern with no zero byte, so each wrong-address defect reads a
pattern word instead; random cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the indexed read
(`record_base_is_0x18`, `scale_is_one`, `scale_is_two`, `ignores_difficulty`,
`pcdata_indirection_skipped`), the answer (`final_eax_is_zero`), what it leaves
in the registers (`ecx_keeps_input`, `ebx_is_zero`, `edx_is_zero`,
`esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`) and the stack words
(`entry_word_missing`, `esp_off_by_four_after`, `heap_written`).

`d2d` has no counterpart of this query (not compared).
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

FUNC = 0x547F50
NAME = "player_waypoint_data"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("56528bf1e847a20d000fb64e6d8b44881c5ec3")
UNIT = emu.HEAP                  # the player unit: [unit] = 0, [unit+0x14] = PCDATA
OBJ = emu.HEAP + 0x20            # a first difficulty-object holder
OBJ2 = emu.HEAP + 0xA0           # a second one, for cases that switch objects
PCDATA = emu.HEAP + 0x4C0        # the player data; +0x1c + diff*4 is the record
SCRATCH_AT = emu.HEAP + 0x900    # nothing may touch it
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # a plain RET pops the caller's word
SCRATCH = 0x80
PCDATA_SIZE = 0x420               # covers the record at 0x1c + 255*4


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator; each case writes the difficulty byte into its object,
    refills the player data with a pattern plus one record word, points the unit
    at the data and calls the query with no stack arguments."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(exe)
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        for name, address in (("UNIT", UNIT), ("OBJ", OBJ), ("OBJ2", OBJ2),
                              ("PCDATA", PCDATA)):
            got = machine.alloc({"UNIT": 0x20, "OBJ": 0x80, "OBJ2": 0x420,
                                 "PCDATA": 0x430}[name])
            if got != address:
                raise SystemExit(f"{name} did not land at {address:08x}; the model's memory reads would miss it")
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """Set the state, call the query with no stack arguments, and return
        what it did and left behind."""
        (obj_in, diff_in, answer_in, eax_in, ebx_in, esi_in, edi_in, ebp_in,
         seed) = case
        machine = self.machine
        mu = machine.mu
        machine.w32(UNIT, 0)                      # player_data's type check passes on it
        machine.w32(UNIT + 0x14, PCDATA)
        mu.mem_write(obj_in + 0x6D, bytes([diff_in]))  # the difficulty the query reads back
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        data = bytearray(pattern(PCDATA_SIZE, seed))
        slot = 0x1C + diff_in * 4
        data[slot:slot + 4] = dword(answer_in)
        machine.mu.mem_write(PCDATA, bytes(data))
        machine.call(FUNC, ecx=obj_in, edx=UNIT,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """Difficulties apart including 255, record words that differ from the
    pattern around them, and distinct incoming registers."""
    return [
        (OBJ, 0x00, 0x5A5AA5A5, 0x11000002, 0x12000003, 0x0B000006,
         0x13000007, 0x21000008, 0),
        (OBJ2, 0x01, 0x0C0FFEEE, 0x0C00000A, 0x2200000B, 0x1400000E,
         0xFFFFFFFF, 0x5100000F, 1),              # a second object holder
        (OBJ, 0x02, 0x80000000, 0x15000010, 0x23000011, 0x16000014,
         0x80000000, 0x52000015, 2),
        (OBJ2, 0xFF, 0x0F00AB1D, 0x64000018, 0x44000019, 0x1700001A,
         0x5300001B, 0x2600001C, 3),              # the far end of the byte
    ]


def random_case(rng):
    """A random difficulty on a random object holder and random incoming
    registers; once out of six times a small value where it matters."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    answer = rng.getrandbits(32) or 0x12345678
    return (rng.choice((OBJ, OBJ2)), rng.randrange(256), answer, reg(), reg(),
            reg(), reg(), reg(), rng.getrandbits(8))


def pcdata_view(seed):
    """The per-case pattern the rig fills PCDATA with."""
    return pattern(PCDATA_SIZE, seed)


def slot_value(data, pos):
    """The dword at a position of the patterned player data."""
    if len(data) - pos < 4:
        raise ValueError(f"the record word at +{pos:#x} would run past the block")
    return struct.unpack("<I", data[pos:pos + 4])[0]


def model(case, mutation=None):
    """What the query should do, from the disassembly and the case inputs only:
    answer the record word at pcdata + 0x1c + difficulty*4, leave ECX as the
    difficulty byte."""
    (obj_in, diff_in, answer_in, eax_in, ebx_in, esi_in, edi_in, ebp_in,
     seed) = case
    data = bytearray(pcdata_view(seed))
    slot = 0x1C + diff_in * 4
    data[slot:slot + 4] = dword(answer_in)
    base = 0x1C
    scale = 4
    if mutation == "record_base_is_0x18":
        base = 0x18
    elif mutation == "scale_is_one":
        scale = 1
    elif mutation == "scale_is_two":
        scale = 2
    pos = 0x1C if mutation == "ignores_difficulty" else base + diff_in * scale
    eax = slot_value(data, pos)
    if not mutation and pos != slot:
        raise AssertionError("the model's read position left the written word")
    if mutation == "pcdata_indirection_skipped":
        eax = PCDATA
    elif mutation == "final_eax_is_zero":
        eax = 0
    ecx = diff_in
    if mutation == "ecx_keeps_input":
        ecx = obj_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edx = 0 if mutation == "edx_is_zero" else UNIT
    esi = 0x7A061C if mutation == "esi_not_kept" else esi_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four_after":
        esp -= 4
    return {
        "scratch": scratch,
        "stack": stack,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": esp,
    }


OBSERVABLES = ("scratch", "stack", "eax", "ebx", "ecx", "edx", "esi", "edi",
               "ebp", "esp")

MUTATIONS = ("record_base_is_0x18", "scale_is_one", "scale_is_two",
             "ignores_difficulty", "pcdata_indirection_skipped",
             "final_eax_is_zero", "ecx_keeps_input", "ebx_is_zero",
             "edx_is_zero", "esi_not_kept", "edi_is_zero", "ebp_is_zero_final",
             "entry_word_missing", "esp_off_by_four_after", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("stack", "scratch"):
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
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
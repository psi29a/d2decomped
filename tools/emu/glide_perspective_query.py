# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0050dd30 of game.exe 1.14d, the seventeen-byte perspective query on the
driver record at DAT_0x7c9148, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python glide_perspective_query.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0050dd30

`FUN_0050dd30` (`0x50dd30..0x50dd41`, 17 bytes, Disasm 0x50dd30..0x50dd60 on
2026-12-22):

    0050dd30  MOV EAX,[0x7c9148]           ; a1 48 91 7c 00
    0050dd35  CMP dword ptr [EAX + 0x4],0x0 ; 83 78 04 00
    0050dd39  JZ 0x0050dd3e                ; 74 03
    0050dd3b  MOV EAX,dword ptr [EAX]      ; 8b 00
    0050dd3d  RET                          ; c3
    0050dd3e  XOR EAX,EAX                  ; 31 c0
    0050dd40  RET                          ; c3

then `cc` padding up to 0x50dd50, where the next function starts. The record at
DAT_0x7c9148 is the one Glide's start takes in ECX (video-drivers.md:177 "Start:
ECX to `0x7c9148`", and :369 "the record at `DAT_0x7c9148` (the start's ECX)");
read_link_7c9148 (FUN_0050bf40, names.tsv) reads field +20 through the same
pointer. This query dereferences it unconditionally — a null record would fault —
and answers its `+0` word when the `+4` word is set, else zero; plain RET with no
stack arguments and no registers touched but EAX.

glide-sprite-texture-setup.md:49 already names this "the perspective query":
"in sprite setup ... reads the link pointer at `0x7c9148` and answers its `+0`
when the link's `+4` is set, else 0", and there a nonzero answer makes the s/t
extents span 0..1 instead of `width / tw`-based ranges, with EAX carrying the
answer.

XrefsTo (2026-12-22) lists nine call sites: 0x50a3fe in glide_sprite_texture_setup
(FUN_0050a2d0, names.tsv), 0x50ad2f in glide_unit_cel_draw (FUN_0050acc0,
names.tsv), then 0x50aa6d in FUN_0050a9a0, 0x50a80b in FUN_0050a7b0, 0x50b27c in
FUN_0050b230, 0x50b576 in FUN_0050b500, 0x50cd93 in FUN_0050cd40, 0x50d45a in
FUN_0050d410 and 0x50d4f1 in FUN_0050d4c0 — the seven latter have no names.tsv
rows, so they are described by address.

The observables of a case: EAX (the answer's word), the six other incoming
registers, a heap buffer nothing may touch, DAT_0x7c9148 and the two words of
the fake record afterwards (the function writes no memory), the caller's return
word at the entry `ESP`, and `ESP` and `EIP` on the way out.

The fixed cases cover both paths — the `+4` word set with a value that differs
from it, the `+4` word clear with a value set, the `+4` word set to only its high
byte, a zero value with the flag set, and two high-bit words at once — so each
answer defect differs under at least one case; random cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the flag test
(`flag_test_inverted`, `condition_reads_plus0`, `flag_low_byte_only`), the answer
selection (`answer_always_value`, `answer_always_zero`, `answer_is_flag_word`),
the registers it leaves (`ecx_not_kept`, `ebx_is_zero`, `edx_is_zero`,
`esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`) and the memory and stack
words (`entry_word_missing`, `esp_off_by_four_after`, `heap_written`,
`global_zeroed`, `link_value_zeroed`).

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

FUNC = 0x50DD30
NAME = "glide_perspective_query"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("a148917c008378040074038b00c333c0c3")
GLOBAL = 0x7C9148                # DAT_0x7c9148, the driver record's pointer word
LINK = emu.HEAP                  # the fake record: each fresh Rig allocates it first
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call writes only the return word there
ESP_AFTER_RET = ENTRY_ESP + 4      # a plain RET pops the caller's word
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator; each case points DAT_0x7c9148 at the fake record, seeds its
    two words and refills the sentinel."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        if machine.read(FUNC, len(STOCK)) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.link = machine.alloc(8)
        if self.link != LINK:
            raise SystemExit("the fake record did not land at emu.HEAP; the model's memory reads would miss it")
        self.scratch = machine.alloc(SCRATCH)

    def run(self, case):
        """Set the record and call the function with no stack arguments, then
        return what it did and left behind."""
        (value_in, flag_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
         ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        machine.w32(GLOBAL, LINK)
        machine.w32(LINK, value_in)
        machine.w32(LINK + 4, flag_in)
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "mem": (machine.r32(GLOBAL), machine.r32(LINK), machine.r32(LINK + 4)),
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
    """Both paths with the record's two words apart and distinct incoming
    registers, so each answer defect differs under at least one case."""
    cases = [
        (0x0050DEAD, 0x00000001, 0x11000002, 0x12000003, 0x61000004,
         0x41000005, 0x0B000006, 0x13000007, 0x21000008, 0),   # flag set, value answers
        (0x12345678, 0x00000000, 0x0C00000A, 0x2200000B, 0x6200000C,
         0x4200000D, 0x1400000E, 0x2300000F, 0x51000010, 1),   # flag clear, value set
        (0x00C0FFEE, 0x00000100, 0x15000011, 0x24000012, 0x63000013,
         0x43000014, 0x16000015, 0x25000016, 0x52000017, 2),   # flag only in its high byte
        (0x00000000, 0x00000002, 0x64000018, 0x44000019, 0x1700001A,
         0x80000000, 0x5300001B, 0x2600001C, 0x5400001D, 3),   # zero value, flag set
        (0x80000001, 0x7FFFFFFF, 0x2700001E, 0x5500001F, 0x66000020,
         0x45000021, 0x18000022, 0x9FFFFFFF, 0x56000023, 4),   # two high-bit words
    ]
    return cases


def random_case(rng):
    """A random record and random incoming registers; once out of six times a
    small word where it matters."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.getrandbits(32), rng.getrandbits(32), reg(), reg(), reg(),
            reg(), reg(), reg(), reg(), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the record's +0 when its +4 is set, else zero."""
    (value_in, flag_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
     ebp_in, seed) = case
    answer = value_in if flag_in != 0 else 0
    if mutation == "flag_test_inverted":
        answer = 0 if flag_in != 0 else value_in
    elif mutation == "answer_always_value":
        answer = value_in
    elif mutation == "answer_always_zero":
        answer = 0
    elif mutation == "answer_is_flag_word":
        answer = flag_in
    elif mutation == "condition_reads_plus0":
        answer = value_in if value_in != 0 else 0
    elif mutation == "flag_low_byte_only":
        answer = value_in if (flag_in & 0xFF) != 0 else 0
    eax = answer
    ecx = ecx_in
    if mutation == "ecx_not_kept":
        ecx = 0
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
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
    mem = (LINK, value_in, flag_in)
    if mutation == "global_zeroed":
        mem = (0, value_in, flag_in)
    elif mutation == "link_value_zeroed":
        mem = (LINK, 0, flag_in)
    return {
        "scratch": scratch,
        "stack": stack,
        "mem": mem,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": esp,
    }


OBSERVABLES = ("scratch", "stack", "mem", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("flag_test_inverted", "condition_reads_plus0", "flag_low_byte_only",
             "answer_always_value", "answer_always_zero", "answer_is_flag_word",
             "ecx_not_kept", "ebx_is_zero", "edx_is_zero", "esi_not_kept",
             "edi_is_zero", "ebp_is_zero_final", "entry_word_missing",
             "esp_off_by_four_after", "heap_written", "global_zeroed",
             "link_value_zeroed")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("stack", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "mem":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"mem[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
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
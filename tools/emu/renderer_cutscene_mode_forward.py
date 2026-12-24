# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004f9050 of game.exe 1.14d, the fifteen-byte tail jump that clears the
renderer's cutscene mode slot first, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python renderer_cutscene_mode_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f9050

`FUN_004f9050` (`0x4f9050..0x4f905e`, 15 bytes, `MOV dword [0x7d55b8],0;
JMP 0x4f5d60`, then one `cc` up to 0x4f905f where the next function starts,
Disasm 0x4f9050..0x4f9070 on 2026-12-22):

    004f9050  MOV dword ptr [0x007d55b8],0x0   ; c7 05 b8 55 7d 00 00 00 00 00
    004f905a  JMP 0x004f5d60                   ; e9 01 cd ff ff

`0x4f5d60` is renderer_cutscene_mode (per its names.tsv row): it reads the
renderer interface pointer at [0x7c8cc0] — fatal through FUN_00408090 when null
— then `MOV EAX,[EAX+0x34]; JMP EAX`, a virtual call into the interface
(Disasm 0x4f5d60..0x4f5d92 on 2026-12-22). DAT_007d55b8 is the mode renderer_mode_apply
(FUN_004f9060, renderer-mode-apply.md) stores; this thunk clears it to zero and
hands over with the tail jump, so the interface sees mode 0 when asked for the
cutscene mode.

XrefsTo (2026-12-22) lists four sites: 0x431888 in d2d_cinematic_play
(FUN_00431870, names.tsv — its row says "with video on (FUN_004f9050)"),
0x435272 in FUN_00435230, and 0x483103 plus 0x483241 in FUN_00482ef0; the last
three callers carry no names.tsv row.

The observables of a case: the hook event (the `ESP` offset from this function's
entry `ESP` when renderer_cutscene_mode is entered — zero, the tail jump leaving
it no frame — the return word it carries and DAT_007d55b8 as it stands there,
zero since the store ran first, together with `EAX`, `EBX`, `ECX`, `EDX`, `ESI`,
`EDI`, `EBP`), the four bytes of DAT_007d55b8 after the call (zero whatever it
held), the 4 bytes at the entry `ESP` (the caller's return word, untouched), a
heap buffer nothing may touch, and the registers plus the `ESP` and `EIP` the
function returns to. The fixed cases put the slot's old value on 0, 1, the
unsigned max, 2 and the sign edge with distinct incoming registers; random cases
add colliding values.

`--mutation-check` plants one defect at a time in the model: the jump
(`tail_jump_not_taken`, `target_esp_off_by_four`), the store (`mode_store_skipped`,
`mode_store_is_one`), the words it would carry (`carried_word_is_zero`), the
registers (`eax_clobbered_at_target`, `eax_is_zero`, `esi_not_kept`,
`edi_is_zero`, `edx_is_zero`, `ebx_is_zero`, `ebp_is_zero_final`), what the slot
holds afterwards (`final_slot_keeps_old_value`) and the stack and heap words
(`entry_word_missing`, `esp_off_by_four`, `heap_written`).

`d2d` has the cinematic caller but no counterpart of this thunk (not compared).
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

FUNC = 0x4F9050
NAME = "renderer_cutscene_mode_forward"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("c705b8557d0000000000e901cdffff")
TARGET = 0x4F5D60                # renderer_cutscene_mode: virtual slot +0x34
SLOT = 0x7D55B8                  # the cutscene mode word, cleared before the jump
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # the tail jump's own return pops that word
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with renderer_cutscene_mode hooked; each case re-rolls the
    answer, seeds the mode slot and refills the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(TARGET, self.on_target, 0)
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_target(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("tail", esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(SLOT),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (slot_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        mu.mem_write(SLOT, dword(slot_in))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "slot": machine.r32(SLOT),
            "stack": bytes(machine.read(ENTRY_ESP, 4)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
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
    """The slot's old value on the edges with distinct incoming registers, so
    the cleared store differs under at least one mutant."""
    cases = [
        (0x0B000001, 0x0C000002, 0x20000003, 0x60000004, 0x40000005, 0x10000006,
         0x7FFE0007, 0x51000008, 0x50000009, 0),
        (0x0D00000A, 0x0E00000B, 0x2100000C, 0x6100000D, 0x4100000E, 0x1100000F,
         0xFFFFFFFF, 0x52000010, 0x51000011, 1),
        (0, 0x0F000012, 0x12000013, 0x23000014, 0x64000015, 0x42000016,
         0x13000017, 0x80000000, 0x52000018, 2),              # slot already zero
        (MASK, 0x1F000019, 0x2400001A, 0x6500001B, 0x4300001C, 0x1400001D,
         0x7FFF001E, 0x5300001F, 0x53000020, 3),              # slot on the edges
        (2, 0x25000021, 0x26000022, 0x66000023, 0x44000024, 0x15000025,
         0x80000000, 0x54000026, 0x55000027, 4),              # slot at two
    ]
    return cases


def random_case(rng):
    """A random old slot value and random incoming registers; once out of six
    times a small value where it matters, and an answer that differs."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.choice((0, 1)) if rng.randrange(6) == 0 else rng.getrandbits(32),
            reg(), reg(), reg(), reg(), reg(), reg(), reg(),
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model, never read back from the hook."""
    (slot_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in, answer,
     seed) = case
    jumped = mutation != "tail_jump_not_taken"
    events = []
    if jumped:
        slot_at_target = {
            "mode_store_skipped": slot_in,
            "mode_store_is_one": 1,
        }.get(mutation, 0)
        carried = emu.RET_MAGIC
        if mutation == "carried_word_is_zero":
            carried = 0
        esp_at_target = -4 if mutation == "target_esp_off_by_four" else 0
        events.append(("tail", esp_at_target, carried, slot_at_target,
                       0 if mutation == "eax_clobbered_at_target" else eax_in,
                       ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in))
    slot = 0
    if not jumped or mutation == "final_slot_keeps_old_value":
        slot = slot_in
    eax = answer
    if not jumped:
        eax = eax_in
    elif mutation == "eax_is_zero":
        eax = 0
    esi = 0x7A061C if mutation == "esi_not_kept" else esi_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    stack = dword(emu.RET_MAGIC)
    if mutation == "entry_word_missing":
        stack = b""
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    return {
        "events": tuple(events),
        "slot": slot,
        "stack": stack,
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx_in,
        "edx": edx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": esp,
    }


OBSERVABLES = ("events", "slot", "stack", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("tail_jump_not_taken", "target_esp_off_by_four", "mode_store_skipped",
             "mode_store_is_one", "carried_word_is_zero", "eax_clobbered_at_target",
             "eax_is_zero", "esi_not_kept", "edi_is_zero", "edx_is_zero",
             "ebx_is_zero", "ebp_is_zero_final", "final_slot_keeps_old_value",
             "entry_word_missing", "esp_off_by_four", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("stack", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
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
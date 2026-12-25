# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004ab2f0 of game.exe 1.14d, the seventeen-byte thunk that caches the
nearest palette index to black into DAT_0x7c0c50, against a model written from
its disassembly.

Run: cd tools/emu && .venv/bin/python skilltree_tooltip_colour_index.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004ab2f0

`FUN_004ab2f0` (`0x4ab2f0..0x4ab301`, 17 bytes, Disasm 0x4ab2f0..0x4ab320 on
2026-12-22):

    004ab2f0  PUSH 0x0                   ; 6a 00
    004ab2f2  PUSH 0x0                   ; 6a 00
    004ab2f4  PUSH 0x0                   ; 6a 00
    004ab2f6  CALL 0x004fb180            ; e8 85 fe 04 00
    004ab2fb  MOV byte ptr [0x7c0c50],AL ; a2 50 0c 7c 00
    004ab300  RET                        ; c3

then one `cc` up to 0x4ab310. The callee FUN_004fb180 is the nearest-palette
search automap.md:207 describes — "a nearest-palette search", its arguments (R,
G, B) per automap.md's reading — which reads its three byte parameters off the
stack (Disasm 0x4fb180..0x4fb1a0 on 2026-12-22: MOVZX from [EBP+0xc],
[EBP+0x10] and [EBP+0x8]) and hands them to a table walk at FUN_00605210; its
callers leave no cleanup, so it pops the three words itself. This thunk pushes
three zeros — black — takes the palette index in AL and stores that byte into
DAT_0x7c0c50, which XrefsTo (2026-12-22) shows skilltree_tooltip_draw
(FUN_004ab310, names.tsv) both writing there itself (the same three zeros at
0x4ab325..0x4ab33d) and reading back at 0x4ab47c for its tooltip box.

XrefsTo (2026-12-22) lists two sites: 0x4547f2 in d2d_loading_screen_end
(FUN_004547b0, names.tsv — one of "the colour setups" it runs at the end of a
loading screen) and 0x45213f in ui_colours_init (FUN_00452130, names.tsv), so
the tooltip colour index is (re)set to black's palette entry when the UI colours
are initialised and again whenever a loading screen ends.

The observables of a case: the hook event at FUN_004fb180 — the `ESP` offset
from this function's entry `ESP`, which is -16 (three pushes plus the call's own
return word), that return word (0x4ab2fb) and the three argument words, all
zero — the byte at DAT_0x7c0c50 after the store, a heap buffer nothing may
touch, the caller's return word at the entry `ESP`, and the registers plus
`ESP` and `EIP` on the way out. The search has the last word in EAX, so the
stored byte is the case's answer's low byte.

The fixed cases seed DAT_0x7c0c50 with old bytes and answers whose low bytes
differ from them, so a wrong store differs under at least one mutant; random
cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the call
(`target_not_called`, `esp_off_by_four_at_target`, `ret_word_clobbered`,
`argument_word_is_one`), the store (`slot_keeps_old_value`,
`slot_takes_high_byte`, `final_eax_is_zero`), the registers it leaves
(`ecx_not_kept`, `ebx_is_zero`, `edx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`) and the stack and heap words (`entry_word_missing`,
`esp_off_by_four_after`, `heap_written`).

`d2d` has no counterpart of this thunk (not compared).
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

FUNC = 0x4AB2F0
NAME = "skilltree_tooltip_colour_index"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("6a006a006a00e885fe0400a2500c7c00c3")
TARGET = 0x4FB180                # the nearest-palette search (R, G, B)
SLOT = 0x7C0C50                  # DAT_0x7c0c50, the tooltip colour byte
RET_WORD = FUNC + 0xB            # the call's return word: the MOV at 0x4ab2fb
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # the search pops its three words, RET pops the caller's
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with FUN_004fb180 hooked; each case re-rolls the answer,
    seeds the colour byte and refills the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(TARGET, self.on_target, 3)    # the search pops its three word args
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_target(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("search", esp - ENTRY_ESP, machine.r32(esp),
                         machine.r32(esp + 4), machine.r32(esp + 8),
                         machine.r32(esp + 12)),)
        return self.answer

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (slot_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
         answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer, ()
        mu.mem_write(SLOT, bytes([slot_in & 0xFF]))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "slot": bytes(machine.read(SLOT, 1)),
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
    """The old colour byte and the answer's low byte apart, with distinct
    incoming registers, so the store differs under at least one mutant."""
    cases = [
        (0x1A, 0x11000002, 0x12000003, 0x61000004, 0x41000005, 0x0B000006,
         0x13000007, 0x21000008, 0x500000C9, 0),
        (0xC9, 0x0C00000A, 0x2200000B, 0x6200000C, 0x4200000D, 0x1400000E,
         0xFFFFFFFF, 0x5100000F, 0x1A0000FF, 1),
        (0, 0x15000010, 0x23000011, 0x63000012, 0x43000013, 0x16000014,
         0x80000000, 0x52000015, 0x00000000, 2),      # old byte already the answer
        (MASK, 0x1F000016, 0x24000017, 0x65000018, 0x44000019, 0x1700001A,
         0x7FFE001B, 0x5300001C, 0x0F000AB1, 3),      # answer with a high byte
        (2, 0x2500001D, 0x2600001E, 0x6600001F, 0x45000020, 0x18000021,
         0x80000000, 0x54000022, 0x55000023, 4),      # answer's low byte two
    ]
    return cases


def random_case(rng):
    """A random old byte and random incoming registers; once out of six times
    a small value where it matters, and an answer that differs."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.getrandbits(8), reg(), reg(), reg(), reg(), reg(), reg(),
            reg(), 0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the search's answer's low byte lands in DAT_0x7c0c50."""
    (slot_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in, ebp_in,
     answer, seed) = case
    events = []
    if mutation != "target_not_called":
        esp_at_target = -16
        if mutation == "esp_off_by_four_at_target":
            esp_at_target = -12
        ret_word = RET_WORD
        if mutation == "ret_word_clobbered":
            ret_word = 0
        words = (0, 0, 0)
        if mutation == "argument_word_is_one":
            words = (1, 0, 0)
        events.append(("search", esp_at_target, ret_word, *words))
    stored = answer & 0xFF
    if mutation == "slot_keeps_old_value":
        stored = slot_in
    elif mutation == "slot_takes_high_byte":
        stored = (answer >> 8) & 0xFF
    eax = answer
    if not events:
        eax = eax_in
    elif mutation == "final_eax_is_zero":
        eax = 0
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
    return {
        "events": tuple(events),
        "slot": bytes([stored]),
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


OBSERVABLES = ("events", "slot", "scratch", "stack", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("target_not_called", "esp_off_by_four_at_target",
             "ret_word_clobbered", "argument_word_is_one", "slot_keeps_old_value",
             "slot_takes_high_byte", "final_eax_is_zero", "ecx_not_kept",
             "ebx_is_zero", "edx_is_zero", "esi_not_kept", "edi_is_zero",
             "ebp_is_zero_final", "entry_word_missing", "esp_off_by_four_after",
             "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("stack", "scratch", "slot"):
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
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043f850 of game.exe 1.14d, the eighteen-byte MCP 0x13 cancel send that
the CANCEL path and create_game_activate call, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python mcp_cancel_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043f850

`FUN_0043f850` (`0x43f850..0x43f861`, 18 bytes, Disasm 0x43f850..0x43f880 on
2026-12-22):

    0043f850  CALL 0x0044aa80                ; e8 2b b2 00 00
    0043f855  PUSH 0x0                       ; 6a 00
    0043f857  CALL 0x00449e50                ; e8 f4 a5 00 00
    0043f85c  MOV EAX,0x1                    ; b8 01 00 00 00
    0043f861  RET                            ; c3

then `cc` padding up to 0x43f870. The callee FUN_0044aa80 (Disasm
0x44aa80..0x44aaa4 on 2026-12-22) publishes a zero as the result word under
FUN_00449bf0 (publish_arg_79929c, names.tsv), stores a single byte 0x13 in its
frame and hands that byte, length 1 and the object at DAT_0x798fb4 — the realm
connection realm_peer_name and mcp_poll_dispatch describe — to FUN_006bc8a0;
chatdlg.md:332 names it "MCP 0x13" there. The second callee FUN_00449e50 is
set_798f7c (names.tsv — "Stores its stack argument in DAT_00798f7c (RET 4), the
create queue flag; FUN_0043f850 ... pass[es] 0"); the wrapper's PUSH 0 is that
word, so the create queue flag clears. The function answers a fixed 1 with no
registers touched but EAX and no stack arguments.

chatdlg.md:288 reads "CANCEL (`0x4438c0`) sends MCP 0x13 (`FUN_0043f850`)" —
Disasm 0x4438c0..0x4438d0 on 2026-12-22 confirms the CALL at 0x4438c5 — and
XrefsTo (2026-12-22) lists the other site: 0x445a4d in create_game_activate
(FUN_004456d0, names.tsv), matching chatdlg.md:332's caller column.

The observables of a case: the hook event at FUN_0044aa80 — the `ESP` offset
from this function's entry `ESP`, which is -4 (the call's own return word), and
that return word (0x43f855) — the dword at DAT_0x798f7c after the call (the
real set_798f7c stores the pushed zero there), EAX on the way out (the fixed 1,
whatever the send answered), the other incoming registers, a heap buffer nothing
may touch, the caller's return word at the entry `ESP`, and `ESP` and `EIP`.

The fixed cases seed DAT_0x798f7c with old values and give the send answers
other than 1 or zero, so the flag clear and the fixed answer differ under at
least one mutant; random cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the send call
(`send_not_called`, `esp_off_by_four_at_send`, `ret_word_clobbered`), the answer
(`final_eax_is_zero`, `eax_keeps_send_answer`), the flag store (`flag_keeps_old_value`,
`store_arg_is_one`), the registers it leaves (`ebx_is_zero`, `ecx_not_kept`,
`edx_is_zero`, `esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`) and the stack
and heap words (`entry_word_missing`, `esp_off_by_four_after`, `heap_written`).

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

FUNC = 0x43F850
NAME = "mcp_cancel_send"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("e82bb200006a00e8f4a50000b801000000c3")
SEND = 0x44AA80                   # the MCP 0x13 sender; pops no stack args
STORE = 0x449E50                  # set_798f7c, runs for real: flag word below
FLAG = 0x798F7C                   # DAT_0x798f7c, the create queue flag
RET_WORD = FUNC + 5               # the send call's return word: 0x43f855
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes only the return word
ESP_AFTER_RET = ENTRY_ESP + 4      # a plain RET pops the caller's word
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with FUN_0044aa80 hooked and set_798f7c running for real;
    each case re-seeds the flag word and refills the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = machine = emu.Emu(exe)
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(SEND, self.on_send, 0)       # the sender pops no stack args
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 1

    def on_send(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("send", esp - ENTRY_ESP, machine.r32(esp)),)
        return self.answer

    def run(self, case):
        """Set the state, call the function with no stack arguments, and return
        what it did and left behind."""
        (flag_in, answer_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
         ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer, self.events = answer_in, ()
        machine.w32(FLAG, flag_in)
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "flag": machine.r32(FLAG),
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
    """Old flag words apart from the zero the store writes, and send answers
    other than 1 or zero, so the answer defects differ under at least one
    case."""
    cases = [
        (0x1234ABCD, 5, 0x11000002, 0x12000003, 0x61000004, 0x41000005,
         0x0B000006, 0x13000007, 0x21000008, 0),
        (0x00000001, 0, 0x0C00000A, 0x2200000B, 0x6200000C, 0x4200000D,
         0x1400000E, 0xFFFFFFFF, 0x5100000F, 1),
        (0x7FFFFFFF, 2, 0x15000010, 0x23000011, 0x63000012, 0x43000013,
         0x16000014, 0x80000000, 0x52000015, 2),
    ]
    return cases


def random_case(rng):
    """A random old flag word and random incoming registers; once out of six
    times a small value where it matters."""
    def reg():
        if rng.randrange(6) == 0:
            return rng.choice((0, 1, 0x7FFFFFFF, 0x80000000))
        return rng.getrandbits(32)
    return (rng.getrandbits(32), rng.getrandbits(32), reg(), reg(), reg(),
            reg(), reg(), reg(), reg(), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: send, clear the flag to zero, answer 1."""
    (flag_in, answer_in, eax_in, ebx_in, ecx_in, edx_in, esi_in, edi_in,
     ebp_in, seed) = case
    events = []
    if mutation != "send_not_called":
        esp_at_send = -4
        if mutation == "esp_off_by_four_at_send":
            esp_at_send = -8
        ret_word = RET_WORD
        if mutation == "ret_word_clobbered":
            ret_word = 0
        events.append(("send", esp_at_send, ret_word))
    eax = 1
    if not events:
        eax = answer_in
    elif mutation == "final_eax_is_zero":
        eax = 0
    elif mutation == "eax_keeps_send_answer":
        eax = answer_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    ecx = 0 if mutation == "ecx_not_kept" else ecx_in
    edx = 0 if mutation == "edx_is_zero" else edx_in
    esi = 0x7A061C if mutation == "esi_not_kept" else esi_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    ebp = 0 if mutation == "ebp_is_zero_final" else ebp_in
    flag = 0
    if mutation == "flag_keeps_old_value":
        flag = flag_in
    elif mutation == "store_arg_is_one":
        flag = 1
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
        "flag": flag,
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


OBSERVABLES = ("events", "flag", "scratch", "stack", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("send_not_called", "esp_off_by_four_at_send", "ret_word_clobbered",
             "final_eax_is_zero", "eax_keeps_send_answer", "flag_keeps_old_value",
             "store_arg_is_one", "ebx_is_zero", "ecx_not_kept", "edx_is_zero",
             "esi_not_kept", "edi_is_zero", "ebp_is_zero_final",
             "entry_word_missing", "esp_off_by_four_after", "heap_written")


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
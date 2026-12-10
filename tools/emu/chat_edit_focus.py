# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043d990 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chat_edit_focus.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043d990

`FUN_0043d990` (`0x43d990..0x43d9a0`, 16 bytes, 6 instructions) has no frame and
takes no argument; it hands the chat edit box the focus when that control exists
(the bytes from `DumpBytes 0x43d990 0x43d9a0`, 2026-12-08):

    0043d990  MOV EAX,[0x0077bd94]      ; a1 94 bd 77 00  DAT_0077bd94, the chat edit box
    0043d995  TEST EAX,EAX              ; 85 c0
    0043d997  JZ 0x0043d99f             ; 74 06
    0043d999  PUSH EAX                  ; 50
    0043d99a  CALL 0x004f91c0           ; e8 21 b8 0b 00  focus_control_set
    0043d99f  RET                       ; c3

`DAT_0077bd94` is the chat edit box control (chatdlg.md:70 and :342 read its text
with `FUN_004fdd90`). The callee `FUN_004f91c0` is `focus_control_set`
(unnamed-frontier.md:187): it stores its argument in the focused control
`DAT_007d55c8` and ends with `RET 0x4` (read at 0x4f91e7 and 0x4f91f8), so the
hook takes 1 stack word and the caller cleans nothing. The slot itself is not
cleared here, and the value the function gives back is the callee's answer, or 0
when there was no control to focus.

XrefsTo (2026-12-08): 3 call sites, `FUN_00445c70` at 0x445dd1 (a `CALL`, then
more code) and the tail jumps of `FUN_00443220` at 0x443357 and `FUN_00443e10` at
0x443ee8, both reached after `FUN_004fa450` on `DAT_0077b080`.

The observables of a case: the hook events (the argument the callee receives, the
ESP the call left, the return address the `CALL` pushed, `ECX` and `EDX`), the
edit box dword after the call, the 0x30 bytes watched around it, `EAX`, `EBX`,
`ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP after the `RET`, `EIP == emu.RET_MAGIC`
and the 0x40-byte stack region under the entry ESP, which keeps `RET_MAGIC` at the
entry word plus the pushed control and the call site when the call ran. A heap
buffer keeps its pattern. The fixed cases are the zero slot and the six
nonzero edges (1, 0x7fffffff, 0x80000000, 0xffffffff, a control-shaped pointer,
an arbitrary dword); the random cases take the nonzero arm four times out of five.

`--mutation-check` plants one defect at a time in the model: the zero test
(`zero_test_inverted`, `zero_test_dropped`), the argument
(`pushed_value_is_ecx`, `sibling_address_pushed`), the stack words the call leaves
(`push_word_missing`, `call_word_missing`, `call_site_is_sibling`), the memory it
leaves behind (`edit_box_cleared`, `edit_box_neighbour_written`, `heap_written`),
the answer (`eax_is_zero`, `eax_is_pointer`, `answer_is_ecx`) and the registers
and ESP it leaves (`esi_not_kept`, `esp_off_by_four`). The function has one
callee, so the decoy for a wrong answer is `eax_is_pointer`, the control value in
place of the callee's.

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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43D990
FOCUS = 0x4F91C0                 # focus_control_set: RET 0x4 at 0x4f91e7 / 0x4f91f8
FOCUS_STACK = 1
EDIT_BOX = 0x77BD94              # the chat edit box control handle
NEIGHBOUR = 0x77BD98             # the dword next door: a write there is a wrong address
WATCH_AT, WATCH = 0x77BD80, 0x30
OFFSET = EDIT_BOX - WATCH_AT
SCRATCH = 0x80
STOCK = bytes.fromhex("a194bd770085c0740650e821b80b00c3")
SITE = 0x43D99F                  # the JZ target, past the CALL
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4          # emu.call pushes RET_MAGIC and no argument
ESP_AFTER_RET = SP_INIT          # the plain RET over the return word pops it
BELOW, FRAME = 0x20, 0x40        # the watched stack region under the entry ESP
OFF_RET, OFF_PUSH, OFF_CALL = BELOW, BELOW - 4, BELOW - 8
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def word(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with focus_control_set hooked; each case re-rolls the answer
    that hook gives and refills the watched regions."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(FOCUS, self.on_focus, FOCUS_STACK)
        self.scratch = self.machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_focus(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.arg(0), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)),)
        return self.answer

    def run(self, case):
        """(edit_in, ecx, edx, ebx, esi, edi, ebp, answer, seed): set the edit
        box and the sentinels, call FUN_0043d990, return what it did."""
        edit_in, ecx_in, edx_in, ebx_in, esi_in, edi_in, ebp_in, answer, seed = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = (), answer
        image = bytearray(pattern(WATCH, seed & 0x7F))
        image[OFFSET:OFFSET + 4] = word(edit_in)
        machine.mu.mem_write(WATCH_AT, bytes(image))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 2) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"eax": edit_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "edit_box": machine.r32(EDIT_BOX),
            "watch": bytes(machine.read(WATCH_AT, WATCH)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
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
    """(edit_in, ecx, edx, ebx, esi, edi, ebp, answer, seed): the zero slot, then
    the smallest nonzero control, the three sign edges, a control-shaped pointer
    and an arbitrary dword. The entry registers and the answers stay clear of the
    edit box values, so a wrong argument or a wrong answer differs."""
    edits = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x00800000, 0x12345678)
    return [(edit, 0x40000000 + index, 0x50000000 + index, 0x20000000 + index,
             0x60000000 + index, 0x30000000 + index, 0x7FFE0000 + index,
             0x10000000 + index * 16 + 3, index)
            for index, edit in enumerate(edits)]


def random_case(rng):
    """The nonzero arm four times out of five, the zero slot once, and a boundary
    value now and then."""
    roll = rng.randrange(5)
    if roll == 0:
        edit = 0
    elif roll == 4:
        edit = rng.choice((1, 0x7FFFFFFF, 0x80000000, MASK))
    else:
        edit = rng.getrandbits(32)
    return (edit, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(8))


def watch_image(edit_in, seed, left, written=None):
    """The watched region as the call should leave it: the pattern with the edit
    box dword as `left`, or the pattern with one word changed at `written`."""
    data = bytearray(pattern(WATCH, seed & 0x7F))
    data[OFFSET:OFFSET + 4] = word(left)
    if written is not None:
        offset = written - WATCH_AT
        data[offset:offset + 4] = word(MASK)
    return bytes(data)


def frame_image(called, edit_in, seed, drop=(), site=SITE):
    """The stack region as the call should leave it: the pattern before the call
    with RET_MAGIC at the entry word and, when the call ran, the control pushed
    and the return address of the CALL."""
    data = bytearray(pattern(FRAME, (seed + 2) & 0x7F))
    writes = [(OFF_RET, emu.RET_MAGIC)]
    if called:
        writes += [(OFF_PUSH, edit_in), (OFF_CALL, site)]
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = word(value)
    return bytes(data)


def model(case, mutation=None):
    """What FUN_0043d990 should do, from the disassembly and the case inputs only:
    the callee's answer is an input of the model, not a value read back from the
    hook log."""
    edit_in, ecx_in, edx_in, ebx_in, esi_in, edi_in, ebp_in, answer, seed = case
    if mutation == "zero_test_inverted":
        called = edit_in == 0
    elif mutation == "zero_test_dropped":
        called = True
    else:
        called = edit_in != 0
    argument = edit_in
    if mutation == "pushed_value_is_ecx":
        argument = ecx_in
    elif mutation == "sibling_address_pushed":
        argument = (edit_in + 4) & MASK
    events = ((argument, -8, SITE, ecx_in, edx_in),) if called else ()
    left = edit_in
    if mutation == "edit_box_cleared":
        left = 0
    watch = watch_image(edit_in, seed, left)
    if mutation == "edit_box_neighbour_written":
        watch = watch_image(edit_in, seed, left, written=NEIGHBOUR)
    frame = frame_image(called, edit_in, seed)
    if mutation == "push_word_missing":
        frame = frame_image(called, edit_in, seed, drop=(OFF_PUSH,))
    elif mutation == "call_word_missing":
        frame = frame_image(called, edit_in, seed, drop=(OFF_CALL,))
    elif mutation == "call_site_is_sibling":
        frame = frame_image(called, edit_in, seed, site=SITE - 6)   # the PUSH EAX word
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    eax = answer if called else 0            # EAX keeps the loaded control when no call ran
    if mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_pointer":
        eax = edit_in
    elif mutation == "answer_is_ecx":
        eax = ecx_in
    return {
        "events": events,
        "edit_box": left,
        "watch": watch,
        "frame": frame,
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx_in,
        "ecx": ecx_in,
        "edx": edx_in,
        "esi": 0x77BD98 if mutation == "esi_not_kept" else esi_in,
        "edi": edi_in,
        "ebp": ebp_in,
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


MUTATIONS = ("zero_test_inverted", "zero_test_dropped", "pushed_value_is_ecx",
             "sibling_address_pushed", "push_word_missing", "call_word_missing",
             "call_site_is_sibling", "edit_box_cleared",
             "edit_box_neighbour_written", "heap_written", "eax_is_zero",
             "eax_is_pointer", "answer_is_ecx", "esi_not_kept", "esp_off_by_four")

OBSERVABLES = ("events", "edit_box", "watch", "frame", "scratch", "eax", "ebx",
               "ecx", "edx", "esi", "edi", "ebp", "esp")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("watch", "frame", "scratch"):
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
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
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
    rig = Rig(str(exe))
    if bytes(rig.machine.read(FUNC, len(STOCK))) != STOCK:
        raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} chat_edit_focus "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()

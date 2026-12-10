# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0043d9b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chat_request_id_callback.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043d9b0

`FUN_0043d9b0` (`0x43d9b0..0x43d9df`, 47 bytes) has an EBP frame and one stack
argument; it takes the next request id and then calls the chat dialog callback
(the bytes from `DumpBytes 0x43d9b0 0x43d9df`, 2026-12-08):

    0043d9b0  PUSH EBP                       ; 55
    0043d9b1  MOV EBP,ESP                    ; 8b ec
    0043d9b3  MOV AX,[0x0070cd60]            ; 66 a1 ...   the request id word
    0043d9b9  LEA ESP,[ESP]                  ; 8d a4 24 00000000   the stack probe
    0043d9c0  ADD AX,0x1                     ; 66 05 01 00
    0043d9c4  JZ 0x0043d9c0                  ; 74 fa       a 0 result goes back to the ADD
    0043d9c6  MOV [0x0070cd60],AX            ; 66 a3 ...   a word store
    0043d9cc  MOV EAX,[EBP+0x8]              ; 8b 45 08    the caller's argument
    0043d9cf  PUSH EAX                       ; 50
    0043d9d0  CALL dword ptr [0x0077bda4]    ; ff 15 ...   the chat dialog callback
    0043d9d6  MOV EAX,0x1                    ; b8 01 00 00 00
    0043d9db  POP EBP                        ; 5d
    0043d9dc  RET 0x4                        ; c2 04 00    the argument, cleaned here

`DAT_0070cd60` is the next request id, which chatdlg.md:169 reads as skipping 0;
the `JZ` at 0x43d9c4 sends a zero result back to the `ADD`, so a stored 0xffff
gives 1 and 0xfffe gives 0xffff. The store is a word (`66 a3`), so the word at
0x70cd62 keeps its value. `DAT_0077bda4` is the chat dialog callback (set by
`FUN_0043f930`, chatdlg.md:301); `FUN_0043eb10` at 0x43eb10 makes the same call
from the same frame shape (`PUSH EBP`, `PUSH` the argument, `CALL`, `MOV EAX,1`,
`POP EBP`, `RET 0x4`), and its `POP EBP` only lands on the saved EBP when the
callback pops its own word, so the callback takes 1 stack word and cleans it
(`RET 4`). The answer of the callback is dropped: the function gives back 1.

XrefsTo (2026-12-08) lists no call site for `FUN_0043d9b0`.

The observables of a case: the callback events (the argument it receives, the ESP
the call left, the return address it pushed, `ECX`, `EDX`, `EBP`), the request id
word and the word after it, the callback pointer, the 0x20 bytes watched around
the id, the 0x40-byte stack region under the entry ESP (`RET_MAGIC`, the saved
`EBP`, the pushed argument and the call site), a heap pattern, `EAX` (1), `EBX`,
`ECX`, `EDX`, `ESI`, `EDI`, the restored `EBP`, the ESP the `RET 0x4` leaves and
`EIP == emu.RET_MAGIC`. The callback stub answers a fresh random value per case
and that value is an input of the model, so a kept answer differs from the 1 the
function returns. The fixed cases are the request ids 0, 1, 0x7fff, 0x8000, 0xfffe
and 0xffff, the last two on either side of the wrap the `JZ` loops over.

`--mutation-check` plants one defect at a time in the model: the id
(`counter_not_stored`, `wrap_stored_as_zero`, `counter_store_is_a_dword`,
`counter_neighbour_written`), the call (`callback_skipped`, `argument_is_entry_eax`,
`callback_pointer_cleared`), the answer (`callback_answer_kept`, `eax_is_zero`),
the stack words (`pushed_argument_missing`, `saved_ebp_missing`, `call_word_missing`,
`call_site_is_sibling`) and the registers, the ESP and the memory it leaves
(`ebp_not_restored`, `esi_not_kept`, `esp_off_by_four`, `heap_written`).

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
FUNC = 0x43D9B0
COUNTER = 0x70CD60                # the next request id, a word that skips 0
NEIGHBOUR = 0x70CD62              # the word after it: only the id word may change
CALLBACK = 0x77BDA4               # the chat dialog callback pointer
CALLBACK_STACK = 1                # the callback pops its own argument (RET 4)
STOCK = bytes.fromhex("558bec66a160cd70008da424000000006605010074fa66a360cd"
                      "70008b450850ff15a4bd7700b8010000005dc20400")
SITE = 0x43D9D6                   # past the CALL, where the callback returns
WATCH_AT, WATCH = 0x70CD50, 0x20
OFFSET = COUNTER - WATCH_AT
SCRATCH = 0x80
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8           # emu.call pushes RET_MAGIC and the one argument
ESP_AFTER_RET = SP_INIT           # the RET 0x4 over the return word and the argument
BELOW, FRAME = 0x20, 0x40        # the watched stack region under the entry ESP
OFF_RET, OFF_EBP, OFF_ARG, OFF_CALL = BELOW, BELOW - 4, BELOW - 8, BELOW - 12
OFF_ARG_SLOT = BELOW + 4          # the argument emu.call pushes above the entry ESP
MASK = 0xFFFFFFFF
WORD_MASK = 0xFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def half(value):
    return struct.pack("<H", value & WORD_MASK)


class Rig:
    """One emulator: `DAT_0077bda4` is set to a stub slot that answers a fresh
    value per case and pops its argument; each case refills the watched regions."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.callback_at = emu.STUB + 16 * (len(machine.slots) + 1)
        if self.callback_at >= emu.RET_MAGIC:
            raise SystemExit("no stub slot left for the callback")
        machine.slots[self.callback_at] = ("callback", self.on_callback)
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_callback(self, machine):
        """The stub slot: log what the callback receives, then answer and pop its
        argument the way the real callee does."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.arg(0), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer, CALLBACK_STACK

    def run(self, case):
        """(counter, neighbour, argument, answer, ecx, edx, ebx, esi, edi, ebp,
        seed): set the id, the callback pointer and the sentinels, call
        FUN_0043d9b0 and return what it did and left behind."""
        counter, neighbour, argument, answer = case[:4]
        ecx_in, edx_in, ebx_in, esi_in, edi_in, ebp_in, seed = case[4:]
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = (), answer
        image = bytearray(pattern(WATCH, seed & 0x7F))
        image[OFFSET:OFFSET + 2] = half(counter)
        image[OFFSET + 2:OFFSET + 4] = half(neighbour)
        machine.mu.mem_write(WATCH_AT, bytes(image))
        machine.w32(CALLBACK, self.callback_at)
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 2) & 0x7F))
        machine.call(FUNC, argument, ecx=ecx_in, edx=edx_in,
                     regs={"eax": counter, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "counter": machine.r16(COUNTER),
            "neighbour": machine.r16(NEIGHBOUR),
            "callback": machine.r32(CALLBACK),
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
    """(counter, neighbour, argument, answer, ecx, edx, ebx, esi, edi, ebp, seed):
    the request ids that reach each side of the wrap test, with an argument on the
    sign edges. The answer is never 1, so the 1 the function returns differs."""
    counters = (0, 1, 0x7FFF, 0x8000, 0xFFFE, 0xFFFF)
    arguments = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x12345678)
    return [(counter, 0x2000 + index, arguments[index], 0x30000000 + index * 16 + 5,
             0x40000000 + index, 0x50000000 + index, 0x20000000 + index,
             0x60000000 + index, 0x70000000 + index, 0x7FFE0000 + index, index)
            for index, counter in enumerate(counters)]


def random_case(rng):
    """The wrap values now and then, an arbitrary id most of the time, and an
    answer that is not 1."""
    counter = rng.choice((0, 0xFFFF, 0xFFFE, rng.randrange(0x10000)))
    answer = rng.getrandbits(32)
    while answer == 1:
        answer = rng.getrandbits(32)
    return (counter, rng.randrange(0x10000), rng.getrandbits(32), answer,
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0x7FFE1234, rng.getrandbits(32)]), rng.getrandbits(8))


def watch_image(counter, neighbour, seed, left=None):
    """The watched region as the call should leave it: the pattern with the id
    word and the word after it."""
    data = bytearray(pattern(WATCH, seed & 0x7F))
    keep = counter if left is None else left
    data[OFFSET:OFFSET + 2] = half(keep)
    data[OFFSET + 2:OFFSET + 4] = half(neighbour)
    return bytes(data)


def frame_image(ebp_in, argument, seed, drop=(), site=SITE):
    """The stack region as the call should leave it: the pattern before the call
    with the word emu.call leaves above the entry ESP (the argument), RET_MAGIC at
    the entry word, the saved EBP, the pushed argument and the return address of
    the CALL."""
    data = bytearray(pattern(FRAME, (seed + 2) & 0x7F))
    writes = [(OFF_RET, emu.RET_MAGIC), (OFF_EBP, ebp_in), (OFF_ARG_SLOT, argument),
              (OFF_ARG, argument), (OFF_CALL, site)]
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(value)
    return bytes(data)


def model(case, callback_at, mutation=None):
    """What FUN_0043d9b0 should do, from the disassembly and the case inputs only:
    the callback answer is an input of the model, never a value read back from the
    stub log."""
    counter, neighbour, argument, answer = case[:4]
    ecx_in, edx_in, ebx_in, esi_in, edi_in, ebp_in, seed = case[4:]
    left = (counter + 1) & WORD_MASK
    if left == 0:                        # the JZ at 0x43d9c4 adds again: 0 is skipped
        left = 1
    if mutation == "counter_not_stored":
        left = counter
    elif mutation == "wrap_stored_as_zero":
        left = 0 if counter == 0xFFFF else left
    events = ((argument, -12, SITE, ecx_in, edx_in, ENTRY_ESP - 4),)
    if mutation == "callback_skipped":
        events = ()
    elif mutation == "argument_is_entry_eax":
        events = ((counter, -12, SITE, ecx_in, edx_in, ENTRY_ESP - 4),)
    if mutation == "counter_neighbour_written":
        neighbour = (neighbour + 1) & WORD_MASK     # a write landed on the word after the id
    watch = watch_image(counter, neighbour, seed, left=left)
    if mutation == "counter_store_is_a_dword":
        data = bytearray(watch_image(counter, neighbour, seed))
        data[OFFSET:OFFSET + 4] = dword(left)       # a dword store would clear 0x70cd62
        watch = bytes(data)
    frame = frame_image(ebp_in, argument, seed)
    if mutation == "pushed_argument_missing":
        frame = frame_image(ebp_in, argument, seed, drop=(OFF_ARG,))
    elif mutation == "saved_ebp_missing":
        frame = frame_image(ebp_in, argument, seed, drop=(OFF_EBP,))
    elif mutation == "call_word_missing":
        frame = frame_image(ebp_in, argument, seed, drop=(OFF_CALL,))
    elif mutation == "call_site_is_sibling":
        frame = frame_image(ebp_in, argument, seed, site=SITE - 7)   # the PUSH EAX word
    eax = 1
    if mutation == "callback_answer_kept":
        eax = answer
    elif mutation == "eax_is_zero":
        eax = 0
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    return {
        "events": events,
        "counter": left,
        "neighbour": neighbour,
        "callback": 0 if mutation == "callback_pointer_cleared" else callback_at,
        "watch": watch,
        "frame": frame,
        "scratch": scratch,
        "eax": eax,
        "ebx": ebx_in,
        "ecx": ecx_in,
        "edx": edx_in,
        "esi": 0x70CD60 if mutation == "esi_not_kept" else esi_in,
        "edi": edi_in,
        "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "counter", "neighbour", "callback", "watch", "frame",
               "scratch", "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("counter_not_stored", "wrap_stored_as_zero", "counter_store_is_a_dword",
             "counter_neighbour_written", "callback_skipped", "argument_is_entry_eax",
             "callback_pointer_cleared", "callback_answer_kept", "eax_is_zero",
             "pushed_argument_missing", "saved_ebp_missing", "call_word_missing",
             "call_site_is_sibling", "ebp_not_restored", "esi_not_kept",
             "esp_off_by_four", "heap_written")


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
        want = model(case, rig.callback_at, mutation)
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} chat_request_id_callback "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()

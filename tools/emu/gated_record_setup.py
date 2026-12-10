# SPDX-License-Identifier: GPL-3.0-or-later
"""The gated record setup twins of game.exe 1.14d, against a model from their disassembly.

Run: cd tools/emu && .venv/bin/python gated_record_setup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044c470
# gaps-runs: FUN_0044c4a0

`FUN_0044c470` (`0x44c470..0x44c49c`, 44 bytes) has an EBP frame and one stack
argument, a record pointer (the bytes from `DumpBytes 0x44c470 0x44c49c`,
2026-12-08):

    0044c470  PUSH EBP                       ; 55
    0044c471  MOV EBP,ESP                    ; 8b ec
    0044c473  CMP dword ptr [0x007a061c],0x0 ; 83 3d 1c 06 7a 00 00
    0044c47a  JZ 0x0044c498                  ; 74 1c
    0044c47c  CALL 0x00469270                ; e8 ef cd 01 00   no argument, plain RET
    0044c481  MOV EAX,[EBP+0x8]              ; 8b 45 08        the record
    0044c484  PUSH EAX                       ; 50
    0044c485  MOV dword ptr [EAX+0x18],0x1   ; c7 40 18 01 00 00 00
    0044c48c  MOV dword ptr [EAX+0x1c],0x0   ; c7 40 1c 00 00 00 00
    0044c493  CALL 0x00420290                ; e8 f8 3d fd ff   the record, one stack word
    0044c498  POP EBP                        ; 5d
    0044c499  RET 0x4                        ; c2 04 00         the argument, cleaned here

`FUN_0044c4a0` (`0x44c4a0..0x44c4cc`, also 44 bytes, `DumpBytes 0x44c4a0 0x44c4cc`,
2026-12-08) is the other twin: the same frame, the same gate, the same two stores and
the same thunk, with the first call aimed at `0x469230` instead.

    0044c4a0  PUSH EBP                       ; 55
    0044c4a1  MOV EBP,ESP                    ; 8b ec
    0044c4a3  CMP dword ptr [0x007a061c],0x0 ; 83 3d 1c 06 7a 00 00
    0044c4aa  JZ 0x0044c4c8                  ; 74 1c
    0044c4ac  CALL 0x00469230                ; e8 7f cd 01 00   no argument, plain RET
    0044c4b1  MOV EAX,[EBP+0x8]              ; 8b 45 08        the record
    0044c4b4  PUSH EAX                       ; 50
    0044c4b5  MOV dword ptr [EAX+0x18],0x1   ; c7 40 18 01 00 00 00
    0044c4bc  MOV dword ptr [EAX+0x1c],0x0   ; c7 40 1c 00 00 00 00
    0044c4c3  CALL 0x00420290                ; e8 c8 3d fd ff   the record, one stack word
    0044c4c8  POP EBP                        ; 5d
    0044c4c9  RET 0x4                        ; c2 04 00         the argument, cleaned here

`DAT_007a061c` is the flag collision.md:429 and net-join.md:1040 read as what keeps a
long game alive (the S->C 0x04 handler sets it); a zero one skips both calls and the
two stores, so the record keeps the bytes the case put there and `EAX` keeps what
the caller had. The first call's target is a 58-byte helper with no names.tsv row,
and the two functions use two of them: `0x469270` loads the callback at `[0x7a740c]`
and asserts on line 0x345, `0x469230` loads the callback at `[0x7a6b10]` and asserts
on line 0x339. Each loads its callback, a null one returns on the plain `RET` at its
last byte, a callback that `IsBadCodePtr` (`[0x6cc34c]`) calls bad asserts and exits
through `FUN_00681e09`, and a good one is tail-jumped to
(`JMP dword ptr [0x7a740c]` / `[0x7a6b10]`); the calls at 0x44c47c and 0x44c4ac push
no argument, so their hook pops none. `FUN_00420290` is the 9-byte thunk
(`PUSH EBP` / `MOV EBP,ESP` / `POP EBP` / `JMP 0x426e80`) to `break_cmd_add`
(names.tsv 00426e80), which builds its own frame, reads its argument at `[EBP+0x8]`
and ends on `RET 0x4`, so the record is cleaned by the callee and its hook takes
1 stack word. The value the function gives back is the thunk's answer, the last
write to `EAX`; `FUN_00452090` (`clear_messages_handler`) makes the same two stores
and the same call for the chat lines.

XrefsTo (2026-12-08) lists no call site for `FUN_0044c470` or for `FUN_0044c4a0`.

The observables of a case of either function: the two hook events in order (the
argument of the second, the ESP each call left, the return address it pushed,
`ECX`, `EDX`, `EAX`, `EBP`),
the record's dwords at `+0x18` and `+0x1c`, the whole 0x40-byte record buffer, the
gate dword, a heap buffer nothing may touch, `EAX`, `EBX`, `ECX`, `EDX`, `ESI`,
`EDI`, the restored `EBP`, the 0x40-byte stack region under the entry ESP (`RET_MAGIC`,
the record `emu.call` leaves above it, the saved `EBP`, the pushed record and the
second call site) and `EIP == emu.RET_MAGIC`. The gate is watched as a 0x30-byte
region, so a write to it or to a dword beside it shows. Both callees answer a fresh value per
case and those two values differ, so the model has to give back the second one. The
fixed cases put the gate on 0 and on 1 and on both sign edges, and the record fields
on values that are neither 0 nor 1, so a stored 1, a stored 0 and a missing store
all differ.

`--mutation-check` runs the two functions and plants one defect at a time in the
model: the gate
(`gate_test_inverted`, `gate_test_dropped`, `gate_cleared`), the calls
(`first_call_skipped`, `second_call_skipped`, `second_argument_is_zero`,
`eax_is_first_answer`), the stores (`field_18_not_stored`, `field_18_is_zero`,
`field_1c_not_stored`, `field_1c_is_one`, `field_18_at_plus_14`,
`record_guard_written`), the answer (`eax_is_zero`), the registers and ESP
(`ebp_not_restored`, `esi_not_kept`, `ecx_is_record`, `edx_is_first_answer`,
`ebx_is_zero`, `edi_is_zero`, `esp_off_by_four`), the stack words
(`saved_ebp_missing`, `pushed_record_missing`, `call_word_missing`,
`call_site_is_sibling`) and the heap sentinel (`heap_written`).

`d2d` has no counterpart of either function (not compared).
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
# (function, name, the first callee it runs, its bytes)
FUNCS = ((0x44C470, "gated_record_setup", 0x469270,
          bytes.fromhex("558bec833d1c067a0000741ce8efcd01008b450850c7401801000000"
                        "c7401c00000000e8f83dfdff5dc20400")),
         (0x44C4A0, "gated_record_setup_7a6b10", 0x469230,
          bytes.fromhex("558bec833d1c067a0000741ce87fcd01008b450850c7401801000000"
                        "c7401c00000000e8c83dfdff5dc20400")),)
ROWS = {func: (name, first) for func, name, first, _ in FUNCS}
GATE = 0x7A061C                   # the flag the CMP at 0x44c473 and 0x44c4a3 reads
GATE_WATCH_AT, GATE_WATCH = 0x7A0600, 0x30
GATE_OFFSET = GATE - GATE_WATCH_AT
SECOND = 0x420290                 # the thunk to break_cmd_add: RET 0x4 at 0x426f1a
SECOND_STACK = 1
FIRST_STACK = 0
RECORD = 0x40                     # bytes of record the case fills with a pattern
FIELD_18, FIELD_1C = 0x18, 0x1C
SCRATCH = 0x80
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8           # emu.call pushes RET_MAGIC and the one argument
ESP_AFTER_RET = SP_INIT           # the RET 0x4 over the return word and the argument
BELOW, FRAME = 0x20, 0x40        # the watched stack region under the entry ESP
OFF_RET, OFF_EBP, OFF_PUSH, OFF_CALL = BELOW, BELOW - 4, BELOW - 8, BELOW - 12
OFF_ARG_SLOT = BELOW + 4          # the record emu.call pushes above the entry ESP
SITE_FIRST = 0x11                 # past the first CALL, from the function's start
SITE_SECOND = 0x28                # past the second CALL, the JZ target as well


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with the two callees hooked; each case re-rolls the two
    answers and refills the record, the gate region and the sentinels."""

    def __init__(self, exe, func, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        stock = dict((f, b) for f, _, _, b in FUNCS)[func]
        if bytes(machine.read(func, len(stock))) != stock:
            raise SystemExit(f"FUN_{func:08x} is not the {len(stock)} bytes the oracle rebuilds")
        machine.hook(ROWS[func][1], self.on_first, FIRST_STACK)
        machine.hook(SECOND, self.on_second, SECOND_STACK)
        self.func, self.mutation = func, mutation
        self.record = machine.alloc(RECORD + 0x10)
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answers = {}

    def on_first(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("first", esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answers["first"]

    def on_second(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("second", machine.arg(0), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answers["second"]

    def run(self, case):
        """(gate, first18, first1c, eax, ecx, edx, ebx, esi, edi, ebp, answers,
        seed): set the state, call the function with the record as its argument,
        and return what it did and left behind."""
        (gate, first18, first1c, eax_in, ecx_in, edx_in, ebx_in, esi_in, edi_in,
         ebp_in, answers, seed) = case
        machine = self.machine
        mu = machine.mu
        record = self.record
        self.answers = {"first": answers[0], "second": answers[1]}
        self.events = ()
        image = bytearray(pattern(GATE_WATCH, seed & 0x7F))
        image[GATE_OFFSET:GATE_OFFSET + 4] = dword(gate)
        machine.mu.mem_write(GATE_WATCH_AT, bytes(image))
        block = bytearray(pattern(RECORD, (seed + 1) & 0x7F))
        block[FIELD_18:FIELD_18 + 4] = dword(first18)
        block[FIELD_1C:FIELD_1C + 4] = dword(first1c)
        machine.mu.mem_write(self.record, bytes(block))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 3) & 0x7F))
        machine.call(self.func, record, ecx=ecx_in, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "fields": (machine.r32(record + FIELD_18), machine.r32(record + FIELD_1C)),
            "record": bytes(machine.read(self.record, RECORD)),
            "gate": bytes(machine.read(GATE_WATCH_AT, GATE_WATCH)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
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
    """(gate, record, first18, first1c, eax, ebx, esi, edi, ebp, answers, seed):
    the gate on 0, on 1 and on both sign edges; the two fields start on values
    that are neither 0 nor 1, so a stored 1, a stored 0 and a missing store differ;
    the two answers differ from each other and from the fields."""
    gates = (0, 1, 0x80000000, 0x7FFFFFFF, 0xFFFFFFFF)
    return [(gate, 0x11111111, 0x22222222, 0x33333333, 0x0B000000 + index,
             0x0C000000 + index, 0x20000000 + index, 0x60000000 + index,
             0x70000000 + index, 0x7FFE0000 + index,
             (0x40000000 + index * 16 + 3, 0x50000000 + index * 16 + 9), index)
            for index, gate in enumerate(gates)]


def random_case(rng):
    """The gate set four times out of five, a boundary value now and then, and two
    answers that differ."""
    roll = rng.randrange(5)
    if roll == 0:
        gate = 0
    elif roll == 4:
        gate = rng.choice((1, 0x80000000, MASK))
    else:
        gate = rng.getrandbits(32)
    first = rng.getrandbits(32)
    second = (first + rng.getrandbits(8) + 1) & MASK
    return (gate, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0x7FFE1234, rng.getrandbits(32)]),
            (first, second), rng.getrandbits(8))


def gate_image(gate, seed, left=None):
    """The watched region as the call should leave it: the pattern with the gate
    dword the case put there."""
    data = bytearray(pattern(GATE_WATCH, seed & 0x7F))
    data[GATE_OFFSET:GATE_OFFSET + 4] = dword(gate if left is None else left)
    return bytes(data)


def record_image(record, first18, first1c, seed, stores, guard=None):
    """The record as the call should leave it: the pattern with the two fields the
    case put there, then each (offset, value) the model claims was stored."""
    data = bytearray(pattern(RECORD, (seed + 1) & 0x7F))
    data[FIELD_18:FIELD_18 + 4] = dword(first18)
    data[FIELD_1C:FIELD_1C + 4] = dword(first1c)
    for offset, value in stores:
        data[offset:offset + 4] = dword(value)
    if guard is not None:
        data[guard:guard + 4] = dword(MASK)
    return bytes(data)


def frame_image(record, ebp_in, seed, called, site, drop=()):
    """The stack region as the call should leave it: the pattern before the call
    with the record emu.call leaves above the entry ESP, RET_MAGIC at the entry
    word, the saved EBP the frame pushes, and when the gate let the calls run the
    pushed record and the second call site."""
    data = bytearray(pattern(FRAME, (seed + 3) & 0x7F))
    writes = [(OFF_RET, emu.RET_MAGIC), (OFF_ARG_SLOT, record), (OFF_EBP, ebp_in)]
    if called:
        writes += [(OFF_PUSH, record), (OFF_CALL, site)]
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(value)
    return bytes(data)


def model(func, case, record, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the two answers are inputs of the model, never values read back from the hooks."""
    (gate, first18, first1c, eax_in, ecx_in, edx_in, ebx_in, esi_in, edi_in,
     ebp_in, answers, seed) = case
    first, second = answers
    site = func + SITE_SECOND
    if mutation == "gate_test_inverted":
        called = gate == 0
    elif mutation == "gate_test_dropped":
        called = True
    else:
        called = gate != 0
    events = []
    if called:
        if mutation != "first_call_skipped":
            events.append(("first", -8, func + SITE_FIRST, ecx_in, edx_in, eax_in,
                           ENTRY_ESP - 4))
        argument = 0 if mutation == "second_argument_is_zero" else record
        if mutation != "second_call_skipped":
            events.append(("second", argument, -12, site, ecx_in, edx_in, record,
                           ENTRY_ESP - 4))
    stores = [(FIELD_18, 1), (FIELD_1C, 0)] if called else []
    if mutation == "field_18_not_stored":
        stores = [store for store in stores if store[0] != FIELD_18]
    elif mutation == "field_18_is_zero":
        stores = [(FIELD_18, 0), (FIELD_1C, 0)] if called else []
    elif mutation == "field_1c_not_stored":
        stores = [store for store in stores if store[0] != FIELD_1C]
    elif mutation == "field_1c_is_one":
        stores = [(FIELD_18, 1), (FIELD_1C, 1)] if called else []
    elif mutation == "field_18_at_plus_14":
        stores = [(0x14, 1), (FIELD_1C, 0)] if called else []
    guard = 0x30 if mutation == "record_guard_written" else None
    eax = second if called else eax_in
    if mutation == "eax_is_first_answer":
        eax = first if called else eax_in
    elif mutation == "eax_is_zero":
        eax = 0
    ecx = record if mutation == "ecx_is_record" else ecx_in
    edx = first if mutation == "edx_is_first_answer" else edx_in
    ebx = 0 if mutation == "ebx_is_zero" else ebx_in
    edi = 0 if mutation == "edi_is_zero" else edi_in
    frame = frame_image(record, ebp_in, seed, called, site)
    if mutation == "saved_ebp_missing":
        frame = frame_image(record, ebp_in, seed, called, site, drop=(OFF_EBP,))
    elif mutation == "pushed_record_missing":
        frame = frame_image(record, ebp_in, seed, called, site, drop=(OFF_PUSH,))
    elif mutation == "call_word_missing":
        frame = frame_image(record, ebp_in, seed, called, site, drop=(OFF_CALL,))
    elif mutation == "call_site_is_sibling":
        frame = frame_image(record, ebp_in, seed, called, func + SITE_FIRST)
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    return {
        "events": tuple(events),
        "fields": tuple(dict(stores).get(offset, value)
                        for offset, value in ((FIELD_18, first18), (FIELD_1C, first1c))),
        "record": record_image(record, first18, first1c, seed, stores, guard=guard),
        "gate": gate_image(gate, seed, left=0 if mutation == "gate_cleared" else None),
        "scratch": scratch,
        "frame": frame,
        "eax": eax,
        "ebx": ebx,
        "ecx": ecx,
        "edx": edx,
        "esi": 0x7A061C if mutation == "esi_not_kept" else esi_in,
        "edi": edi,
        "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "fields", "record", "gate", "scratch", "frame", "eax",
               "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("gate_test_inverted", "gate_test_dropped", "gate_cleared",
             "first_call_skipped", "second_call_skipped", "second_argument_is_zero",
             "eax_is_first_answer", "field_18_not_stored", "field_18_is_zero",
             "field_1c_not_stored", "field_1c_is_one", "field_18_at_plus_14",
             "record_guard_written", "eax_is_zero", "ebp_not_restored",
             "esi_not_kept", "ecx_is_record", "edx_is_first_answer",
             "ebx_is_zero", "edi_is_zero", "esp_off_by_four", "saved_ebp_missing",
             "pushed_record_missing", "call_word_missing", "call_site_is_sibling",
             "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("record", "gate", "scratch", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key in ("events", "fields"):
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, func, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), func, mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(func, case, rig.record, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{func:08x} left esp={got['esp']:08x} "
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
    for func, name, _, _ in FUNCS:
        difference = check(exe, func, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {max(args.count, fixed)} cases for FUN_{func:08x} {name} ({fixed} of them fixed)")
        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = check(exe, func, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()

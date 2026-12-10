# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0047d0a0 of game.exe 1.14d, the Resolution option write and its mode tail call,
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python resolution_value_and_mode_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047d0a0

`FUN_0047d0a0` (`0x47d0a0..0x47d0d0`, 49 bytes, `DumpBytes 0x47d0a0 0x47d0d1`,
2026-12-08):

    0047d0a0  PUSH ESI                        ; 56                 the caller's ESI, kept in the frame
    0047d0a1  MOV ESI,ECX                     ; 8b f1             the options object
    0047d0a3  MOV EAX,dword ptr [ESI + 0x124] ; 8b 86 24 01 00 00 the option value
    0047d0a9  PUSH EAX                        ; 50
    0047d0aa  PUSH 0x0                        ; 6a 00             the type
    0047d0ac  PUSH 0x6cc8ac                   ; 68 ac c8 6c 00    "Resolution"
    0047d0b1  PUSH 0x6cc8b8                   ; 68 b8 c8 6c 00    "Diablo II"
    0047d0b6  CALL 0x004150e0                 ; e8 25 80 f9 ff    the registry write
    0047d0bb  CMP dword ptr [ESI + 0x124],0x0 ; 83 be 24 01 00 00 00
    0047d0c2  MOV ECX,0x2                     ; b9 02 00 00 00
    0047d0c7  POP ESI                         ; 5e
    0047d0c8  JNZ 0x0047d0cc                  ; 75 02
    0047d0ca  XOR ECX,ECX                     ; 33 c9
    0047d0cc  JMP 0x0044ba20                  ; e9 4f e9 fc ff

`ESI` takes `ECX`, the options object, and the dword at object `+0x124` is the value
this function reads twice: once before the call, to push it, and once after it, for the
`CMP`. The first call is the registry write
[ui-module-frontier.md](ui-module-frontier.md) documents for the automap option setters:
four stack words, the key `0x6cc8b8` ("Diablo II"), the value name `0x6cc8ac`
("Resolution", both read out of the image on 2026-12-08), the type `0` and the value,
in that order at `[ebp+0x8]` .. `[ebp+0x14]`, cleaned by the callee (`ret 0x10` at
`0x41515d`), so the hook takes 4. The `JNZ` keeps `ECX = 2` when the second read is not
zero and `XOR ECX,ECX` gives `ECX = 0` when it is, and `JMP 0x44ba20` leaves through
that register instead of returning: it is a tail call, so it pushes no word and
`0x44ba20` gives its answer back to the caller of this function. `0x44ba20` is the
resolution mode setter (no names.tsv row, cited by address): `Disasm 0x44ba20 0x44ba80`
on 2026-12-08 shows `PUSH ESI` / `MOV ESI,ECX` / `CALL 0x4f5160` / `CMP ESI,EAX` and
then, for `ESI` 0 and for `ESI` 2, `DAT_0071146c` = 0x280 and `DAT_00711470` = 0x1e0
and `DAT_007a5218` = 0, or 0x320, 0x258 and 1. The frame keeps the caller's `ESI` at
the entry ESP - 4 and the four words of the registry write at the entry ESP - 8,
- 0xc, - 0x10 and - 0x14; the `CALL` leaves its return word `0x47d0bb` at the entry
ESP - 0x18, and the hook of the registry write pops it with the four words, so `POP
ESI` and the `JMP` meet the entry `ESP` again and the tail callee reads the return
word `emu.call` pushed. `EAX` comes back as the tail callee left it, `ECX` as the
`JNZ`/`XOR` pair left it (2 or 0, not the object) and `ESI` as `POP ESI` restored it.
`XrefsTo 0x47d0a0` (2026-12-08) lists no reference, and `build/gaps/functions.tsv`
(2026-12-08) counts 0 callers and 2 callees.

Watched memory is the 0x40 bytes of stack at the entry ESP - 0x20 (the saved `ESI` at
+0x1c, the value at +0x18, the type `0` at +0x14, the value name at +0x10, the key at
+0xc, the return word `0x47d0bb` at +8, the return word `emu.call` pushed at the entry
word, with the words below and above as decoys), the 0x20 bytes under that frame, the
0x140 bytes of the options object, the 0x20 bytes around `DAT_0071146c` and the 0x20
bytes around `DAT_007a5218` -- the dwords the tail callee writes and this function
reaches only through it --, the registers, the `ESP` the tail callee's `ret` leaves,
`EIP == emu.RET_MAGIC` and the two call events (the four words and the registers of
the registry write, then `ECX` the mode, the registers of the tail call and the return
word it reads, each with the `ESP` against the entry `ESP`). The two callees answer one
word per case and the two answers differ, so the model has to give back the second
one. The registry hook also stores its answer at the field the function reads a second
time, so the two reads differ: the mode is then the answer, not the value that was
pushed, and the fixed cases carry a case for each of the four combinations of the two
being zero. The random cases draw the value and both answers at random, an edge once
out of five times and a zero answer for the registry write once out of three, so both
arms of the `JNZ` are reached.

`--mutation-check` plants one defect at a time in the model: the two calls
(`registry_call_skipped`, `key_and_name_swapped`, `type_word_is_one`,
`value_argument_is_zero`, `value_read_at_plus_120`, `tail_call_skipped`,
`tail_pops_a_word`, `esi_at_tail_is_object`), the mode and the registers the tail call
carries (`mode_from_field_before_call`, `mode_test_inverted`, `mode_is_always_two`,
`mode_is_always_zero`, `mode_constant_is_one`, `tail_mode_is_registry_answer`), the
frame (`saved_esi_missing`, `value_word_missing`, `type_word_missing`,
`name_word_missing`, `key_word_missing`, `call_return_word_missing`,
`return_word_missing`), the answer and the registers (`eax_is_registry_answer`,
`eax_is_zero`, `eax_at_tail_is_zero`, `ecx_is_object`, `esi_not_restored`,
`ebp_not_kept`, `ebx_is_zero`, `edi_not_kept`, `edx_not_kept`), the stack
(`esp_off_by_four`) and the sentinels (`object_written`, `resolution_globals_written`,
`mode_globals_written`, `band_under_written`).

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

FUNC = 0x47D0A0
NAME = "resolution_value_and_mode_set"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("568bf1" "8b8624010000" "50" "6a00" "68acc86c00" "68b8c86c00"
                      "e82580f9ff" "83be2401000000" "b902000000" "5e" "7502" "33c9"
                      "e94fe9fcff")
REGISTRY = 0x4150E0                # the registry write ui-module-frontier.md documents
REGISTRY_STACK = 4                 # its RET 0x10 pops the four words
MODE = 0x44BA20                    # the resolution mode setter the JMP tail-calls
MODE_STACK = 0                     # the JMP pushes nothing, the callee's RET pops the return word
KEY = 0x6CC8B8                     # "Diablo II"
VALUE_NAME = 0x6CC8AC              # "Resolution"
TYPE = 0                           # PUSH 0x0, the type word
FIELD = 0x124                      # the option value in the object ECX names, read twice
OBJECT_SIZE = 0x140
OBJECT_SEED = 7                    # the pattern seed the object image is built with
MODE_TWO = 2                       # MOV ECX,0x2
RESOLUTION_AT = 0x71146C           # DAT_0071146c / DAT_00711470, the mode setter's dwords
MODE_FLAG_AT = 0x7A5218            # DAT_007a5218, the mode setter's third dword
WATCH = 0x20
RESOLUTION_WATCH_AT = RESOLUTION_AT - 0xC
MODE_WATCH_AT = MODE_FLAG_AT - 8
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4             # emu.call pushes RET_MAGIC, no argument
SAVED_ESI = ENTRY_ESP - 4           # PUSH ESI
VALUE_SLOT = ENTRY_ESP - 8          # the value the registry write takes
CALL_RETURN = ENTRY_ESP - 0x18      # the return word the CALL pushes, 0x47d0bb
ESP_AFTER_RET = ENTRY_ESP + 4       # the tail callee's RET over the return word
BELOW, FRAME, UNDER = 0x20, 0x40, 0x20    # the frame band, and the band under it
OFF_SAVED_ESI, OFF_VALUE = BELOW - 4, BELOW - 8
OFF_NAME, OFF_KEY = BELOW - 0x10, BELOW - 0x14
OFF_TYPE, OFF_CALL = BELOW - 0xC, BELOW - 0x18
OFF_RET = BELOW                     # the entry word, RET_MAGIC
FIRST_SITE = FUNC + 0x1B            # 0x47d0bb, past the CALL
CLOBBER = 0x7A061C                  # what a callee could leave in a register it keeps
EDGES = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x0000FFFF, 0xFFFF0000)
PAIRS = ((0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1), (0x7FFFFFFF, 0),
         (0x80000000, 1), (0xFFFFFFFF, 0), (0x0000FFFF, 1), (0xFFFF0000, 0),
         (0, 0x80000000), (0x12345678, 0x5A5A5A5A))
VALUES = EDGES + (0x12345678,)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def word_at(field):
    """The dword the object image holds at `field`, what a read at the wrong offset takes."""
    return struct.unpack("<I", pattern(field + 4, OBJECT_SEED)[field:field + 4])[0]


def object_image(value, after=None, mutation=""):
    """The 0x140 bytes of the options object: the pattern with the case value at +0x124
    before the call, and once the registry hook has stored its answer there the field
    the second read takes."""
    data = bytearray(pattern(OBJECT_SIZE, OBJECT_SEED))
    data[FIELD:FIELD + 4] = dword(value if after is None else after)
    if mutation == "object_written":
        data[FIELD + 8:FIELD + 9] = b"\x00"
    return bytes(data)


def resolution_image(mutation=""):
    """The 0x20 bytes around DAT_0071146c, left as the case put them."""
    data = bytearray(pattern(WATCH, 5))
    if mutation == "resolution_globals_written":
        data[RESOLUTION_AT - RESOLUTION_WATCH_AT:RESOLUTION_AT - RESOLUTION_WATCH_AT + 4] = dword(0x320)
    return bytes(data)


def mode_image(mutation=""):
    """The 0x20 bytes around DAT_007a5218, left as the case put them."""
    data = bytearray(pattern(WATCH, 9))
    if mutation == "mode_globals_written":
        data[MODE_FLAG_AT - MODE_WATCH_AT:MODE_FLAG_AT - MODE_WATCH_AT + 4] = dword(1)
    return bytes(data)


def frame_image(seed, case, mutation="", drop=()):
    """The stack region as the call should leave it: the pattern with the saved ESI, the
    four words of the registry write, the return word the CALL leaves and the return
    word emu.call pushed, from the case inputs."""
    (value, incoming, _answers, _seed) = case
    data = bytearray(pattern(FRAME, seed & 0x7F))
    swapped = mutation == "key_and_name_swapped"
    writes = ((OFF_RET, emu.RET_MAGIC), (OFF_SAVED_ESI, incoming["esi"]), (OFF_VALUE, value),
              (OFF_NAME, KEY if swapped else VALUE_NAME),
              (OFF_KEY, VALUE_NAME if swapped else KEY), (OFF_TYPE, TYPE),
              (OFF_CALL, FIRST_SITE))
    for offset, entry in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(entry)
    return bytes(data)


class Rig:
    """One emulator with the two callees hooked; each case re-rolls the option value,
    the incoming registers, the two answers and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(REGISTRY, self.on_registry, REGISTRY_STACK)
        machine.hook(MODE, self.on_mode, MODE_STACK)
        self.mutation = mutation
        self.object = machine.alloc(OBJECT_SIZE)
        self.events = ()
        self.answers = (0, 0)

    def on_registry(self, machine):
        """The registry write: record its four words and its registers, store the answer
        at the field the function reads a second time, and answer it."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        ecx = mu.reg_read(UC_X86_REG_ECX)
        machine.w32(ecx + FIELD, self.answers[0])
        self.events += (("registry", machine.arg(0), machine.arg(1), machine.arg(2),
                         machine.arg(3), esp - ENTRY_ESP, machine.r32(esp),
                         ecx, mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_ESI),
                         mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_EDI), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answers[0]

    def on_mode(self, machine):
        """The tail call: record the mode ECX carries, the return word it reads and the
        registers it carries."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("mode", mu.reg_read(UC_X86_REG_ECX), esp - ENTRY_ESP,
                         machine.r32(esp), mu.reg_read(UC_X86_REG_EAX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answers[1]

    def run(self, case):
        """(value, incoming, answers, seed): set the state, call the function with the
        object in ECX, and return what it did and left behind."""
        (value, incoming, answers, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answers = answers
        self.events = ()
        machine.mu.mem_write(self.object, object_image(value))
        machine.mu.mem_write(RESOLUTION_WATCH_AT, resolution_image())
        machine.mu.mem_write(MODE_WATCH_AT, mode_image())
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW - UNDER, pattern(UNDER, (seed + 4) & 0x7F))
        incoming = dict(incoming, ecx=self.object)
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "under": bytes(machine.read(ENTRY_ESP - BELOW - UNDER, UNDER)),
            "object": bytes(machine.read(self.object, OBJECT_SIZE)),
            "resolution": bytes(machine.read(RESOLUTION_WATCH_AT, WATCH)),
            "mode_globals": bytes(machine.read(MODE_WATCH_AT, WATCH)),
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


def incoming_of(index):
    """The registers the case hands the function: one distinct value per register, ECX
    among them being the object the Rig fills in."""
    return dict(eax=0x30000000 + index, ebx=0x0C000000 + index, ecx=0xAABBCC00 + index,
                edx=0x11220000 + index, esi=0x40000000 + index,
                edi=0x10000000 + index, ebp=0x7FFE0000 + index)


def answers_of(index, written):
    """The two answers of a case: the registry write's, which may be zero so the JNZ
    takes either arm, and the mode setter's, which differs from it."""
    second = 0x50000000 + index * 32 + 5
    return (written, second if second != written else second + 1)


def fixed_cases():
    """(value, incoming, answers, seed): the option value and the registry answer on
    both sides of zero, on the sign edges and on the two halves of a dword that differ,
    so each of the four combinations of the two reads shows its own mode."""
    return [(value, incoming_of(index), answers_of(index, written), index)
            for index, (value, written) in enumerate(PAIRS)]


def random_case(rng):
    """A random option value and two random answers, an edge once out of five times and
    a zero registry answer once out of three, so both arms of the JNZ are reached."""
    value = rng.choice(EDGES) if rng.randrange(5) == 0 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    written = 0 if rng.randrange(3) == 0 else rng.getrandbits(32)
    return (value, incoming, answers_of(rng.getrandbits(24), written), rng.getrandbits(8))


def model(case, object_at, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    registry write takes the key, the name, the type and the value, the mode the tail
    call carries is the second read of the field -- the answer the hook stored there --
    and the mode setter's answer comes back in EAX."""
    (value, incoming, answers, seed) = case
    read_at = word_at(FIELD - 4) if mutation == "value_read_at_plus_120" else value
    mode = MODE_TWO if answers[0] else 0
    if mutation == "mode_from_field_before_call":
        mode = MODE_TWO if value else 0
    elif mutation == "mode_test_inverted":
        mode = 0 if answers[0] else MODE_TWO
    elif mutation == "mode_is_always_two":
        mode = MODE_TWO
    elif mutation == "mode_is_always_zero":
        mode = 0
    elif mutation == "mode_constant_is_one":
        mode = 1 if answers[0] else 0
    elif mutation == "tail_mode_is_registry_answer":
        mode = answers[0]
    events = ()
    if mutation != "registry_call_skipped":
        key = VALUE_NAME if mutation == "key_and_name_swapped" else KEY
        name = KEY if mutation == "key_and_name_swapped" else VALUE_NAME
        events += (("registry", key, name, 1 if mutation == "type_word_is_one" else TYPE,
                    0 if mutation == "value_argument_is_zero" else read_at,
                    CALL_RETURN - ENTRY_ESP, FIRST_SITE, object_at, read_at, object_at,
                    incoming["edx"], incoming["ebx"], incoming["edi"], incoming["ebp"]),)
    if mutation != "tail_call_skipped":
        events += (("mode", mode, 4 if mutation == "tail_pops_a_word" else 0, emu.RET_MAGIC,
                    0 if mutation == "eax_at_tail_is_zero" else answers[0],
                    object_at if mutation == "esi_at_tail_is_object" else incoming["esi"],
                    incoming["edx"], incoming["ebx"], incoming["edi"], incoming["ebp"]),)
    eax = answers[0] if mutation == "eax_is_registry_answer" else answers[1]
    if mutation == "eax_is_zero":
        eax = 0
    under = pattern(UNDER, (seed + 4) & 0x7F)
    if mutation == "band_under_written":
        under = under[:0x10] + b"\x00" + under[0x11:]
    drop = ()
    for name, offset in (("saved_esi_missing", OFF_SAVED_ESI), ("value_word_missing", OFF_VALUE),
                         ("name_word_missing", OFF_NAME), ("key_word_missing", OFF_KEY),
                         ("type_word_missing", OFF_TYPE),
                         ("call_return_word_missing", OFF_CALL), ("return_word_missing", OFF_RET)):
        if mutation == name:
            drop = (offset,)
    return {
        "events": events,
        "frame": frame_image(seed, case, mutation, drop),
        "under": under,
        "object": object_image(value, answers[0], mutation),
        "resolution": resolution_image(mutation),
        "mode_globals": mode_image(mutation),
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": object_at if mutation == "ecx_is_object" else mode,
        "edx": CLOBBER if mutation == "edx_not_kept" else incoming["edx"],
        "esi": object_at if mutation == "esi_not_restored" else incoming["esi"],
        "edi": CLOBBER if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_kept" else incoming["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "under", "object", "resolution", "mode_globals",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("registry_call_skipped", "key_and_name_swapped", "type_word_is_one",
             "value_argument_is_zero", "value_read_at_plus_120", "tail_call_skipped",
             "tail_pops_a_word", "esi_at_tail_is_object", "mode_from_field_before_call",
             "mode_test_inverted", "mode_is_always_two", "mode_is_always_zero",
             "mode_constant_is_one", "tail_mode_is_registry_answer", "eax_at_tail_is_zero",
             "saved_esi_missing", "value_word_missing", "type_word_missing",
             "name_word_missing", "key_word_missing", "call_return_word_missing",
             "return_word_missing", "eax_is_registry_answer", "eax_is_zero",
             "ecx_is_object", "esi_not_restored", "ebp_not_kept", "ebx_is_zero",
             "edi_not_kept", "edx_not_kept", "esp_off_by_four", "object_written",
             "resolution_globals_written", "mode_globals_written", "band_under_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "under", "object", "resolution", "mode_globals"):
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


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference
    between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.object, mutation)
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


if __name__ == "__main__":
    main()
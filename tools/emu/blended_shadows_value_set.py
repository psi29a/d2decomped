# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0047d040 of game.exe 1.14d, the Blended Shadows option write, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python blended_shadows_value_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047d040

`FUN_0047d040` (`0x47d040..0x47d068`, 41 bytes, `DumpBytes 0x47d040 0x47d069`,
2026-12-08):

    0047d040  PUSH ESI                        ; 56                the caller's ESI, kept in the frame
    0047d041  MOV ESI,ECX                     ; 8b f1             the options object
    0047d043  MOV EAX,dword ptr [ESI + 0x124] ; 8b 86 24 01 00 00 the option value
    0047d049  PUSH EAX                        ; 50
    0047d04a  PUSH 0x0                        ; 6a 00             the type
    0047d04c  PUSH 0x6d73b8                   ; 68 b8 73 6d 00    "Blended Shadows"
    0047d051  PUSH 0x6cc8b8                   ; 68 b8 c8 6c 00    "Diablo II"
    0047d056  CALL 0x004150e0                 ; e8 85 80 f9 ff    the registry write
    0047d05b  MOV ECX,dword ptr [ESI + 0x124] ; 8b 8e 24 01 00 00 the same dword, read again
    0047d061  PUSH ECX                        ; 51
    0047d062  CALL 0x004f5200                 ; e8 99 81 07 00    the Video Options store
    0047d067  POP ESI                         ; 5e
    0047d068  RET                             ; c3

`ESI` takes `ECX`, the options object, and the dword at object `+0x124` is the value
this function passes on. The first call is the registry write
[ui-module-frontier.md](ui-module-frontier.md) documents for the automap option setters:
four stack words, the key `0x6cc8b8` ("Diablo II"), the value name `0x6d73b8`
("Blended Shadows", both read out of the image on 2026-12-08), the type `0` and the
value, in that order at `[ebp+0x8]` .. `[ebp+0x14]`, cleaned by the callee (`ret 0x10`
at `0x41515d`), so the hook takes 4. The second is `FUN_004f5200`, the 21-byte store
stubs.md:56 lists as "the Video Options value": `PUSH EBP` / `MOV EBP,ESP` /
`MOV EAX,[EBP+0x8]` / `MOV [DAT_0072da5c],EAX` / `POP EBP` / `RET 0x4`, one stack word
cleaned by the callee, so its hook takes 1; neither callee has a names.tsv row and both
are cited by address. The frame keeps the caller's `ESI` at the entry ESP - 4, pushes
the value at the entry ESP - 8 (where the second call pushes it again) and the three
other words at the entry ESP - 0xc, - 0x10 and - 0x14; the `CALL` of the registry write
leaves its return word `0x47d05b` at the entry ESP - 0x18 and the one of the store
leaves `0x47d067` at the entry ESP - 0xc, over the type `0` the first call pushed
there. `POP ESI` and the plain `RET` leave the entry ESP + 4. Between the two calls
nothing loads `EAX` again, so the store is entered with `EAX` still holding the answer
of the registry write, and `EAX` comes back as the store left it while `ECX` comes back
as the second read left it, the option value, not the object. There is no branch in the
function. `XrefsTo 0x47d040` (2026-12-08) lists no reference, and
`build/gaps/functions.tsv` (2026-12-08) counts 0 callers and 2 callees.

Watched memory is the 0x40 bytes of stack at the entry ESP - 0x20 (the saved `ESI` at
+0x1c, the value at +0x18, the return word `0x47d067` at +0x14, the value name at
+0x10, the key at +0xc, the return word `0x47d05b` at +8, the return word `emu.call`
pushed at the entry word, with the words below and above as decoys), the 0x20 bytes
under that frame, the 0x140 bytes of the options object (nothing is written to it, and
the value at +0x124 keeps what the case put there), the 0x20 bytes around
`DAT_0072da5c` -- the dword the store writes and this function does not --, the
registers, the `ESP` after the `RET`, `EIP == emu.RET_MAGIC` and the two call events (the
four words and the registers of the registry write, then the word, `EAX` the first
answer and the registers of the store, each with the `ESP` against the entry `ESP` and
the return address it reads from the stack). The two callees answer one word per case
and the two answers differ, so the model has to give back the second one. The fixed
cases put the option value on 0, on 1, on 2, on `0x7fffffff`, on `0x80000000`, on
`0xffffffff`, on `0x0000ffff`, on `0xffff0000` and on two values beside them; the
random cases draw it at random, one on an edge once out of five times.

`--mutation-check` plants one defect at a time in the model: the two calls
(`registry_call_skipped`, `store_call_skipped`, `key_and_name_swapped`, `type_word_is_one`,
`value_argument_is_zero`, `value_read_at_plus_120`, `store_argument_is_first_answer`,
`eax_at_store_is_value`, `esi_at_calls_is_zero`, `ecx_at_registry_is_zero`), the frame
(`saved_esi_missing`, `value_word_missing`, `type_word_survives`, `name_word_missing`,
`key_word_missing`, `first_return_word_missing`, `second_return_word_missing`,
`return_word_missing`, `first_site_is_second`), the answer and the registers
(`eax_is_first_answer`, `eax_is_zero`, `ecx_is_object`, `esi_not_restored`, `ebp_not_kept`,
`ebx_is_zero`, `edi_not_kept`, `edx_not_kept`), the stack (`esp_off_by_four`) and the
sentinels (`object_written`, `flag_written`, `band_under_written`).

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

FUNC = 0x47D040
NAME = "blended_shadows_value_set"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("568bf18b8624010000506a0068b8736d0068b8c86c00"
                      "e88580f9ff8b8e2401000051e899810700" "5ec3")
REGISTRY = 0x4150E0                # the registry write ui-module-frontier.md documents
REGISTRY_STACK = 4                 # its RET 0x10 pops the four words
STORE = 0x4F5200                   # FUN_004f5200, the Video Options store stubs.md lists
STORE_STACK = 1                    # its RET 0x4 pops the value word
KEY = 0x6CC8B8                     # "Diablo II"
VALUE_NAME = 0x6D73B8              # "Blended Shadows"
TYPE = 0                           # PUSH 0x0, the type word
FIELD = 0x124                      # the option value in the object ECX names
OBJECT_SIZE = 0x140
OBJECT_SEED = 7                   # the pattern seed the object image is built with
FLAG = 0x72DA5C                    # the dword FUN_004f5200 stores and this one leaves
FLAG_WATCH_AT, FLAG_WATCH = 0x72DA40, 0x20
FIRST_SITE, SECOND_SITE = FUNC + 0x1B, FUNC + 0x27      # 0x47d05b and 0x47d067
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4             # emu.call pushes RET_MAGIC, no argument
SAVED_ESI = ENTRY_ESP - 4           # PUSH ESI
VALUE_SLOT = ENTRY_ESP - 8          # the value the two calls push
HOOK_ONE = ENTRY_ESP - 0x18         # the return word the first CALL pushes
HOOK_TWO = ENTRY_ESP - 0xc          # the return word the second CALL pushes
ESP_AFTER_RET = ENTRY_ESP + 4       # the plain RET over the return word
BELOW, FRAME, UNDER = 0x20, 0x40, 0x20    # the frame band above, and the band under it
OFF_SAVED_ESI, OFF_VALUE = BELOW - 4, BELOW - 8
OFF_NAME, OFF_KEY = BELOW - 0x10, BELOW - 0x14
OFF_FIRST, OFF_RET = BELOW - 0x18, BELOW
OFF_SECOND = BELOW - 0xc           # the type word the first call pushes and the second
                                   # CALL's return word lands on afterwards
CLOBBER = 0x7A061C                  # what a callee could leave in a register it keeps
EDGES = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x0000FFFF, 0xFFFF0000)
VALUES = EDGES + (0x12345678, 0x5A5A5A5A)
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


def object_image(value, mutation=""):
    """The 0x140 bytes of the options object: the pattern with the case value at +0x124,
    which the function reads twice and does not write."""
    data = bytearray(pattern(OBJECT_SIZE, OBJECT_SEED))
    data[FIELD:FIELD + 4] = dword(value)
    if mutation == "object_written":
        data[FIELD + 8:FIELD + 9] = b"\x00"
    return bytes(data)


def flag_image(mutation=""):
    """The 0x20 bytes around DAT_0072da5c, left as the case put them."""
    data = bytearray(pattern(FLAG_WATCH, 5))
    if mutation == "flag_written":
        data[FLAG - FLAG_WATCH_AT:FLAG - FLAG_WATCH_AT + 4] = dword(1)
    return bytes(data)


def frame_image(seed, case, mutation="", drop=()):
    """The stack region as the call should leave it: the pattern with the saved ESI, the
    value both calls push, the words of the registry write that stay, the two return
    words the CALLs leave and the return word emu.call pushed, from the case inputs."""
    (value, incoming, _answers, _seed) = case
    data = bytearray(pattern(FRAME, seed & 0x7F))
    swapped = mutation == "key_and_name_swapped"
    writes = ((OFF_RET, emu.RET_MAGIC), (OFF_SAVED_ESI, incoming["esi"]), (OFF_VALUE, value),
              (OFF_NAME, KEY if swapped else VALUE_NAME),
              (OFF_KEY, VALUE_NAME if swapped else KEY),
              (OFF_FIRST, SECOND_SITE if mutation == "first_site_is_second" else FIRST_SITE),
              (OFF_SECOND, TYPE if mutation == "type_word_survives" else SECOND_SITE))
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
        machine.hook(STORE, self.on_store, STORE_STACK)
        self.mutation = mutation
        self.object = machine.alloc(OBJECT_SIZE)
        self.events = ()
        self.answers = (0, 0)

    def on_registry(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("registry", machine.arg(0), machine.arg(1), machine.arg(2),
                         machine.arg(3), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EAX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answers[0]

    def on_store(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("store", machine.arg(0), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EAX),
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
        machine.mu.mem_write(FLAG_WATCH_AT, flag_image())
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW - UNDER, pattern(UNDER, (seed + 4) & 0x7F))
        incoming = dict(incoming, ecx=self.object)
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "under": bytes(machine.read(ENTRY_ESP - BELOW - UNDER, UNDER)),
            "object": bytes(machine.read(self.object, OBJECT_SIZE)),
            "flag": bytes(machine.read(FLAG_WATCH_AT, FLAG_WATCH)),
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


def fixed_cases():
    """(value, incoming, answers, seed): the option value on both sign edges, on 0, on 1
    and on the two halves of a dword that differ, with one answer per callee."""
    return [(value, incoming_of(index), (0x40000000 + index * 16 + 3, 0x50000000 + index * 32 + 5),
             index) for index, value in enumerate(VALUES)]


def random_case(rng):
    """A random option value, an edge once out of five times, random incoming registers
    and two answers that differ."""
    value = rng.choice(EDGES) if rng.randrange(5) == 0 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    first, second = rng.getrandbits(32), rng.getrandbits(32)
    while second == first:
        second = rng.getrandbits(32)
    return (value, incoming, (first, second), rng.getrandbits(8))


def model(case, object_at, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    registry write takes the key, the name, the type and the value, the store takes the
    value that was read again, and the answers come back the way the calls left them."""
    (value, incoming, answers, seed) = case
    read_at = word_at(FIELD - 4) if mutation == "value_read_at_plus_120" else value
    events = ()
    if mutation != "registry_call_skipped":
        key = VALUE_NAME if mutation == "key_and_name_swapped" else KEY
        name = KEY if mutation == "key_and_name_swapped" else VALUE_NAME
        events += (("registry", key, name, 1 if mutation == "type_word_is_one" else TYPE,
                    0 if mutation == "value_argument_is_zero" else read_at,
                    HOOK_ONE - ENTRY_ESP, FIRST_SITE,
                    0 if mutation == "ecx_at_registry_is_zero" else object_at, value,
                    0 if mutation == "esi_at_calls_is_zero" else object_at,
                    incoming["edx"], incoming["ebx"], incoming["edi"], incoming["ebp"]),)
    if mutation != "store_call_skipped":
        events += (("store", answers[0] if mutation == "store_argument_is_first_answer" else read_at,
                    HOOK_TWO - ENTRY_ESP, SECOND_SITE, read_at,
                    value if mutation == "eax_at_store_is_value" else answers[0], object_at,
                    incoming["edx"], incoming["ebx"], incoming["edi"], incoming["ebp"]),)
    eax = answers[1]
    if mutation == "eax_is_first_answer":
        eax = answers[0]
    elif mutation == "eax_is_zero":
        eax = 0
    under = pattern(UNDER, (seed + 4) & 0x7F)
    if mutation == "band_under_written":
        under = under[:0x10] + b"\x00" + under[0x11:]
    drop = ()
    for name, offset in (("saved_esi_missing", OFF_SAVED_ESI), ("value_word_missing", OFF_VALUE),
                         ("name_word_missing", OFF_NAME), ("key_word_missing", OFF_KEY),
                         ("first_return_word_missing", OFF_FIRST),
                         ("second_return_word_missing", OFF_SECOND),
                         ("return_word_missing", OFF_RET)):
        if mutation == name:
            drop = (offset,)
    return {
        "events": events,
        "frame": frame_image(seed, case, mutation, drop),
        "under": under,
        "object": object_image(value, mutation),
        "flag": flag_image(mutation),
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": object_at if mutation == "ecx_is_object" else read_at,
        "edx": CLOBBER if mutation == "edx_not_kept" else incoming["edx"],
        "esi": object_at if mutation == "esi_not_restored" else incoming["esi"],
        "edi": CLOBBER if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_kept" else incoming["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "under", "object", "flag", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("registry_call_skipped", "store_call_skipped", "key_and_name_swapped",
             "type_word_is_one", "value_argument_is_zero", "value_read_at_plus_120",
             "store_argument_is_first_answer", "eax_at_store_is_value",
             "esi_at_calls_is_zero", "ecx_at_registry_is_zero",
             "saved_esi_missing", "value_word_missing", "type_word_survives",
             "name_word_missing", "key_word_missing", "first_return_word_missing",
             "second_return_word_missing", "return_word_missing", "first_site_is_second",
             "eax_is_first_answer", "eax_is_zero", "ecx_is_object", "esi_not_restored",
             "ebp_not_kept", "ebx_is_zero", "edi_not_kept", "edx_not_kept",
             "esp_off_by_four", "object_written", "flag_written", "band_under_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "under", "object", "flag"):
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
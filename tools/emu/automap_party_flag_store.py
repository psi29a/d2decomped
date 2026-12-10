# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0047d4d0 of game.exe 1.14d, the AutoMap Party flag stored into the options
object, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_party_flag_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047d4d0

`FUN_0047d4d0` (`0x47d4d0..0x47d4fb`, 44 bytes, `DumpBytes 0x47d4d0 0x47d4fc 0x2c 47d4d0.txt`,
2026-12-08):

    0047d4d0  PUSH ESI                        ; 56                 the caller's ESI, kept in the frame
    0047d4d1  MOV ESI,ECX                     ; 8b f1             the options object
    0047d4d3  CALL 0x004577b0                 ; e8 d8 a2 fd ff    the party value getter
    0047d4d8  TEST EAX,EAX                    ; 85 c0
    0047d4da  JZ 0x0047d4f2                   ; 74 16             a zero answer skips the rest
    0047d4dc  CALL 0x004577e0                 ; e8 ff a2 fd ff    automap_party_name_value_get
    0047d4e1  TEST EAX,EAX                    ; 85 c0
    0047d4e3  JZ 0x0047d4f2                   ; 74 0d
    0047d4e5  MOV EAX,0x1                     ; b8 01 00 00 00    the flag
    0047d4ea  MOV dword ptr [ESI + 0x124],EAX ; 89 86 24 01 00 00 the flag, into the field
    0047d4f0  POP ESI                         ; 5e
    0047d4f1  RET                             ; c3
    0047d4f2  XOR EAX,EAX                     ; 33 c0             both JZ land here
    0047d4f4  MOV dword ptr [ESI + 0x124],EAX ; 89 86 24 01 00 00 0, into the same field
    0047d4fa  POP ESI                         ; 5e
    0047d4fb  RET                             ; c3

`ESI` takes `ECX`, the options object. The first callee is `0x4577b0` (`MOV EAX,dword
ptr [0x007113e4]` then a plain `RET`, read with `Disasm 0x4577b0 0x4577d0` on
2026-12-08; it has no names.tsv row and is cited by address), the second is
`FUN_004577e0` (`automap_party_name_value_get`, names.tsv 004577e0, `MOV
EAX,dword ptr [0x007113e8]` then a plain `RET`). Both take no stack argument, so
their hooks pop none. `TEST EAX,EAX` / `JZ` is a zero test on each answer: when the
first answer is 0 the function stores 0 and returns; when it is not 0 the second
callee runs with `EAX` = that answer, and a 0 answer there also stores 0. Only when
both answers are not 0 does the field take 1, and `EAX` is the word stored on either
path -- not either answer. The store copies the dword into the field at object
`+0x124`, the slot [blended-shadows-value.md](blended-shadows-value.md) and
[resolution-value-and-mode.md](resolution-value-and-mode.md) read on the option
setters; it is a field copy, not a pointer store. `POP ESI` and the plain `RET` leave
the entry ESP + 4, `ECX` comes back as the object and `ESI` as `POP ESI` restored it.

`XrefsTo 0x47d4d0` (2026-12-08) lists no code call, four DATA references -- the
dwords at `0x71eda0`, `0x71eda4`, `0x7212d0` and `0x7212d4`, each holding this
address (docs/research/re/game-calls.tsv) -- and `build/gaps/functions.tsv`
(2026-12-08) counts 0 callers and 2 callees. `names.tsv` and `ui-module-frontier.md`
cite this address as the caller of `automap_party_name_value_get` that keeps 1 at
`[ECX+0x124]` when `0x4577b0` and that getter both answer nonzero; the disassembly
above is the reading behind those rows.

Watched memory is the 0x40 bytes of stack at the entry ESP - 0x20 (the saved `ESI` at
+0x1c, the return word of the last `CALL` that ran at +0x18, the return word
`emu.call` pushed at the entry word, with the words below and above as decoys), the
0x20 bytes under that frame, the 0x140 bytes of the options object (the field takes
the flag, the rest of it keeps the pattern the case installed), the 0x20 bytes at
`0x7113d0` -- the region holding both globals `DAT_007113e4` and `DAT_007113e8`, at
its +0x14 and +0x18, which this function only has the callees read --, the
registers, the `ESP` after the `RET`, `EIP == emu.RET_MAGIC` and the call events (the
tag of the callee, the `ESP` against the entry `ESP`, the return word each `CALL`
pushed and the seven registers). The two callees answer one word each per case and
those two words differ, so the model has to give the second call the first answer in
`EAX` and take the flag from the two of them; the case also carries the dword the
field holds before the call, different from the flag, from either answer and from 0
and 1, so a dropped store, a store at the wrong offset, a pointer store and a stored
answer all differ. The fixed cases put the two answers on (0, 0), (0, 1), (1, 0),
(1, 1), (`0x80000000`, 1), (1, `0x80000000`), (`0x7fffffff`, `0xffffffff`),
(`0xffffffff`, `0x7fffffff`), (2, `0xffff0000`) and (`0x12345678`, `0x9abcdef0`),
which reach both `JZ` arms on both tests and on the sign edge of each answer; the
random cases draw the two answers at random, an edge once out of five times and a
zero once out of four besides.

`--mutation-check` plants one defect at a time in the model: the calls (`call_skipped`,
`call_esp_is_zero`, `second_call_site_is_the_first`, `first_call_eax_is_zero`,
`second_call_eax_is_the_name_answer`, `zero_path_calls_the_second`, `ecx_at_call_is_incoming`,
`esi_at_first_call_is_incoming`, `edx_at_call_is_clobber`), the tests and the flag
(`first_test_is_signed`, `second_test_is_signed`, `first_answer_one_takes_the_zero_path`,
`second_answer_one_takes_the_zero_path`, `name_zero_keeps_the_flag`), the store
(`flag_store_dropped`, `zero_store_dropped`, `flag_is_the_party_answer`,
`flag_store_is_pointer`, `field_store_at_plus_120`), the registers (`eax_is_the_party_answer`,
`eax_is_incoming`, `ecx_is_incoming`, `esi_not_restored`, `ebp_not_kept`, `ebx_is_zero`,
`edi_not_kept`, `edx_not_kept`), the frame (`saved_esi_missing`, `call_return_word_missing`,
`return_word_missing`, `frame_site_is_the_first_call`), the `ESP` (`esp_off_by_four`)
and the sentinels (`object_written`, `globals_written`, `party_global_written`,
`band_under_written`).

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

FUNC = 0x47D4D0
NAME = "automap_party_flag_store"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("568bf1e8d8a2fdff85c07416e8ffa2fdff85c0740db801000000"
                      "8986240100005ec333c08986240100005ec3")
PARTY_GET = 0x4577B0                # MOV EAX,[0x7113e4], RET: no names.tsv row
NAME_GET = 0x4577E0                 # automap_party_name_value_get: MOV EAX,[0x7113e8], RET
STACK_WORDS = 0                     # neither callee takes an argument, both end on a plain RET
FIELD = 0x124                       # the option field of the object ECX names
OBJECT_SIZE = 0x140
OBJECT_SEED = 7                     # the pattern seed the object image is built with
PARTY_GLOBAL = 0x7113E4             # DAT_007113e4, the dword the first callee reads
NAME_GLOBAL = 0x7113E8              # DAT_007113e8, the dword the second callee reads
GLOBAL_WATCH_AT = 0x7113D0
WATCH = 0x20
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4             # emu.call pushes RET_MAGIC, no argument
SAVED_ESI = ENTRY_ESP - 4           # PUSH ESI
CALL_RETURN = ENTRY_ESP - 8         # the return word a CALL pushes, over the word the hook pops
ESP_AFTER_RET = ENTRY_ESP + 4       # the plain RET over the return word
BELOW, FRAME, UNDER = 0x20, 0x40, 0x20    # the frame band, and the band under it
OFF_SAVED_ESI, OFF_CALL = BELOW - 4, BELOW - 8
OFF_RET = BELOW                     # the entry word, RET_MAGIC
SITE_FIRST = FUNC + 8               # 0x47d4d8, past the first CALL
SITE_SECOND = FUNC + 0x11           # 0x47d4e1, past the second CALL
CLOBBER = 0x7A061C                  # what a callee could leave in a register it keeps
EDGES = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x0000FFFF, 0xFFFF0000)
PAIRS = ((0, 0), (0, 1), (1, 0), (1, 1), (0x80000000, 1), (1, 0x80000000),
         (0x7FFFFFFF, 0xFFFFFFFF), (0xFFFFFFFF, 0x7FFFFFFF), (2, 0xFFFF0000),
         (0x12345678, 0x9ABCDEF0))
OLD_BASE = 0x11220000               # the dword the field holds before the call
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def object_image(old, object_at, party, flag, mutation="", after=True):
    """The 0x140 bytes of the options object: the pattern with the case's old word at
    +0x124 before the call and, once the call ran, the word the store leaves there."""
    data = bytearray(pattern(OBJECT_SIZE, OBJECT_SEED))
    data[FIELD:FIELD + 4] = dword(old)
    if not after:
        return bytes(data)
    if mutation == "flag_store_dropped" or (mutation == "zero_store_dropped" and flag == 0):
        held = old
    elif mutation == "flag_is_the_party_answer":
        held = party & MASK
    elif mutation == "flag_store_is_pointer":
        held = object_at
    else:
        held = flag
    if mutation == "field_store_at_plus_120":
        data[FIELD - 4:FIELD] = dword(flag)
    elif mutation != "flag_store_dropped":
        data[FIELD:FIELD + 4] = dword(held)
    if mutation == "object_written":
        data[FIELD + 8:FIELD + 9] = b"\x00"
    return bytes(data)


def global_image(mutation=""):
    """The 0x20 bytes holding both globals, left as the case put them."""
    data = bytearray(pattern(WATCH, 5))
    if mutation == "globals_written":
        data[NAME_GLOBAL - GLOBAL_WATCH_AT:NAME_GLOBAL - GLOBAL_WATCH_AT + 4] = dword(1)
    if mutation == "party_global_written":
        data[PARTY_GLOBAL - GLOBAL_WATCH_AT:PARTY_GLOBAL - GLOBAL_WATCH_AT + 4] = dword(1)
    return bytes(data)


def frame_image(incoming, site, mutation="", drop=()):
    """The stack region as the call should leave it: the pattern with the saved ESI, the
    return word of the last CALL that ran and the return word emu.call pushed, from the
    case inputs."""
    data = bytearray(pattern(FRAME, 3))
    if mutation == "frame_site_is_the_first_call":
        site = SITE_FIRST
    writes = ((OFF_RET, emu.RET_MAGIC), (OFF_SAVED_ESI, incoming["esi"]), (OFF_CALL, site))
    for offset, entry in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(entry)
    return bytes(data)


class Rig:
    """One emulator with both callees hooked; each case re-rolls the two answers, the
    incoming registers, the old field word and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(PARTY_GET, self.on_party, STACK_WORDS)
        machine.hook(NAME_GET, self.on_name, STACK_WORDS)
        self.mutation = mutation
        self.object = machine.alloc(OBJECT_SIZE)
        self.events = ()
        self.answers = {}

    def on_party(self, machine):
        """The first callee: record the ESP it was entered at, the return word it reads
        and the registers, then answer with the case word."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("party", esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EAX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answers["party"]

    def on_name(self, machine):
        """The second callee, the same record: `EAX` holds the first answer here."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("name", esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EAX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answers["name"]

    def run(self, case):
        """(party, name, old, incoming): set the state, call the function with the object
        in ECX, and return what it did and left behind."""
        (party, name, old, incoming) = case
        machine = self.machine
        mu = machine.mu
        self.answers = {"party": party, "name": name}
        self.events = ()
        machine.mu.mem_write(self.object, object_image(old, self.object, party, 0,
                                                       after=False))
        machine.mu.mem_write(GLOBAL_WATCH_AT, global_image())
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, 3))
        machine.mu.mem_write(ENTRY_ESP - BELOW - UNDER, pattern(UNDER, 7))
        incoming = dict(incoming, ecx=self.object)
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "under": bytes(machine.read(ENTRY_ESP - BELOW - UNDER, UNDER)),
            "object": bytes(machine.read(self.object, OBJECT_SIZE)),
            "global": bytes(machine.read(GLOBAL_WATCH_AT, WATCH)),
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
    """(party, name, old, incoming): the two answers of both `JZ` arms, the sign edge of
    each answer on its own, and pairs whose two words differ, each with an old field
    word that is neither 0 nor 1 nor either answer."""
    return [(party, name, OLD_BASE + index, incoming_of(index))
            for index, (party, name) in enumerate(PAIRS)]


def answer(rng):
    """One callee answer: an edge once out of five times, otherwise a random dword that
    is 0 once out of four, so both `JZ` arms and the flag path all appear."""
    if rng.randrange(5) == 0:
        return rng.choice(EDGES)
    if rng.randrange(4) == 0:
        return 0
    return rng.getrandbits(32) or 1


def random_case(rng):
    """A random pair of answers, a random old field word that is neither 0 nor 1, and
    random incoming registers."""
    party, name = answer(rng), answer(rng)
    incoming = dict((register, rng.getrandbits(32)) for register in REGISTERS)
    old = rng.getrandbits(32)
    while old in (0, 1):
        old = rng.getrandbits(32)
    return (party, name, old, incoming)


def model(case, object_at, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    party getter answers, then -- unless that answer is 0 -- the party name getter
    answers, and the field at +0x124 takes 1 when both answers are not 0 and 0
    otherwise; EAX is the word stored and ECX and ESI keep what the function had."""
    (party, name, old, incoming) = case
    first = party & MASK != 0
    second_test = name & MASK != 0
    if mutation == "first_test_is_signed":
        first = not (party >> 31)
    if mutation == "second_test_is_signed":
        second_test = not (name >> 31)
    if mutation == "first_answer_one_takes_the_zero_path" and party == 1:
        first = False
    if mutation == "second_answer_one_takes_the_zero_path" and name == 1:
        second_test = False
    if mutation == "name_zero_keeps_the_flag":
        second_test = True
    second = first
    if mutation == "zero_path_calls_the_second":
        second = True
    if mutation == "second_call_skipped":
        second = False
    flag = 1 if first and second_test else 0
    events = ()
    call_edx = CLOBBER if mutation == "edx_at_call_is_clobber" else incoming["edx"]
    if mutation != "call_skipped":
        events += (("party", 0 if mutation == "call_esp_is_zero" else -8, SITE_FIRST,
                    incoming["ecx"] if mutation == "ecx_at_call_is_incoming" else object_at,
                    0 if mutation == "first_call_eax_is_zero" else incoming["eax"],
                    incoming["esi"] if mutation == "esi_at_first_call_is_incoming" else object_at,
                    call_edx, incoming["ebx"], incoming["edi"], incoming["ebp"]),)
    if second and mutation != "second_call_skipped":
        events += (("name", -8,
                    SITE_FIRST if mutation == "second_call_site_is_the_first" else SITE_SECOND,
                    object_at,
                    name if mutation == "second_call_eax_is_the_name_answer" else party & MASK,
                    object_at, call_edx, incoming["ebx"], incoming["edi"], incoming["ebp"]),)
    site = SITE_SECOND if second else SITE_FIRST
    drop = ()
    for name_, offset in (("saved_esi_missing", OFF_SAVED_ESI),
                          ("call_return_word_missing", OFF_CALL), ("return_word_missing", OFF_RET)):
        if mutation == name_:
            drop = (offset,)
    under = pattern(UNDER, 7)
    if mutation == "band_under_written":
        under = under[:0x10] + b"\x00" + under[0x11:]
    return {
        "events": events,
        "frame": frame_image(incoming, site, mutation, drop),
        "under": under,
        "object": object_image(old, object_at, party, flag, mutation),
        "global": global_image(mutation),
        "eax": (party & MASK if mutation == "eax_is_the_party_answer"
                else incoming["eax"] if mutation == "eax_is_incoming" else flag),
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": incoming["ecx"] if mutation == "ecx_is_incoming" else object_at,
        "edx": CLOBBER if mutation == "edx_not_kept" else incoming["edx"],
        "esi": 0 if mutation == "esi_not_restored" else incoming["esi"],
        "edi": CLOBBER if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_kept" else incoming["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "under", "object", "global", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("call_skipped", "call_esp_is_zero", "second_call_site_is_the_first",
             "first_call_eax_is_zero", "second_call_eax_is_the_name_answer",
             "zero_path_calls_the_second", "ecx_at_call_is_incoming",
             "esi_at_first_call_is_incoming", "edx_at_call_is_clobber",
             "first_test_is_signed", "second_test_is_signed",
             "first_answer_one_takes_the_zero_path", "second_answer_one_takes_the_zero_path",
             "name_zero_keeps_the_flag", "flag_store_dropped", "zero_store_dropped",
             "flag_is_the_party_answer", "flag_store_is_pointer", "field_store_at_plus_120",
             "eax_is_the_party_answer", "eax_is_incoming", "ecx_is_incoming",
             "esi_not_restored", "ebp_not_kept", "ebx_is_zero", "edi_not_kept",
             "edx_not_kept", "saved_esi_missing", "call_return_word_missing",
             "return_word_missing", "frame_site_is_the_first_call", "esp_off_by_four",
             "object_written", "globals_written", "party_global_written",
             "band_under_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "under", "object", "global"):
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
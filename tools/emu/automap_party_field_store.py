# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0047d4a0 of game.exe 1.14d, the value at DAT_007113e4 stored into the options
object, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_party_field_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0047d4a0

`FUN_0047d4a0` (`0x47d4a0..0x47d4af`, 16 bytes, `DumpBytes 0x47d4a0 0x47d4b0 0x10 47d4a0.txt`,
2026-12-08):

    0047d4a0  PUSH ESI                        ; 56                 the caller's ESI, kept in the frame
    0047d4a1  MOV ESI,ECX                     ; 8b f1             the options object
    0047d4a3  CALL 0x004577b0                 ; e8 08 a3 fd ff    the plain-RET read of DAT_007113e4
    0047d4a8  MOV dword ptr [ESI + 0x124],EAX ; 89 86 24 01 00 00 the answer, into the field
    0047d4ae  POP ESI                         ; 5e
    0047d4af  RET                             ; c3

`ESI` takes `ECX`, the options object, and `0x4577b0` runs with no stack argument:
`Disasm 0x4577b0 0x4577d0` (2026-12-08) shows `MOV EAX,dword ptr [0x007113e4]` then a
plain `RET`, five bytes and padding after them, so the hook of it pops none. That address
has no names.tsv row and is cited by address; the dword it reads, `DAT_007113e4`, is the
`AutoMap Party` value that `automap_party_value_set` (`FUN_004577c0`,
[ui-module-frontier.md](ui-module-frontier.md)) fills, the dword above the `AutoMap
Centers` one `FUN_00457750` fills, and the pair `0x457740` / `0x4577b0` sits before the
setters `0x457750` / `0x4577c0` the way `automap_centers_value_get` sits before its
setter. The answer lands in the dword at object `+0x124`, the field
[blended-shadows-value.md](blended-shadows-value.md) and
[resolution-value-and-mode.md](resolution-value-and-mode.md) read on the option setters;
the store copies the field, it does not keep a pointer. `POP ESI` and the plain `RET`
leave the entry ESP + 4, `EAX` comes back as the callee left it -- the store leaves it
alone -- `ECX` as the object, and `ESI` as `POP ESI` restored it. The frame keeps the
caller's `ESI` at the entry ESP - 4 and the `CALL` leaves its return word `0x47d4a8` at
the entry ESP - 8, over the word the hook pops with it. There is no branch in the
function and it writes the object field and nothing else. `XrefsTo 0x47d4a0`
(2026-12-08) lists no reference, and `build/gaps/functions.tsv` (2026-12-08) counts
0 callers and 1 callee. It is the twin of `FUN_0047d480`
(`automap_centers_field_store`, [option-field-stores.md](option-field-stores.md)), which
runs the same six instructions on `automap_centers_value_get`.

Watched memory is the 0x40 bytes of stack at the entry ESP - 0x20 (the saved `ESI` at
+0x1c, the return word `0x47d4a8` at +0x18, the return word `emu.call` pushed at the
entry word, with the words below and above as decoys), the 0x20 bytes under that frame,
the 0x140 bytes of the options object (the field takes the answer, the rest of it keeps
the pattern the case installed), the 0x20 bytes around `DAT_007113e4` -- the global the
callee reads and this function leaves --, the registers, the `ESP` after the `RET`,
`EIP == emu.RET_MAGIC` and the call event (the `ESP` against the entry `ESP`, the return
word it reads and the seven registers). The callee answers one word per case and the
case also carries the dword the field holds before the call, different from the answer,
so a dropped store, a store at the wrong offset and a pointer store all differ. The
fixed cases put the answer on 0, on 1, on 2, on `0x7fffffff`, on `0x80000000`, on
`0xffffffff`, on `0x0000ffff`, on `0xffff0000` and on a value beside them; the random
cases draw the answer at random, one on an edge once out of five times.

`--mutation-check` plants one defect at a time in the model: the call (`call_skipped`,
`call_stack_words_is_one`, `call_site_is_the_pop`, `ecx_at_call_is_zero`,
`esi_at_call_is_incoming`, `eax_at_call_is_zero`), the store
(`field_store_dropped`, `field_store_at_plus_120`, `field_store_is_zero`,
`field_store_is_object`, `field_keeps_the_old_word`), the answer and the registers
(`eax_is_zero`, `eax_is_the_old_word`, `ecx_is_answer`, `esi_not_restored`,
`ebp_not_kept`, `ebx_is_zero`, `edi_not_kept`, `edx_not_kept`), the frame
(`saved_esi_missing`, `call_return_word_missing`, `return_word_missing`), the stack
(`esp_off_by_four`) and the sentinels (`object_written`, `global_written`,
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

FUNC = 0x47D4A0
NAME = "automap_party_field_store"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("568bf1e808a3fdff8986240100005ec3")
GET = 0x4577B0                        # MOV EAX,[0x7113e4], RET: no names.tsv row
GET_STACK = 0                         # no argument and a plain RET
FIELD = 0x124                         # the option field of the object ECX names
OBJECT_SIZE = 0x140
OBJECT_SEED = 7                       # the pattern seed the object image is built with
GLOBAL_AT = 0x7113E4                  # DAT_007113e4, the global the callee reads
GLOBAL_WATCH_AT = 0x7113D4
WATCH = 0x20
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4             # emu.call pushes RET_MAGIC, no argument
SAVED_ESI = ENTRY_ESP - 4           # PUSH ESI
CALL_RETURN = ENTRY_ESP - 8         # the return word the CALL pushes, 0x47d4a8
ESP_AFTER_RET = ENTRY_ESP + 4       # the plain RET over the return word
BELOW, FRAME, UNDER = 0x20, 0x40, 0x20    # the frame band, and the band under it
OFF_SAVED_ESI, OFF_CALL = BELOW - 4, BELOW - 8
OFF_RET = BELOW                     # the entry word, RET_MAGIC
SITE = FUNC + 8                     # 0x47d4a8, past the CALL
SIBLING = FUNC + 0xE                # 0x47d4ae, POP ESI: what a wrong site would read
CLOBBER = 0x7A061C                  # what a callee could leave in a register it keeps
EDGES = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x0000FFFF, 0xFFFF0000)
ANSWERS = EDGES + (0x12345678,)
OLD_BASE = 0x11220000               # the dword the field holds before the call
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def object_image(old, object_at, answer=None, mutation=""):
    """The 0x140 bytes of the options object: the pattern with the case's old word at
    +0x124 before the call and, once the call ran, the word the store leaves there."""
    data = bytearray(pattern(OBJECT_SIZE, OBJECT_SEED))
    data[FIELD:FIELD + 4] = dword(old)
    if answer is not None:
        if mutation in ("field_store_dropped", "field_keeps_the_old_word"):
            held = old
        elif mutation == "field_store_is_zero":
            held = 0
        elif mutation == "field_store_is_object":
            held = object_at
        else:
            held = answer
        data[FIELD:FIELD + 4] = dword(held)
    if mutation == "field_store_at_plus_120":
        data[FIELD:FIELD + 4] = dword(old)
        data[FIELD - 4:FIELD] = dword(answer)
    if mutation == "object_written":
        data[FIELD + 8:FIELD + 9] = b"\x00"
    return bytes(data)


def global_image(mutation=""):
    """The 0x20 bytes around DAT_007113e4, left as the case put them."""
    data = bytearray(pattern(WATCH, 5))
    if mutation == "global_written":
        data[GLOBAL_AT - GLOBAL_WATCH_AT:GLOBAL_AT - GLOBAL_WATCH_AT + 4] = dword(1)
    return bytes(data)


def frame_image(incoming, mutation="", drop=()):
    """The stack region as the call should leave it: the pattern with the saved ESI, the
    return word the CALL leaves and the return word emu.call pushed, from the case
    inputs."""
    data = bytearray(pattern(FRAME, 3))
    site = SIBLING if mutation == "call_site_is_the_pop" else SITE
    writes = ((OFF_RET, emu.RET_MAGIC), (OFF_SAVED_ESI, incoming["esi"]), (OFF_CALL, site))
    for offset, entry in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(entry)
    return bytes(data)


class Rig:
    """One emulator with the callee hooked; each case re-rolls the answer, the incoming
    registers, the old field word and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(GET, self.on_get, GET_STACK)
        self.mutation = mutation
        self.object = machine.alloc(OBJECT_SIZE)
        self.events = ()
        self.answer = 0

    def on_get(self, machine):
        """The callee: record the ESP it was entered at, the return word it reads and the
        registers, then answer with the case word."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((esp - ENTRY_ESP, machine.r32(esp), mu.reg_read(UC_X86_REG_ECX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_ESI),
                         mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_EDI), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(answer, old, incoming): set the state, call the function with the object in
        ECX, and return what it did and left behind."""
        (answer, old, incoming) = case
        machine = self.machine
        mu = machine.mu
        self.answer = answer
        self.events = ()
        machine.mu.mem_write(self.object, object_image(old, self.object))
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
    """(answer, old, incoming): the answer on both sign edges, on 0, on 1 and on the two
    halves of a dword that differ, each with an old field word it differs from."""
    return [(answer, OLD_BASE + index, incoming_of(index))
            for index, answer in enumerate(ANSWERS)]


def random_case(rng):
    """A random answer and a random old field word that differs from it, an edge once out
    of five times, and random incoming registers."""
    answer = rng.choice(EDGES) if rng.randrange(5) == 0 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    old = rng.getrandbits(32)
    while old == answer:
        old = rng.getrandbits(32)
    return (answer, old, incoming)


def model(case, object_at, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    callee answers, the answer is copied into the field at +0x124 and comes back in EAX,
    and ECX and ESI keep what the function was given."""
    (answer, old, incoming) = case
    events = ()
    if mutation != "call_skipped":
        events += ((-8 if mutation != "call_stack_words_is_one" else -4,
                    SIBLING if mutation == "call_site_is_the_pop" else SITE,
                    0 if mutation == "ecx_at_call_is_zero" else object_at,
                    0 if mutation == "eax_at_call_is_zero" else incoming["eax"],
                    incoming["esi"] if mutation == "esi_at_call_is_incoming" else object_at,
                    incoming["edx"], incoming["ebx"], incoming["edi"], incoming["ebp"]),)
    eax = 0 if mutation == "eax_is_zero" else answer
    if mutation == "eax_is_the_old_word":
        eax = old
    drop = ()
    for name, offset in (("saved_esi_missing", OFF_SAVED_ESI),
                         ("call_return_word_missing", OFF_CALL), ("return_word_missing", OFF_RET)):
        if mutation == name:
            drop = (offset,)
    under = pattern(UNDER, 7)
    if mutation == "band_under_written":
        under = under[:0x10] + b"\x00" + under[0x11:]
    return {
        "events": events,
        "frame": frame_image(incoming, mutation, drop),
        "under": under,
        "object": object_image(old, object_at, None if mutation == "call_skipped" else answer,
                                mutation),
        "global": global_image(mutation),
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": answer if mutation == "ecx_is_answer" else object_at,
        "edx": CLOBBER if mutation == "edx_not_kept" else incoming["edx"],
        "esi": 0 if mutation == "esi_not_restored" else incoming["esi"],
        "edi": CLOBBER if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_kept" else incoming["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "under", "object", "global", "eax", "ebx", "ecx",
               "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("call_skipped", "call_stack_words_is_one", "call_site_is_the_pop",
             "ecx_at_call_is_zero", "esi_at_call_is_incoming", "eax_at_call_is_zero",
             "field_store_dropped", "field_store_at_plus_120", "field_store_is_zero",
             "field_store_is_object", "field_keeps_the_old_word", "eax_is_zero",
             "eax_is_the_old_word", "ecx_is_answer", "esi_not_restored", "ebp_not_kept",
             "ebx_is_zero", "edi_not_kept", "edx_not_kept", "saved_esi_missing",
             "call_return_word_missing", "return_word_missing", "esp_off_by_four",
             "object_written", "global_written", "band_under_written")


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
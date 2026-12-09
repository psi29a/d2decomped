# SPDX-License-Identifier: GPL-3.0-or-later
"""The second reply-word pick of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python logon_reply_word_2_pick.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051c3b0

`FUN_0051c3b0` (43 bytes, 0x51c3b0..0x51c3da) is the sibling of `FUN_0051c320`
(`logon_reply_word_pick`, src-logon-word-dispatch.md): it stores a global into
the object `ECX` points at and then picks a table entry by the reply word:

    0051c3b0  PUSH ESI
    0051c3b1  MOV ESI,ECX
    0051c3b3  CALL 0x00520b20            ; MOV EAX,[0x8822a0] ; RET
    0051c3b8  MOV dword ptr [ESI],EAX
    0051c3ba  CALL 0x0051a570            ; logon_reply_word_2_get
    0051c3bf  SUB EAX,0x0
    0051c3c2  POP ESI
    0051c3c3  JZ 0x0051c3d4              ; the word is 0
    0051c3c5  SUB EAX,0x1
    0051c3c8  JZ 0x0051c3cd              ; the word is 1
    0051c3ca  XOR EAX,EAX
    0051c3cc  RET
    0051c3cd  MOV CL,0x56
    0051c3cf  JMP 0x00520bf0             ; bnet_table_882128
    0051c3d4  MOV CL,0x31
    0051c3d6  JMP 0x00520bf0

`FUN_00520b20` answers with the global `0x8822a0` (`MOV EAX,[0x8822a0] ; RET`,
six bytes, no names.tsv row) where the first pick reads `0x8822a4`.
`FUN_00520bf0` is `bnet_table_882128` (names.tsv:1430, unnamed-frontier.md:202):
`MOVZX EAX,CL` then `MOV EAX,[EAX*4 + 0x882128]`, the per-id reply arrays
(docs/research/re/bnclient.md:161), and the two indices here, `0x31` and `0x56`,
are the pair `logon_word_send_pick` clears through `FUN_00520c00`. `FUN_0051a570`
is `logon_reply_word_2_get` ([src-logon-reply-words.md](src-logon-reply-words.md)).
`XrefsTo 0x51c3b0` on 2026-12-09 lists one reference, the data word at
`0x72fb40`, which is the slot `+0xa0` of the Bnclient API table at `0x72faa0`
(bnclient.md:12), so the function has no caller in the code. What `0x8822a0`
holds and what the two indices mean is not established from the image, so the
oracle claims the store, the two picks and the answer.

The three callees are hooked, so the observables of a case are the calls they saw
(address, return word, `ESP` delta from the entry, `ECX`), the object `ECX`
points at, the four object buffers and a scratch buffer that stay put, the 0x40
bytes below and at the entry `ESP`, the seven registers after the return and
`ESP`. The tail `JMP` ends the run at `emu.RET_MAGIC` the way a `RET` would.

The fixed cases walk twelve reply words (0, 1, 2, 3 and mixed patterns) with
their own stored value, table answer, registers, seed and object slot; the
random cases draw any dword for the word and the two answers.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only: d2d has no counterpart of this pick
(not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x51C3B0
NAME = "logon_reply_word_2_pick"
CALL_STORE = 0x520B20                   # MOV EAX,[0x8822a0] ; RET
CALL_WORD = 0x51A570                    # logon_reply_word_2_get
CALL_TABLE = 0x520BF0                   # bnet_table_882128
SITE_STORE = 0x51C3B8                   # the return word of the first CALL
SITE_WORD = 0x51C3BF                    # the return word of the second CALL
INDEX_NONE = 0x31                       # the pick for the word 0
INDEX_ONE = 0x56                        # the pick for the word 1
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("568bf1e8684700008906e8b1e1ffff83e8005e740f83e801740333c0c3"
                      "b156e91c480000b131e915480000")
MASK = 0xFFFFFFFF
WINDOW = 0x40
OBJECT = 16
OBJECTS = 4
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                 # the return word only: the function takes no argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
WORDS = (0x00000000, 0x00000001, 0x00000002, 0x00000003, 0xFFFFFFFF,
         0x80000000, 0x7FFFFFFF, 0xDEADBEEF, 0x12345678, 0x00000010,
         0x000000FF, 0x55555555)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def registers_of(index, stored, word):
    """Seven registers apart from the words the function handles."""
    return {"eax": (stored ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "edx": 0x60000000 + index,
            "esi": (word ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve (stored, word, answer) triples from the boundary patterns, each
    with its own registers, seed and one of the object slots."""
    cases = []
    for index, word in enumerate(WORDS):
        stored = (WORDS[(index + 5) % len(WORDS)] ^ index) & MASK
        answer = (0x3F000000 + 0x10101 * index) & MASK
        cases.append((stored, word, answer, registers_of(index, stored, word),
                      index + 5, index % OBJECTS))
    return cases


def random_case(rng):
    """Random stored value, reply word, table answer and registers."""
    word = rng.choice(WORDS) if rng.randrange(3) == 0 else rng.getrandbits(32)
    stored = rng.getrandbits(32)
    answer = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    return (stored, word, answer, incoming, rng.getrandbits(8),
            rng.randrange(OBJECTS))


def resolve(rig, raw):
    """A case with its object: (stored, word, answer, registers, seed, this,
    object slot). ECX carries this and ESI and EAX stay apart from the words."""
    (stored, word, answer, incoming, seed, index) = raw
    this = rig.object_of(index)
    kept = dict(incoming)
    kept["ecx"] = this
    kept["esi"] = (this ^ incoming["esi"] ^ seed) & MASK
    kept["eax"] = (answer ^ incoming["eax"] ^ seed) & MASK
    return (stored, word, answer, kept, seed, this, index)


def ecx_of(index, this):
    """MOV CL,imm replaces the low byte only: ECX keeps the object above it."""
    return (this & 0xFFFFFF00) | index


def pick_of(word):
    """The index the function hands to bnet_table_882128, or None."""
    if word == 0x00000000:
        return INDEX_NONE
    if word == 0x00000001:
        return INDEX_ONE
    return None


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the table answer is an input of the model, never a value read back
    from the hook."""
    (stored, word, answer, incoming, seed, this, slot_index) = case
    events = [(CALL_STORE, SITE_STORE, -8, this), (CALL_WORD, SITE_WORD, -8, this)]
    index = pick_of(word)
    if index is not None:
        events.append((CALL_TABLE, emu.RET_MAGIC, 0, ecx_of(index, this)))

    if mutation == "event_not_recorded":
        events = ()
    elif mutation == "event_store_site_off_by_one":
        events[0] = (CALL_STORE, SITE_STORE + 1, -8, this)
    elif mutation == "event_store_esp_delta_zero":
        events[0] = (CALL_STORE, SITE_STORE, 0, this)
    elif mutation == "event_store_ecx_is_zero":
        events[0] = (CALL_STORE, SITE_STORE, -8, 0)
    elif mutation == "event_word_missing":
        events = events[:1]
    elif mutation == "event_word_site_off_by_one":
        events[1] = (CALL_WORD, SITE_WORD + 1, -8, this)
    elif mutation == "event_order_swapped":
        events = [events[1], events[0]] + events[2:]
    elif mutation == "event_table_missing":
        events = events[:2]
    elif mutation == "event_table_esp_delta_off_by_four":
        events[-1] = (CALL_TABLE, emu.RET_MAGIC, -4, events[-1][3])
    elif mutation == "event_table_ecx_is_this":
        events[-1] = (CALL_TABLE, emu.RET_MAGIC, 0, this)
    elif mutation == "event_table_ecx_low_byte_kept":
        address, ret, delta, ecx = events[-1]
        events[-1] = (address, ret, delta, (ecx & 0xFFFFFF00) | INDEX_NONE)
    elif mutation == "event_table_ret_not_magic":
        events[-1] = (CALL_TABLE, SITE_WORD, 0, events[-1][3])

    kept = dict(incoming)
    kept["ecx"] = this                   # ECX keeps the object through the two calls
    kept["eax"] = answer if index is not None else 0
    if index is not None:
        kept["ecx"] = ecx_of(index, this)  # MOV CL,imm leaves the object's high bytes
    if mutation == "index_picks_swapped" and index is not None:
        other = INDEX_ONE if index == INDEX_NONE else INDEX_NONE
        kept["eax"] = answer
        events[-1] = (CALL_TABLE, emu.RET_MAGIC, 0, other)
    elif mutation == "index_off_by_one":
        kept["eax"] = answer if index is not None else 0
        if index is not None:
            events[-1] = (CALL_TABLE, emu.RET_MAGIC, 0, index + 1)
    elif mutation == "index_any_word_picks":
        kept["eax"] = answer
        events.append((CALL_TABLE, emu.RET_MAGIC, 0, ecx_of(INDEX_NONE, this)))
    elif mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_word":
        kept["eax"] = word
    elif mutation == "eax_is_stored":
        kept["eax"] = stored
    elif mutation == "tail_answer_is_zero":
        kept["eax"] = 0
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "esi_is_this":
        kept["esi"] = this
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "edx_not_kept":
        kept["edx"] = 0
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0

    objects = bytearray()
    for number in range(OBJECTS):
        block = pattern(OBJECT, (seed + 3 + number) & 0x7F)
        if number == slot_index:
            block = dword(stored) + block[4:]
        objects += block
    if mutation == "object_not_written":
        objects = bytearray()
        for number in range(OBJECTS):
            objects += pattern(OBJECT, (seed + 3 + number) & 0x7F)
    elif mutation == "object_is_word":
        objects = objects[:4] + dword(word) + objects[8:]
    elif mutation == "object_high_byte_missing":
        objects[3] = pattern(OBJECT, (seed + 3 + slot_index) & 0x7F)[3]
    elif mutation == "object_written_twice":
        objects = objects[:4] + dword(stored) + dword(stored) + objects[12:]
    elif mutation == "object_other_slot_written":
        other = (slot_index + 1) % OBJECTS
        base = other * OBJECT
        objects[base:base + 4] = dword(stored)

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 8:WINDOW - 4] = dword(SITE_WORD)    # the CALL word, the second over the first
    below[WINDOW - 4:WINDOW] = dword(incoming["esi"])  # the PUSH ESI word
    clean = pattern(WINDOW, seed)
    if mutation == "below_site_missing":
        below[WINDOW - 8:WINDOW - 4] = clean[WINDOW - 8:WINDOW - 4]
    elif mutation == "below_esi_missing":
        below[WINDOW - 4:WINDOW] = clean[WINDOW - 4:WINDOW]
    elif mutation == "below_site_is_store_site":
        below[WINDOW - 8:WINDOW - 4] = dword(SITE_STORE)
    elif mutation == "below_written":
        below[WINDOW - 12:WINDOW - 8] = dword(stored)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_caller_written":
        above[4:8] = dword(answer)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 4               # the tail JMP or the RET leaves the return word
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": tuple(events), "below": bytes(below), "above": bytes(above),
              "objects": bytes(objects), "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "below", "above", "objects", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_store_site_off_by_one",
             "event_store_esp_delta_zero", "event_store_ecx_is_zero",
             "event_word_missing", "event_word_site_off_by_one",
             "event_order_swapped", "event_table_missing",
             "event_table_esp_delta_off_by_four", "event_table_ecx_is_this",
             "event_table_ret_not_magic", "event_table_ecx_low_byte_kept",
             "index_picks_swapped",
             "index_off_by_one", "index_any_word_picks", "eax_is_incoming",
             "eax_is_word", "eax_is_stored", "tail_answer_is_zero",
             "ecx_is_zero", "esi_is_this", "esi_not_kept", "ebx_not_kept",
             "edx_not_kept", "edi_not_kept", "ebp_not_kept",
             "object_not_written", "object_is_word", "object_high_byte_missing",
             "object_written_twice", "object_other_slot_written",
             "below_site_missing", "below_esi_missing", "below_site_is_store_site",
             "below_written", "above_caller_written", "heap_written",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "objects", "scratch"):
        for position in range(min(len(got), len(want))):
            if got[position] != want[position]:
                return (f"first difference at +0x{position:x}: got=0x{got[position]:02x} "
                        f"want=0x{want[position]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case re-rolls the words, the registers and the
    sentinels around the object."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        machine.hook(CALL_STORE, lambda _emu_obj: self.on_store(), 0)
        machine.hook(CALL_WORD, lambda _emu_obj: self.on_word(), 0)
        machine.hook(CALL_TABLE, lambda _emu_obj: self.on_table(), 0)
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case points ECX at."""
        return self.objects[index % OBJECTS]

    def record(self, addr):
        """One hooked call: the address, the return word, the ESP delta from
        the entry and ECX."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((addr, self.machine.r32(esp), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX)),)

    def on_store(self):
        """FUN_00520b10: the global the function stores into the object."""
        self.record(CALL_STORE)
        return self.current[0]

    def on_word(self):
        """FUN_0051a570: the reply word the two SUBs test."""
        self.record(CALL_WORD)
        return self.current[1]

    def on_table(self):
        """FUN_00520bf0: the tail JMP, which ends the run at emu.RET_MAGIC."""
        self.record(CALL_TABLE)
        return self.current[2]

    def run(self, case):
        """Set the state, call the function with the object in ECX, and return
        what it did and left behind."""
        seed = case[4]
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.current = case
        for index, address in enumerate(self.objects):
            mu.mem_write(address, pattern(OBJECT, (seed + 3 + index) & 0x7F))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(case[3]))
        result = {"events": self.events,
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "objects": b"".join(bytes(mu.mem_read(a, OBJECT)) for a in self.objects),
                  "scratch": bytes(mu.mem_read(self.scratch, SCRATCH)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, raw in enumerate(cases):
        case = resolve(rig, raw)
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 4:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 4:08x}")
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()

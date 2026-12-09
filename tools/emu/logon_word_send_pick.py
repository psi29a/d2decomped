# SPDX-License-Identifier: GPL-3.0-or-later
"""The reply-word send pick of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python logon_word_send_pick.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051c350

`FUN_0051c350` (89 bytes, 0x51c350..0x51c3a8) takes `ECX` as the object and
`EDX` plus one stack word, clears a pair of reply slots by the reply word and
then sends:

    0051c350  PUSH EBP
    0051c351  MOV EBP,ESP
    0051c353  PUSH ESI
    0051c354  PUSH EDI
    0051c355  MOV ESI,EDX
    0051c357  MOV EDI,ECX
    0051c359  CALL 0x0051a570            ; logon_reply_word_2_get
    0051c35e  SUB EAX,0x0
    0051c361  JZ 0x0051c38a
    0051c363  SUB EAX,0x1
    0051c366  JZ 0x0051c370
    0051c368  POP EDI
    0051c369  XOR EAX,EAX
    0051c36b  POP ESI
    0051c36c  POP EBP
    0051c36d  RET 0x4                    ; the answer 0
    0051c370  MOV CL,0x56                ; the word 1
    0051c372  CALL 0x00520c00
    0051c377  MOV EAX,dword ptr [EBP + 0x8]
    0051c37a  PUSH EAX
    0051c37b  MOV EDX,ESI
    0051c37d  MOV ECX,EDI
    0051c37f  CALL 0x005221f0            ; its EAX is the answer
    0051c384  POP EDI
    0051c385  POP ESI
    0051c386  POP EBP
    0051c387  RET 0x4
    0051c38a  MOV CL,0x31                ; the word 0
    0051c38c  CALL 0x00520c00
    0051c391  MOV ECX,dword ptr [EBP + 0x8]
    0051c394  PUSH ECX
    0051c395  MOV EDX,ESI
    0051c397  MOV ECX,EDI
    0051c399  CALL 0x0051a7d0            ; the 0x31 CHANGEPASSWORD sender
    0051c39e  POP EDI
    0051c39f  MOV EAX,0x1
    0051c3a4  POP ESI
    0051c3a5  POP EBP
    0051c3a6  RET 0x4

`FUN_00520c00` (22 bytes, `MOVZX EAX,CL`, `ADD EAX,EAX` twice, `XOR ECX,ECX`,
then `MOV [EAX + 0x882128],ECX` and `MOV [EAX + 0x8822a8],ECX`) clears the pair
of per-id reply slots that `bnet_table_882128` (names.tsv:1430) reads; neither
`FUN_005221f0` nor `FUN_0051a7d0` has a names.tsv row, and both end in `RET 0x4`
(their epilogues at `0x522307` and `0x51a8e5`). `FUN_0051a7d0` is
the 0x31 CHANGEPASSWORD sender that [battlenet.md](../../design/battlenet.md)
line 55 lists. `XrefsTo 0x51c350` on 2026-12-09 lists one reference, the data
word at `0x72fb3c`, the slot `+0x9c` of the API table at `0x72faa0`
(bnclient.md:12). What the two indices and the answers mean is not established
from the image, so the oracle claims the clear, the send and the answer.

The four callees are hooked, so the observables of a case are the calls they saw
(address, return word, `ESP` delta from the entry, `ECX`, `EDX` and the word
below the return word), the object `ECX` points at, a scratch buffer and the
0x40 bytes below and at the entry `ESP`, the seven registers after the return
and `ESP`.

The fixed cases walk twelve reply words (0, 1, 2, 3 and mixed patterns) with
their own stack word, second argument, answer, registers, seed and object slot;
the random cases draw any dword. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only: d2d
has no counterpart of this pick (not compared).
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

FUNC = 0x51C350
NAME = "logon_word_send_pick"
CALL_WORD = 0x51A570                    # logon_reply_word_2_get
CALL_CLEAR = 0x520C00                   # clears 0x882128[n] and 0x8822a8[n]
CALL_SEND_ONE = 0x5221F0                # the send of the word 1 branch
CALL_SEND_ZERO = 0x51A7D0               # the 0x31 CHANGEPASSWORD sender
SITE_WORD = 0x51C35E                    # the return word of the first CALL
SITE_ONE = 0x51C384                     # the return word of the word 1 send
SITE_ZERO = 0x51C39E                    # the return word of the word 0 send
INDEX_ONE = 0x56
INDEX_ZERO = 0x31
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec56578bf28bf9e812e2ffff83e800742783e80174085f33c05e5dc20400"
                      "b156e8894800008b4508508bd68bcfe86c5e00005f5e5dc20400b131e86f480000"
                      "8b4d08518bd68bcfe832e4ffff5fb8010000005e5dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
OBJECT = 16
OBJECTS = 4
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                 # [ENTRY_ESP] the return word, [ENTRY_ESP + 4] the argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
WORDS = (0x00000000, 0x00000001, 0x00000002, 0x00000003, 0xFFFFFFFF,
         0x80000000, 0x7FFFFFFF, 0xDEADBEEF, 0x12345678, 0x00000010,
         0x000000FF, 0x55555555)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def registers_of(index, arg, second):
    """Seven registers apart from the words the function handles."""
    return {"eax": (arg ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index,
            "esi": (second ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve (stack word, second argument, answer) triples from the boundary
    patterns, each with its own registers, seed and one of the object slots."""
    cases = []
    for index, word in enumerate(WORDS):
        arg = (WORDS[(index + 5) % len(WORDS)] ^ index) & MASK
        second = (WORDS[(index + 3) % len(WORDS)] ^ (index << 1)) & MASK
        answer = (0x3F000000 + 0x10101 * index) & MASK
        cases.append((word, arg, second, answer, registers_of(index, arg, second),
                      index + 5, index % OBJECTS))
    return cases


def random_case(rng):
    """Random reply word, stack word, second argument, answer and registers."""
    word = rng.choice(WORDS) if rng.randrange(3) == 0 else rng.getrandbits(32)
    arg = rng.getrandbits(32)
    second = rng.getrandbits(32)
    answer = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    return (word, arg, second, answer, incoming, rng.getrandbits(8),
            rng.randrange(OBJECTS))


def resolve(rig, raw):
    """A case with its object: (word, arg, second, answer, registers, seed,
    this, object slot). ECX carries this, EDX the second argument and ESI and
    EAX stay apart from the words."""
    (word, arg, second, answer, incoming, seed, index) = raw
    this = rig.object_of(index)
    kept = dict(incoming)
    kept["ecx"] = this
    kept["edx"] = second
    kept["esi"] = (this ^ incoming["esi"] ^ seed) & MASK
    kept["eax"] = (arg ^ incoming["eax"] ^ seed) & MASK
    return (word, arg, second, answer, kept, seed, this, index)


def branch_of(word):
    """Which of the three paths the reply word takes: 1, 0 or None."""
    if word == 0x00000000:
        return 0
    if word == 0x00000001:
        return 1
    return None


def ecx_with(index, this):
    """MOV CL,imm replaces the low byte only: ECX keeps the object above it."""
    return (this & 0xFFFFFF00) | index


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model, never a value read back from a
    hook."""
    (word, arg, second, answer, incoming, seed, this, slot_index) = case
    path = branch_of(word)
    events = [(CALL_WORD, SITE_WORD, -16, this, second, incoming["edi"])]
    if path == 1:
        events.append((CALL_CLEAR, 0x51C377, -16, ecx_with(INDEX_ONE, this),
                       second, incoming["edi"]))
        events.append((CALL_SEND_ONE, SITE_ONE, -20, this, second, arg))
    elif path == 0:
        events.append((CALL_CLEAR, 0x51C391, -16, ecx_with(INDEX_ZERO, this),
                       second, incoming["edi"]))
        events.append((CALL_SEND_ZERO, SITE_ZERO, -20, this, second, arg))

    if mutation == "event_not_recorded":
        events = ()
    elif mutation == "event_word_site_off_by_one":
        events[0] = (CALL_WORD, SITE_WORD + 1, -16, this, second, incoming["edi"])
    elif mutation == "event_word_esp_delta_zero":
        events[0] = (CALL_WORD, SITE_WORD, 0, this, second, incoming["edi"])
    elif mutation == "event_word_edx_is_zero":
        events[0] = (CALL_WORD, SITE_WORD, -16, this, 0, incoming["edi"])
    elif mutation == "event_clear_missing":
        events = events[:1]
    elif mutation == "event_clear_site_off_by_one":
        head = events[1]
        events[1] = (head[0], head[1] + 1, head[2], head[3], head[4], head[5])
    elif mutation == "event_clear_index_swapped":
        head = events[1]
        other = INDEX_ZERO if path == 1 else INDEX_ONE
        events[1] = (head[0], head[1], head[2], ecx_with(other, this), head[4], head[5])
    elif mutation == "event_clear_ecx_is_this":
        head = events[1]
        events[1] = (head[0], head[1], head[2], this, head[4], head[5])
    elif mutation == "event_clear_ecx_high_bytes_cleared":
        head = events[1]
        events[1] = (head[0], head[1], head[2], head[3] & 0xFF, head[4], head[5])
    elif mutation == "event_send_missing":
        events = events[:2]
    elif mutation == "event_send_site_off_by_one":
        head = events[2]
        events[2] = (head[0], head[1] + 1, head[2], head[3], head[4], head[5])
    elif mutation == "event_send_ecx_is_zero":
        head = events[2]
        events[2] = (head[0], head[1], head[2], 0, head[4], head[5])
    elif mutation == "event_send_edx_is_zero":
        head = events[2]
        events[2] = (head[0], head[1], head[2], head[3], 0, head[5])
    elif mutation == "event_send_arg_is_zero":
        head = events[2]
        events[2] = (head[0], head[1], head[2], head[3], head[4], 0)
    elif mutation == "event_send_arg_is_second":
        head = events[2]
        events[2] = (head[0], head[1], head[2], head[3], head[4], second)
    elif mutation == "event_send_is_the_other_one":
        head = events[2]
        other = CALL_SEND_ZERO if path == 1 else CALL_SEND_ONE
        events[2] = (other, head[1], head[2], head[3], head[4], head[5])
    elif mutation == "event_order_swapped":
        events = [events[0], events[2], events[1]]

    kept = dict(incoming)
    kept["ecx"] = this                   # the two MOVs put this back before the send
    kept["edx"] = second
    if path == 1:
        kept["eax"] = answer             # the send's own answer passes through
    elif path == 0:
        kept["eax"] = 1                  # MOV EAX,0x1 after the sender
    else:
        kept["eax"] = 0                  # XOR EAX,EAX
    if mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_word":
        kept["eax"] = word
    elif mutation == "eax_is_arg":
        kept["eax"] = arg
    elif mutation == "send_answer_is_zero":
        kept["eax"] = 0
    elif mutation == "zero_path_answer_is_zero":
        kept["eax"] = 0
    elif mutation == "zero_path_answer_is_send_answer":
        kept["eax"] = answer
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "edx_is_zero":
        kept["edx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "esi_is_this":
        kept["esi"] = this
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "edi_is_this":
        kept["edi"] = this
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0

    objects = bytearray()
    for number in range(OBJECTS):
        objects += pattern(OBJECT, (seed + 3 + number) & 0x7F)
    if mutation == "object_written":
        base = slot_index * OBJECT
        objects = objects[:base] + dword(arg) + objects[base + 4:]

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])   # the PUSH EBP word
    below[WINDOW - 8:WINDOW - 4] = dword(incoming["esi"])
    below[WINDOW - 12:WINDOW - 8] = dword(incoming["edi"])
    clean = pattern(WINDOW, seed)
    if path is None:
        below[WINDOW - 16:WINDOW - 12] = dword(SITE_WORD)  # the popped return word
    else:
        below[WINDOW - 16:WINDOW - 12] = dword(arg)        # the pushed argument
        site = SITE_ONE if path == 1 else SITE_ZERO
        below[WINDOW - 20:WINDOW - 16] = dword(site)
    if mutation == "below_ebp_missing":
        below[WINDOW - 4:WINDOW] = clean[WINDOW - 4:WINDOW]
    elif mutation == "below_esi_missing":
        below[WINDOW - 8:WINDOW - 4] = clean[WINDOW - 8:WINDOW - 4]
    elif mutation == "below_edi_missing":
        below[WINDOW - 12:WINDOW - 8] = clean[WINDOW - 12:WINDOW - 8]
    elif mutation == "below_arg_is_zero":
        below[WINDOW - 16:WINDOW - 12] = dword(0)
    elif mutation == "below_site_missing":
        below[WINDOW - 16:WINDOW - 12] = clean[WINDOW - 16:WINDOW - 12]
    elif mutation == "below_written":
        below[WINDOW - 24:WINDOW - 20] = dword(answer)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(arg)              # the argument RET 0x4 pops
    if mutation == "above_caller_written":
        above[8:12] = dword(arg)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 8                 # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8
    elif mutation == "esp_off_by_twelve":
        esp -= 12

    result = {"events": tuple(events), "below": bytes(below), "above": bytes(above),
              "objects": bytes(objects), "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "below", "above", "objects", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_word_site_off_by_one",
             "event_word_esp_delta_zero", "event_word_edx_is_zero",
             "event_clear_missing", "event_clear_site_off_by_one",
             "event_clear_index_swapped", "event_clear_ecx_is_this",
             "event_clear_ecx_high_bytes_cleared", "event_send_missing",
             "event_send_site_off_by_one", "event_send_ecx_is_zero",
             "event_send_edx_is_zero", "event_send_arg_is_zero",
             "event_send_arg_is_second", "event_send_is_the_other_one",
             "event_order_swapped", "eax_is_incoming", "eax_is_word",
             "eax_is_arg", "send_answer_is_zero", "zero_path_answer_is_zero",
             "zero_path_answer_is_send_answer", "ecx_is_zero", "edx_is_zero",
             "esi_not_kept", "esi_is_this", "edi_not_kept", "edi_is_this",
             "ebp_not_kept", "ebx_not_kept", "object_written",
             "below_ebp_missing", "below_esi_missing", "below_edi_missing",
             "below_arg_is_zero", "below_site_missing", "below_written",
             "above_caller_written", "heap_written", "esp_off_by_four",
             "esp_off_by_eight", "esp_off_by_twelve")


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
        machine.hook(CALL_WORD, lambda _emu_obj: self.on_call(CALL_WORD, 0), 0)
        machine.hook(CALL_CLEAR, lambda _emu_obj: self.on_call(CALL_CLEAR, 0), 0)
        machine.hook(CALL_SEND_ONE, lambda _emu_obj: self.on_call(CALL_SEND_ONE, 3), 1)
        machine.hook(CALL_SEND_ZERO, lambda _emu_obj: self.on_call(CALL_SEND_ZERO, 3), 1)
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case points ECX at."""
        return self.objects[index % OBJECTS]

    def on_call(self, addr, field):
        """One hooked call: the address, the return word, the ESP delta from
        the entry, ECX, EDX and the word above the return word; the answer is
        the case field `field`, which is the reply word for the two lookups
        and the send answer for the two sends."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((addr, self.machine.r32(esp), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         self.machine.r32(esp + 4)),)
        return self.current[field]

    def run(self, case):
        """Set the state, call the function with the object in ECX and one
        stack word, and return what it did and left behind."""
        seed = case[5]
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.current = case
        for index, address in enumerate(self.objects):
            mu.mem_write(address, pattern(OBJECT, (seed + 3 + index) & 0x7F))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, case[1], limit=CALL_LIMIT, regs=dict(case[4]))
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
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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

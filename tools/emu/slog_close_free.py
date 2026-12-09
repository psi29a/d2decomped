# SPDX-License-Identifier: GPL-3.0-or-later
"""The slog close-and-free wrapper of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python slog_close_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00518bd0

`FUN_00518bd0` (thiscall, `ret 4`, 42 bytes 0x518bd0..0x518bf9) takes this in
ECX and one 32-bit word on the stack. It closes the log whose id is the dword at
this, then frees this when the argument's bit 0 is set, and answers with this:

    00518bd0  PUSH EBP                        ; 55
    00518bd1  MOV EBP,ESP                     ; 8b ec
    00518bd3  PUSH ESI                        ; 56            the incoming ESI, saved
    00518bd4  MOV ESI,ECX                     ; 8b f1         ESI = this
    00518bd6  MOV EAX,[ESI]                   ; 8b 06         the log id word
    00518bd8  PUSH EAX                        ; 50
    00518bd9  CALL 0x0041fd00                 ; e8 22 71 f0 ff  the log close
    00518bde  TEST byte ptr [EBP + 0x8],0x1   ; f6 45 08 01    the argument's bit 0
    00518be2  JZ 0x00518bf3                   ; 74 0f
    00518be4  PUSH 0x0                        ; 6a 00         flags
    00518be6  PUSH -0x1                       ; 6a ff          line
    00518be8  PUSH 0x6cc824                   ; 68 24 c8 6c 00 the tag, the string "delete"
    00518bed  PUSH ESI                        ; 56            this
    00518bee  CALL 0x00412650                 ; e8 5d 9a ef ff  SMemFree
    00518bf3  MOV EAX,ESI                     ; 8b c6         the answer is this
    00518bf5  POP ESI                         ; 5e
    00518bf6  POP EBP                         ; 5d
    00518bf7  RET 0x4                         ; c2 04 00

`FUN_0041fd00` (58 bytes, win32.tsv:65 lists it with CloseHandle;
source-frontier.md:51 describes it as the close a log still open goes through)
takes the id word and cleans it with its own `RET 0x4`, and `FUN_00412650`
(`SMemFree(ptr, file, line, flags)`, chat-ignorelist.md:172) cleans its four
words with the `RET 0x10` of `0x4126a0`, so the oracle hooks the first with
nstack 1 and the second with nstack 4. Both answers are dropped: the close's
`EAX` is overwritten on the way out and the free's by `MOV EAX,ESI`, and the
two `POP`s bring back the incoming `ESI` and `EBP` the prologue saved. `ECX`
keeps this throughout. `XrefsTo 0x518bd0` on 2026-12-09 lists no reference.

The hooks read the call site (the return word at `[ESP]`), the frame words and
the seven registers, record one event each and return the case's answer, which
the stub puts in `EAX`; they write no register of their own, so the `EAX` of
the second call is the answer of the first. The object the case points this at
carries the id word the wrapper reads and nothing else it may touch.

The observables of a case: the hook events in order (the close, then the free
when the argument's bit 0 is set), the seven registers after the return, `ESP`,
`EIP == emu.RET_MAGIC`, the 0x40 bytes below and at the entry `ESP` (the frame
and the caller's words above), the four object buffers and a heap buffer the
wrapper must not touch.

The fixed cases walk twelve (id word, argument) pairs, six of them with the
argument's bit 0 clear and six with it set, the id word from the word edges,
each with its own two answers, seed, registers and one of the four object
buffers. The random cases draw any dwords, half of them with the argument's bit
0 set. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. No callee body is run. Checks game.exe only: d2d logs
through `d2d::log`, with no counterpart of this function (not compared).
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

FUNC = 0x518BD0
NAME = "slog_close_free"
CLOSE = 0x41FD00                      # the log close: win32.tsv:65, source-frontier.md:51
FREE = 0x412650                       # SMemFree(ptr, file, line, flags): chat-ignorelist.md:172
SITE_CLOSE = 0x518BDE                 # the word the CALL of 0x518bd9 pushes
SITE_FREE = 0x518BF3                  # the word the CALL of 0x518bee pushes
TAG = 0x6CC824                        # the string "delete"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec568bf18b0650e82271f0fff6450801740f6a006aff6824c86c00"
                      "56e85d9aefff8bc65e5dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SCRATCH = 0x80
OBJECT = 0x10
OBJECTS = 4
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8              # the return word plus the one argument
FRAME_CLOSE = ENTRY_ESP - 16         # the ESP the CALL of 0x518bd9 leaves
FRAME_FREE = ENTRY_ESP - 28          # the ESP the CALL of 0x518bee leaves
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ARG_WORDS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
             0x00800000, 0x3F800000, 0x40000000, 0xDEADBEEF, 0x12345678,
             0x55555555, 0x00000999)
FLAGS = (0x00000000, 0x00000001, 0x00000002, 0x00000003, 0x80000000,
         0xFFFFFFFF, 0x7FFFFFFF, 0x00800000, 0x00000100, 0x55555555,
         0x2AAAAAAB, 0x00000005)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def registers_of(index, word, flags):
    """Seven registers apart from the words the function handles."""
    return {"eax": (word ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "edx": 0x60000000 + index,
            "esi": (flags ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve (id word, argument) pairs, six with the argument's bit 0 clear
    and six with it set, each with its own answers, seed, registers and one of
    the four object buffers."""
    cases = []
    for index, word in enumerate(ARG_WORDS):
        flags = FLAGS[index]
        answer = (0x3F000000 + 0x10101 * index) & MASK
        other = (0x12000000 - 0x10101 * index) & MASK
        cases.append((word, flags, answer, other, registers_of(index, word, flags),
                      index + 5, index % OBJECTS))
    return cases


def random_case(rng):
    """Random id word, argument, answers and registers."""
    word = rng.choice(ARG_WORDS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    flags = rng.getrandbits(32)
    if rng.randrange(2):
        flags |= 1
    answer = rng.getrandbits(32)
    other = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    return (word, flags, answer, other, incoming, rng.getrandbits(8),
            rng.randrange(OBJECTS))


def resolve(rig, raw):
    """A case with its object: (id word, argument, answers, registers, seed,
    this, object index). ECX carries this and ESI and EAX stay apart."""
    (word, flags, answer, other, incoming, seed, index) = raw
    this = rig.object_of(index)
    kept = dict(incoming)
    kept["ecx"] = this
    kept["esi"] = (this ^ incoming["esi"] ^ seed) & MASK
    kept["eax"] = (word ^ incoming["eax"] ^ seed) & MASK
    return (word, flags, answer, other, kept, seed, this, index)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the two answers are inputs of the model and the wrapper drops both,
    never values read back from the hooks."""
    (word, flags, answer, other, incoming, seed, this, slot_index) = case
    closes = bool(flags & 1)
    close_event = (CLOSE, SITE_CLOSE, FRAME_CLOSE - ENTRY_ESP, word,
                   incoming["esi"], incoming["ebp"], this, incoming["edx"],
                   word, incoming["ebx"], this, incoming["edi"], ENTRY_ESP - 4)
    free_event = (FREE, SITE_FREE, FRAME_FREE - ENTRY_ESP, this, TAG, MASK, 0,
                  incoming["esi"], incoming["ebp"], this, incoming["edx"],
                  answer, incoming["ebx"], this, incoming["edi"], ENTRY_ESP - 4)
    events = [close_event] + ([free_event] if closes else [])
    if mutation == "event_not_recorded":
        events = []
    elif mutation == "event_site_off_by_one":
        events = [((close_event[0], SITE_CLOSE + 1) + close_event[2:],)] + events[1:]
    elif mutation == "event_esp_delta_zero":
        events = [((close_event[0], close_event[1], 0) + close_event[3:],)] + events[1:]
    elif mutation == "event_esp_delta_off_by_four":
        events = [((close_event[0], close_event[1], FRAME_CLOSE - ENTRY_ESP + 4)
                   + close_event[3:],)] + events[1:]
    elif mutation == "event_word_is_this":
        events = [((close_event[0], close_event[1], close_event[2], this)
                   + close_event[4:],)] + events[1:]
    elif mutation == "event_word_is_zero":
        events = [((close_event[0], close_event[1], close_event[2], 0)
                   + close_event[4:],)] + events[1:]
    elif mutation == "event_saved_esi_is_zero":
        events = [((close_event[0], close_event[1], close_event[2], close_event[3], 0)
                   + close_event[5:],)] + events[1:]
    elif mutation == "event_ecx_is_zero":
        events = [((close_event[0], close_event[1], close_event[2], close_event[3],
                    close_event[4], close_event[5], 0) + close_event[7:],)] + events[1:]
    elif mutation == "event_edx_is_zero":
        events = [((close_event[0], close_event[1], close_event[2], close_event[3],
                    close_event[4], close_event[5], close_event[6], 0)
                   + close_event[8:],)] + events[1:]
    elif mutation == "event_eax_is_incoming":
        events = [((close_event[0], close_event[1], close_event[2], close_event[3],
                    close_event[4], close_event[5], close_event[6], close_event[7],
                    incoming["eax"]) + close_event[9:],)] + events[1:]
    elif mutation == "event_esi_is_incoming":
        events = [((close_event[0], close_event[1], close_event[2], close_event[3],
                    close_event[4], close_event[5], close_event[6], close_event[7],
                    close_event[8], close_event[9], incoming["esi"])
                   + close_event[11:],)] + events[1:]
    elif mutation == "event_free_never":
        events = events[:1]
    elif mutation == "event_free_always":
        if not closes:
            events = events + [free_event]
    elif closes and mutation == "event_free_site_off_by_one":
        events = events[:1] + [(free_event[0], SITE_FREE + 1) + free_event[2:]]
    elif closes and mutation == "event_free_pointer_is_zero":
        events = events[:1] + [(free_event[0], free_event[1], free_event[2], 0)
                               + free_event[4:]]
    elif closes and mutation == "event_free_tag_is_zero":
        events = events[:1] + [(free_event[0], free_event[1], free_event[2],
                                free_event[3], 0) + free_event[5:]]
    elif closes and mutation == "event_free_line_is_zero":
        events = events[:1] + [(free_event[0], free_event[1], free_event[2],
                                free_event[3], free_event[4], 0) + free_event[6:]]
    elif closes and mutation == "event_free_flags_is_one":
        events = events[:1] + [(free_event[0], free_event[1], free_event[2],
                                free_event[3], free_event[4], free_event[5], 1)
                               + free_event[8:]]
    elif closes and mutation == "event_free_eax_is_zero":
        events = events[:1] + [(free_event[0], free_event[1], free_event[2],
                                free_event[3], free_event[4], free_event[5],
                                free_event[6], free_event[7], free_event[8],
                                free_event[9], free_event[10], 0) + free_event[13:]]

    kept = dict(incoming)
    kept["eax"] = this
    kept["ecx"] = this
    if mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_word":
        kept["eax"] = word
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "edx_not_kept":
        kept["edx"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "esi_is_this":
        kept["esi"] = this
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 16:WINDOW - 12] = dword(SITE_CLOSE)   # the word the CALL pushed
    below[WINDOW - 12:WINDOW - 8] = dword(word)          # the PUSH EAX word
    below[WINDOW - 8:WINDOW - 4] = dword(incoming["esi"])
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])    # the PUSH EBP word
    clean = pattern(WINDOW, seed)
    if closes:
        below[WINDOW - 28:WINDOW - 24] = dword(SITE_FREE)
        below[WINDOW - 24:WINDOW - 20] = dword(this)
        below[WINDOW - 20:WINDOW - 16] = dword(TAG)
        below[WINDOW - 16:WINDOW - 12] = dword(MASK)
        below[WINDOW - 12:WINDOW - 8] = dword(0)
    if mutation == "below_site_missing":
        below[WINDOW - 16:WINDOW - 12] = clean[WINDOW - 16:WINDOW - 12]
    elif mutation == "below_word_missing":
        below[WINDOW - 12:WINDOW - 8] = clean[WINDOW - 12:WINDOW - 8]
    elif mutation == "below_esi_missing":
        below[WINDOW - 8:WINDOW - 4] = clean[WINDOW - 8:WINDOW - 4]
    elif mutation == "below_ebp_missing":
        below[WINDOW - 4:WINDOW] = clean[WINDOW - 4:WINDOW]
    elif mutation == "below_free_frame_missing" and closes:
        for offset in range(28, 8, -4):
            below[WINDOW - offset:WINDOW - offset + 4] = \
                clean[WINDOW - offset:WINDOW - offset + 4]
    elif mutation == "below_written":
        below[WINDOW - 32:WINDOW - 28] = dword(answer)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(flags)
    if mutation == "above_caller_written":
        above[8:12] = dword(answer)

    objects = bytearray()
    for index in range(OBJECTS):
        block = pattern(OBJECT, (seed + 3 + index) & 0x7F)
        if index == slot_index:
            block = dword(word) + block[4:]
        objects += block
    if mutation == "object_written":
        objects = objects[:4] + b"\x00" + objects[5:]

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 8        # the callees clean their words and the RET 0x4 the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": tuple(events), "below": bytes(below), "above": bytes(above),
              "objects": bytes(objects), "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "below", "above", "objects", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_site_off_by_one", "event_esp_delta_zero",
             "event_esp_delta_off_by_four", "event_word_is_this", "event_word_is_zero",
             "event_saved_esi_is_zero", "event_ecx_is_zero", "event_edx_is_zero",
             "event_eax_is_incoming", "event_esi_is_incoming", "event_free_never",
             "event_free_always", "event_free_site_off_by_one",
             "event_free_pointer_is_zero", "event_free_tag_is_zero",
             "event_free_line_is_zero", "event_free_flags_is_one",
             "event_free_eax_is_zero", "eax_is_incoming", "eax_is_word",
             "ecx_is_zero", "edx_not_kept", "ebx_not_kept", "esi_is_this",
             "edi_not_kept", "ebp_not_kept", "below_site_missing",
             "below_word_missing", "below_esi_missing", "below_ebp_missing",
             "below_free_frame_missing", "below_written", "object_written",
             "above_caller_written", "heap_written", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "objects", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the log close and SMemFree hooked; each case re-rolls
    the words, the answers and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        machine.hook(CLOSE, lambda emu_obj: self.on_close(emu_obj), 1)
        machine.hook(FREE, lambda emu_obj: self.on_free(emu_obj), 4)
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case points this at."""
        return self.objects[index % OBJECTS]

    def frame(self, machine, esp, count):
        """The `count` frame words above the return and the seven registers."""
        mu = machine.mu
        words = tuple(machine.r32(esp + 4 + 4 * step) for step in range(count))
        return words + tuple(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
                             for name in ("ecx", "edx", "eax", "ebx", "esi", "edi", "ebp"))

    def on_close(self, machine):
        """The hooked log close: record the call, then answer with the case's
        close answer, which the wrapper drops."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((CLOSE, machine.r32(esp), esp - ENTRY_ESP)
                        + self.frame(machine, esp, 3),)
        (_, _, answer, _, _, _, _, _) = self.current
        return answer        # the hook leaves the registers alone

    def on_free(self, machine):
        """The hooked SMemFree: record the call, then answer with the case's
        second answer, which the wrapper drops."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((FREE, machine.r32(esp), esp - ENTRY_ESP)
                        + self.frame(machine, esp, 6),)
        (_, _, _, other, _, _, _, _) = self.current
        return other        # the hook leaves the registers alone


def run(rig, case):
    """Set the state, call the function with this in ECX, and return what it
    did and left behind."""
    (word, flags, _, _, _, seed, this, _) = case
    machine = rig.machine
    mu = machine.mu
    rig.events = ()
    rig.current = case
    for index, address in enumerate(rig.objects):
        mu.mem_write(address, pattern(OBJECT, (seed + 3 + index) & 0x7F))
    mu.mem_write(this, dword(word))
    mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
    mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
    mu.mem_write(rig.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
    machine.call(FUNC, flags, limit=CALL_LIMIT, regs=dict(case[4]))
    result = {"events": rig.events,
              "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
              "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
              "objects": b"".join(bytes(mu.mem_read(a, OBJECT)) for a in rig.objects),
              "scratch": bytes(mu.mem_read(rig.scratch, SCRATCH)),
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
        got = run(rig, case)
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
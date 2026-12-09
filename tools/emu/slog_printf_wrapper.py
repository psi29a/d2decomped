# SPDX-License-Identifier: GPL-3.0-or-later
"""The slog_printf wrapper of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python slog_printf_wrapper.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00518ba0

`FUN_00518ba0` (thiscall, `ret 4`, 22 bytes 0x518ba0..0x518bb6) takes this in
ECX and one 32-bit word on the stack, reads the dword at this and forwards the
two words to `slog_printf` (`FUN_00420190`, names.tsv: the record's buffer
formatted with vsprintf, also to `OutputDebugStringA` while `DAT_007790ac`):

    00518ba0  PUSH EBP                        ; 55
    00518ba1  MOV EBP,ESP                     ; 8b ec
    00518ba3  MOV EAX,[EBP + 0x8]             ; 8b 45 08      arg, the stack argument
    00518ba6  MOV ECX,[ECX]                   ; 8b 09         [this], the log word
    00518ba8  PUSH EAX                        ; 50            arg
    00518ba9  PUSH ECX                        ; 51            [this]
    00518baa  CALL 0x00420190                 ; e8 e1 75 f0 ff
    00518baf  ADD ESP,0x8                     ; 83 c4 08      the caller cleans the two words
    00518bb2  POP EBP                         ; 5d
    00518bb3  RET 0x4                         ; c2 04 00

The callee takes the two words on the stack, `[this]` first and then the
argument, the last pushed first, and it cleans nothing: the wrapper's
`ADD ESP, 0x8` takes the two words back and the `RET 0x4` takes the incoming
argument, so the oracle hooks the callee with nstack 0. In the callee
`[EBP + 0x8]` is `[this]` and `[EBP + 0xc]` is the argument; `0x4201b1` moves
the second into `EDX` and pushes it as the vsprintf format of `0x682da1`, and
the first stays in `EDI` across the record lookup `FUN_0041fa80` that `0x42019f`
runs with `ECX` = `[this]`.

The wrapper keeps no answer of its own: nothing between the `CALL` and the
`RET` writes `EAX`, so the callee's `EAX` passes through. `ECX` leaves holding
`[this]` (the `MOV ECX,[ECX]` of `0x518ba6` and a callee that leaves `ECX`
alone), `EBP` comes back through the `PUSH EBP` / `POP EBP` pair and the other
four registers keep the values they went in with. `XrefsTo 0x518ba0` on
2026-12-09 lists no reference, so the consumers of the two words stay unknown
from the image.

The callee's own body is not run. The hook reads the call site (the return
word at `[ESP]`), the three frame words at `[ESP + 4]`, `[ESP + 8]` and
`[ESP + 12]` and the seven registers, records them as one event and returns
the case's answer, which the stub puts in `EAX`. It writes no register of its
own. The object the case points `this` at carries one dword the wrapper reads
and nothing else it may touch; the oracle checks those bytes as well.

The observables of a case: the hook event (the callee, the return address, the
`ESP` at the call, the three frame words and the seven registers), the seven
registers after the return, `ESP`, `EIP == emu.RET_MAGIC`, the 0x40 bytes
below and at the entry `ESP` (the frame — the return word, `[this]`, the
argument and the saved `EBP` — and the caller's words above), the four object
buffers and a heap buffer the wrapper must not touch.

The fixed cases walk twelve (`[this]`, arg) pairs (0, 1, -1, the word edges,
the float patterns 1.0 and 2.0 and mixed byte patterns) with distinct
registers, their own answers and seeds and `this` cycling over the four object
buffers. The random cases draw any dwords. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught. No callee body
is run. Checks game.exe only: d2d logs through `d2d::log`, with no counterpart
of this function (not compared).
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

FUNC = 0x518BA0
NAME = "slog_printf_wrapper"
CALLEE = 0x420190                    # slog_printf: names.tsv, source-frontier.md
SITE = 0x518BAF                      # the word the CALL of 0x518baa pushes
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b45088b095051e8e175f0ff83c4085dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SCRATCH = 0x80
OBJECT = 0x10
OBJECTS = 4
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8              # the return word plus the one argument
FRAME = ENTRY_ESP - 16               # the ESP the CALL leaves at the callee
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ARG_WORDS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
             0x00800000, 0x3F800000, 0x40000000, 0xDEADBEEF, 0x12345678,
             0x55555555, 0x00000999)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def fixed_cases():
    """Twelve (this word, arg) pairs from the boundary patterns, each with its
    own answer, seed, registers and one of the four object buffers."""
    cases = []
    for index, word in enumerate(ARG_WORDS):
        arg = (ARG_WORDS[(index + 5) % len(ARG_WORDS)] ^ index) & MASK
        answer = (0x3F000000 + 0x10101 * index) & MASK
        cases.append((word, arg, answer, registers_of(index, word, arg),
                      index + 5, index % OBJECTS))
    return cases


def registers_of(index, word, arg):
    """Seven registers apart from the words the function handles."""
    return {"eax": (arg ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "edx": 0x60000000 + index,
            "esi": (word ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def random_case(rng):
    """Random this word, arg, answer and registers."""
    word = rng.choice(ARG_WORDS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    arg = rng.getrandbits(32)
    answer = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    return (word, arg, answer, incoming, rng.getrandbits(8),
            rng.randrange(OBJECTS))


def resolve(rig, raw):
    """A case with its object: (this word, arg, answer, registers, seed, this,
    object index). ECX carries this and ESI and EAX stay apart from the words."""
    (word, arg, answer, incoming, seed, index) = raw
    this = rig.object_of(index)
    kept = dict(incoming)
    kept["ecx"] = this
    kept["esi"] = (this ^ incoming["esi"] ^ seed) & MASK
    kept["eax"] = (arg ^ incoming["eax"] ^ seed) & MASK
    return (word, arg, answer, kept, seed, this, index)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer is an input of the model and the wrapper passes it on,
    never a value read back from the hook."""
    (word, arg, answer, incoming, seed, this, slot_index) = case
    event = [CALLEE, SITE, FRAME - ENTRY_ESP, word, arg, incoming["ebp"],
             word, incoming["edx"], arg, incoming["ebx"], incoming["esi"],
             incoming["edi"], ENTRY_ESP - 4]
    if mutation == "event_site_off_by_one":
        event[1] = SITE + 1
    elif mutation == "event_esp_delta_zero":
        event[2] = 0
    elif mutation == "event_esp_delta_off_by_four":
        event[2] = FRAME - ENTRY_ESP + 4
    elif mutation == "event_first_word_is_arg":
        event[3] = arg
    elif mutation == "event_first_word_is_this":
        event[3] = this
    elif mutation == "event_second_word_is_zero":
        event[4] = 0
    elif mutation == "event_second_word_is_this":
        event[4] = this
    elif mutation == "event_saved_ebp_is_zero":
        event[5] = 0
    elif mutation == "event_ecx_is_zero":
        event[6] = 0
    elif mutation == "event_ecx_is_this":
        event[6] = this
    elif mutation == "event_edx_is_zero":
        event[7] = 0
    elif mutation == "event_eax_is_zero":
        event[8] = 0
    elif mutation == "event_eax_is_incoming":
        event[8] = incoming["eax"]
    elif mutation == "event_esi_is_this":
        event[10] = this
    elif mutation == "event_ebp_is_zero":
        event[12] = 0
    events = () if mutation == "event_not_recorded" else (tuple(event),)

    kept = dict(incoming)
    kept["eax"] = answer
    kept["ecx"] = word
    if mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_argument":
        kept["eax"] = arg
    elif mutation == "eax_is_word":
        kept["eax"] = word
    elif mutation == "ecx_is_incoming":
        kept["ecx"] = this
    elif mutation == "ecx_is_zero":
        kept["ecx"] = 0
    elif mutation == "edx_not_kept":
        kept["edx"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 16:WINDOW - 12] = dword(SITE)        # the word the CALL pushed
    below[WINDOW - 12:WINDOW - 8] = dword(word)         # the PUSH ECX word
    below[WINDOW - 8:WINDOW - 4] = dword(arg)          # the PUSH EAX word
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])  # the PUSH EBP word
    clean = pattern(WINDOW, seed)
    if mutation == "below_site_missing":
        below[WINDOW - 16:WINDOW - 12] = clean[WINDOW - 16:WINDOW - 12]
    elif mutation == "below_word_missing":
        below[WINDOW - 12:WINDOW - 8] = clean[WINDOW - 12:WINDOW - 8]
    elif mutation == "below_arg_missing":
        below[WINDOW - 8:WINDOW - 4] = clean[WINDOW - 8:WINDOW - 4]
    elif mutation == "below_ebp_missing":
        below[WINDOW - 4:WINDOW] = clean[WINDOW - 4:WINDOW]
    elif mutation == "below_written":
        below[WINDOW - 20:WINDOW - 16] = dword(answer)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(arg)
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

    esp = ENTRY_ESP + 8        # the ADD ESP 0x8 and the RET 0x4 clean the words
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events, "below": bytes(below), "above": bytes(above),
              "objects": bytes(objects), "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "below", "above", "objects", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_site_off_by_one", "event_esp_delta_zero",
             "event_esp_delta_off_by_four", "event_first_word_is_arg",
             "event_first_word_is_this", "event_second_word_is_zero",
             "event_second_word_is_this", "event_saved_ebp_is_zero",
             "event_ecx_is_zero", "event_ecx_is_this", "event_edx_is_zero",
             "event_eax_is_zero", "event_eax_is_incoming", "event_esi_is_this",
             "event_ebp_is_zero",
             "eax_is_incoming", "eax_is_argument", "eax_is_word",
             "ecx_is_incoming", "ecx_is_zero", "edx_not_kept", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept", "below_site_missing",
             "below_word_missing", "below_arg_missing", "below_ebp_missing",
             "below_written", "object_written", "above_caller_written",
             "heap_written", "esp_off_by_four", "esp_off_by_eight")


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
    """One emulator with slog_printf hooked; each case re-rolls the words, the
    answer and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        machine.hook(CALLEE, lambda emu_obj: self.on_call(emu_obj), 0)
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case points this at."""
        return self.objects[index % OBJECTS]

    def on_call(self, machine):
        """The hooked callee: record the call site, the three frame words and
        the registers, then answer with the case's answer, which the wrapper
        passes on."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        words = (machine.r32(esp + 4), machine.r32(esp + 8), machine.r32(esp + 12))
        self.events += ((CALLEE, machine.r32(esp), esp - ENTRY_ESP) + words +
                         tuple(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
                               for name in ("ecx", "edx", "eax", "ebx", "esi", "edi", "ebp")),)
        (_, _, answer, _, _, _, _) = self.current
        return answer        # the hook leaves the registers alone


def run(rig, case):
    """Set the state, call the function with this in ECX, and return what it
    did and left behind."""
    (word, arg, _, _, seed, this, _) = case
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
    machine.call(FUNC, arg, limit=CALL_LIMIT, regs=dict(case[3]))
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
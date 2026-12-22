# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061c100 (env_phase_type) of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python env_phase_type.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061c100

`FUN_0061c100` (80 bytes, 0x61c100..0x61c14e) is the read the client makes of
the day's phase type. lighting.md "The environment struct" gives +4 as the
phase's type (0 day, 1 dusk, 2 night, 3 dawn) and +8 as the time in frames;
objects.md "Time of day (EnvEffect)" records that `FUN_004bc5e0` reads it to
pick an object's mode, and `XrefsTo 0x61c100` on 2026-12-21 lists 12 call sites
in `FUN_00472fb0`, `FUN_00473090`, `FUN_00485240` (twice), `FUN_00485ee0`
(twice), `FUN_004646c0`, `FUN_004bc5e0`, `FUN_00581250`, `FUN_004e4d80` and
`FUN_00626200` (twice). Two of them pass a null second word: the decompilation
of `FUN_004bc5e0` shows `FUN_0061c100(DAT_007a0634, 0)`, and
`FUN_004646c0` compares the answer with a cached dword before it walks the two
object hash lists.

    0061c100  PUSH EBP                       ; frame
    0061c101  MOV EBP,ESP
    0061c103  MOV ECX,dword ptr [EBP + 0x8]  ; the game word
    0061c106  PUSH ESI
    0061c107  CALL 0x0061aa60                ; the environment, in EAX
    0061c10c  MOV ESI,EAX
    0061c10e  TEST ESI,ESI
    0061c110  JNZ 0x0061c122
    0061c112  MOV EAX,dword ptr [EBP + 0xc]  ; no environment: the second word
    0061c115  TEST EAX,EAX
    0061c117  JZ 0x0061c11b
    0061c119  MOV dword ptr [EAX],ESI        ; and a null environment stores 0 there
    0061c11b  XOR EAX,EAX                    ; that end answers 0
    0061c11d  POP ESI
    0061c11e  POP EBP
    0061c11f  RET 0x8
    0061c122  PUSH EDI
    0061c123  MOV EDI,dword ptr [EBP + 0xc]
    0061c126  TEST EDI,EDI
    0061c128  JZ 0x0061c148                  ; a null second word skips the pair below
    0061c12a  MOV ECX,dword ptr [ESI + 0x28] ; the scale
    0061c12d  TEST ECX,ECX
    0061c12f  JZ 0x0061c142                  ; a zero scale stores 0
    0061c131  MOV EAX,dword ptr [ESI + 0x8]  ; the time
    0061c134  CDQ
    0061c135  IDIV ECX                       ; signed time / scale
    0061c137  MOV dword ptr [EDI],EAX        ; the quotient is the phase's type
    0061c139  MOV EAX,dword ptr [ESI + 0x4]  ; the answer is the type at +4
    0061c13c  POP EDI
    0061c13d  POP ESI
    0061c13e  POP EBP
    0061c13f  RET 0x8
    0061c142  MOV dword ptr [EDI],0x0
    0061c148  MOV EAX,dword ptr [ESI + 0x4]
    0061c14b  POP EDI
    0061c14c  POP ESI
    0061c14d  POP EBP
    0061c14e  RET 0x8

So the second word is an output slot holding the phase's type, the answer in
EAX is the environment's +4, and the quotient of the time by the scale is what
gets stored. The 12-byte keyframe entries of lighting.md hold {start degree,
type, RGB}, and `FUN_0061c180` writes the type into +4 from the entry the phase
selects; the quotient here is the same quantity derived from the time instead.

The oracle hooks `FUN_0061aa60`, which takes no stack word, and answers a
random environment per case. Each case calls the entry with a game word, a
second word that is null or a slot in a block, and compares the answer, the
slot, the environment bytes, the callee's ECX, the frame, the stack and the
registers against a model. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE, x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x61C100
NAME = "env_phase_type"
ACCESSOR = 0x61AA60                        # the environment lookup: no stack word
PHASE, PHASE_TYPE, TIME, SCALE = 0x0, 0x4, 0x8, 0x28   # lighting.md "The environment struct"
ENV_SIZE = 0x40                            # the struct is 0x38; the oracle rounds it up
ARGC = 2                                   # the game word and the output slot
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b4d08"             # MOV ECX,[EBP+0x8]
                      "56"                 # PUSH ESI
                      "e854e9ffff"         # CALL FUN_0061aa60
                      "8bf085f67510"       # MOV ESI,EAX, TEST ESI,ESI, JNZ
                      "8b450c85c07402"     # MOV EAX,[EBP+0xc], TEST EAX,EAX, JZ
                      "8930"               # MOV [EAX],ESI
                      "33c05e5dc20800"     # XOR EAX,EAX, POP ESI, POP EBP, RET 8
                      "578b7d0c85ff741e"   # PUSH EDI, MOV EDI,[EBP+0xc], TEST, JZ
                      "8b4e2885c97411"     # MOV ECX,[ESI+0x28], TEST ECX,ECX, JZ
                      "8b460899f7f9"       # MOV EAX,[ESI+0x8], CDQ, IDIV ECX
                      "89078b46045f5e5dc20800"   # store the quotient, EAX [ESI+4], pops, RET 8
                      "c70700000000"       # MOV dword ptr [EDI],0x0
                      "8b46045f5e5dc20800")       # EAX [ESI+4], pops, RET 8
MASK = 0xFFFFFFFF
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
RET_WORD = SP_INIT - 12                  # Emu.call writes the return word third from last
ESP_AFTER_RET = SP_INIT                  # the RET 0x8 pops the return word and both arguments
# One window around the frame, addressed from its start: the two registers the
# prologue pushes (0x61c122 EDI at +0x04, 0x61c106 ESI at +0x08), then the
# incoming EBP, the caller's return word and its two arguments.
FRAME_BASE = RET_WORD - 0x10
WINDOW = 0x24
EDI_SAVED, ESI_SAVED, EBP_SAVED = 0x04, 0x08, 0x0C
DIVIDE_AT = 0x61C135                       # the IDIV that takes the #DE
ENV_BLOCK = 0                              # the environment block the Rig allocates


class Fault(Exception):
    """The time over the scale does not fit a dword: the IDIV at 0x61c135 takes
    the CPU exception there. The rig's hook at that address raises this instead,
    because unicorn reports that exception on the first fault of a machine only."""
SCRATCH = 0x20000040                               # the block Rig hands over as the slot
RET_AT, GAME_AT, SLOT_AT = 0x10, 0x14, 0x18
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    """The signed reading of a word, the way IDIV reads it."""
    return int.from_bytes(dword(value), "little", signed=True)


def idiv(dividend, divisor):
    """x86 IDIV: the quotient truncated toward zero and the remainder with the
    sign of the dividend, both as the words the machine keeps. A quotient that
    does not fit a dword takes the #DE."""
    quotient = abs(dividend) // abs(divisor)
    if (dividend < 0) != (divisor < 0):
        quotient = -quotient
    return quotient & MASK, (dividend - quotient * divisor) & MASK


def incoming_of(seed):
    """The registers the entry sees."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def env_image(time, scale, phase_type, seed):
    """The environment the case hands over: the fields the entry reads sit in an
    otherwise patterned block."""
    block = bytearray(pattern(ENV_SIZE, seed))
    struct.pack_into("<I", block, PHASE_TYPE, phase_type)
    struct.pack_into("<I", block, TIME, time)
    struct.pack_into("<I", block, SCALE, scale)
    return bytes(block)


def fixed_cases():
    """Ten shapes: a null slot, a null environment, a zero scale, the four
    signs of a quotient, a time whose magnitude needs the sign extension, and
    the one pair whose quotient does not fit a dword."""
    rows = ((0x10000000, 0, 0x00000064, 0x0000000a, 0x20),
            (0x20000000, 0x20000000, 0x00000064, 0x0000000a, 0x21),
            (0x30000000, 0x30000000, 0x00000000, 0x0000000a, 0x22),
            (0x40000000, 0x40000000, 0x00000064, 0x7FFFFFFF, 0x23),
            (0x50000000, 0x50000000, MASK, 0x0000000a, 0x24),
            (0x60000000, 0x60000000, 0xFFFFFF9C, 0x0000000a, 0x25),
            (0x70000000, 0x70000000, 0x00000001, 0x0000000a, 0x26),
            (0x80000000, 0x80000000, 0xFFFFFF9C, MASK, 0x27),
            (0x90000000, 0x90000000, 0x80000000, MASK, 0x28),
            (0xA0000000, 0xA0000000, 0x80000000, MASK, 0x29))
    return [(game, slot, time, scale, phase_type, incoming_of(seed), seed)
            for seed, (game, slot, time, scale, phase_type) in enumerate(rows, start=1)]


def random_case(rng):
    """A random game word, a slot that is often null, a time and a scale of any
    sign, and a stale type at +4. A pair of small magnitudes turns up often
    enough for the #DE to reach its address."""
    seed = rng.getrandbits(8)
    game = rng.getrandbits(32)
    slot = 0 if rng.randrange(5) == 0 else rng.getrandbits(32)
    if rng.randrange(4) == 0:
        # A magnitude of 0x80000000 over a scale of one is the pair whose
        # quotient leaves the signed dword range, so the #DE at 0x61c135 gets its
        # turn; the other small scales keep the quotient inside.
        time = rng.choice((MASK, 0xFFFFFF9C, 0x80000000, 0, 1))
        scale = rng.choice((1, MASK, 2, 0xFFFFFFFE, 0x7FFFFFFF, 0x80000000))
    else:
        time = rng.choice((0, 1, MASK, 0x7FFFFFFF, 0x80000000)) if rng.randrange(3) == 0 else rng.getrandbits(32)
        scale = rng.choice((0, 1, MASK, 0x7FFFFFFF, 0x80000000)) if rng.randrange(3) == 0 else rng.getrandbits(32)
    phase_type = rng.getrandbits(32)
    return (game, slot, time, scale, phase_type, incoming_of(seed), seed)


class Rig:
    """One emulator with the environment lookup hooked; each case re-rolls the
    environment, the slot and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} bytes this oracle rebuilds")
        self.seen = []
        machine.hook(ACCESSOR, self.on_accessor, 0)
        machine.mu.hook_add(UC_HOOK_CODE, self.on_divide, begin=DIVIDE_AT, end=DIVIDE_AT)
        self.env = machine.alloc(ENV_SIZE)
        self.scratch = machine.alloc(0x100)
        global ENV_BLOCK
        ENV_BLOCK = self.env

    def on_accessor(self, machine):
        self.seen.append(("accessor", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.env_value

    def on_divide(self, mu, address, size, _):
        """0x61c135 IDIV ECX. A quotient outside a dword takes the #DE and stops
        the entry there; unicorn reports that exception only on the first fault
        of a machine, so the hook ends the case itself."""
        dividend = signed((mu.reg_read(UC_X86_REG_EDX) << 32) | mu.reg_read(UC_X86_REG_EAX))
        divisor = signed(mu.reg_read(UC_X86_REG_ECX))
        quotient, _ = idiv(dividend, divisor)
        if not -0x80000000 <= quotient < 0x80000000:
            raise Fault()

    def run(self, case, env_value=None):
        """Fill the environment and the slot, call the entry and read back what
        it did."""
        (game, slot, time, scale, phase_type, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = []
        self.env_value = self.env if env_value is None else env_value
        # The entry reads the slot word and writes the quotient into it, so the
        # case points it at a scratch block holding a recognisable pattern.
        self.slot = self.scratch if slot else 0
        mu.mem_write(self.env, env_image(time, scale, phase_type, seed))
        if self.slot:
            mu.mem_write(self.slot, pattern(4, (seed + 2) & 0x7F))
        # Emu.call leaves ESP at the return word; the prologue's two pushes land
        # below it and the caller's own words above.
        mu.mem_write(FRAME_BASE, pattern(WINDOW, (seed + 1) & 0x7F))
        try:
            machine.call(FUNC, game, self.slot, ecx=incoming["ecx"], edx=incoming["edx"],
                         regs={"eax": incoming["eax"], "ebx": incoming["ebx"],
                               "esi": incoming["esi"], "edi": incoming["edi"],
                               "ebp": incoming["ebp"]}, limit=CALL_LIMIT)
        except Fault:
            fault = DIVIDE_AT
        else:
            fault = 0
        result = {"fault": fault,
                  "calls": tuple(self.seen),
                  "frame": bytes(mu.mem_read(FRAME_BASE, WINDOW)),
                  "env": bytes(mu.mem_read(self.env, ENV_SIZE)),
                  "slot": bytes(mu.mem_read(self.slot, 4)) if self.slot else b"",
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the environment it asks for, the quotient it stores at environment +0, the
    type at +4 it answers with, and the frame it leaves."""
    (game, slot, time, scale, phase_type, incoming, seed) = case
    image = bytearray(env_image(time, scale, phase_type, seed))

    def field(offset):
        if not 0 <= offset <= len(image) - 4:
            raise ValueError(f"field offset out of range: {offset}")
        return int.from_bytes(image[offset:offset + 4], "little")

    asked = game
    if mutation == "game_is_zero":
        asked = 0
    elif mutation == "game_plus_four":
        asked = (game + 4) & MASK
    calls = [("accessor", asked)]

    # The environment the lookup answers is the block the case filled; a null
    # answer is what the mutation stands in for.
    present = not mutation == "env_is_null"

    # A time over a scale whose quotient leaves the signed dword range takes the
    # #DE at 0x61c135, before any store and before the answer: the entry stops
    # there with the frame half built. Only the real environment reaches it, so
    # a mutation that stands in a null environment keeps the run whole.
    time_signed, scale_signed = signed(field(TIME)), signed(field(SCALE))
    overflows = (present and bool(slot) and scale_signed
                 and not -0x80000000 <= idiv(time_signed, scale_signed)[0] < 0x80000000)
    if overflows and mutation == "divide_overflow_stores_zero":
        overflows = False                    # bug: the model stores 0 and carries on
    if overflows and mutation == "divide_overflow_not_checked":
        return None                          # bug: the model expects no fault at all
    if overflows:
        frame = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
        frame[EDI_SAVED:EDI_SAVED + 4] = dword(incoming["edi"])   # the PUSH EDI of 0x61c122
        frame[ESI_SAVED:ESI_SAVED + 4] = dword(incoming["esi"])   # the PUSH ESI of 0x61c106
        frame[EBP_SAVED:EBP_SAVED + 4] = dword(incoming["ebp"])   # the PUSH EBP of 0x61c100
        frame[RET_AT:RET_AT + 4] = dword(emu.RET_MAGIC)
        frame[GAME_AT:GAME_AT + 4] = dword(game)
        frame[SLOT_AT:SLOT_AT + 4] = dword(self_slot_of(slot))
        # The entry's own registers at the fault: ESI the environment, EDI the
        # slot, ECX the scale, EAX the time the CDQ sign-extended into EDX.
        stopped = dict(incoming)
        stopped.update({"esi": self_env_of(present), "edi": self_slot_of(slot),
                        "ecx": field(SCALE), "eax": field(TIME),
                        "edx": MASK if time_signed < 0 else 0,
                        "ebp": RET_WORD - 4})
        return {"fault": DIVIDE_AT, "calls": tuple(calls), "frame": bytes(frame),
                "env": bytes(image), "slot": mu_mem(slot, (seed + 2) & 0x7F),
                "esp": FRAME_BASE + 0x04, "eip": DIVIDE_AT, **stopped}

    # With an environment and a slot, the entry divides the time at +8 by the
    # scale at +0x28 and stores the quotient at +0; a zero scale stores 0.
    quotient, remainder = idiv(time_signed, scale_signed) if scale_signed else (0, 0)
    if mutation == "quotient_uses_unsigned_time":
        quotient, remainder = idiv(field(TIME), scale_signed) if scale_signed else (0, 0)
    elif mutation == "quotient_uses_unsigned_scale":
        quotient, remainder = idiv(time_signed, field(SCALE)) if field(SCALE) else (0, 0)
    elif mutation == "quotient_is_the_scale":
        quotient = field(SCALE)
    elif mutation == "quotient_is_time_over_two":
        quotient, remainder = idiv(time_signed, 2)
    if mutation == "scale_zero_stores_type":
        quotient = field(PHASE_TYPE)
    # The store at 0x61c137 lands in the slot, so a zero time still stores its
    # quotient of 0 and a zero scale stores 0 (0x61c142). IDIV leaves EDX as the
    # remainder, which is an observable of its own.
    written = None
    if present and slot:
        written = 0 if not scale else quotient
    if mutation == "type_not_stored":
        written = None

    # What the entry answers is environment +4, the phase's type; +8, the time,
    # is only the numerator of the stored quotient.
    answer = field(PHASE_TYPE) if present else 0
    if mutation == "answer_is_the_time":
        answer = field(TIME)
    elif mutation == "answer_is_the_scale":
        answer = field(SCALE)
    elif mutation == "answer_is_zero":
        answer = 0

    # The frame holds the EDI, ESI and EBP the prologue saves (0x61c122,
    # 0x61c106, 0x61c100), then the caller's return word and its two arguments.
    frame = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    for name, offset in (("edi", EDI_SAVED), ("esi", ESI_SAVED), ("ebp", EBP_SAVED)):
        value = incoming[name]
        if mutation == name + "_saved_wrong":
            value ^= 0x40
        frame[offset:offset + 4] = dword(value)
    frame[RET_AT:RET_AT + 4] = dword(emu.RET_MAGIC)      # the caller's return word
    frame[GAME_AT:GAME_AT + 4] = dword(game)             # the game word, untouched
    frame[SLOT_AT:SLOT_AT + 4] = dword(self_slot_of(slot))  # the slot word the entry got
    if mutation == "frame_caller_written":
        frame[RET_AT:RET_AT + 4] = dword(0)

    kept = dict(incoming)
    # IDIV at 0x61c135 leaves EDX as the remainder of the time by the scale on
    # the dividing path; the other two leave it where the caller had it.
    divides = present and bool(slot) and scale
    kept["edx"] = remainder if divides else incoming["edx"]
    kept["eax"] = answer
    # MOV ECX,[ESI+0x28] at 0x61c12a leaves the entry's scale in ECX on both the
    # dividing path and the zero-scale path, so the incoming value only survives
    # when there is no entry or no slot. EDI, ESI and EBP pop back to what the
    # caller had.
    kept["ecx"] = 0 if mutation == "ecx_is_zero" else (field(SCALE) if present and bool(slot) else asked)

    # EAX is the entry's answer, so the zero mutants of it are answer_is_zero and
    # the one below; EDX keeps the caller's word on the two paths that divide
    # nothing.
    for name in ("ebx", "esi", "ebp", "ecx", "edx"):
        if mutation == name + "_is_zero":
            kept[name] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    # The store at 0x61c137 reaches the slot; the record keeps its own +0.
    slot_after = bytearray(mu_mem(slot, (seed + 2) & 0x7F))
    if written is not None and slot:
        slot_after[0:4] = dword(written)

    whole = {"fault": 0, "calls": tuple(calls), "frame": bytes(frame),
             "env": bytes(image), "esp": esp, "slot": slot_after, "eip": emu.RET_MAGIC}
    whole.update(kept)
    return whole


def self_slot_of(slot):
    """The slot word the entry is handed: a scratch block when the case asks for
    one, and nothing when it passes null."""
    return SCRATCH if slot else 0


def self_env_of(present):
    """The environment word the entry holds in ESI: the block the case filled,
    or nothing when the lookup answers null."""
    return ENV_BLOCK if present else 0


def mu_mem(slot, seed):
    """The four bytes a slot holds before the entry touches it."""
    return pattern(4, seed) if slot else b""


OBSERVABLES = ("fault", "calls", "frame", "env", "slot", "esp", "eip") + REGISTERS

MUTATIONS = ("game_is_zero", "game_plus_four", "env_is_null", "scale_zero_stores_type",
             "quotient_uses_unsigned_time", "quotient_uses_unsigned_scale",
             "quotient_is_the_scale", "quotient_is_time_over_two", "type_not_stored",
             "answer_is_the_time", "answer_is_the_scale", "answer_is_zero",
             "ecx_is_zero", "edx_is_zero", "ebx_is_zero",
             "esi_is_zero", "ebp_is_zero",
             "esi_saved_wrong", "edi_saved_wrong",
             "esp_off_by_four", "esp_off_by_eight", "frame_caller_written",
             "divide_overflow_not_checked", "divide_overflow_stores_zero")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "env", "slot"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"{key}[{index}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    seen = faults = 0
    for number, case in enumerate(cases):
        got = rig.run(case, 0 if mutation == "env_is_null" else None)
        want = model(case, mutation)
        if want is None:
            continue
        seen += 1
        faults += 1 if want["fault"] else 0
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[6]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if not want["fault"]:
            if got["eip"] != emu.RET_MAGIC:
                return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
            if got["esp"] != ESP_AFTER_RET:
                return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                        f"want={ESP_AFTER_RET:08x}")
    if mutation in ("divide_overflow_not_checked", "divide_overflow_stores_zero") and not faults:
        # A mutant whose cases never reach the divide says nothing about the
        # #DE, so it would pass without proving anything.
        return "no case reaches the divide"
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
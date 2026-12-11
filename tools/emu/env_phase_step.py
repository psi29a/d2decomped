# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x61c180 environment phase step of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python env_phase_step.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0061c180

`FUN_0061c180` (146 bytes, 0x61c180..0x61c20f) takes two words on the stack: the
game pointer `FUN_0061aa60` answers the environment from, and a room pointer. It
moves the phase at +0 on by one and wraps it at 6, takes the phase table the
eclipse flag at +0x30 picks (0x7443f0 by day, 0x744480 under the eclipse), writes
that phase's type into +4 and its start degree times the scale at +0x28 into +8,
then asks `room_level_id` for the level id of the room, `level_act_index` for the
act, runs the intensity and the colour on it and writes the fixed ambient
(245, 240, 255) when the level id is 120. lighting.md "The environment struct"
gives the field meanings.

    0061c183  MOV ECX,dword ptr [EBP + 0x8]    ; the game pointer
    0061c187  CALL 0x0061aa60                  ; the environment
    0061c18e  ADD dword ptr [ESI],0x1          ; the phase moves on
    0061c193  CMP EAX,0x6
    0061c198  MOV dword ptr [ESI],0x0          ; and wraps at 6
    0061c19e  CMP dword ptr [ESI + 0x30],0x0   ; the eclipse picks the table
    0061c1a4  LEA EAX,[EAX + EAX*0x2]
    0061c1a9  LEA EAX,[EAX*0x4 + 0x7443f0]     ; 12 bytes a phase
    0061c1b2  LEA EAX,[EAX*0x4 + 0x744480]
    0061c1b9  MOV ECX,dword ptr [EAX + 0x4]    ; the phase's type
    0061c1bc  MOV EDX,dword ptr [ESI + 0x28]   ; the scale
    0061c1bf  MOV dword ptr [ESI + 0x4],ECX
    0061c1c2  IMUL EDX,dword ptr [EAX]         ; the start degree
    0061c1ce  MOV dword ptr [ESI + 0x8],EDX    ; the time snaps to it
    0061c1d1  MOV dword ptr [EBP + 0x8],EBX    ; the first stack word is reused
    0061c1d7  CALL 0x0061a1b0                  ; room_level_id(room)
    0061c1e2  CALL 0x006427f0                  ; level_act_index(level id)
    0061c1ec  CALL 0x0061bb80                  ; the intensity of the level id
    0061c1f4  CALL 0x0061bce0                  ; the colour of the act
    0061c1f9  CMP dword ptr [EBP + 0x8],0x78   ; level 120
    0061c201  MOV byte ptr [ESI + 0x18],0xf5
    0061c205  MOV byte ptr [ESI + 0x19],0xf0
    0061c209  MOV byte ptr [ESI + 0x1a],0xff
    0061c20f  RET 0x8

The five callees are hooked: `FUN_0061aa60` takes no stack word, `room_level_id`,
`level_act_index` and the colour routine (`0x61bce0`) take one each, and the
intensity takes none; `room_level_id` returns the level id the case supplies, and a
null room skips it and asks the next calls for level 0. What this claims is therefore the two
stack words, the phase wrap, the table choice, the two writes of the environment,
the level id and act the callees are asked for, the fixed ambient and the frame
it leaves. `XrefsTo 0x61c180` on 2026-12-09 lists no reference at all.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x61C180
NAME = "env_phase_step"
ACCESSOR = 0x61AA60                        # answers the environment, no stack word
ROOM_LEVEL_ID = 0x61A1B0                   # room_level_id: one stack word
ACT_INDEX = 0x6427F0                       # level_act_index: one stack word
INTENSITY = 0x61BB80                       # the intensity: no stack word
COLOUR = 0x61BCE0                          # the colour: one stack word
PHASE_WRAP = 6                             # the phase wraps here
PHASE_SIZE = 12                            # bytes a phase of a table takes
NORMAL_TABLE = 0x7443F0                    # lighting.md: the day's phases
ECLIPSE_TABLE = 0x744480                   # lighting.md: the eclipse's phases
TABLE_SPAN = 0x150                         # one blob holding both tables
ECLIPSE_OFFSET = ECLIPSE_TABLE - NORMAL_TABLE
FIXED_LEVEL = 0x78                         # level 120 keeps its own ambient
FIXED_AMBIENT = (0xF5, 0xF0, 0xFF)
# lighting.md "The environment struct"
PHASE, PHASE_TYPE, TIME, AMBIENT, SCALE, ECLIPSE = 0x0, 0x4, 0x8, 0x18, 0x28, 0x30
ENV_SIZE = 0x40                            # the struct is 0x38; the oracle rounds it up
ARGC = 2
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec"             # PUSH EBP, MOV EBP,ESP
                      "8b4d08"             # MOV ECX,[EBP+0x8]
                      "56"                 # PUSH ESI
                      "e8d4e8ffff")        # CALL FUN_0061aa60
TAIL_AT = FUNC + 0x81
TAIL = bytes.fromhex("c64618f5"            # MOV byte ptr [ESI+0x18],0xf5
                     "c64619f0"            # MOV byte ptr [ESI+0x19],0xf0
                     "c6461aff")           # MOV byte ptr [ESI+0x1a],0xff
MASK = 0xFFFFFFFF
BELOW = 0x10                               # the four registers the frame saves
ABOVE = 0x10                               # the return word and the two arguments
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)
ESP_AFTER_RET = ENTRY_ESP + 4 * (1 + ARGC)  # the RET 0x8 pops the return word and both arguments
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    """The signed reading of a word, the way IMUL reads it."""
    return struct.unpack("<i", dword(value))[0]


def incoming_of(seed):
    """The registers the entry sees."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def table_image(seed):
    """The two phase tables as one blob at 0x7443f0: the day's phases first and
    the eclipse's at +0x90, a start degree, a type and nine kept bytes a phase."""
    blob = bytearray(pattern(TABLE_SPAN, seed))
    for which, base in enumerate((0, ECLIPSE_OFFSET)):
        for index in range(PHASE_WRAP):
            start = ((index * 37 + seed * 11 + which * 53) & 0x7F) | 0x80
            kind = (index + seed + which * 3) & 0x7F
            at = base + index * PHASE_SIZE
            struct.pack_into("<I", blob, at, start)
            struct.pack_into("<I", blob, at + 4, kind)
    return bytes(blob)


def env_image(case_phase, case_scale, case_eclipse, seed):
    """The environment the case hands over: the three fields the entry reads sit
    in an otherwise patterned block."""
    block = bytearray(pattern(ENV_SIZE, seed))
    struct.pack_into("<I", block, PHASE, case_phase)
    struct.pack_into("<I", block, SCALE, case_scale)
    struct.pack_into("<I", block, ECLIPSE, case_eclipse)
    return bytes(block)


def fixed_cases():
    """Seven shapes: the phase that wraps, a phase just under the wrap, an eclipse
    off and on, a null room and a room, with a negative scale and a start degree
    whose product overflows."""
    rows = ((0x10000000, 0x00000010, 5, 0x80, 0, 0x10000000, 0x20000000, 3),
            (0x20000000, 0x00000020, 4, MASK, 1, 0x20000000, 0x20000000, 0x1FF),
            (0x30000000, 0x00000030, 0, 0x7FFFFFFF, 0, 0x78, 4, 0),
            (0x40000000, 0x00000040, 2, 0x00000080, 0xFFFFFFFF, 0x40000000, 0x100, 0x80),
            (0x50000000, 0x00000050, 1, 0xFFFFFF80, 2, 0x50000000, 1, 0xFFFFFF00),
            (0x60000000, 0x00000060, 3, 0x00010000, 3, 0x60000000, 2, 0x78),
            (0x70000000, 0x00000000, 0x00000044, 0x00000010, 0, 0x70000000, 6, 0x0))
    return [(game, room, phase, scale, eclipse, level_id, act, colour_answer,
             incoming_of(seed), seed)
            for seed, (game, room, phase, scale, eclipse, level_id, act, colour_answer)
            in enumerate(rows, start=1)]


def random_case(rng):
    """A random game and room word, a phase anywhere, a scale and a start degree
    that can overflow, an eclipse flag and the three callee answers."""
    seed = rng.getrandbits(8)
    game = rng.getrandbits(32)
    room = 0 if rng.randrange(6) == 0 else rng.getrandbits(32)
    phase = rng.choice((0, 1, 4, 5, 7, 8, MASK))
    scale = rng.choice((0, 1, MASK, 0x7FFFFFFF, 0x80000000)) if rng.randrange(3) == 0 else rng.getrandbits(32)
    eclipse = rng.randrange(4)
    level_id = rng.choice((0, 0x78, 0x77, 0x79)) if rng.randrange(2) == 0 else rng.getrandbits(32)
    act = rng.randrange(1 << 9)
    colour_answer = rng.getrandbits(32)
    return (game, room, phase, scale, eclipse, level_id, act, colour_answer,
            incoming_of(seed), seed)


class Rig:
    """One emulator with the five callees hooked; each case re-rolls the
    environment, the two phase tables and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(ACCESSOR, self.on_accessor, 0)
        machine.hook(ROOM_LEVEL_ID, self.on_room_level_id, 1)
        machine.hook(ACT_INDEX, self.on_act_index, 1)
        machine.hook(INTENSITY, self.on_intensity, 0)
        machine.hook(COLOUR, self.on_colour, 1)
        self.env = machine.alloc(ENV_SIZE)

    def ecx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_ECX)

    def on_accessor(self, machine):
        self.seen.append(("accessor", self.ecx(machine)))
        return self.env

    def on_room_level_id(self, machine):
        self.seen.append(("room_level_id", self.ecx(machine), machine.arg(0)))
        return self.level_id

    def on_act_index(self, machine):
        self.seen.append(("act_index", self.ecx(machine), machine.arg(0)))
        return self.act

    def on_intensity(self, machine):
        self.seen.append(("intensity", self.ecx(machine)))
        return 0x10

    def on_colour(self, machine):
        self.seen.append(("colour", self.ecx(machine), machine.arg(0)))
        return self.colour_answer

    def run(self, case):
        """Fill the environment and the tables, call the entry and read back what
        it did."""
        (game, room, phase, scale, eclipse, level_id, act, colour_answer,
         incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = []
        self.env, self.level_id, self.act, self.colour_answer = self.env, level_id, act, colour_answer
        mu.mem_write(self.env, pattern(ENV_SIZE, seed))
        env = machine.view("environment", self.env)
        env.phase, env.scale, env.eclipse = phase, scale, eclipse
        mu.mem_write(NORMAL_TABLE, table_image(seed))
        mu.mem_write(ENTRY_ESP - BELOW, pattern(BELOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (seed + 1) & 0x7F))
        machine.call(FUNC, game, room, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={"eax": incoming["eax"], "ebx": incoming["ebx"],
                           "esi": incoming["esi"], "edi": incoming["edi"],
                           "ebp": incoming["ebp"]}, limit=CALL_LIMIT)
        result = {"calls": tuple(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - BELOW, BELOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE)),
                  "env": bytes(mu.mem_read(self.env, ENV_SIZE)),
                  "tables": bytes(mu.mem_read(NORMAL_TABLE, TABLE_SPAN)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the phase wrap, the table it picks, the two writes, the level id and act it
    asks the callees for, the fixed ambient and the frame."""
    (game, room, phase, scale, eclipse, level_id, act, colour_answer, incoming, seed) = case
    env = bytearray(env_image(phase, scale, eclipse, seed))
    blob = table_image(seed)

    def field(offset):
        return struct.unpack_from("<I", env, offset)[0]

    stepped = (field(PHASE) + 1) & MASK
    if mutation == "phase_not_stepped":
        stepped = field(PHASE)
    elif mutation == "wrap_is_five":
        stepped = 0 if stepped >= 5 else stepped
    elif mutation == "wrap_is_gt":
        stepped = 0 if stepped > PHASE_WRAP else stepped
    elif mutation == "wrap_is_never":
        pass
    else:
        stepped = 0 if stepped >= PHASE_WRAP else stepped
    stored = field(PHASE) if mutation == "phase_stored_is_incoming" else stepped
    struct.pack_into("<I", env, PHASE, stored)

    if mutation == "table_is_normal":
        which = 0
    elif mutation == "table_is_eclipse":
        which = 1
    elif mutation == "table_test_is_inverted":
        which = 0 if field(ECLIPSE) else 1
    else:
        which = 1 if field(ECLIPSE) else 0
    index = stepped * 2 if mutation == "phase_index_is_times_2" else stepped * 3
    entry = which * ECLIPSE_OFFSET + index * 4        # the LEA folds the x3 and the x4
    if mutation == "entry_is_plus_8":
        entry += 8

    def at(offset):
        return struct.unpack_from("<I", blob, offset)[0]

    wrote_type = at(entry + 4)
    start = signed(at(entry))
    if mutation == "type_from_plus_0":
        wrote_type = at(entry)
    if mutation != "type_not_written":
        struct.pack_into("<I", env, PHASE_TYPE, wrote_type)

    product = (signed(field(SCALE)) * start) & MASK
    if mutation == "time_is_scale_only":
        product = field(SCALE)
    elif mutation == "time_is_start_only":
        product = start & MASK
    if mutation != "time_not_written":
        struct.pack_into("<I", env, TIME, product)

    asked_level = 0 if mutation in ("level_is_zero", "alloc_is_zero") else (0 if room == 0 else level_id)
    calls = [("accessor", 0 if mutation == "game_is_zero" else game)]
    if room and mutation != "room_level_id_not_called":
        # ECX still holds the phase's type the entry wrote into +4
        calls.append(("room_level_id", wrote_type, 0 if mutation == "room_is_zero" else room))
    # ECX still holds the phase's type; the entry loads the level id into it only
    # after the act is back
    calls.append(("act_index", wrote_type, asked_level))
    calls.append(("intensity", asked_level))
    byte_act = act & 0xFF
    if mutation == "act_not_masked":
        byte_act = act
    elif mutation == "colour_arg_is_the_level":
        byte_act = asked_level
    calls.append(("colour", asked_level, byte_act))

    if mutation == "ambient_test_is_never":
        ambient = None
    elif mutation == "ambient_test_is_always":
        ambient = FIXED_AMBIENT
    elif mutation == "ambient_test_is_the_level":
        ambient = FIXED_AMBIENT if asked_level == 0x77 else None
    elif asked_level == FIXED_LEVEL:
        ambient = FIXED_AMBIENT
    else:
        ambient = None
    if ambient:
        order = (1, 0, 2) if mutation == "ambient_bytes_swapped" else (0, 1, 2)
        for slot, source in enumerate(order):
            env[AMBIENT + slot] = ambient[source]

    saved = (("edi", 0x00), ("ebx", 0x04), ("esi", 0x08), ("ebp", 0x0C))
    below = bytearray(pattern(BELOW, seed))
    for name, offset in saved:
        below[offset:offset + 4] = dword(incoming[name])
    for name, offset in saved:
        if mutation == name + "_saved_wrong":
            below[offset:offset + 4] = dword(MASK)
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(0)

    above = bytearray(pattern(ABOVE, (seed + 1) & 0x7F))
    above[0x00:0x04] = dword(emu.RET_MAGIC)              # the caller's return word
    above[0x04:0x08] = dword(game if mutation == "arg_slot_not_written" else asked_level)
    above[0x08:0x0C] = dword(room)                       # the room, untouched
    if mutation == "above_caller_written":
        above[0x0C:0x10] = dword(0)

    kept = dict(incoming)
    # The hooks leave the registers alone, so EAX is what the colour answers and
    # ECX and EDX are the last words the entry itself put there.
    kept["eax"] = 0 if mutation == "eax_is_zero" else colour_answer
    kept["ecx"] = 0 if mutation == "ecx_is_zero" else asked_level
    kept["edx"] = 0 if mutation == "edx_is_zero" else product
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_is_zero":
            kept[name] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = {"calls": tuple(calls), "below": bytes(below), "above": bytes(above),
             "env": bytes(env), "esp": esp, "tables": blob}
    whole.update(kept)
    return whole


OBSERVABLES = ("calls", "below", "above", "env", "tables", "esp") + REGISTERS

MUTATIONS = ("game_is_zero", "room_is_zero", "room_level_id_not_called",
             "phase_not_stepped", "phase_stored_is_incoming", "wrap_is_five", "wrap_is_gt",
             "wrap_is_never", "phase_index_is_times_2", "entry_is_plus_8",
             "table_is_normal", "table_is_eclipse", "table_test_is_inverted",
             "type_from_plus_0", "type_not_written", "time_is_scale_only",
             "time_is_start_only", "time_not_written", "level_is_zero", "alloc_is_zero",
             "act_not_masked", "colour_arg_is_the_level", "ambient_test_is_never",
             "ambient_test_is_always", "ambient_test_is_the_level", "ambient_bytes_swapped",
             "arg_slot_not_written", "eax_is_zero", "ecx_is_zero", "edx_is_zero",
             "ebx_is_zero", "esi_is_zero", "edi_is_zero", "ebp_is_zero", "ebp_saved_wrong",
             "esi_saved_wrong", "ebx_saved_wrong", "edi_saved_wrong", "esp_off_by_four",
             "esp_off_by_eight", "below_caller_written", "above_caller_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "env", "tables"):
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
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[9]:02x} {key}: "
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

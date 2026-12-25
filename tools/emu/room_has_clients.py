# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00553160 (room_has_clients) of game.exe 1.14d against a model
transcribed from its disassembly and the two documented call sites.

Run: cd tools/emu && .venv/bin/python room_has_clients.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00553160

`FUN_00553160` is twenty-two bytes at 0x553160..0x553175 (`Disasm 0x553160 0x553180`,
2026-12-23), `50 e8 4a da 0c 00 85 c0 75 01 c3 33 c9 39 48 78 0f 95 c1 8b c1 c3`:

    00553160  push eax              ; the unit, as unit_room's stack word
    00553161  call 0x620bb0         ; unit_room (names.tsv): the unit's room, RET 4
    00553166  test eax,eax          ; a null room ...
    00553168  jnz 0x55316b
    0055316a  ret                   ; ... answers 0, with ECX untouched
    0055316b  xor ecx,ecx
    0055316d  cmp dword ptr [eax+0x78],ecx
    00553170  setnz cl              ; the client count at +0x78 ...
    00553173  mov eax,ecx           ; ... answers 1 when nonzero, 0 otherwise
    00553175  ret

So the gate hands back whether the unit's room has a client: a nonzero +0x78 word gives
1 (and clobbers ECX with it), a zero count or a null room gives 0.

Both call sites (XrefsTo, 2026-12-23) branch on the answer the way town-npcs.md
describes: `0x55490d` in FUN_00554850 runs `test eax,eax; jz` to FUN_00553220 (keep the
aidel) or falls through to FUN_00573780 (drop the unit's events), and `0x554b4e` in
FUN_00554a30 runs the same pair.

This oracle hooks unit_room — its native oracle already covers it — answering with a
chosen room pointer per case; each case reseeds the room's +0x78 count word and the word
at +0x74 beside it, then checks the forwarded unit word, the answer, ECX, the other
registers and ESP.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x553160                       # push the unit; unit_room; answer (room+0x78 != 0)
NAME = "room_has_clients"
CALLEE = 0x620BB0                     # unit_room (names.tsv): stack word in, room out, RET 4
COUNT = 0x78                          # the room's client count word

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("50e84ada0c0085c07501c333c9394878 0f95c18bc1c3".replace(" ", ""))

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # no argument of its own; EAX carries the unit
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops only the return word

ROOM_SIZE = 0x100                      # room structs handed to the hooked unit_room
NEIGHBOUR = 0x74                       # the word beside the count, for the wrong-offset mutant


def shaped(ecx_seed):
    """A caller-shaped preset: the spawn paths keep their registers live across the gate
    (town-npcs.md), so one preset carries a real EBP and the given ECX."""
    return {"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": ecx_seed & 0xFFFFFFFF,
            "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234}


def random_preset(rng):
    return {"eax": rng.getrandbits(32), "ebx": rng.getrandbits(32), "ecx": rng.getrandbits(32),
            "edx": rng.getrandbits(32), "esi": rng.getrandbits(32), "edi": rng.getrandbits(32),
            "ebp": 0x7FFE_1234 if rng.getrandbits(1) else rng.getrandbits(32)}


# (preset seed ECX, unit word, room: index into the rig's rooms or None for a null answer,
#  the +0x78 count, the +0x74 neighbour). The fixed cases cover the zero count, a small
#  and a large count, a high-half-only count beside a zeroed neighbour and the null room.
FIXED = ((0x3333_0003, 0x0088_1234, 0, 0, 0),
         (0xFEED_FACE, 0xDEAD_C0DE, 1, 1, 0),
         (0x0000_0005, 0x0000_0000, 2, 0xDEAD_BEEF, 0x0000_DEAD),
         (0x5A5A_0000, 0x0000_BEEF, 3, 0x0001_0000, 0),
         (0x1234_5678, 0x0000_CAFE, None, 0, 0))


class Rig:
    """One emulator reused across cases: unit_room is hooked to answer with the case's
    room pointer, the room words are reseeded per case and the gate runs natively."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        self.room_seed = 0
        self.rooms = [machine.alloc(ROOM_SIZE) for _ in range(len(FIXED))]
        machine.hook(CALLEE, self.on_unit_room, 1)

    def on_unit_room(self, e):
        self.log.append(("unit_room", e.arg(0)))
        return self.room_seed

    def run(self, preset, unit, room_seed, count, neighbour):
        machine = self.machine
        self.room_seed = room_seed
        if room_seed:
            machine.w32(room_seed + COUNT, count)
            machine.w32(room_seed + NEIGHBOUR, neighbour)
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        regs["EAX"] = unit & 0xFFFFFFFF              # the gate reads its unit from EAX
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"log": tuple(self.log),
               "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out


REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def model(preset, unit, count, neighbour, mutation=None, null_room=False):
    """What the gate should do from its twenty-two bytes and the case inputs alone: one
    unit_room call carrying the unit word, then 1 exactly when the room's +0x78 word is
    nonzero; a null room answers 0 with ECX untouched."""
    log = (("unit_room", unit & 0xFFFFFFFF),)

    if null_room:
        answer, ecx_out = 0, preset["ecx"] & 0xFFFFFFFF
    else:
        answer = 1 if count else 0
        ecx_out = answer

    registers = {"eax": answer & 0xFFFFFFFF, "ebx": preset["ebx"] & 0xFFFFFFFF,
                 "ecx": ecx_out & 0xFFFFFFFF,
                 "edx": preset["edx"] & 0xFFFFFFFF,
                 "esi": preset["esi"] & 0xFFFFFFFF, "edi": preset["edi"] & 0xFFFFFFFF,
                 "ebp": preset["ebp"] & 0xFFFFFFFF}

    if mutation == "helper_skipped":                       # as if the call never happened
        log = ()
    elif mutation == "helper_twice":                       # as if the body ran a second time
        log = (log[0], log[0])
    elif mutation == "unit_word_not_forwarded":            # as if the push carried nothing
        log = (("unit_room", 0),)
    elif mutation == "null_room_true" and null_room:       # as if a null room still had clients
        registers["eax"] = 1
        registers["ecx"] = 1
    elif mutation == "helper_answer_zeroed":               # as if every room came back null
        registers["eax"] = 0
        registers["ecx"] = preset["ecx"] & 0xFFFFFFFF
    elif mutation == "inverted_test":                      # as if a zero count answered 1
        registers["eax"] = (0 if count else 1) & 0xFFFFFFFF
        registers["ecx"] = registers["eax"]
    elif mutation == "wrong_offset_74":                    # as if +0x74 held the count
        registers["eax"] = (1 if neighbour else 0) & 0xFFFFFFFF
        registers["ecx"] = registers["eax"]
    elif mutation == "count_low_word_only":                # as if only the low word counted
        registers["eax"] = (1 if count & 0xFFFF else 0) & 0xFFFFFFFF
        registers["ecx"] = registers["eax"]
    elif mutation == "answer_always_one":                  # as if setnz never cleared it
        registers["eax"] = 1
        registers["ecx"] = 1
    elif mutation == "registers_dropped":                  # as if the call cleared them on its way out
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_zeroed":
        registers["ebx"] = 0
    elif mutation == "esi_clobbered":                      # as if the room answer landed there too
        registers["esi"] = answer & 0xFFFFFFFF
    elif mutation == "edi_clobbered":
        registers["edi"] = preset["ecx"] & 0xFFFFFFFF
    elif mutation == "ebp_not_restored":                   # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                    # as if the RET cleaned one word less
        esp -= 4
    elif mutation == "esp_long_by_four":                   # as if the RET cleaned one word more
        esp += 4

    return {"log": log, **registers, "esp": esp}


OBSERVABLES = ("log",) + REGISTERS + ("esp",)

MUTATIONS = ("helper_skipped", "helper_twice", "unit_word_not_forwarded", "null_room_true",
             "helper_answer_zeroed", "inverted_test", "wrong_offset_74", "count_low_word_only",
             "answer_always_one", "registers_dropped", "ebx_zeroed", "esi_clobbered",
             "edi_clobbered", "ebp_not_restored", "esp_short_by_four", "esp_long_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (list, tuple)) and isinstance(want, (list, tuple)):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}]: got={a!r} want={b!r}"
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases with their rooms and counts then random ones and compare against
    the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = [shaped(ecx_seed) for ecx_seed, _, _, _, _ in FIXED]
    cases = [(presets[i], unit,
              None if room_index is None else rig.rooms[room_index], count, neighbour)
             for i, (_, unit, room_index, count, neighbour) in enumerate(FIXED)]
    while len(cases) < max(count, 8):
        cases.append((random_preset(rng), rng.getrandbits(32),
                      rng.choice(rig.rooms), rng.choice((0, 1, rng.getrandbits(32) | 1,
                                                         rng.getrandbits(16) << 16)),
                      rng.getrandbits(32)))
    for case_index in range(max(count, 8)):
        preset, unit, room_seed, count_word, neighbour = cases[case_index]
        got = rig.run(preset, unit, room_seed, count_word, neighbour)
        want = model(preset, unit, count_word, neighbour, mutation, null_room=room_seed is None)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} unit=0x{unit:08x} "
                    f"room=0x{(room_seed or 0):08x} count=0x{count_word:08x} {key}: {difference}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(FIXED)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"1 only when the room's +0x78 count is nonzero", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()
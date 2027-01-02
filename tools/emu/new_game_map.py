#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Which map a game gets and what its save keeps of it, from game.exe 1.14d's own code.

    uv run python new_game_map.py --exe <game.exe> [--mutation-check]
    uv run python new_game_map.py --exe <game.exe> --inc ../../tests/new_game_map_cases.inc

Four pieces of game.exe run for real, against models of the disassembly:

- FUN_0052c280 (EDI game): a new game's map seed, game +0x7c. DAT_00731004 other than -1 is
  taken as it is (+0x84 = 1); else it's made from the clock (+0x84 = 0), anew for each game.
  The game's own seed, +0xd0: {the forced seed, 666}, else {a number off the clock, 666}
  stepped once, whose low word (the clock on it) makes the map seed.
- FUN_00477ca0: the create packet's type byte (+0x11, game +0x6a) from the menu's game type
  DAT_007a0610: 0 single player gives 3, 6 gives 1, 8 a TCP/IP host gives 2, others 0.
- FUN_0056a090 (ECX game, EDX client): the save's header read. The game takes the save's map
  (+0xab) when its type is 3, no seed was forced, and the save's byte for this game's difficulty
  (+0xa8 + game +0x6d) has 0x80; the game's own seed (+0xd0) and object seed (+0x80) stay.
  The act is that byte's low 7 bits, 5 or more act 1.
- FUN_00568f20 (ECX game, EDX player): the header written. +0xab is game +0x7c whatever the type;
  only this game's difficulty has a byte (act | 0x80), the other two are 0.

Hooked, not claimed: the client's fields, the player unit made, the skills, the look, the merc, the
checksum. `--inc` writes the C++ test's cases (tests/test_new_game_map.cpp).
"""
import argparse
import random
import struct
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

# gaps-runs: 0052c280 00477ca0 0056a090 00568f20
FORCED = 0x731004                 # the forced seed, -1 for none (FUN_0052c320 writes it)
MENU_TYPE = 0x7A0610
CONFIG = 0x7A0438                 # -> the config record
HEADER = 0x14F
M32 = 0xFFFFFFFF
MUTATIONS = ("any_type", "ignore_forced", "any_difficulty", "act_mask_7", "act_not_reset", "keeps_other_acts",
             "single_player_saves", "host_is_single", "one_seed_a_run", "game_seed_unstepped", "game_seed_is_map")
OWN = (0x11111111, 0x22222222, 0x33333333)   # a game's own seed (+0xd0, +0xd4) and object seed (+0x80) before a load


class Rig:
    """game.exe with each function's callees answered."""

    def __init__(self, exe):
        """Hook every callee this oracle leaves unclaimed."""
        self.e = e = emu.Emu(exe)
        self.act = None
        self.sent = None
        self.clock = 0
        self.name = e.put(b"Tester\0")
        self.game, self.client, self.data = e.alloc(0x2000), e.alloc(0x600), e.alloc(0x200)
        tables = e.alloc(0x1000)
        e.w32(0x744304, tables)
        # FUN_0056a090's: the client's fields, the checksum, the name, the status, the player, the skills.
        e.stub(0, {0x538630: 0, 0x538620: 0, 0x539230: 0, 0x538760: 0, 0x569D80: 1, 0x555230: 7, 0x569F20: 1, 0x5387C0: 0,
                   0x571F90: 1, 0x569EC0: 2, 0x5390A0: 3, 0x5391C0: 2, 0x6841E9: 0})
        e.hook(0x538830, lambda m: self.name, 0)
        e.hook(0x6221A0, lambda m: self.data, 1)
        e.hook(0x411130, lambda m: 0x1234, 2)
        e.hook(0x5382E0, self.on_act, 0)
        # FUN_00568f20's.
        e.stub(0, {0x538640: 0, 0x5385F0: 0, 0x625480: 3, 0x538790: 0, 0x5385C0: 0, 0x539220: 0, 0x5390D0: 3,
                   0x568DC0: 1, 0x620190: 1, 0x6201D0: 1, 0x643CE0: 3, 0x643AD0: 1, 0x623220: 3, 0x623290: 3, 0x63E510: 3, 0x568E60: 1,
                   0x539190: 2, 0x4135D0: 3})
        e.hook(0x5531C0, lambda m: self.client, 1)
        e.hook(0x568D80, lambda m: 6, 0)
        e.hook(0x5382B0, lambda m: self.act, 0)
        # FUN_00477ca0's, and the clock of FUN_00650de0.
        e.stub(0, {0x47AA30: 0, 0x47AA20: 0, 0x525150: 0})
        e.hook(0x52AE50, self.on_send, 3)
        e.hook(0x6850E6, lambda m: 1700000000 + self.clock, 0)
        config = e.alloc(0x300)
        e.w32(CONFIG, config)

    def on_act(self, machine):
        """FUN_005382e0 (ECX client, DL act)."""
        self.act = machine.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        assert machine.mu.reg_read(UC_X86_REG_ECX) == self.client
        return 0

    def on_send(self, machine):
        """FUN_0052ae50(size, 0, packet)."""
        self.sent = machine.read(machine.arg(2), machine.arg(0))
        return 0

    def set_game(self, kind, forced, difficulty, seed):
        """A game record's fields these functions read."""
        self.e.mu.mem_write(self.game, bytes(0x2000))
        self.e.mu.mem_write(self.game + 0x6A, bytes([kind]))
        self.e.mu.mem_write(self.game + 0x6D, bytes([difficulty]))
        self.e.w32(self.game + 0x7C, seed)
        self.e.w32(self.game + 0x84, forced)

    def new_game(self, forced, clock):
        """FUN_0052c280: (map seed, +0x84, the game's own seed)."""
        self.clock = clock
        self.set_game(0, 7, 0, 0)
        self.e.w32(FORCED, M32 if forced is None else forced)
        self.e.call(0x52C280, regs={"edi": self.game}, require_return=True)
        return self.e.r32(self.game + 0x7C), self.e.r32(self.game + 0x84), self.own_seed()

    def own_seed(self):
        """Game +0xd0's two words."""
        return self.e.r32(self.game + 0xD0), self.e.r32(self.game + 0xD4)

    def packet_type(self, menu):
        """FUN_00477ca0's type byte."""
        self.e.w32(MENU_TYPE, menu)
        self.e.call(0x477CA0, ecx=self.name, edx=0, require_return=True)
        assert self.sent[0] == 0x67
        return self.sent[0x11]

    def load(self, kind, forced, difficulty, seed, played, map_id):
        """FUN_0056a090: (map seed, act)."""
        self.set_game(kind, forced, difficulty, seed)
        for at, word in zip((0xD0, 0xD4, 0x80), OWN, strict=True): self.e.w32(self.game + at, word)
        save = bytearray(HEADER)
        struct.pack_into("<4I", save, 0, 0xAA55AA55, 0x60, HEADER, 0x1234)
        save[0x14:0x1A] = b"Tester"
        save[0xA8:0xAB] = bytes(played)
        struct.pack_into("<I", save, 0xAB, map_id)
        at = self.e.put(bytes(save))
        cursor, player = self.e.alloc(4), self.e.alloc(4)
        self.e.w32(cursor, at)
        self.act = None
        answer = self.e.call(0x56A090, cursor, at + HEADER, player, ecx=self.game, edx=self.client, require_return=True)
        if answer != 0 or self.act is None: raise RuntimeError(f"FUN_0056a090 refused the header: {answer}")
        if (*self.own_seed(), self.e.r32(self.game + 0x80)) != OWN: raise RuntimeError("FUN_0056a090 wrote the game's own seed")
        return self.e.r32(self.game + 0x7C), self.act

    def save(self, kind, difficulty, act, seed):
        """FUN_00568f20: (the three bytes, map id)."""
        self.set_game(kind, 0, difficulty, seed)
        self.act = act
        at, cursor = self.e.alloc(HEADER), self.e.alloc(4)
        self.e.w32(cursor, at)
        answer = self.e.call(0x568F20, cursor, at + HEADER, ecx=self.game, edx=self.e.alloc(0x100), require_return=True)
        if answer != 0: raise RuntimeError(f"FUN_00568f20 answered {answer}")
        return tuple(self.e.read(at + 0xA8, 3)), self.e.r32(at + 0xAB)


def model_load(case, broken=None):
    """FUN_0056a090's choice."""
    kind, forced, difficulty, seed, played, map_id = case
    byte = max(played) if broken == "any_difficulty" else played[difficulty]
    keeps = byte & 0x80 and (kind == 3 or broken == "any_type") and (not forced or broken == "ignore_forced")
    act = byte & (7 if broken == "act_mask_7" else 0x7F)
    if act >= 5 and broken != "act_not_reset": act = 0
    return (map_id if keeps else seed), act


def model_save(case, broken=None):
    """FUN_00568f20's four fields."""
    kind, difficulty, act, seed = case
    played = [1 if broken == "keeps_other_acts" else 0] * 3
    played[difficulty] = act | 0x80
    return tuple(played), (0 if broken == "single_player_saves" and kind != 3 else seed)


def clock_number(value, clock):
    """FUN_00650de0: value, the time and GetTickCount (0 here) through an LCG three times, 31 bits."""
    value += 1700000000 + clock
    for _ in range(3): value = (value * 0x19660D + 0x3C6EF35F) & M32
    return value & 0x7FFFFFFF


def model_new_game(clock, broken=None):
    """FUN_0052c280 with no seed forced: (map seed, +0x84, the game's own seed). QueryPerformanceCounter answers 0."""
    low, high = clock_number(0, clock), 666
    if broken != "game_seed_unstepped":
        product = low * 0x6AC690C5 + high
        low, high = product & M32, product >> 32
    made = clock_number(low, clock)
    return made, 0, ((made, 666) if broken == "game_seed_is_map" else (low, high))


def model_type(menu, broken=None):
    """FUN_00477ca0's type byte."""
    return {0: 3, 6: 1, 8: 3 if broken == "host_is_single" else 2}.get(menu, 0)


def load_cases(count, seed):
    """Every type, forced flag and difficulty, on saves as game.exe and as older d2ds wrote them."""
    rng = random.Random(seed)
    for index in range(count):
        played = [0, 0, 0]
        played[rng.randrange(3)] = 0x80 | rng.choice((0, 1, 2, 3, 4, 5, 0x7F, rng.randrange(0x80)))
        if index % 2:                                        # other difficulties' acts still there
            played = [byte or rng.randrange(0x80) for byte in played]
        yield (rng.choice((3, 3, 0, 1, 2)), int(rng.random() < 0.2), rng.randrange(3), rng.getrandbits(31), tuple(played), rng.getrandbits(32) | 1)


def save_cases(count, seed):
    """Every type, difficulty and act."""
    rng = random.Random(seed)
    for _ in range(count):
        yield rng.choice((0, 1, 2, 3)), rng.randrange(3), rng.randrange(5), rng.getrandbits(32)


def compare(loads, saves, types, seeds, broken=None):
    """The number of answers a model gets wrong."""
    wrong = sum(model_load(case, broken) != got for case, got in loads)
    wrong += sum(model_save(case, broken) != got for case, got in saves)
    wrong += sum(model_type(menu, broken) != got for menu, got in types)
    forced, made = seeds
    wrong += sum(got != (want, 1, (want, 666)) for want, got in forced)
    wrong += sum(model_new_game(clock, broken) != got for clock, got in enumerate(made))
    distinct = len({seed for seed, _, _ in made})
    wrong += distinct != (1 if broken == "one_seed_a_run" else len(made))
    return wrong + sum(flag != 0 or seed >> 31 for seed, flag, _ in made)


def main():
    """Run the cases, the model against them and each broken model."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", type=Path, metavar="FILE", help="write the C++ test's cases")
    args = parser.parse_args()
    rig = Rig(args.exe)
    loads = [(case, rig.load(*case)) for case in load_cases(200 if args.inc else 3000, 1)]
    saves = [(case, rig.save(*case)) for case in save_cases(60 if args.inc else 600, 2)]
    if args.inc:
        lines = ["// Stock game.exe 1.14d, FUN_0056a090 and FUN_00568f20; tools/emu/new_game_map.py --inc.", "#ifdef LOAD_CASES"]
        lines += [f"{{ {kind}, {forced}, {difficulty}, {seed:#x}u, {{ {played[0]:#x}, {played[1]:#x}, {played[2]:#x} }}, {map_id:#x}u, {got[0]:#x}u, {got[1]} }},"
                  for (kind, forced, difficulty, seed, played, map_id), got in loads]
        lines += ["#else"]
        lines += [f"{{ {difficulty}, {act}, {{ {got[0][0]:#x}, {got[0][1]:#x}, {got[0][2]:#x} }} }},"
                  for (_, difficulty, act, _), got in saves]
        lines += ["#endif", ""]
        args.inc.write_text("\n".join(lines), encoding="utf-8", newline="\n")
        print(f"{len(loads)} loads and {len(saves)} saves written")
        return 0
    types = [(menu, rig.packet_type(menu)) for menu in range(12)]
    rng = random.Random(3)
    values = [0, 1, 3, 0x7FFFFFFF, 0xFFFFFFFE] + [rng.getrandbits(32) for _ in range(50)]
    seeds = [(value, rig.new_game(value, 0)) for value in values], [rig.new_game(None, clock) for clock in range(200)]
    wrong = compare(loads, saves, types, seeds)
    print(f"{len(loads)} loads, {len(saves)} saves, {len(types)} menu types, {len(values)} forced and 200 new seeds: {wrong} differ")
    if args.mutation_check:
        missed = [name for name in MUTATIONS if compare(loads, saves, types, seeds, name) == 0]
        print(f"mutations: {len(MUTATIONS) - len(missed)} of {len(MUTATIONS)} caught{': missed ' + ', '.join(missed) if missed else ''}")
        wrong += len(missed)
    return int(wrong != 0)


if __name__ == "__main__":
    sys.exit(main())

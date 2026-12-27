# SPDX-License-Identifier: GPL-3.0-or-later
"""What the mercenary says about an item given to it: game.exe 1.14d's belt use
with Shift (FUN_00498a90), the item in hand on its portrait (FUN_004934d0 with 1),
the server's answer to 0x61 (FUN_0054d230) and the voice (FUN_004cbde0), run for
real against a model.

Run: cd tools/emu && uv run python merc_voice.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004cbde0 FUN_00498a90 FUN_004934d0 FUN_0054d230

Given: the merc's class, the item's types (FUN_00629bb0), its flags (0x10
identified, 0x100 broken), whether it's two-handed, whether it meets the
requirements, and for the server whether the equip works. The lookups round them
are hooked, the sounds (FUN_004b9a00) and the server's events (FUN_00553380) logged.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ROGUE, DESERT, WOLF, BARBARIAN, BARBARIAN_2 = MERCS = (0x10f, 0x152, 0x167, 0x230, 0x231)
DRINKS, USE_SOUND = {0x4c, 0x50, 0x51}, 0x777      # hpot, apot, wpot; the potion's own sound
TYPES = (0x4c, 0x50, 0x51, 0x4e, 0x4f, 2, 3, 0x25, 0x1b, 0x1c, 0x1e, 0x21, 0x22, 0x47, 0x0a)
THANKS, CANT, NOT_YET, WILL_USE = 0x54, 0x55, 0x56, 0x57
VOICE = {THANKS: (0x1207, 0x1211), CANT: (0x1204, 0x1208), NOT_YET: (0x1205, 0x120b), WILL_USE: (0x1206, 0x120e)}
MUTATIONS = ("silent", "rogue_male", "drinks_rejuv", "belt_use_sound_too", "unidentified_cant", "broken_worn",
             "unmet_not_yet", "two_handed_sword", "no_will_use", "server_talks_of_unidentified")


def takes(case, bug, server):
    """The merc class's items (the server's list has the 0x47 class items of the barbarians too)."""
    (_, merc, types, _, two_handed, *_) = case
    if types & {3, 0x25}:
        return True
    if merc == ROGUE:
        return 0x1b in types
    if merc == DESERT:
        return bool(types & {0x21, 0x22})
    one_handed = not two_handed or bug == "two_handed_sword"
    if merc == WOLF:
        return 2 in types or (0x1e in types and one_handed)
    if server and 0x47 in types:
        return True
    return (0x1c in types and one_handed) if merc == BARBARIAN else 0x1e in types


def model(case, bug=None):
    (way, merc, types, flags, _, meets, fits) = case
    drinks = bool(types & (DRINKS | {0x4e} if bug == "drinks_rejuv" else DRINKS))
    usable = flags & 0x10 and (not flags & 0x100 or bug == "broken_worn")
    if way == "belt":
        event = THANKS if drinks else CANT
    elif not usable:
        event = NOT_YET if way == "portrait" else None
        event = CANT if bug == "unidentified_cant" and event else event
        event = NOT_YET if bug == "server_talks_of_unidentified" else event
    elif drinks:
        event = THANKS if way == "portrait" else None
    elif not takes(case, bug, way == "server"):
        event = CANT
    elif not meets:                                    # the portrait says nothing of a requirement it fails
        event = CANT if way == "server" else NOT_YET if bug == "unmet_not_yet" else None
    else:
        event = None if way == "portrait" else WILL_USE if fits else NOT_YET
    if event is None or bug == "silent" or (bug == "no_will_use" and event == WILL_USE):
        return []
    said = [VOICE[event][0 if merc == ROGUE and bug != "rogue_male" else 1]]
    return said + ([USE_SOUND] if way == "belt" and bug == "belt_use_sound_too" else [])


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.item, self.merc, self.player, self.game = (machine.alloc(0x100) for _ in range(4))
        machine.w32(self.merc, 1)                      # a monster
        machine.w32(self.player + 0x60, 1)
        machine.w32(self.game + 0x70, 1)
        read = machine.mu.reg_read

        def stack(index):
            return machine.r32(read(UC_X86_REG_ESP) + 4 + 4 * index)

        def sound(_):
            self.said.append(read(UC_X86_REG_ECX))
            return 1

        def event(_):
            self.event = read(UC_X86_REG_EDX)
            return 1

        for address, answer, count in (
                (0x44dcc0, lambda _: 1, 0), (0x463dd0, lambda _: self.player, 0),
                (0x63c1e0, lambda _: 0 if self.case[0] == "belt" else self.item, 1), (0x4538d0, lambda _: 0, 0),
                (0x621050, lambda _: 0, 3), (0x65c1f0, lambda _: 0, 3), (0x63c7f0, lambda _: self.item, 2),
                (0x6335f0, lambda _: 1, 1), (0x498a20, lambda _: 1, 2), (0x4c2240, lambda _: 0, 0),
                (0x4786d0, lambda _: 0, 2), (0x4c21f0, lambda _: 0, 0), (0x478f20, lambda _: 9, 1),
                (0x629bb0, lambda _: int(stack(1) in self.case[2]), 2),
                (0x6280a0, lambda _: self.case[3] & stack(1), 4), (0x6289c0, lambda _: int(self.case[4]), 1),
                (0x62eaf0, lambda _: int(self.case[5]), 6), (0x54ced0, lambda _: int(self.case[6]), 2),
                (0x463990, lambda _: self.merc, 0), (0x479120, lambda _: self.case[1], 0),
                (0x4ca2c0, lambda _: self.case[1], 0), (0x4a0200, lambda _: 0, 0),
                (0x4c1e20, lambda _: USE_SOUND, 0), (0x4b9a00, sound, 3), (0x553380, event, 1),
                (0x5bf240, lambda _: 1, 4), (0x55eea0, lambda _: 1, 1), (0x63c180, lambda _: 1, 2)):
            machine.hook(address, answer, count)

    def call(self, address, *args, **kwargs):
        self.machine.call(address, *args, limit=20000, **kwargs)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return")
        return self.machine.mu.reg_read(UC_X86_REG_EAX)

    def run(self, case):
        self.case, self.said, self.event = case, [], None
        self.machine.w32(self.merc + 4, case[1])
        if case[0] == "belt":
            self.call(0x498a90, 0, ecx=1, edx=self.player, regs={"eax": 1})
        elif case[0] == "portrait":
            self.call(0x4934d0, 1)
        else:
            self.call(0x54d230, self.game, self.player, ecx=self.merc, regs={"eax": self.item})
            if self.event is not None:                 # S->C 0x2c brings it to the client
                self.call(0x4cbde0, self.event, ecx=9, edx=1)
        return self.said


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=6000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig, rng = Rig(exe), random.Random(args.seed)
    cases = [(rng.choice(("belt", "portrait", "server")), rng.choice(MERCS), frozenset(rng.sample(TYPES, rng.randint(1, 2))),
              rng.choice((0x10, 0x10, 0x10, 0, 0x110)), rng.random() < 0.5, rng.random() < 0.7, rng.random() < 0.8)
             for _ in range(args.count)]
    runs = [rig.run(case) for case in cases]

    def difference(bug=None):
        return next((f"{case[0]}, merc {case[1]:#x}, types {sorted(map(hex, case[2]))}, flags {case[3]:#x}, two-handed {case[4]}, "
                     f"meets {case[5]}, fits {case[6]}: game.exe {list(map(hex, got))}, model {list(map(hex, model(case, bug)))}"
                     for case, got in zip(cases, runs) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {len(runs)} items given, {sum(map(bool, runs))} answered")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()

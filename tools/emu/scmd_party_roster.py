# SPDX-License-Identifier: GPL-3.0-or-later
"""Check game.exe 1.14d's party roster sender FUN_0053da90 (S->C 0x75).

ECX is the viewing client's unit, EDX the player it is told of. The function
runs for real and its queued packet is compared with the model
d2d::net::d2gs::scmd::party_roster follows, over random ids and values with
junk in the unused upper halves.

Hooked (their work is not claimed), with their arguments checked: FUN_005531c0,
FUN_00625480 (the stat read), FUN_00554630 (party id), FUN_0055b350 (relation
flags), FUN_0055b3f0 (party button state) and the queue FUN_0053b280.

Run: D2_MPQ_DIR=/path/to/mpqs uv run python scmd_party_roster.py [--mutation-check]
"""
import argparse
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

SEND = 0x53DA90
STAT_LEVEL = 0xC
CASES = 200
MUTATIONS = ("id_of_viewer", "swap_party_level", "swap_relation_button", "size_12")


class Mismatch(Exception):
    """A check disagreed with the model."""


def require(condition, message):
    """Raise Mismatch with message unless condition holds."""
    if not condition:
        raise Mismatch(message)


def model(mutation, viewer_id, player_id, party, level, relation, button):
    """The packet as scmd::party_roster builds it, or one planted defect of it."""
    if mutation == "id_of_viewer":
        player_id = viewer_id
    if mutation == "swap_party_level":
        party, level = level, party
    if mutation == "swap_relation_button":
        relation, button = button, relation
    packet = struct.pack("<BIHHHH", 0x75, player_id, party, level, relation, button)
    return packet[:12] if mutation == "size_12" else packet


def run(exe, mutation):
    """Run every case; raise Mismatch on the first difference."""
    engine = emu.Emu(exe) if exe else emu.Emu()
    values, sent = {}, []

    def regs(current):
        """ECX and EDX at a hooked call."""
        return current.mu.reg_read(UC_X86_REG_ECX), current.mu.reg_read(UC_X86_REG_EDX)

    def stat(current):
        """FUN_00625480: stat 0xc of the player told of."""
        require((current.arg(0), current.arg(1), current.arg(2)) == (values["other"], STAT_LEVEL, 0), "stat read arguments")
        return values["level"]

    def party(current):
        """FUN_00554630: that player's party id."""
        require(regs(current)[0] == values["other"], "party id of the wrong unit")
        return values["party"]

    def pair(name):
        """A hook for a relation read (FUN_0055b350 / FUN_0055b3f0) of viewer and player."""
        def hook(current):
            """Check the pair and answer the case's value."""
            require(regs(current) == (values["viewer"], values["other"]), f"{name} read for the wrong pair")
            return values[name]
        return hook

    def queue(current):
        """FUN_0053b280: keep the queued bytes."""
        sent.append(current.read(current.arg(0), current.arg(1)))
        return 0

    engine.hook(0x5531C0, lambda current: 0, 1)
    engine.hook(0x625480, stat, 3)
    engine.hook(0x554630, party, 0)
    engine.hook(0x55B350, pair("relation"), 0)
    engine.hook(0x55B3F0, pair("button"), 0)
    engine.hook(0x53B280, queue, 2)
    units = [engine.alloc(0x40), engine.alloc(0x40)]
    rng = random.Random(0x75)
    for case in range(CASES):
        values["viewer"], values["other"] = units
        viewer_id, player_id = rng.getrandbits(32), rng.getrandbits(32)
        engine.w32(units[0] + 0xC, viewer_id)
        engine.w32(units[1] + 0xC, player_id)
        for name in ("party", "level", "relation", "button"):
            values[name] = rng.getrandbits(32)
        sent.clear()
        engine.call(SEND, ecx=units[0], edx=units[1], limit=5000)
        want = model(mutation, viewer_id, player_id, *(values[name] & 0xFFFF for name in ("party", "level", "relation", "button")))
        require(sent == [want], f"case {case}: game {[p.hex() for p in sent]} model {want.hex()}")
    return CASES


def main():
    """Run the cases, then each planted defect."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--exe", help="game.exe (default: the MPQ folder's bin/game.exe)")
    parser.add_argument("--mutation-check", action="store_true", help="also require each planted model defect to fail")
    args = parser.parse_args()
    print(f"scmd_party_roster: {run(args.exe, None)} cases match")
    if args.mutation_check:
        for name in MUTATIONS:
            try:
                run(args.exe, name)
            except Mismatch as caught:
                print(f"mutation {name}: caught ({caught})")
            else:
                sys.exit(f"mutation {name}: NOT caught")


if __name__ == "__main__":
    main()

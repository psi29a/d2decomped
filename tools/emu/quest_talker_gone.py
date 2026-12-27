# SPDX-License-Identifier: GPL-3.0-or-later
"""What a talker is sent when a quest takes their NPC away, in stock game.exe 1.14d.

    uv run python quest_talker_gone.py [--mutation-check]

The walk of the talkers is monster_talk.py's (FUN_00573180). This checks the
packets and what the client does with them:

  FUN_0053d6d0 ECX client, DL 0x62, stack (unit type, unit id, -): the 7-byte
      S->C 0x62 (the last byte is stack garbage, not checked).
  FUN_00589070 / FUN_00592880 ECX talker: the callbacks' 6-byte S->C 0x5d,
      {0x21, 0x20} as the frozen Anya stays and {0x04, 0x01} as Cain does.
  LAB_004b5320 CL unit type, EDX unit id (0x62): a type-1 unit gets +0xc4 |= 2
      (selectable), then the NPC window shuts by the dialog state 0x7c0c6b.
  FUN_004a2cb0 EDX packet (0x5d): those two run FUN_00464990 over the client's
      monsters (hash 0x7a6070) with LAB_004a2c90 / LAB_004a2c70, which clear
      +0xc4 bit 1 on class 0x20f / 0x92. The walk and both callbacks are real.

The unit lookup, the client's window closers, the socket send and the client
lookup FUN_005531c0 are hooked and logged, not claimed.
`--mutation-check` breaks the model on purpose, one defect at a time, and
requires each to fail. No MPQs are read.
"""
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX

import _monster_world as mw
from _monster_world import require

GONE_PACKET, ANYA_STAYS, CAIN_STAYS, CLIENT_GONE, CLIENT_QUEST = 0x53D6D0, 0x589070, 0x592880, 0x4B5320, 0x4A2CB0
MONSTERS, DIALOG, DIALOG_WAIT = 0x7A6070, 0x7C0C6B, 0x7C0C69
CAIN, ANYA, CLIENT = 0x92, 0x20F, 0x5151
CLOSERS = {0x4B_3ED0: "menu", 0x48_A6A0: "trade", 0x4B_2110: "boxes", 0x4C_0440: "item-panel", 0x4B_3DE0: "talk-end",
           0x45_6300: "other-types"}
MUTATIONS = ("shut-leaves-flag", "shut-any-type", "shut-state-ignored", "packet-type", "cain-packet", "anya-packet",
             "quest-keeps-flag", "quest-wrong-class", "quest-every-monster")
mutation = None


def mut(name):
    """True while the model carries this deliberate defect."""
    return mutation == name


def build():
    """One machine with the send, client lookup, unit lookup and closers hooked."""
    world = mw.World()
    machine = world.m

    def send(current):
        """FUN_0053b280 (EDI client, stack buffer, size): log the bytes."""
        world.log.append(("send", current.mu.reg_read(UC_X86_REG_EDI), current.read(current.arg(0), current.arg(1))))
        return 0

    machine.hook(0x53_B280, send, 2)
    machine.hook(0x55_31C0, lambda current: CLIENT, 1)
    machine.hook(0x46_3990, lambda current: world.log.append(("unit", current.mu.reg_read(UC_X86_REG_ECX),
                                                              current.mu.reg_read(UC_X86_REG_EDX)))
                 or world.script["unit"], 0)
    for address, name in CLOSERS.items():
        machine.hook(address, lambda current, name=name: world.log.append((name,)) or 0, 0)
    return world


def check_packets(world, rng):
    """The three server sends, byte for byte."""
    npc_id = rng.randrange(1 << 32)
    world.run(GONE_PACKET, 1, npc_id, 0, ecx=CLIENT, edx=0x62)
    sent = world.log[0]
    want = struct.pack("<BBI", 0x62, 2 if mut("packet-type") else 1, npc_id)
    require(sent[1] == CLIENT and len(sent[2]) == 7 and sent[2][:6] == want, f"0x62: {sent}")
    for address, name, quest, flags in ((ANYA_STAYS, "anya-packet", 0x21, 0x20), (CAIN_STAYS, "cain-packet", 4, 1)):
        world.run(address, ecx=rng.randrange(1, 1 << 30))
        want = bytes([0x5D, quest, flags ^ (1 if mut(name) else 0), 0, 0, 0])
        require(world.log == [("send", CLIENT, want)], f"{address:#x}: {world.log}")


def check_shut(world, rng):
    """LAB_004b5320: the flag, then the windows by the dialog state."""
    machine = world.m
    kind = rng.choice((0, 1, 1, 1, 2, 3, 4, 5, 6, 7))
    state = rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 0xA))
    wait = rng.choice((0, 1))
    npc_id = rng.randrange(1 << 32)
    unit = machine.alloc(0x100)
    flags = rng.randrange(1 << 32)
    machine.w32(unit + 0xC4, flags)
    machine.w32(DIALOG, state)
    machine.mu.mem_write(DIALOG_WAIT, bytes([wait]))
    world.script["unit"] = unit if kind < 6 else 0
    world.run(CLIENT_GONE, ecx=kind, edx=npc_id)
    log = [("unit", npc_id, kind)] if kind < 6 else []
    after = flags
    if kind == 1 or (mut("shut-any-type") and kind == 2):
        if not mut("shut-leaves-flag"):
            after = flags | 2
        branch = 0 if mut("shut-state-ignored") else state
        if 3 <= branch <= 6:
            log += [("menu",), ("trade",), ("boxes",)]
        elif branch == 7:
            log += [("item-panel",), ("boxes",)]
        else:
            if branch == 1 or wait:
                log += [("talk-end",)]
            log += [("boxes",)]
    elif kind in (2, 4, 6):
        log += [("other-types",)]
    require(machine.r32(unit + 0xC4) == after, f"0x62 type {kind}: flags {machine.r32(unit + 0xC4):#x}")
    require(world.log == log, f"0x62 type {kind} state {state}: {world.log} != {log}")


def check_quest(world, rng):
    """FUN_004a2cb0 on a callback's 0x5d: the monsters' selectable bit."""
    machine = world.m
    quest, flags, taken = rng.choice(((4, 1, CAIN), (0x21, 0x20, ANYA)))
    machine.mu.mem_write(MONSTERS, bytes(0x200))
    units = []
    for _ in range(rng.randrange(1, 8)):
        unit = machine.alloc(0x100)
        cls = rng.choice((CAIN, ANYA, 0x93, 1))
        bits = rng.randrange(1 << 32) | 2
        bucket = MONSTERS + 4 * rng.randrange(0x80)
        machine.w32(unit + 4, cls)
        machine.w32(unit + 0xC4, bits)
        machine.w32(unit + 0xE4, machine.r32(bucket))
        machine.w32(bucket, unit)
        units.append((unit, cls, bits))
    packet = machine.put(bytes([0x5D, quest, flags, 0, 0, 0]))
    world.run(CLIENT_QUEST, edx=packet)
    require(world.log == [], f"0x5d {quest}: {world.log}")
    if mut("quest-wrong-class"):
        taken = CAIN if taken == ANYA else ANYA
    for unit, cls, bits in units:
        clear = (cls == taken or mut("quest-every-monster")) and not mut("quest-keeps-flag")
        require(machine.r32(unit + 0xC4) == (bits & ~2 if clear else bits), f"0x5d {quest}: class {cls:#x}")


def run_all():
    """Every case; returns how many."""
    rng = random.Random(573180)
    world = build()
    for _ in range(100):
        check_packets(world, rng)
    for _ in range(400):
        check_shut(world, rng)
    for _ in range(200):
        check_quest(world, rng)
    return 700


def main():
    """Command line entry."""
    mw.drive(__doc__, sys.modules[__name__], run_all, "quest-takes-the-NPC cases")


if __name__ == "__main__":
    main()

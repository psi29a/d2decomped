# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the 1.14d Seven Tombs join, orifice, portal timer and prison door callbacks.

Only the two quest words from #1006 are used. Synthetic object registry,
player data and room. Capture mode changes, timers and unit creation.
"""
from struct import pack_into

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu


def check(staff, completed, loaded):
    e = emu.Emu()
    game, record, data, ctx, player, bits, door, orifice, portal, row, init = (e.alloc(512) for _ in range(11))
    quest = e.view("quest_record", record)
    quest.game = game
    quest.state = 1
    quest.open = int(not completed)
    assert quest.state == 1
    quest.state = 0
    quest.data = data
    quest.number = 14
    event = e.view("quest_event", ctx)
    event.game = game
    event.player = player
    obj = e.view("object_init", init)
    obj.game = game
    e.view("player_data", player).quest_flags_0 = bits
    words = bytearray(512)
    pack_into("<H", words, 2 * 10, 0xc79 if staff else 0xc78)
    pack_into("<H", words, 2 * 14, 0x25 if completed else 0x24)
    e.view("quest_buffer", bits).words = e.put(bytes(words))
    e.view("unit", door).id = 153
    e.view("unit", orifice).id = 152
    modes, timers, events, made = [], [], [], []
    e.stub(player, {0x6221a0: 1})
    e.stub(record, {0x543640: 0})
    e.stub(0, {0x544070: 2, 0x544350: 2, 0x5537d0: 2, 0x545760: 0})
    e.stub(game, {0x620bb0: 1, 0x463740: 1})
    e.stub(100, {0x45adf0: 0, 0x45ae20: 0})
    e.stub(row, {0x640e90: 1})
    e.view("objects_txt", row).operate_frames = 12 << 8
    e.hook(0x552f60, lambda m: {152: orifice, 153: door}[m.arg(0)], 1)
    e.hook(0x624690, lambda m: modes.append((m.arg(0), m.arg(1))) or 1, 2)
    e.hook(0x543f10, lambda m: timers.append((m.mu.reg_read(UC_X86_REG_EDX), m.arg(0))) or 1, 1)
    e.hook(0x5417d0, lambda m: events.append((m.mu.reg_read(UC_X86_REG_EDX), m.arg(0), m.arg(1))) or 0, 4)

    def create(m):
        made.append((m.mu.reg_read(UC_X86_REG_ECX), m.mu.reg_read(UC_X86_REG_EDX), m.arg(0), m.arg(1)))
        return portal

    e.hook(0x555230, create, 7)

    def call(address, ecx, edx=0):
        e.call(address, ecx=ecx, edx=edx, limit=5000)
        assert e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, hex(address)

    call(0x59d4f0, record, ctx)
    obj.unit = orifice
    call(0x59db50, init)
    if staff:
        assert timers == [(0x59d870, 1)]
        call(0x59d870, game, record)
        assert made == [(2, 100, 87, 103)], made
        assert modes == [(orifice, 2), (portal, 2)]
    else:
        assert not timers and not modes
    modes.clear()
    obj.unit = door
    if loaded:
        call(0x59dad0, init)
        assert modes == [(door, 2 if completed else 0)]
    if not completed:
        event.player = 0
        call(0x59d050, record, ctx)
        if loaded:
            assert modes[-1] == (door, 1) and events == [(door, 1, 12)]
        else:
            assert not events
        call(0x59dad0, init)
        assert modes[-1] == (door, 2)


if __name__ == "__main__":
    for placed in (False, True):
        for present in (False, True):
            check(placed, False, present)
    check(True, True, True)
    print("Seven Tombs: 5 cases passed")

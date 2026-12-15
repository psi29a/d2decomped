# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the 1.14d Seven Tombs join, orifice, portal timer and prison door callbacks.

Only the two quest words from #1006 are used. Synthetic object registry,
player data and room. Capture mode changes, timers and unit creation.
"""
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu


def check(staff, completed, loaded):
    e = emu.Emu()
    game, record, data, ctx, player, bits, words, door, orifice, portal = (e.alloc(512) for _ in range(10))
    e.w32(record + 4, game)
    e.w32(record + 9, int(not completed))
    e.w32(record + 0x18, data)
    e.w32(record + 0xe0, 14)
    e.w32(ctx, game)
    e.w32(ctx + 12, player)
    e.w32(player + 16, bits)
    e.w32(bits, words)
    e.w32(words + 20, 0xc79 if staff else 0xc78)
    e.w32(words + 28, 0x25 if completed else 0x24)
    e.w32(door + 12, 153)
    e.w32(orifice + 12, 152)
    modes, timers, events, made = [], [], [], []
    e.stub(player, {0x6221a0: 1})
    e.stub(record, {0x543640: 0})
    e.stub(0, {0x544070: 2, 0x544350: 2, 0x5537d0: 2, 0x545760: 0})
    e.stub(game, {0x620bb0: 1, 0x463740: 1})
    e.stub(100, {0x45adf0: 0, 0x45ae20: 0})
    e.stub(data + 128, {0x640e90: 1})
    e.w32(data + 128 + 0xdc, 12 << 8)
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
    e.w32(ctx + 4, orifice)
    call(0x59db50, ctx)
    if staff:
        assert timers == [(0x59d870, 1)]
        call(0x59d870, game, record)
        assert made == [(2, 100, 87, 103)], made
        assert modes == [(orifice, 2), (portal, 2)]
    else:
        assert not timers and not modes
    modes.clear()
    e.w32(ctx + 4, door)
    if loaded:
        call(0x59dad0, ctx)
        assert modes == [(door, 2 if completed else 0)]
    if not completed:
        e.w32(ctx + 12, 0)
        call(0x59d050, record, ctx)
        if loaded:
            assert modes[-1] == (door, 1) and events == [(door, 1, 12)]
        else:
            assert not events
        call(0x59dad0, ctx)
        assert modes[-1] == (door, 2)


if __name__ == "__main__":
    for placed in (False, True):
        for present in (False, True):
            check(placed, False, present)
    check(True, True, True)
    print("Seven Tombs: 5 cases passed")

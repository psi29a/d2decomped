# SPDX-License-Identifier: GPL-3.0-or-later
"""The Arach spiders' goo (game.exe 1.14d): where a laying spider drops it, and how long it holds who steps in.

    uv run python spider_goo.py check
    uv run python spider_goo.py inc         # the offsets by direction, for rules::spider_lay_offset

# gaps-runs: FUN_005ce4f0 FUN_005aad40 FUN_005aae10

Real: the lay of a frame (FUN_005ce4f0) with its direction tables, missile hits 15 and 16. Answered here: the path's
new-subtile flag, the skill's calcs, the missile maker (its record is read), the state lists.
"""
import argparse

import emu
from unicorn.x86_const import UC_X86_REG_EDX

OFFSETS = [(-2, -2), (0, -2), (2, -2), (2, 0), (2, 2), (0, 2), (-2, 2), (-2, 0)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=("check", "inc"))
    parser.add_argument("--exe")
    options = parser.parse_args()
    e = emu.Emu(options.exe)
    spider, path, missile, struck, game = (e.alloc(0x200) for _ in range(5))
    tables, rows, skills = e.alloc(0x1000), e.alloc(0x1A4 * 200), e.alloc(0x23C * 200)
    e.w32(0x744304, tables)
    for offset, value in ((0xB64, rows), (0xB6C, 200), (0xB98, skills), (0xBA0, 200), (0xC4, 200)): e.w32(tables + offset, value)
    e.w32(spider, 1); e.w32(spider + 0x2C, path); e.w32(spider + 0xC, 9)
    e.mu.mem_write(rows + 143 * 0x1A4 + 0x24, (146).to_bytes(2, "little"))
    e.mu.mem_write(skills + 173 * 0x23C + 0x82, (24).to_bytes(2, "little"))
    e.w32(game + 0xA8, 1000)
    state, log = {}, []

    def made(_):
        record = e.mu.reg_read(UC_X86_REG_EDX)
        words = [e.s32(record + 4 * index) for index in range(0x17)]
        log.append({"flags": words[0], "row": words[4], "x": words[5], "y": words[6], "aim_x": words[7], "aim_y": words[8], "skill": words[11], "level": words[12]})
        return 1

    e.hook(0x6505C0, lambda _: state["fresh"], 1)
    e.hook(0x648810, lambda _: state["direction"], 1)
    e.hook(0x6439F0, lambda _: 1, 0)
    e.hook(0x6442A0, lambda _: 5, 3)
    e.hook(0x6488C0, lambda _: 100, 1); e.hook(0x648900, lambda _: 200, 1)
    e.hook(0x620BB0, lambda _: 1, 1); e.hook(0x463740, lambda _: 1, 1)
    e.hook(0x59FA30, made, 0)
    offsets = {}
    for direction in range(64):
        state.update(fresh=1, direction=direction)
        log.clear()
        e.call(0x5CE4F0, ecx=game, edx=spider)
        lay = log[0]
        offset = (lay["x"] - 100, lay["y"] - 200)
        offsets[direction] = offset
        if (lay["aim_x"] - lay["x"], lay["aim_y"] - lay["y"]) != (offset[0] * 2, offset[1] * 2) or (lay["row"], lay["skill"], lay["level"], lay["flags"]) != (143, 173, 5, 0x21):
            raise SystemExit(f"direction {direction}: {lay}")
    state.update(fresh=0)
    log.clear()
    e.call(0x5CE4F0, ecx=game, edx=spider)
    if log: raise SystemExit("a lay without a new subtile")
    groups = {}
    for direction, offset in offsets.items(): groups.setdefault(offset, []).append(direction)
    if options.mode == "inc":
        print("{ " + ", ".join("{ %d, %d }" % offsets[direction] for direction in range(64)) + " },")
        return
    for offset, directions in groups.items(): print("offset", offset, "directions of 64", directions)

    e.hook(0x552FD0, lambda _: state["owner"], 0)
    e.hook(0x64A280, lambda _: 173, 1)
    e.hook(0x64A210, lambda _: 5, 1)
    e.hook(0x45ADF0, lambda _: 7, 0); e.hook(0x45AE20, lambda _: 8, 0)
    e.w32(missile + 4, 143)
    for owner in (spider, 0):
        state["owner"] = owner; log.clear()
        print("hit 15,", "owner in the game:" if owner else "owner gone:", e.call(0x5AAD40, 0, ecx=game, edx=missile), log)
    e.hook(0x646CA0, lambda _: state["calc4"], 4)
    e.hook(0x6256B0, lambda _: state["held"], 2)
    e.hook(0x6251F0, lambda _: log.append("list made") or 0x77, 5)
    e.hook(0x6252D0, lambda _: 0, 2); e.hook(0x625CE0, lambda _: 0, 2); e.hook(0x626E10, lambda _: 0, 3)
    e.hook(0x639DB0, lambda _: log.append(("state on", e.arg(1))) or 0, 3)
    e.hook(0x5C6CC0, lambda _: log.append("aurastats") or 0, 3)
    e.hook(0x639E30, lambda _: 0, 3)
    e.hook(0x6260B0, lambda _: log.append(("until", e.arg(1) - 1000)) or 0, 2)
    e.hook(0x5417D0, lambda _: 0, 4)
    state["owner"] = spider
    for name, unit, held, calc4 in (("nobody", 0, 0, 20), ("fresh", struck, 0, 20), ("held already", struck, 0x55, 20), ("calc4 3", struck, 0, 3)):
        state.update(held=held, calc4=calc4); log.clear()
        print(f"hit 16, {name}:", e.call(0x5AAE10, unit, ecx=game, edx=missile), log)


if __name__ == "__main__":
    main()

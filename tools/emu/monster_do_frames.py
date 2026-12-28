# SPDX-License-Identifier: GPL-3.0-or-later
"""When a monster's cltdofunc runs on the client, a frame of FUN_004af4c0 (game.exe 1.14d).

    uv run python monster_do_frames.py [N] [SEED] [--exe game.exe]
    uv run python monster_do_frames.py --mutation-check [--exe game.exe]

# gaps-runs: FUN_004af4c0

A breath's (srvdofunc 95, 126) runs each frame whatever its animation's event; DiabLight's (152) on its event, then each
frame from MonStats2 InfernoAnim (+0x109) on while state 0xc holds; any other on its event alone. Real: the function.
Answered here: the unit's used skill and its flags, the walk's end, states, the roll, the do itself (counted).
"""
import argparse

import emu
from _mutants import mutant, report
from unicorn.x86_const import UC_X86_REG_EDX

FUNCTION, SKILL_ROW, UNIT_BITS = 0x4AF4C0, 0x23C, 0x40


def model(case):
    """(the do's runs, the frame after, the flags set)"""
    runs, flags, waits = 0, None, True
    frame = case["frame"]
    if case["flags"] & 1 and case["over"]:
        flags = None if case["do"] == 0x43 else case["flags"] | 2
        runs, waits = 1, False
    if case["event"] == 4 or (waits and not case["done"] and case["event"] in (1, 2, 3)):
        return runs + 1, frame, flags
    whole = frame >> 8
    if case["do"] == 95:
        return runs + 1, case["back"] << 8 if whole > case["anim"] else frame, flags
    if case["do"] == 126:
        return runs + 1, 0x800 if frame & ~0xFF > 0xBFF else frame, flags
    if case["do"] == 152 and case["state"]:
        runs += whole >= case["anim"]
        if whole >= case["back"]:
            frame = (case["roll"] - 4 + case["back"]) << 8
    return runs, frame, flags


MUTATIONS = (('case["flags"] & 1 and case["over"]', 'case["flags"] & 1'), ('case["do"] == 0x43', "False"), ("runs, waits = 1, False", "runs, waits = 1, True"),
             ('case["event"] == 4 or', ""), ("in (1, 2, 3)", "in (1, 2)"), ('whole > case["anim"]', 'whole >= case["anim"]'), ("0xBFF", "0xAFF"),
             ('152 and case["state"]', "152"), ("runs += whole >=", "runs += whole >"), ('case["roll"] - 4', 'case["roll"] - 3'))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("count", nargs="?", type=int, default=20000)
    parser.add_argument("seed", nargs="?", type=int, default=7)
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    game = emu.Emu(options.exe)
    unit, node, tables, skills, stats = game.alloc(0x200), game.alloc(0x40), game.alloc(0x1000), game.alloc(SKILL_ROW * 4), game.alloc(0x134)
    game.w32(0x744304, tables)
    game.w32(tables + 0xB98, skills)
    game.w32(tables + 0xBA0, 4)
    case, log = {}, {}

    def asked_state(_):
        log["state"] = game.arg(1)
        return case["state"]

    def rolled(_):
        log["below"] = game.mu.reg_read(UC_X86_REG_EDX)
        return case["roll"]

    def bits(_):
        log["bits"] = game.mu.reg_read(UC_X86_REG_EDX)
        return case["done"]

    game.hook(0x620250, lambda _: node, 1)
    game.hook(0x643CE0, lambda _: 3, 3)
    game.hook(0x6446A0, lambda _: case["flags"], 1)
    game.hook(0x4807C0, lambda _: case["over"], 0)
    game.hook(0x644660, lambda _: log.update(flags=game.arg(1)) or 0, 2)
    game.hook(0x4C68F0, lambda _: log.update(runs=log["runs"] + 1) or 0, 0)
    game.hook(0x451F30, bits, 0)
    game.hook(0x451FE0, lambda _: stats, 0)
    game.hook(0x639DF0, asked_state, 2)
    game.hook(0x45C390, rolled, 0)
    state = options.seed

    def draw(below):
        nonlocal state
        state = (state * 0x41C64E6D + 12345) & 0x7FFFFFFF
        return (state >> 12) % below

    bad, breaths, seen = 0, 0, []
    for number in range(options.count):
        case.update(do=(95, 126, 152, 0x43, 17)[number % 5], frame=draw(20) << 8 | draw(256), event=draw(6), done=draw(2), flags=draw(4), over=draw(2), state=draw(2),
                    anim=draw(16), back=draw(16), roll=draw(4))
        log.clear()
        log.update(runs=0, flags=None)
        game.w32(unit, 1)
        game.w32(unit + 0x44, case["frame"])
        game.mu.mem_write(unit + 0x4E, bytes([case["event"]]))
        game.mu.mem_write(skills + 3 * SKILL_ROW + 0x2E, case["do"].to_bytes(2, "little"))
        game.mu.mem_write(stats + 0x109, bytes([case["anim"], case["back"]]))

        game.call(FUNCTION, regs={"esi": unit})
        ran = log["runs"], game.s32(unit + 0x44), log["flags"]
        seen.append((dict(case), ran))
        asked = log.get("state", 0xC) == 0xC and log.get("bits", UNIT_BITS) == UNIT_BITS and log.get("below", 4) == 4
        breaths += case["do"] == 95
        if ran != model(case) or not asked:
            bad += 1
            if bad < 4:
                print("DIFFERS", case, "game.exe", ran, "model", model(case), log)
    if options.mutation_check and not bad:
        raise SystemExit(report({f"{old!r} -> {new!r}": any(mutant(model, old, new)(given) != ran for given, ran in seen) for old, new in MUTATIONS}))
    print(f"{options.count} cases ({breaths} breaths), {bad} differ")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()

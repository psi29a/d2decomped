# SPDX-License-Identifier: GPL-3.0-or-later
"""OK on the character creation screen, the oracle for d2d's create_answer, created_expansion and created_game
(apps/d2d/frontend/create_rules.hpp).

    uv run python create_ok.py --exe /path/to/game.exe --mutation-check
    uv run python create_ok.py --exe /path/to/game.exe --inc > ../../tests/create_ok_cases.inc

FUN_004365b0 runs over every class, both ticks, a save by the name there or not, and the modes 0 (single player),
2 (TCP/IP host) and 3 (TCP/IP join); mode 1 is Battle.net's and left out. Hooked and recorded: is the name taken
(0x431f70), the refusal (0x433460) and its string (0x524a30), hardcore's warning (0x430520), the new save's header
(0x43c540: the name, the class, the status word) and its write (0x43c6b0), and the screen's end (0x4f9190). The name
box's text is narrowed (0x5263e0) and printed ("%s", 0x6823fd) in Python. The game to start is record +0x35e.
"""
import argparse
import itertools

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FUNC = 0x4365B0                       # gaps-runs: 0x4365b0
TAKEN, STRING, REFUSE, WARN, HEADER, WRITE, FINISH = 0x431F70, 0x524A30, 0x433460, 0x430520, 0x43C540, 0x43C6B0, 0x4F9190
BOX_TEXT, TEARDOWN, REALM_CLOSE, SPARE_BIT, WIPE = 0x4FDD90, 0x42F480, 0x449AD0, 0x43C6A0, 0x41D300
NARROW, SPRINTF = 0x5263E0, 0x6823FD
RECORD, MODE = 0x7795D4, 0x7795EC
HARDCORE, EXPANSION = 4, 0x20
MADE, NAME_TAKEN, WARNED = "made", "name_taken", "warn_hardcore"
NAMES = ("Ab", "Fifteen_letters")


def run(exe):
    machine = emu.Emu(exe)
    events, case = [], {}
    record, box = machine.alloc(0x400), machine.alloc(0x40)

    def ecx(e):
        return e.mu.reg_read(UC_X86_REG_ECX)

    def text(value):
        return value if isinstance(value, str) else value.decode()

    def header(e):
        events.append(("header", text(e.cstr(ecx(e))), e.mu.reg_read(UC_X86_REG_EDX) & 0xFF, e.arg(1)))
        return 1

    def narrow(e):
        source, units = e.mu.reg_read(UC_X86_REG_EDX), b""
        while (unit := e.read(source + 2 * len(units), 2)) != b"\0\0":
            units += unit[:1]
        if len(units) >= e.arg(0):
            raise SystemExit("create_ok: a name past the buffer")
        e.mu.mem_write(ecx(e), units + b"\0")
        return ecx(e)

    def sprintf(e):
        if text(e.cstr(e.arg(1))) != "%s":
            raise SystemExit("create_ok: another format")
        value = text(e.cstr(e.arg(2))).encode()
        e.mu.mem_write(e.arg(0), value + b"\0")
        return len(value)

    machine.hook(NARROW, narrow, 1)
    machine.hook(SPRINTF, sprintf, 0)
    machine.stub(0, {TEARDOWN: 0, REALM_CLOSE: 0, SPARE_BIT: 0, WIPE: 2})
    machine.hook(TAKEN, lambda _: case["taken"], 0)
    machine.hook(STRING, lambda e: ecx(e), 0)
    machine.hook(REFUSE, lambda e: events.append(("refuse", ecx(e))) or 1, 0)
    machine.hook(WARN, lambda _: events.append(("warn",)) or 1, 0)
    machine.hook(BOX_TEXT, lambda _: box, 0)
    machine.hook(HEADER, header, 2)
    machine.hook(WRITE, lambda e: events.append(("write", text(e.cstr(ecx(e))))) or 1, 0)
    machine.hook(FINISH, lambda _: events.append(("finish",)) or 1, 0)
    machine.w32(RECORD, record)
    rows = []
    for name in NAMES:
        machine.mu.mem_write(box, name.encode("utf-16-le") + b"\0\0")
        for taken, cls, hardcore, expansion, mode in itertools.product((0, 1), range(7), (0, 1), (0, 1), (0, 2, 3)):
            events.clear()
            case["taken"] = taken
            machine.mu.mem_write(record, bytes(0x400))
            machine.mu.mem_write(record + 0x1EE, bytes([cls]))
            machine.mu.mem_write(record + 0x1EF, bytes([hardcore * HARDCORE | expansion * EXPANSION, 0]))
            machine.w32(MODE, mode)
            machine.call(FUNC, limit=200_000, require_return=True)
            status, game = machine.r16(record + 0x1EF), machine.read(record + 0x35E, 1)[0]
            if events == [("refuse", 0x142D)]:
                answer = NAME_TAKEN
            elif events == [("warn",)]:
                answer = WARNED
            elif events == [("header", name, cls, status), ("write", name), ("finish",)]:
                answer = MADE
            else:
                raise SystemExit(f"create_ok: {events}")
            if (game != 0) != (answer == MADE):
                raise SystemExit(f"create_ok: a game {game} after {answer}")
            row = (taken, cls, hardcore, expansion, mode, answer, int(bool(status & EXPANSION)), game)
            if name == NAMES[0]:
                rows.append(row)
            elif row not in rows:
                raise SystemExit(f"create_ok: another answer for {name}")
    return rows


def model(taken, cls, hardcore, expansion, mode, defect=None):
    """d2d's rule. The expansion bit isn't set where the name is refused."""
    if taken and defect != "overwrite":
        return NAME_TAKEN, expansion, 0
    expansion = int(expansion or cls > (5 if defect == "classic_druid" else 4))
    if hardcore and defect != "no_warning":
        return WARNED, expansion, 0
    return MADE, expansion, 1 if defect == "always_alone" else {0: 1, 2: 3, 3: 4}[mode]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe")
    parser.add_argument("--inc", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rows = run(args.exe)
    if args.inc:
        print("// Stock game.exe 1.14d, FUN_004365b0; generated by tools/emu/create_ok.py --inc.")
        print("// name taken, class, hardcore, expansion, mode (0x7795ec); the answer, expansion after it, the game (+0x35e)")
        for row in rows:
            print("    {{ {}, {}, {}, {}, {}, CreateAnswer::{}, {}, {} }},".format(*row))
        return
    wrong = [row for row in rows if model(*row[:5]) != row[5:]]
    if wrong:
        raise SystemExit(f"create_ok: {len(wrong)} of {len(rows)} differ, first {wrong[0]}")
    print(f"create_ok: ok, {len(rows)} cases")
    if args.mutation_check:
        for defect in ("overwrite", "classic_druid", "no_warning", "always_alone"):
            if all(model(*row[:5], defect) == row[5:] for row in rows):
                raise SystemExit(f"create_ok: {defect} not caught")
        print("create_ok: 4 planted defects caught")


if __name__ == "__main__":
    main()

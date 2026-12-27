# SPDX-License-Identifier: GPL-3.0-or-later
"""The automap's unit marks and names, by game.exe's own FUN_0045a860.

    export D2_MPQ_DIR=/path/to/d2
    uv run python automap_marks.py --mutation-check
    uv run python automap_marks.py gen 3000 1 > cases.txt
    uv run python automap_marks.py game cases.txt > g.txt
    uv run python automap_marks.py inc 80 1 > ../../tests/automap_marks_cases.inc   # test_automap_marks' fixture

FUN_0045a860 runs with its real FUN_00459bc0 (which unit shows, in which colour), FUN_0045a7f0 (the 13-point
shape), FUN_0045a760 (a name), FUN_00464820 (dead), FUN_00478d90 (the pet list, over planted PetType rows) and
FUN_00451f30; FUN_0045a620 (the colours) runs on its own; FUN_00457640, FUN_0045b440 and FUN_00459700 set the scroll and clip box. Hooked: the unit's client
px, the player unit (FUN_00463dd0), party ids (FUN_00465400, FUN_00479bc0, FUN_00479bb0), a corpse's owner
(FUN_0063d450), state tests (FUN_00639df0, FUN_0063a7b0), MonStats interact (FUN_00457490), the shapeshift
transform (FUN_00645270), a unit's owner (FUN_004639d0), its room and level (FUN_00620bb0, FUN_0061a1b0), names
(FUN_006221a0, FUN_00464a60, the string FUN_00524a30), the font (FUN_00502ef0), the text's measure and draw
(8 px a character) and the line draw FUN_004f6380.

A case line is `seq W H mini side left portraits party names cx cy units`: party / names the options, cx / cy the
player's client px, units `kind:x,y` (client px; kinds in KINDS) split by `;`. An answer is `seq` then in call
order `m:colour,x,y` a mark (the shape's origin) and `n:text,colour,x,y` a name (x: its left, y: its line).
"""
# gaps-runs: FUN_0045a860 FUN_00459bc0 FUN_0045a7f0 FUN_0045a760 FUN_0045a620 FUN_00464820 FUN_00478d90
import random
import sys

import checked_emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

SHAPE = ((0, -1), (2, -2), (4, -1), (2, 0), (4, 1), (2, 2), (0, 1), (-2, 2), (-4, 1), (-2, 0), (-4, -1), (-2, -2), (0, -1))
# 0x7a51b0..0x7a51b8 as distinct stand-in palette indices: blue, red, magenta, green, teal, party-pet green, white, grey, yellow
COLOURS = {0x7A51B0: 10, 0x7A51B1: 11, 0x7A51B2: 12, 0x7A51B3: 13, 0x7A51B4: 14, 0x7A51B5: 15, 0x7A51B6: 16, 0x7A51B7: 17, 0x7A51B8: 18}
KINDS = ("self", "selfdying", "mate", "stranger", "deadstranger", "corpse", "barecorpse", "npc", "statue", "monster", "dead",
         "hidden", "pet", "matepet", "strangerpet", "unlisted", "portal", "redportal", "redportalsealed", "bank", "shrine")
INSIDE = ("mate", "stranger", "corpse", "npc", "pet", "portal")
MUTANTS = ("no_mini_offset", "strangers_unnamed", "corpse_without_state", "screen_box", "rounded_px", "statue_white", "red_anywhere")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"automap_marks: {what}")


def cdiv(a, b):
    """C's signed division, toward zero."""
    return int(a / b)


def signed(value):
    """A register word as signed."""
    return value - 0x100000000 if value & 0x80000000 else value


def scroll(W, H, mini, side, left, portraits, cx, cy):
    """The scroll and the mark box (FUN_00457520's), as automap_scroll.py checks the former."""
    div = 20 if mini else 10
    on_left = 1 if side == 1 else 0 if side == 2 else left
    box_x = 0 if on_left else cdiv(W * 2, 3)
    box_y = (0x60 if portraits else 0) if on_left else 0x4E
    off_x = cdiv(W, 3) - box_x - 0x10 if mini else 0
    off_y = cdiv(H, 3) - box_y - 0x10 if mini else 0
    shift = 0 if mini else -cdiv(W, 4) if side == 1 else cdiv(W, 4) if side == 2 else 0
    box = (box_x - 8, cdiv(W, 3) + box_x, box_y, cdiv(H, 3) + box_y) if mini else (-16, W, -16, H)
    return (cdiv(cx - cdiv(W, 2), div) - cdiv(W, 2) - shift + 0x28 + off_x,
            cdiv(cy - cdiv(H, 2) + 0x10, div) - cdiv(H - 40, 2) + 0xF + off_y, box)


def gen(count, seed, inside=False):
    """Units of every kind round the player and past the mark box. `inside`: only what d2d's draw is compared on
    (the full map, well inside the screen,
    no names, your own mark last)."""
    rng = random.Random(seed)
    for seq in range(count):
        W, H = rng.choice(((800, 600), (800, 600), (640, 480)))
        mini = 0 if inside else rng.randrange(2)
        side, left, portraits = rng.choice((0, 0, 1, 2)), rng.randrange(2), rng.randrange(2)
        party, names = rng.randrange(2), rng.randrange(2)
        cx, cy = rng.randrange(-40000, 40000), rng.randrange(-40000, 40000)
        sx, sy, box = scroll(W, H, mini, side, left, portraits, cx, cy)
        div = 20 if mini else 10
        units = []
        for _ in range(rng.randrange(1, 10)):
            kind = rng.choice(INSIDE if inside else KINDS)
            if inside:
                at_x, at_y = rng.randrange(40, W - 40), rng.randrange(40, H - 80)
                x, y = (at_x + sx - 8) * div + rng.randrange(div), (at_y + sy + 8) * div + rng.randrange(div)
            else:
                if rng.random() < 0.5:
                    at_x = rng.choice((box[0], box[1])) + rng.randrange(-20, 21)
                    at_y = rng.choice((box[2], box[3])) + rng.randrange(-20, 21)
                else:
                    at_x, at_y = rng.randrange(-60, W + 60), rng.randrange(-60, H + 60)
                x, y = (at_x + sx - 8) * div + rng.randrange(div), (at_y + sy + 8) * div + rng.randrange(div)
            units.append(f"{kind}:{x},{y}")
        if inside:
            party, names = 1, 0
            units.append(f"self:{cx},{cy}")            # your own mark: d2d draws it last
        yield " ".join(map(str, (seq, W, H, mini, side, left, portraits, party, names, cx, cy))) + " " + ";".join(units)


def parse(line):
    """A case line's fields by name."""
    parts = line.split()
    keys = "seq W H mini side left portraits party names cx cy".split()
    case = {name: int(value) for name, value in zip(keys, parts)}
    case["units"] = [(u.split(":")[0], *map(int, u.split(":")[1].split(","))) for u in parts[11].split(";")]
    return case


class Game:
    """game.exe with the units, their lists and the hooked calls."""

    def __init__(self, exe=None):
        """Plant the player, the pet list and its PetType rows, and hook the calls out."""
        e = self.e = checked_emu.CheckedEmu(exe=exe)
        self.now, self.calls, self.lines, self.info = {}, [], [], {}
        self.layer = e.alloc(0x1C)
        self.me = e.alloc(0x200)
        tables, rows = e.alloc(0x1000), e.alloc(0xE0 * 2)
        e.w32(0x744304, tables)
        e.w32(tables + 0xBF0, 2)
        e.w32(tables + 0xBE8, rows)
        e.mu.mem_write(rows + 4, b"\x10")                  # PetType 0: automap; 1: not
        self.nodes = [e.alloc(0x40) for _ in range(16)]
        self.units = [e.alloc(0x200) for _ in range(16)]
        self.name_of = e.put(b"Ann\0")
        self.npc_name = e.put("Akara".encode("utf-16-le") + b"\0\0")
        self.bank_name = e.put("Bank".encode("utf-16-le") + b"\0\0")

        def reg(e, which):
            """A register."""
            return e.mu.reg_read(which)

        def info(e, unit):
            """What the case says of a unit."""
            return self.info[unit]

        def wide(e, at):
            """The UTF-16 string at `at`."""
            raw = bytearray()
            while e.read(at + len(raw), 2) != b"\0\0":
                raw += e.read(at + len(raw), 2)
            return raw.decode("utf-16-le")

        def line(e):
            """FUN_004f6380(x1, y1, x2, y2, colour, 0xff)."""
            x1, y1, x2, y2, colour = (signed(e.arg(i)) for i in range(5))
            need(e.arg(5) == 0xFF, "line alpha")
            self.lines.append((x1, y1, x2, y2, colour & 0xFF))
            if len(self.lines) == 12:
                self.flush()
            return 0

        def text(e):
            """FUN_00502320(str ECX, x EDX, y, colour, 0)."""
            self.calls.append(f"n:{wide(e, reg(e, UC_X86_REG_ECX))},{e.arg(1)},{signed(reg(e, UC_X86_REG_EDX))},{signed(e.arg(0))}")
            return 0

        def party_of(e):
            """FUN_00465400(unit ECX): a player's party id."""
            unit = reg(e, UC_X86_REG_ECX)
            return 1 if unit == self.me else info(e, unit)["party"]

        e.hook(0x620650, lambda e: self.pos(e.arg(0))[0] & 0xFFFFFFFF, 1)
        e.hook(0x6206B0, lambda e: self.pos(e.arg(0))[1] & 0xFFFFFFFF, 1)
        e.hook(0x463DD0, lambda e: self.me, 0)
        e.hook(0x476AC0, lambda e: 0, 0)
        e.hook(0x45AE90, lambda e: self.now["side"], 0)
        e.hook(0x492C10, lambda e: self.now["portraits"], 0)
        e.hook(0x465400, party_of, 0)
        e.hook(0x479BB0, lambda e: reg(e, UC_X86_REG_ECX), 0)
        e.hook(0x479BC0, lambda e: {1: 1, 100: 1, 101: 1, 102: 2}.get(reg(e, UC_X86_REG_ECX), 0xFFFF), 0)   # a unit id's party
        e.hook(0x63D450, lambda e: info(e, self.holders[e.arg(0)])["owner"], 1)
        e.hook(0x639DF0, lambda e: int(e.arg(1) in info(e, e.arg(0))["states"]), 2)
        e.hook(0x63A7B0, lambda e: int(e.arg(1) in info(e, e.arg(0))["states"]), 2)
        e.hook(0x457490, lambda e: int(signed(reg(e, UC_X86_REG_ECX)) in (148, 0x219, 0x21A, 0x21B)) if reg(e, UC_X86_REG_EDX) == 9 else 0, 0)
        e.hook(0x645270, lambda e: 0, 6)
        e.hook(0x4639D0, lambda e: 0, 0)
        e.hook(0x620BB0, lambda e: e.arg(0), 1)
        e.hook(0x61A1B0, lambda e: info(e, e.arg(0))["level"], 1)
        e.hook(0x6221A0, lambda e: self.name_of, 1)
        e.hook(0x464A60, lambda e: self.npc_name, 0)
        e.hook(0x524A30, lambda e: self.bank_name if reg(e, UC_X86_REG_ECX) == 0xCF3 else 0, 0)
        e.hook(0x502EF0, lambda e: 0, 0)
        e.hook(0x501820, lambda e: 8 * len(wide(e, reg(e, UC_X86_REG_ECX))), 0)
        e.hook(0x502320, text, 3)
        e.hook(0x4F6380, line, 6)
        for address, value in COLOURS.items():
            e.mu.mem_write(address, bytes([value]))

    def pos(self, unit):
        """A unit's client px."""
        return self.info[unit]["at"]

    def flush(self):
        """Twelve lines seen: the shape they make, as one mark."""
        x, y = self.lines[0][0], self.lines[0][1] + 2
        colour = self.lines[0][4]
        want = [(x + SHAPE[i][0] * 2, y + SHAPE[i][1] * 2, x + SHAPE[i + 1][0] * 2, y + SHAPE[i + 1][1] * 2, colour) for i in range(12)]
        need(self.lines == want, f"not the 0x6d6638 shape: {self.lines}")
        self.calls.append(f"m:{colour},{x},{y}")
        self.lines = []

    def plant(self, at, kind, x, y):
        """A unit of `kind` at client px (x, y)."""
        e = self.e
        unit, ident = self.units[at], 200 + at
        e.mu.mem_write(unit, bytes(0x200))
        data = {"at": (x, y), "party": 0xFFFF, "states": set(), "owner": 0, "level": 1}
        kind_type, cls, mode, flags = 0, 0, 1, 0
        if kind == "self":
            return self.me
        if kind == "selfdying":
            e.w32(self.me + 0x10, 0)
            return self.me
        if kind in ("mate", "stranger", "deadstranger"):
            data["party"] = 1 if kind == "mate" else 2
            mode = 0x11 if kind == "deadstranger" else 1
        elif kind in ("corpse", "barecorpse"):
            mode, data["owner"] = 0x11, ident
            data["states"] = {7} if kind == "corpse" else set()
            holder = e.alloc(4)
            e.w32(unit + 0x60, holder)
            self.holders[holder] = unit
        elif kind in ("npc", "statue", "monster", "dead", "hidden", "pet", "matepet", "strangerpet", "unlisted"):
            kind_type, cls = 1, {"npc": 148, "dead": 148, "hidden": 148, "statue": 0x219}.get(kind, 5)
            mode = 0xC if kind == "dead" else 1
            flags = 0x200000 if kind == "hidden" else 0
        else:
            kind_type = 2
            cls = {"portal": 0x3B, "redportal": 0x3C, "redportalsealed": 0x3C, "bank": 0x10B, "shrine": 2}[kind]
            data["level"] = 0x6F if kind == "redportalsealed" else 1
        e.w32(unit, kind_type)
        e.w32(unit + 4, cls)
        e.w32(unit + 0xC, ident)
        e.w32(unit + 0x10, mode)
        e.w32(unit + 0xC4, flags)
        self.info[unit] = data
        if kind in ("pet", "matepet", "strangerpet", "unlisted"):
            node = self.nodes[at]
            owner = {"pet": 1, "matepet": 101, "strangerpet": 102, "unlisted": 1}[kind]
            e.w32(node + 4, 1 if kind == "unlisted" else 0)
            e.w32(node + 8, ident)
            e.w32(node + 0xC, owner)
            e.w32(node + 0x30, e.r32(0x7BB5BC))
            e.w32(0x7BB5BC, node)
        return unit

    def answer(self, line):
        """One frame's marks of a case's units."""
        case = self.now = parse(line)
        e, W, H = self.e, case["W"], case["H"]
        self.calls, self.lines, self.info, self.holders = [], [], {}, {}
        e.w32(0x7BB5BC, 0)
        e.mu.mem_write(self.me, bytes(0x200))
        e.w32(self.me + 0xC, 1)
        e.w32(self.me + 0x10, 1)
        self.info[self.me] = {"at": (case["cx"], case["cy"]), "party": 1, "states": set(), "owner": 0, "level": 1}
        e.mu.mem_write(self.layer, bytes(0x1C))
        for address, value in ((0x7A5164, self.layer), (0x71146C, W), (0x711470, H), (0x7A5220, W), (0x7A521C, H - 40),
                               (0x7A5150, case["mini"]), (0x711254, 20 if case["mini"] else 10), (0x7A51F0, case["portraits"]),
                               (0x7113E4, case["party"]), (0x7113E8, case["names"])):
            e.w32(address, value)
        left = 1 if case["side"] == 1 else 0 if case["side"] == 2 else case["left"]
        for address in (0x7A51E0, 0x7A51E4, 0x7A51E8, 0x7A51EC):
            e.w32(address, left)
        e.call(0x457640, ecx=1)
        e.call(0x45B440)
        e.call(0x459700)
        for at, (kind, x, y) in enumerate(case["units"]):
            unit = self.plant(at, kind, x, y)
            if unit == self.me:
                self.info[self.me]["at"] = (x, y)
            e.call(0x45A860, regs={"eax": unit})
            need(not self.lines, "a part of a shape")
            self.info[self.me]["at"] = (case["cx"], case["cy"])
            e.w32(self.me + 0x10, 1)
        return " ".join([str(case["seq"])] + self.calls)


def model(line, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    case = parse(line)
    W, H, mini, party, names = case["W"], case["H"], case["mini"], case["party"], case["names"]
    sx, sy, box = scroll(W, H, mini, case["side"], case["left"], case["portraits"], case["cx"], case["cy"])
    if mutant == "screen_box":
        box = (0, W - 1, 0, H - 1)
    div = 20 if mini else 10
    out = [str(case["seq"])]
    for kind, ux, uy in case["units"]:
        if kind == "selfdying" or kind == "deadstranger" or (kind == "barecorpse" and mutant != "corpse_without_state"):
            continue
        colour = {"self": 10, "mate": 13, "stranger": 11, "corpse": 12, "barecorpse": 12, "npc": 16, "pet": 14, "monster": None,
                  "matepet": 15 if party else None, "strangerpet": None, "portal": 18, "redportal": 18, "bank": 0,
                  "redportalsealed": 18 if mutant == "red_anywhere" else None,
                  "statue": 16 if mutant == "statue_white" else None}.get(kind)
        if colour is None:
            continue
        if mutant == "rounded_px":
            x, y = int(round(ux / div)) - sx + 8, int(round(uy / div)) - sy - 8
        else:
            x, y = cdiv(ux, div) - sx + 8, cdiv(uy, div) - sy - 8
        if not (box[0] <= x <= box[1] and box[2] <= y <= box[3]):
            continue
        dx, dy = (-1, 5) if mini and mutant != "no_mini_offset" else (0, 0)
        mark = f"m:{colour},{x + dx},{y + dy}"

        def name(text, font_colour, y=y, x=x):
            """A name line: centred on the mark, 10 above."""
            return f"n:{text},{font_colour},{x - 4 * len(text)},{y - 10}"

        if kind in ("self", "mate", "stranger", "corpse", "barecorpse"):
            if party or kind != "mate":
                out.append(mark)
            if names and party and kind != "self":
                if kind == "mate":
                    out.append(name("Ann", 2))
                elif mutant != "strangers_unnamed":
                    out.append(name("Ann", 1))
        elif kind == "bank" and names:
            out.append(name("Bank", 0))
        else:
            out.append(mark)
            if names and kind in ("npc", "statue"):
                out.append(name("Akara", 4))
    return " ".join(out)


# FUN_0045a620's eleven colours 0x7a51b0.., (R, G, B)
PALETTE_ASKS = ((0, 0, 0xFF), (0xFF, 0, 0), (0xFF, 0, 0xFF), (0, 0xFF, 0), (0x44, 0x70, 0x74), (0x48, 0xA0, 0x34), (0xF4, 0xF4, 0xF4),
                (0x80, 0x80, 0x80), (0xF4, 0xF4, 0), (0, 0, 0xFF), (0, 0xFF, 0))


def check_colours(exe=None):
    """FUN_0045a620: each colour is the nearest-palette search's (FUN_004fb180) answer, stored in order."""
    e = checked_emu.CheckedEmu(exe=exe)
    asked = []

    def nearest(e):
        """FUN_004fb180(r, g, b): kept, answering its ordinal."""
        asked.append(tuple(e.arg(i) for i in range(3)))
        return 0x20 + len(asked)

    e.hook(0x4FB180, nearest, 3)
    e.call(0x45A620)
    need(tuple(asked) == PALETTE_ASKS, f"colours asked: {asked}")
    need(e.read(0x7A51B0, 11) == bytes(range(0x21, 0x2C)), "colours stored")
    print("ok: the 11 automap colours")


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    check_colours(exe)
    game = Game(exe)
    cases = list(gen(3000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading ({len(wrong)}): {wrong[:2]}")
    print(f"ok: {len(cases)} automap mark cases, {sum(len(g.split()) - 1 for g in got)} marks and names")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture: the cases d2d's draw is compared on, and game.exe's answers."""
    game = Game(exe)
    print(f"// game.exe's FUN_0045a860 (tools/emu/automap_marks.py inc {count} {seed}): a case line, then its marks and names.")
    for case in gen(count, seed, inside=True):
        print(f'    {{ "{case}",\n      "{game.answer(case)}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        game = Game(exe)
        with open(args[1], encoding="ascii") as file:
            for case in file:
                print(game.answer(case.strip()))
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

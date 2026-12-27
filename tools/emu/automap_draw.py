# SPDX-License-Identifier: GPL-3.0-or-later
"""The automap's cel draws, by game.exe's own FUN_00459700 and FUN_00459440.

    export D2_MPQ_DIR=/path/to/d2
    uv run python automap_draw.py --mutation-check
    uv run python automap_draw.py gen 3000 1 > cases.txt
    uv run python automap_draw.py game cases.txt > g.txt
    ../../build/tests/test_automap_draw --cases cases.txt | diff - g.txt     # where d2d differs (automap-verified.md)
    uv run python automap_draw.py inc 80 1 > ../../tests/automap_draw_cases.inc   # test_automap_draw's fixture

The cells go into the layer's four trees through FUN_00457c30 and FUN_00457b00; FUN_00457640, FUN_0045b440,
FUN_00457520, FUN_004576c0 and the draw run for real. Hooked: the player unit (FUN_00463dd0: only its act byte
+0x18 is read) and its client px, the screen shake (FUN_00476ac0), the side panel (FUN_0045ae90), the portraits
(FUN_00492c10), the chunk pool's allocator and the DC6 draw FUN_004f6510, which is recorded.

A case line is `seq W H mini fade chosen act town side left portraits cx cy file cells`: fade the option held in
DAT_007a51a8, chosen the last one set this session (DAT_007a51ac), act the player's act byte, town whether the
level is a town (d2d's input; game.exe has none), side 1 / 2 a panel open, left "AutoMap Left", cx / cy the
player's client px, file the layer's cel file, cells `list:cel,x,y;...`. An answer is `seq` then one
`file:cel,x,bottom,mode,x0,y0,x1,y1` a draw, in draw order (file: the cel file's handle, 0 MaxiMap; y0 no lower than 0:
the screen clips it). Only draws that write a pixel are listed (game.exe also calls the draw for cels wholly
outside the box, which its driver clips away).
"""
# gaps-runs: FUN_00459700 FUN_00459440 FUN_004576c0 FUN_00457640 FUN_0045b440
import random
import sys

import checked_emu

FILES = (0x7A5168, 0x7A516C, 0x7A5170, 0x7A5174)
LISTS = (8, 0xC, 0x10, 0x14)
MUTANTS = ("no_width_margin", "open_bottom", "act_rule_town", "centre_on_anchor", "mini_box_screen", "fade_file_blind",
           "list_order")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"automap_draw: {what}")


def cdiv(a, b):
    """C's signed division, toward zero."""
    return int(a / b)


def scroll(W, H, mini, side, left, portraits, cx, cy):
    """The scroll (rules/automap_scroll.hpp, checked by automap_scroll.py): the generator aims cells with it."""
    div = 20 if mini else 10
    on_left = 1 if side == 1 else 0 if side == 2 else left
    box_x = 0 if on_left else cdiv(W * 2, 3)
    box_y = (0x60 if portraits else 0) if on_left else 0x4E
    off_x = cdiv(W, 3) - box_x - 0x10 if mini else 0
    off_y = cdiv(H, 3) - box_y - 0x10 if mini else 0
    shift = 0 if mini else -cdiv(W, 4) if side == 1 else cdiv(W, 4) if side == 2 else 0
    return (cdiv(cx - cdiv(W, 2), div) - cdiv(W, 2) - shift + 0x28 + off_x,
            cdiv(cy - cdiv(H, 2) + 0x10, div) - cdiv(H - 40, 2) + 0xF + off_y, box_x, box_y, on_left)


def gen(count, seed, inside=False):
    """Random layers. `inside`: only what game.exe and d2d agree on (see the test's header): fade none or everything,
    cells added in the tree's order and clear of the edges."""
    rng = random.Random(seed)
    for seq in range(count):
        W, H = rng.choice(((800, 600), (800, 600), (640, 480)))
        mini = rng.randrange(2)
        fade = rng.choice((0, 2) if inside else (0, 1, 2, 3))
        chosen = rng.choice((0, fade))
        act, town = rng.randrange(5), rng.randrange(2)
        side, left, portraits = rng.choice((0, 0, 1, 2)), rng.randrange(2), rng.randrange(2)
        cx, cy = rng.randrange(-40000, 40000) * 2, rng.randrange(-40000, 40000) * 2
        file = rng.choice((0, 0, 1, 2, 3))
        sx, sy, box_x, box_y, on_left = scroll(W, H, mini, side, left, portraits, cx, cy)
        div = 20 if mini else 10
        shift = 0 if mini else -cdiv(W, 4) if side == 1 else cdiv(W, 4) if side == 2 else 0
        cells, seen = [], set()
        for _ in range(rng.randrange(1, 40)):
            lst = rng.randrange(4) if file else rng.randrange(3)
            cel = rng.randrange(64) if lst < 3 else rng.randrange(4)
            if inside:
                if mini:
                    at_x = rng.randrange(box_x + 1, box_x + cdiv(W, 3) - 8)
                    at_y = rng.randrange(max(box_y, 0x39) + 8, box_y + cdiv(H - 40, 3))
                else:
                    at_x, at_y = rng.randrange(8, W - 24), rng.randrange(8, H - 48)
            elif rng.random() < 0.4:       # round the centre, where the fade is
                at_x = cdiv(W, 2) + shift + rng.randrange(-190, 190)
                at_y = cdiv(H - 40, 2) + rng.randrange(-200, 170)
            elif rng.random() < 0.5:       # round the edges
                at_x = rng.choice((-200, -20, 0, W - 1, W + 20, W + 200, cdiv(W, 3), box_x)) + rng.randrange(-24, 25)
                at_y = rng.choice((-200, -20, 0, H - 40, H, H + 180, box_y, box_y + cdiv(H, 3))) + rng.randrange(-40, 41)
            else:
                at_x, at_y = rng.randrange(-60, W + 60), rng.randrange(-60, H + 60)
            x, y = cdiv((at_x + sx) * div, 10), cdiv((at_y + sy) * div, 10)
            if (lst, x, y) not in seen and -32000 < x < 32000 and -32000 < y < 32000:
                seen.add((lst, x, y))
                cells.append((lst, cel, x, y))
        if not cells:
            cells = [(0, 1, cdiv((200 + sx) * div, 10), cdiv((200 + sy) * div, 10))]
        if inside:
            cells.sort(key=lambda c: (c[0], c[3], c[2]))
        text = ";".join(f"{a}:{b},{c},{d}" for a, b, c, d in cells)
        yield f"{seq} {W} {H} {mini} {fade} {chosen} {act} {town} {side} {left} {portraits} {cx} {cy} {file} {text}"


def parse(line):
    """A case line's fields by name."""
    parts = line.split()
    names = "seq W H mini fade chosen act town side left portraits cx cy file".split()
    case = {name: int(value) for name, value in zip(names, parts)}
    case["cells"] = [(int(c.split(":")[0]), *map(int, c.split(":")[1].split(","))) for c in parts[14].split(";")]
    return case


SIZES = ((16, 32), (160, 100), (136, 90), (180, 170))   # MaxiMap's, Act2Map's, Act4Map's, ExTnMap's cels; half each when mini


def shown(case, file, x, y, clip):
    """Whether a draw writes any pixel: its cel (bottom-left at x, y) inside the clip box and the screen."""
    width, height = (side // (2 if case["mini"] else 1) for side in SIZES[file])
    x0, y0, x1, y1 = clip
    return (x <= min(x1, case["W"] - 1) and x + width > max(x0, 0) and y >= max(y0, 0) and y - height + 1 <= min(y1, case["H"] - 1))


class Game:
    """game.exe with a layer map, a player unit and the hooked calls."""

    def __init__(self, exe=None):
        """Plant the unit and the layer map and hook what the draw calls out to."""
        e = self.e = checked_emu.CheckedEmu(exe=exe)
        self.now, self.draws = {}, []
        self.unit, self.layer = e.alloc(0x200), e.alloc(0x1C)
        self.pool = [e.alloc(0x2804) for _ in range(2)]
        self.chunk = 0

        def alloc(e):
            """FUN_0040b380: a chunk of the cell pool, reused from case to case."""
            chunk = self.pool[self.chunk]
            self.chunk += 1
            e.mu.mem_write(chunk, bytes(0x2804))
            return chunk

        def draw(e):
            """FUN_004f6510(cel record, x, y, clip, mode)."""
            record, x, y, clip, mode = (e.arg(i) for i in range(5))
            box = [e.s32(clip + 4 * i) for i in range(4)]     # {x0, x1, y0, y1}: FUN_00459440's local rectangle
            self.draws.append((e.r32(record), e.r32(record + 0x34), signed(x), signed(y), mode, box))
            return 0

        e.hook(0x40B380, alloc, 2)
        e.hook(0x463DD0, lambda e: self.unit, 0)
        e.hook(0x620650, lambda e: self.now["cx"] & 0xFFFFFFFF, 1)
        e.hook(0x6206B0, lambda e: self.now["cy"] & 0xFFFFFFFF, 1)
        e.hook(0x476AC0, lambda e: 0, 0)
        e.hook(0x45AE90, lambda e: self.now["side"], 0)
        e.hook(0x492C10, lambda e: self.now["portraits"], 0)
        e.hook(0x4F6510, draw, 5)
        pairs = e.read(0x711258, 0x7113E0 - 0x711258)           # FUN_0045a4c0's group table, {cel, group}
        e.mu.mem_write(0x7A3150, b"\xff" * 0x2000)
        for at in range(0, len(pairs), 8):
            e.w32(0x7A3150 + 4 * int.from_bytes(pairs[at:at + 4], "little"), int.from_bytes(pairs[at + 4:at + 8], "little"))

    def answer(self, line):
        """One frame's draws of a case's layer."""
        case = self.now = parse(line)
        e, W, H = self.e, case["W"], case["H"]
        self.chunk, self.draws = 0, []
        e.w32(0x7A5158, 0)
        e.w32(0x7A515C, 0)
        e.mu.mem_write(self.layer, bytes(0x1C))
        e.w32(self.layer + 4, case["file"])
        e.w32(0x7A5164, self.layer)
        for lst, cel, x, y in case["cells"]:
            cell = e.call(0x457C30)
            e.mu.mem_write(cell + 4, b"".join((v & 0xFFFF).to_bytes(2, "little") for v in (cel, x, y)))
            e.call(0x457B00, ecx=cell, edx=self.layer + LISTS[lst])
        e.mu.mem_write(self.unit + 0x18, bytes([case["act"]]))
        for address, value in ((0x71146C, W), (0x711470, H), (0x7A5220, W), (0x7A521C, H - 40),
                               (0x7A5150, case["mini"]), (0x711254, 20 if case["mini"] else 10),
                               (0x7A51A8, case["fade"]), (0x7A51AC, case["chosen"]), (0x7A51F0, case["portraits"])):
            e.w32(address, value)
        for address in FILES:
            e.w32(address, address)              # each cel file's handle: its own global's address
        left = 1 if case["side"] == 1 else 0 if case["side"] == 2 else case["left"]
        for address in (0x7A51E0, 0x7A51E4, 0x7A51E8, 0x7A51EC):
            e.w32(address, left)
        e.call(0x457640, ecx=1)
        e.call(0x45B440)
        e.call(0x459700)
        out = [str(case["seq"])]
        for cel, handle, x, y, mode, box in self.draws:
            need(handle in FILES, f"case {case['seq']}: a draw from no cel file: {handle:#x}")
            x0, x1, y0, y1 = box
            if shown(case, FILES.index(handle), x, y, (x0, y0, x1, y1)):
                out.append(f"{FILES.index(handle)}:{cel},{x},{y},{mode},{x0},{max(y0, 0)},{x1},{y1}")
        return " ".join(out)


def signed(value):
    """A register word as signed."""
    return value - 0x100000000 if value & 0x80000000 else value


def model(line, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    case = parse(line)
    W, H, mini, side = case["W"], case["H"], case["mini"], case["side"]
    sx, sy, box_x, box_y, on_left = scroll(W, H, mini, side, case["left"], case["portraits"], case["cx"], case["cy"])
    div = 20 if mini else 10
    if mini:
        x0 = 0 if on_left else W - 0x119
        y0 = (0x60 if case["portraits"] else 0) - 0x15 if on_left else 0x39
        clip = (x0, y0, x0 + 0x117, y0 + 0xE1)
        if mutant == "mini_box_screen":
            clip = (0, 0, W - 1, H - 1)
    else:
        clip = (0, 0, W - 1, H - 1)
    shift = 0 if mini else -cdiv(W, 4) if side == 1 else cdiv(W, 4) if side == 2 else 0
    fade, out = case["fade"], [str(case["seq"])]
    order = (3, 0, 1, 2) if mutant == "list_order" else (0, 1, 2, 3)
    for lst in order:
        file = case["file"] if lst == 3 else 0
        half_w, half_h, point_x, point_y = ((0x10, 0x20, 8, 0x10), (0xA0, 0x64, 0x50, 0x32), (0x88, 0x5A, 0x44, 0x2D),
                                            (0xB4, 0xAA, 0x5A, 0x55))[file]
        if mini:
            if file == 0:
                point_x, point_y = 4, 8
                region = (box_x - 8, cdiv(W, 3) + box_x + 8, box_y - 0x10, cdiv(H - 40, 3) + box_y + 0x10)
            else:
                point_x, point_y = ((4, 8), (0x50, 0x32), (0x44, 0x2D), (0x5A, 0x55))[file]
                region = (box_x - half_w, cdiv(W, 3) + box_x + half_w, box_y - half_h, cdiv(H - 40, 3) + box_y + half_h)
        else:
            region = (-half_w, W + half_w, -half_h, H - 40 + half_h)
        if mutant == "no_width_margin":
            region = (0, W - 1, region[2], region[3])
        if mutant == "open_bottom":
            region = (region[0], region[1], region[2], 30000)
        for _, cel, x, y in sorted((c for c in case["cells"] if c[0] == lst), key=lambda c: (c[3], c[2], c[1])):
            at_x, at_y = cdiv(x * 10, div) - sx, cdiv(y * 10, div) - sy
            if not (region[0] <= at_x <= region[1] and region[2] <= at_y <= region[3]):
                continue
            mode = 5
            if fade == 1 and mini:
                fade = 0 if case["chosen"] else 2                 # FUN_004576c0, and it stays
            if fade == 1:
                if (file == 0 or mutant == "fade_file_blind") and not mini:
                    px, py = (at_x, at_y) if mutant == "centre_on_anchor" else (at_x + point_x, at_y + point_y)
                    mid_x, mid_y = cdiv(W, 2), cdiv(H - 40, 2)
                    if mid_x + shift - 0x8C <= px <= mid_x + shift + 0x8C and mid_y - 0x96 <= py <= mid_y + 0x82:
                        across, down = abs(mid_x - px + shift), abs(mid_y - 10 - py)
                        far = (down + across * 2 if down < across else across + down * 2) // 2
                        if far < 0x96:
                            mode = 0 if far < 50 else 1 if far < 100 else 2
            elif fade == 2:
                mode = 1
            elif fade == 3:
                quiet = case["town"] if mutant == "act_rule_town" else case["act"] in (0, 2)
                if quiet:
                    mode = 1 if mini else 2
            if shown(case, file, at_x, at_y, clip):
                out.append(f"{file}:{cel},{at_x},{at_y},{mode},{clip[0]},{max(clip[1], 0)},{clip[2]},{clip[3]}")
    return " ".join(out)


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(3000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading ({len(wrong)}): {wrong[:2]}")
    print(f"ok: {len(cases)} automap draw cases, {sum(len(g.split()) - 1 for g in got)} cel draws")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture: the cases d2d agrees on, and game.exe's answers."""
    game = Game(exe)
    print(f"// game.exe's FUN_00459700 (tools/emu/automap_draw.py inc {count} {seed}): a case line, then its draws.")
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

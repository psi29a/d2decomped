# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's grid click with an item held (FUN_0048ffe0) as the oracle.

With an item on the cursor, a left click on a grid sends one of C->S 0x18
(put), 0x1f (swap), 0x21 (stack), 0x28 (socket), 0x29 (scroll to tome),
0x2a (into a stored cube), says "impossible" (FUN_004cb9c0, a cube without
room) or does nothing. d2d's choice is rules::held_on_grid
(itemmode.md "The client's grid click with an item held").

Run for real on the loaded 1.14d tables: FUN_0048ffe0, the cursor getter
FUN_0063c1e0, the grid id FUN_00621050 (a fake player: type 0, its class),
what the footprint covers (FUN_0063b9d0), the cube scan FUN_0063bb20, the
class records (FUN_006335f0, the size reader FUN_006286c0), Inventory.txt's
grid sizes (FUN_0065c1f0, FUN_0063add0) and the cube's room search
(FUN_0063b850 and its best-fit walks). Hooked: the senders (FUN_004786a0,
FUN_00478680, FUN_00478700: the opcode in CL is recorded with its ids),
FUN_004cb9c0 (recorded as `impossible`), the inventory mode (FUN_00468830:
0), the send guards (FUN_004c2240: 0, FUN_00486d10: 1), the sounds and
redraws (FUN_004c21f0, FUN_004c1d60, FUN_004b9a00, FUN_004a9df0), the
mouse-to-cell step (FUN_00486bd0: the case's cell) and, by item code with
the same rule test_held_drop's runner builds its tables from, the three
predicates: FUN_0062c850 (stacks: the same code, one of STACKS),
FUN_004843e0 (a filler onto an item with a free socket), FUN_00629bb0 /
FUN_00627f80 (a scroll's and a tome's type and book kind). The units are
fakes: an item is {type 4, class, +0xc id, +0x14 item data}; the inventory
is {0x1020304, +8 the player, +0x14 grids, +0x18 their count, +0x20 the
cursor}, grid page + 2 sized from Inventory.txt (the pack, the cube).

    uv run python held_drop.py gen 20000 1 > cases.tsv
    uv run python held_drop.py game cases.tsv > game.txt
    ../../build/tests/test_held_drop --cases cases.tsv > d2d.txt
    diff game.txt d2d.txt

    uv run python held_drop.py cursor      # FUN_004c2650 sets a full cursor too
    uv run python held_drop.py --mutation-check
    uv run python held_drop.py inc 2000 7 > ../../tests/held_drop_cases.inc

`--mutation-check` patches game.exe three ways (FUN_0063b9d0 reads on
past the item it counted last, 0x63bad3; 0x2a sent as 0x2b, 0x4905f2; the
cube's no-room jump gone, 0x4905dd) and fails unless each changes some
answer. `inc` writes test_held_drop's fixture: each case and game.exe's
answer, which CI checks without game.exe.

A case is `id page cols rows cube_cols cube_rows full held hw hh col row
n [code w h page col row]*n`: the clicked grid's page (0 the pack, 3 the
cube), the pack's and the cube's sizes (Inventory.txt), whether the tomes
are full (game.exe's click doesn't look: d2d's runner fills them), the
held item's code and size, the hover cell, then each stored item (the cube `box` among
them, page 0 or 3). `game` prints `id` and what was sent: `18 col row
page`, `1f target col row`, `21 target`, `28 target`, `29 target`, `2a
cube`, `impossible` or `none`; targets are item indexes in the case.
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_CL, UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import skill_tips

STACKS = ("key", "tkf", "aqv")                      # FUN_0062c850 hook: the same code, stackable
FILLERS = ("gcv", "r01", "jew")                     # FUN_004843e0 hook: a filler...
SOCKETED = ("crs", "lsd")                           # ...onto one of these (a free socket)
SCROLLS = {"tsc": 0, "isc": 1}                      # FUN_00629bb0(item, 0x16), FUN_00627f80's book kind
TOMES = {"tbk": 0, "ibk": 1}                        # FUN_00629bb0(item, 0x12)
CODES = ["box", "key", "tkf", "aqv", "gcv", "r01", "jew", "crs", "lsd", "tsc", "isc", "tbk", "ibk", "hp1", "cap", "hax"]
SORCERESS = 1
CUBE_PAGE = 3


class Oracle:
    def __init__(self):
        self.e = e = skill_tips.boot()
        self.cls, self.size = {}, {}
        for c in range(e.r32(0x96ca58)):
            rec = e.call(0x6335f0, c)
            code = e.read(rec + 0x80, 4).decode("latin1").strip()
            if code in CODES and code not in self.cls:
                self.cls[code] = c
                self.size[code] = (e.read(rec + 0x10f, 1)[0], e.read(rec + 0x110, 1)[0])
        missing = [code for code in CODES if code not in self.cls]
        if missing: raise SystemExit(f"held_drop: no Items row for {missing}")
        self.player = e.alloc(0x10)
        e.w32(self.player, 0)
        e.w32(self.player + 4, SORCERESS)
        self.grid_dims = {}
        for page in (0, CUBE_PAGE):
            row = e.call(0x621050, self.player, page, e.r32(0x7a04f4))
            rec = e.r32(0x96d4f4) + row * 0xf0
            self.grid_dims[page] = (e.read(rec + 0x10, 1)[0], e.read(rec + 0x11, 1)[0])
        self.inv = e.alloc(0x40)
        e.w32(self.inv, 0x1020304)
        e.w32(self.inv + 8, self.player)
        self.grids = e.alloc(7 * 0x10)
        e.w32(self.inv + 0x14, self.grids)
        e.w32(self.inv + 0x18, 7)
        self.cells = {}
        for page, (cols, rows) in self.grid_dims.items():
            g = self.grids + (page + 2) * 0x10
            e.mu.mem_write(g + 8, bytes([cols, rows]))
            self.cells[page] = e.alloc(cols * rows * 4)
            e.w32(g + 0xc, self.cells[page])
        self.code_of = {}
        self.sent = []
        self.hooks()

    def hooks(self):
        e = self.e
        reg = e.mu.reg_read

        def send(nstack, args):
            def fn(em):
                op = reg(UC_X86_REG_CL)
                vals = [reg(UC_X86_REG_EDX)] + [em.arg(i) for i in range(args)]
                self.sent.append((op, vals))
                return 0
            e.hook({1: 0x4786a0, 0: 0x478680, 3: 0x478700}[nstack], fn, nstack)
        send(1, 1)
        send(0, 0)
        send(3, 3)
        e.hook(0x4cb9c0, lambda em: self.sent.append(("impossible", [reg(UC_X86_REG_EDX)])) or 0, 0)
        e.hook(0x468830, lambda em: 0, 0)
        e.hook(0x4c2240, lambda em: 0, 0)
        e.hook(0x486d10, lambda em: 1, 0)
        for addr, n in ((0x4c21f0, 0), (0x4c1d60, 0), (0x4b9a00, 3), (0x4a9df0, 0)):
            e.hook(addr, lambda em: 0, n)

        def cell(em):                                   # FUN_00486bd0: the cell under the mouse
            em.w32(em.arg(2), self.cell[0])
            em.w32(em.arg(3), self.cell[1])
            return 1
        e.hook(0x486bd0, cell, 4)

        def code(unit): return self.code_of.get(unit, "")
        e.hook(0x62c850, lambda em: int(code(em.arg(0)) == code(em.arg(1)) and code(em.arg(0)) in STACKS), 2)
        e.hook(0x4843e0, lambda em: int(code(reg(UC_X86_REG_ECX)) in FILLERS and code(reg(UC_X86_REG_EAX)) in SOCKETED), 0)

        def is_type(em):
            c, t = code(em.arg(0)), em.arg(1)
            return int((t == 0x16 and c in SCROLLS) or (t == 0x12 and c in TOMES))
        e.hook(0x629bb0, is_type, 2)
        e.hook(0x627f80, lambda em: SCROLLS.get(code(em.arg(0)), TOMES.get(code(em.arg(0)), 9)), 2)

        def fatal(em): raise SystemExit(f"held_drop: game.exe fatal error from {em.r32(reg(UC_X86_REG_ESP)):08x}")
        e.hook(0x408a60, fatal, 0)
        e.hook(0x681e09, fatal, 1)

    def unit(self, code, unit_id):
        e = self.e
        u, data = e.alloc(0x20), e.alloc(0x80)
        e.w32(u, 4)
        e.w32(u + 4, self.cls[code])
        e.w32(u + 0xc, unit_id)
        e.w32(u + 0x14, data)
        self.code_of[u] = code
        return u

    def run(self, page, held, cell, stored):
        e = self.e
        self.code_of.clear()
        self.sent.clear()
        self.cell = cell
        for p, (cols, rows) in self.grid_dims.items():
            e.mu.mem_write(self.cells[p], b"\0" * (cols * rows * 4))
        units = []
        for index, (code, p, col, row) in enumerate(stored):
            u = self.unit(code, 100 + index)
            units.append(u)
            w, h = self.size[code]
            cols = self.grid_dims[p][0]
            for y in range(row, row + h):
                for x in range(col, col + w):
                    e.w32(self.cells[p] + (y * cols + x) * 4, u)
        cursor = self.unit(held, 99)
        e.w32(self.inv + 0x20, cursor)
        e.w32(0x721e4c, cell[0])
        e.w32(0x721e50, cell[1])
        layout = e.alloc(0x20)                           # the hover maths reads it; the cell comes from 0x721e4c
        e.mu.mem_write(layout + 0x14, bytes([29, 29]))
        e.call(0x48ffe0, self.player, self.inv, 0, 0, 0, layout, regs={"eax": page})
        return self.sent

    def describe(self, sent):
        if not sent: return "none"
        op, vals = sent[0]
        target = lambda v: v - 100
        if op == "impossible": return "impossible"
        if op == 0x18: return f"18 {vals[1]} {vals[2]} {vals[3]}"
        if op == 0x1f: return f"1f {target(vals[1])} {vals[2]} {vals[3]}"
        if op in (0x21, 0x28, 0x29, 0x2a): return f"{op:x} {target(vals[1])}"
        return f"op{op:x}"


def place(rng, size, cols, rows, codes, count, used=None):
    used, out = used if used is not None else set(), []
    for _ in range(count * 4):
        if len(out) == count: break
        code = rng.choice(codes)
        w, h = size[code]
        if w > cols or h > rows: continue
        col, row = rng.randrange(cols - w + 1), rng.randrange(rows - h + 1)
        cells = {(x, y) for x in range(col, col + w) for y in range(row, row + h)}
        if cells & used: continue
        used |= cells
        out.append((code, col, row))
    return out


def cases(o, n, seed):
    """n case lines, drawn from seed."""
    rng = random.Random(seed)
    out = []
    (cols, rows), (cube_cols, cube_rows) = o.grid_dims[0], o.grid_dims[CUBE_PAGE]
    for case in range(n):
        page = CUBE_PAGE if rng.random() < 0.15 else 0
        used = set()
        pack = place(rng, o.size, cols, rows, ["box"], 1, used) if rng.random() < 0.6 else []   # most cases hold a cube
        pack += place(rng, o.size, cols, rows, CODES, rng.randint(0, 12), used)
        stored = [(code, 0, col, row) for code, col, row in pack]
        stored += [(code, CUBE_PAGE, col, row) for code, col, row in
                   place(rng, o.size, cube_cols, cube_rows, [c for c in CODES if c != "box"], rng.choice((0, 1, 3, 6, 12)))]
        full = int(rng.random() < 0.3)
        held = rng.choice(CODES)
        if stored and rng.random() < 0.45:               # often what goes onto a stored one: itself, its scroll, a filler
            onto = rng.choice(stored)[0]
            held = ({v: k for k, v in zip(SCROLLS, TOMES)}.get(onto)
                    or (rng.choice(FILLERS) if onto in SOCKETED else onto))
        gcols, grows = (cube_cols, cube_rows) if page == CUBE_PAGE else (cols, rows)
        cell = (rng.randint(-1, gcols), rng.randint(-1, grows))
        if rng.random() < 0.06:                          # FUN_0063b9d0's row stop decides: a cube on the bottom rows
            x = rng.randrange(cols - 3)                  # hides the item right of it on its second row, the footprint
            page = 0                                     # past the bottom (count 1: into the cube; 2: no fit, nothing)
            stored = [("box", 0, x, rows - 2), (rng.choice(("key", "hp1", "gcv")), 0, x + 2, rows - 1)] + \
                     [s for s in stored if s[1] == CUBE_PAGE]
            held, cell = rng.choice(("crs", "lsd")), (x + 1, rows - 2)
        hw, hh = o.size[held]
        fields = [case, page, cols, rows, cube_cols, cube_rows, full, held, hw, hh, cell[0], cell[1], len(stored)]
        for code, p, col, row in stored:
            fields += [code, *o.size[code], p, col, row]
        out.append(" ".join(str(f) for f in fields))
    return out


def answers(o, lines):
    for line in lines:
        case, page, held, cell, stored = parse(line)
        yield f"{case} {o.describe(o.run(page, held, cell, stored))}"


MUTATIONS = (
    ("FUN_0063b9d0 reads past the item it counted last", 0x63bad3, bytes([0x74, 0x08])),   # JZ 0x63baed -> JZ 0x63badd
    ("0x2a sent as 0x2b", 0x4905f2, bytes([0xb1, 0x2b])),
    ("the cube's no-room jump gone", 0x4905dd, bytes([0x90, 0x90])),
)


def mutation_check(n=3000, seed=11):
    o = Oracle()
    lines = cases(o, n, seed)
    plain = list(answers(o, lines))
    for name, addr, patch in MUTATIONS:
        saved = o.e.read(addr, len(patch))
        o.e.mu.mem_write(addr, patch)
        o.e.mu.ctl_remove_cache(addr, addr + len(patch))
        changed = sum(a != b for a, b in zip(plain, answers(o, lines)))
        o.e.mu.mem_write(addr, saved)
        o.e.mu.ctl_remove_cache(addr, addr + len(saved))
        if not changed: raise SystemExit(f"held_drop: mutation not caught: {name}")
        print(f"caught: {name} ({changed} of {n} answers change)")
    print("mutation check ok")


def inc(n, seed):
    o = Oracle()
    lines = cases(o, n, seed)
    print(f"// tools/emu/held_drop.py inc {n} {seed}: each case and game.exe's FUN_0048ffe0 answer.")
    for line, answer in zip(lines, answers(o, lines)):
        print(f'{{ "{line}", "{answer}" }},')


def parse(line):
    p = line.split()
    case, page = int(p[0]), int(p[1])
    held, cell, n = p[7], (int(p[10]), int(p[11])), int(p[12])
    stored = [(p[13 + 6 * i], int(p[16 + 6 * i]), int(p[17 + 6 * i]), int(p[18 + 6 * i])) for i in range(n)]
    return case, page, held, cell, stored


def cursor():
    """FUN_004c2650 (S->C 0x9c action 1): the new item goes on the cursor (FUN_0063c180, 0x4c26cc)
    whether or not it held one; only a duplicate unit id (FUN_00463990) is fatal."""
    e = skill_tips.boot()
    inv = e.alloc(0x40)
    e.w32(inv, 0x1020304)
    player = e.alloc(0x80)
    e.w32(player + 0x60, inv)
    old, new = e.alloc(0x20), e.alloc(0x20)
    for unit, data in ((old, e.alloc(0x80)), (new, e.alloc(0x80))):
        e.w32(unit, 4)
        e.w32(unit + 0x14, data)
    e.hook(0x62e410, lambda em: em.mu.mem_write(em.arg(3) + 8, bytes([4])) or 0, 4)   # the parsed record: mode 4 at -0x10
    e.hook(0x463dd0, lambda em: player, 0)
    e.hook(0x463990, lambda em: 0, 0)                   # no unit has that id yet
    e.hook(0x4c0f20, lambda em: new, 3)
    for addr in (0x468070, 0x4c2180):
        e.hook(addr, lambda em: 0, 0)
    packet = e.alloc(0x40)
    e.mu.mem_write(packet, bytes([0x9c, 1, 0x20]))
    results = []
    for held in (0, old):
        e.w32(inv + 0x20, held)
        e.call(0x4c2650, ecx=packet)
        results.append(e.r32(inv + 0x20) == new)
    if not all(results): raise SystemExit(f"held_drop cursor: FAIL {results}")
    print("ok: FUN_004c2650 puts the item on the cursor, empty or full")


def main():
    if len(sys.argv) > 3 and sys.argv[1] == "gen":
        for line in cases(Oracle(), int(sys.argv[2]), int(sys.argv[3])):
            print(line)
    elif len(sys.argv) > 2 and sys.argv[1] == "game":
        with open(sys.argv[2]) as f:
            for answer in answers(Oracle(), [line for line in f if line.strip()]):
                print(answer)
    elif len(sys.argv) > 3 and sys.argv[1] == "inc":
        inc(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) > 1 and sys.argv[1] == "--mutation-check":
        mutation_check()
    elif len(sys.argv) > 1 and sys.argv[1] == "cursor":
        cursor()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()

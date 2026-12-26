# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4def80 wall-2 tile pass of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python wall2_tile_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004def80

`FUN_004def80` (0x4def80..0x4df1ac) takes three stack words (`RET 0xc`) and walks a tile list. Measured at
the disassembly; its one in-game caller is `FUN_004df510`, which passes the view's wall-2 record (the buffer
`FUN_004dcf30` frees as ".\\GAME\\Wall2.cpp" line 0x55) with a second word of 1:

    004def87  CALL panel state, perspective-on, driver option and the clock   ; four answers kept in locals
    004defac  CMP esi,4 / SETGE                                              ; signed: has4 = driver >= 4
    004defb5  second word tested; not 0 and not 1 -> the internal error, line 0xf3, then exit(-1)

Then, per node of `[arg0 + 0x14]` (the next at `+0x10`, its tile at `+0xc`; a null head returns at once;
the node's `+4` and `+8` are two coordinate bases), where the tile is:

    004deff8  CMP dword [tile+0x1c],0xf -> the internal error, line 0xf9, then exit(-1)

The tile's word at `+0x24` bit 1 steps its alpha byte (`+0x28`, from `+0x29` toward `+0x2a`, deadline
`+0x2c`):

    has4 and the clock below the deadline (both comparisons read the deadline as an unsigned dword:
    JNC at 0x4df015, JC at 0x4df077):
        [tile+0x28] = (the high word of the signed product
                       (to - from) * (tick - deadline + 500) * 0x10624dd3, shifted right five
                       places arithmetically, plus one when that quotient is negative) + from
                                                                            ; 004df017..004df043
    otherwise: [tile+0x28] = to and bit 1 of +0x24 clears                    ; 004df048

That same block also updates `[tile+0x14]` (a dword of draw flags): 0x400 while the alpha byte is 0, clear
otherwise; a tile whose bit 1 is clear keeps whatever that flag held. Then bit 2 of `+0x24` with the clock
at or past the deadline clears bit 2, sets flag 8 and stops there. A node
whose flags now hold 0x408 is skipped, and so is one whose bits 0x1c000 disagree with the second word (one
when any of them is set; `CMP [ebp+0xc],eax` at 0x4df09c skips when they are equal).

A node that reaches 0x4df0a5 lights and draws. The id is `*([tile+0x18])`; the count is `[id*4 +
0x6db9d8]`; the entry table is `0x72abc8` or `0x72a9e8`, picked by bit 0 of `+0x24`, entries at
`base + id*0x30`. Each entry is eight bytes: two consecutive dwords at `+0` and `+4`:

    004df0f7  CALL the light sampler with the node's bases plus each entry*8 and four output-byte pointers

The sampler's four bytes become one dword (the fourth byte kept highest); the counter increments before
each store, so the first packed dword sits exactly where the draw call's pointer points. Then x and y are
the node's `+4`/`+8` under perspective-on, or the
tile's `+0`/`+4` with the third word's `+4 - +0x24` and `+8 - +0x28` otherwise; an alpha of 0xff goes to
the renderer's wall tile `FUN_004f6920` (five words), any other to `FUN_004f6950` with the saved alpha as
its sixth word. An answer of nonzero sets flag 0x20000 in `[tile+0x14]`.

## The oracle

The four answers, the light sampler and both renderer calls are hooked, so no view, light table or screen
is touched: each hook records what it was handed and answers from a planted case; the internal error's two
helpers record their words and `exit(-1)` stops the run as the real code never comes back. A case plants
the list (nodes, tiles, their id words), both entry tables and the counts, the third word's fields and the
sampler's answer bytes; what is observed is the ordered event log, each tile's final `+0x14`, `+0x24` and
alpha byte, and whether the body returned or reached exit. Named cases cover the null list, both renderer
calls, the alpha flag, the timer expiry and its boundary, both pass selectors, a mid-list fatal, the bad
second word, the signed driver test, perspective and offset coordinates, an empty light count and negative
steps. `--mutation-check` plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x4DEF80
NAME = "wall2_tile_draw"
STOCK = bytes.fromhex("558BEC83EC44")   # push ebp; mov ebp,esp; sub esp,0x44

PANEL_GET = 0x45AE90                    # which side panels are open (automap.md); no stack words
PERSP_ON = 0x4F51D0                     # renderer_perspective_on; no stack words
DRIVER_OPT = 0x477730                   # driver_option: DAT_00712ccc; no stack words
TICK_IMPORT = "GetTickCount"            # the clock, called through [0x6cc260]
SETUP = ((PANEL_GET, "panel", "panel"), (PERSP_ON, "persp_on", "persp"), (DRIVER_OPT, "driver_option", "driver"))

SAMPLER = 0x475AA0                      # ECX/EDX pre-scaled coordinates, four output-byte pointers
TILE_9C = 0x4F6920                      # renderer wall tile without an alpha (five words)
TILE_A0 = 0x4F6950                      # renderer wall tile with the alpha (six words)
ASSERT_SITE = 0x408090                  # one stack word, the line; pops none of its own
REPORT_LINE = 0x408A60                  # the site's answer and the file name; pops none of its own
FATAL_EXIT = 0x681E09                   # exit(-1); the real code does not come back from it
SITE_ANSWER = 0x4DEFC8                  # what the real site reads out of [ESP]: its own return address
STRING_NAME = 0x6CC837

COUNT_TAB = 0x6DB9D8                    # one dword per id: how many entries that id's table has
TAB_A = 0x72A9E8                        # entries at base + id*0x30, two dwords each ...
TAB_B = 0x72ABC8                        # ... bit 0 of the tile's word picking one

ALPHA_FLAG = 0x400                      # flag set while the alpha byte is 0 (walls.md)
HIDE_FLAG = 8                           # flag set once a timer of +0x2c passes
PASS_BITS = 0x1C000                     # the three bits the second word selects on
DRAWN_FLAG = 0x20000                    # flag set when a renderer call answered nonzero
BAD_ORIENT = 0xF                        # the tile word at +0x1c that asserts, line 0xf9

NODE_BYTES = 0x14                       # +4 x-base, +8 y-base, +0xc tile, +0x10 next
TILE_BYTES = 0x30                       # +0/+4 position, +0x14 flags, +0x18 id word, +0x1c orient,
                                        # +0x24 alpha step word, +0x28 alpha, +0x29 from, +0x2a to, +0x2c deadline

CALL_LIMIT = 20000


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


class CaseFailure(Exception):
    """One case whose events, fields or end state are not what the model says."""


class Fatal(Exception):
    """Raised inside the exit hook, which the real code does not come back from."""


def mk_tile(**overrides):
    """A tile with a plain alpha and no flags; a case overrides what it exercises."""
    tile = {"px": 0x100, "py": 0x200, "f14": 0, "idword": 1, "orient": 3,
            "f24": 2, "ramp": 0x10, "frm": 0xFF, "to": 0x80, "deadline": 0}
    tile.update(overrides)
    return tile


def mk_node(tile=None, **overrides):
    """A list node over a tile, with two coordinate bases of its own."""
    node = {"xb": 0x40, "yb": 0x50, "tile": tile if tile is not None else mk_tile()}
    node.update(overrides)
    return node


def base_case(**overrides):
    """One node over one tile: an alpha of 0x80 the software path snaps to its target."""
    spec = {"panel": 0, "persp": 0, "driver": 2, "tick": 600, "arg1": 1,
            "arg2": {"d0": 0x7F, "d4": 12, "d8": -6, "d24": 4, "d28": 4},
            "nodes": [mk_node()], "counts": {1: 2},
            "tab_a": {1: [[3, 5], [-2, 1]]}, "tab_b": {1: [[7, -7], [0, 0]]},
            "light_out": [[0x11, 0x22, 0x33, 0x44], [0x55, 0x66, 0x77, 0x88]],
            "ans9c": 0, "ansa0": 0}
    spec.update(overrides)
    return spec


def step_ramp(frm, to, tick, deadline):
    """The alpha the body computes when it steps.

    A two-operand IMUL forms (to - from) * (tick - deadline + 500) in one dword; a one-operand
    IMUL then multiplies that by the magic for its full signed product, and EDX keeps the high
    word (0x4df035). That word shifts arithmetically right five places, gains one when negative,
    then adds from (0x4df037..0x4df041)."""
    span = wrap(tick - deadline + 0x1F4)
    product64 = wrap((to - frm) * span) * 0x10624DD3
    quotient = (product64 >> 32) >> 5
    if quotient < 0:
        quotient += 1
    return (quotient + frm) & 0xFF


def step_ramp_no_fixup(frm, to, tick, deadline):
    """The same step without the fixup that adds one to a negative quotient."""
    span = wrap(tick - deadline + 0x1F4)
    product64 = wrap((to - frm) * span) * 0x10624DD3
    return (((product64 >> 32) >> 5) + frm) & 0xFF


def pack_quad(quad, rotated=False):
    """The sampler's four bytes as the body packs them into one dword."""
    if rotated:
        return (quad[0] << 24 | quad[1] << 16 | quad[2] << 8 | quad[3]) & 0xFFFFFFFF
    return (quad[3] << 24 | quad[2] << 16 | quad[1] << 8 | quad[0]) & 0xFFFFFFFF


class Rig:
    """One emulator for many runs; its helpers, the sampler, both renderer calls and the error path hooked."""

    def __init__(self, machine):
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        self.machine = machine
        self.case_spec = None
        self.events = []
        self.packed = 0                 # sampler answers since the last renderer call
        self.sample_at = 0              # which planted quad the next sample answers with

        for address, event_name, key in SETUP:
            machine.hook(address, self.marker(event_name, key), 0)
        machine.hook(SAMPLER, self.on_sample, 4)
        machine.hook(TILE_9C, self.on_tile9c, 5)
        machine.hook(TILE_A0, self.on_tilea0, 6)
        machine.hook(ASSERT_SITE, self.on_site, 0)
        machine.hook(REPORT_LINE, self.on_report, 0)

        def fatal(current):
            """exit(-1): recorded, and the run stops here as the real code never comes back."""
            self.events.append(("fatal", wrap(current.arg(0))))
            raise Fatal(wrap(current.arg(0)))

        machine.hook(FATAL_EXIT, fatal, 0)
        slot = next((address for address, (label, _) in machine.slots.items() if label == TICK_IMPORT), None)
        if slot is None:
            raise CaseFailure(f"the image has no {TICK_IMPORT} import this body can reach")

        def tick(current):
            """The clock: recorded and answered from the case."""
            self.events.append(("tick", wrap(self.case_spec["tick"])))
            return wrap(self.case_spec["tick"])

        machine.slots[slot] = (TICK_IMPORT, lambda current: (tick(current), 0))

    def marker(self, event_name, key):
        """A setup hook that records its planted answer."""
        def hooked(current):
            self.events.append((event_name, wrap(self.case_spec[key])))
            return wrap(self.case_spec[key])
        return hooked

    def on_sample(self, current):
        """The light sampler: coordinates recorded and the planted quad written through its pointers."""
        cx = wrap(current.mu.reg_read(UC_X86_REG_ECX))
        dy = wrap(current.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("sample", cx, dy))
        quads = self.case_spec["light_out"]
        quad = quads[self.sample_at % len(quads)]
        self.sample_at += 1
        for slot in range(4):
            current.mu.mem_write(current.arg(slot), bytes([quad[slot] & 0xFF]))
        self.packed += 1
        return 0

    def snapshot(self, current, pointer_argument):
        """The packed dwords the array holds, read back through the pointer a renderer call got.

        The body increments its counter before each store, so the first packed dword sits at the pointer
        itself and later ones above it.
        """
        base = current.arg(pointer_argument)
        return tuple(wrap(current.r32(base + 4 * index)) for index in range(self.packed))

    def on_tile9c(self, current):
        """The renderer call without an alpha: coordinates and the packed dwords recorded."""
        self.events.append(("draw9c", wrap(current.arg(1)), wrap(current.arg(2)),
                            self.snapshot(current, 3)))
        self.packed = 0
        return wrap(self.case_spec["ans9c"])

    def on_tilea0(self, current):
        """The renderer call with the alpha: coordinates, the alpha and the packed dwords recorded."""
        self.events.append(("drawa0", wrap(current.arg(1)), wrap(current.arg(2)), wrap(current.arg(5)),
                            self.snapshot(current, 3)))
        self.packed = 0
        return wrap(self.case_spec["ansa0"])

    def on_site(self, current):
        """The internal error's first helper: the line it is handed."""
        self.events.append(("site", wrap(current.arg(0))))
        return SITE_ANSWER

    def on_report(self, current):
        """The internal error's second helper: the name it was handed and the site answer."""
        self.events.append(("report", wrap(current.arg(0)), wrap(current.arg(1))))
        return 0

    def plant(self, spec):
        """The list, both entry tables, the counts and the third word; the blocks a case observes."""
        machine = self.machine
        nodes = spec["nodes"]
        root = machine.alloc(0x18)
        node_blocks = [machine.alloc(NODE_BYTES) for _ in nodes]
        tile_blocks = [machine.alloc(TILE_BYTES) for _ in nodes]
        id_blocks = [machine.alloc(4) for _ in nodes]
        arg2 = machine.alloc(TILE_BYTES)
        for key, offset in (("d0", 0), ("d4", 4), ("d8", 8), ("d24", 0x24), ("d28", 0x28)):
            machine.w32(arg2 + offset, wrap(spec["arg2"][key]))
        for index, node in enumerate(nodes):
            block, tile_block, id_block = node_blocks[index], tile_blocks[index], id_blocks[index]
            tile = node["tile"]
            machine.w32(block + 4, wrap(node["xb"]))
            machine.w32(block + 8, wrap(node["yb"]))
            machine.w32(block + 0xC, tile_block)
            machine.w32(block + 0x10, node_blocks[index + 1] if index + 1 < len(nodes) else 0)
            machine.w32(tile_block, wrap(tile["px"]))
            machine.w32(tile_block + 4, wrap(tile["py"]))
            machine.w32(tile_block + 0x14, wrap(tile["f14"]))
            machine.w32(tile_block + 0x18, id_block)
            machine.w32(id_block, wrap(tile["idword"]))
            machine.w32(tile_block + 0x1C, wrap(tile["orient"]))
            machine.w32(tile_block + 0x24, wrap(tile["f24"]))
            machine.mu.mem_write(tile_block + 0x28, bytes([tile["ramp"] & 0xFF]))
            machine.mu.mem_write(tile_block + 0x29, bytes([tile["frm"] & 0xFF]))
            machine.mu.mem_write(tile_block + 0x2A, bytes([tile["to"] & 0xFF]))
            machine.w32(tile_block + 0x2C, wrap(tile["deadline"]))
        machine.w32(root + 0x14, node_blocks[0] if nodes else 0)
        for identifier in set(spec["counts"]) | {node["tile"]["idword"] for node in nodes}:
            length = spec["counts"].get(identifier, 0)
            machine.w32(COUNT_TAB + 4 * identifier, wrap(length))
            for table, planted in ((TAB_A, spec["tab_a"]), (TAB_B, spec["tab_b"])):
                entries = planted.get(identifier, ())
                for entry_index in range(max(length, len(entries))):
                    first, second = entries[entry_index] if entry_index < len(entries) else (0, 0)
                    machine.w32(table + 0x30 * identifier + 8 * entry_index, wrap(first))
                    machine.w32(table + 0x30 * identifier + 8 * entry_index + 4, wrap(second))
        return root, arg2, tile_blocks

    def run(self, spec):
        """The event log, the tiles' final fields and how the body ended."""
        machine = self.machine
        root, arg2, tile_blocks = self.plant(spec)
        self.events = []
        self.packed = 0
        self.sample_at = 0
        self.case_spec = spec
        reached = "returned"
        try:
            machine.call(FUNC, root, spec["arg1"], arg2, limit=CALL_LIMIT)
        except Fatal:
            reached = "fatal"
        fields = []
        for block in tile_blocks:
            fields.append((wrap(machine.r32(block + 0x14)), wrap(machine.r32(block + 0x24)),
                           machine.mu.mem_read(block + 0x28, 1)[0]))
        return list(self.events), tuple(fields), reached


def model(spec):
    """The event log, the tiles' final fields and the end state as the disassembly says."""
    claim = spec.get("claim")
    events = [(event_name, wrap(spec[key])) for _, event_name, key in SETUP]
    events.append(("tick", wrap(spec["tick"])))
    tiles = [{"f14": node["tile"]["f14"], "f24": node["tile"]["f24"], "ramp": node["tile"]["ramp"]}
             for node in spec["nodes"]]
    sample_at = 0

    def report_fatal(line):
        events.extend([("site", line), ("report", STRING_NAME, SITE_ANSWER), ("fatal", -1)])

    if spec["arg1"] not in (0, 1) and claim != "validation_dropped":
        report_fatal(0xF3)
        return finalize(events, tiles, spec, "fatal")

    has4 = ((spec["driver"] & 0xFFFFFFFF) >= 4) if claim == "driver_unsigned" else (wrap(spec["driver"]) >= 4)
    for node, tile in zip(spec["nodes"], tiles):
        orient_bad = tile_orient(node["tile"]) == BAD_ORIENT
        if claim == "orient_gate_inverted":
            orient_bad = not orient_bad
        if orient_bad:
            report_fatal(0xF9)
            return finalize(events, tiles, spec, "fatal")

        tick_u = wrap(spec["tick"]) & 0xFFFFFFFF
        if tile["f24"] & 2:
            deadline = node["tile"]["deadline"]
            deadline_u = wrap(deadline) & 0xFFFFFFFF
            below = (tick_u <= deadline_u) if claim == "ramp_deadline_inclusive" else (tick_u < deadline_u)
            if has4 and below:
                step = step_ramp_no_fixup if claim == "no_sign_fixup" else step_ramp
                tile["ramp"] = step(node["tile"]["frm"], node["tile"]["to"], spec["tick"], deadline)
            else:
                tile["ramp"] = (node["tile"]["frm"] & 0xFF) if claim == "snap_uses_from" else (node["tile"]["to"] & 0xFF)
                tile["f24"] &= ~2

            # bit 1 clear jumps past this whole block, so the flag keeps whatever it held
            inverted = claim == "alpha_flag_polarity"
            if (tile["ramp"] == 0) != inverted:
                tile["f14"] |= ALPHA_FLAG
            else:
                tile["f14"] &= ~ALPHA_FLAG

        if tile["f24"] & 4:
            stop_u = wrap(deadline_of(node)) & 0xFFFFFFFF
            expired = (tick_u > stop_u) if claim == "timer_exclusive" else (tick_u >= stop_u)
            if expired:
                tile["f24"] &= ~4
                if claim != "hide_flag_skipped":
                    tile["f14"] |= HIDE_FLAG

        if tile["f14"] & 0x408:
            continue
        has_bits = 1 if (tile["f14"] & PASS_BITS) else 0
        skipped = (spec["arg1"] == has_bits) if claim != "pass_select_inverted" else (spec["arg1"] != has_bits)
        if skipped:
            continue

        # lighting: the sampler per entry, its four planted bytes packed into one dword each
        identifier = wrap(node["tile"]["idword"])
        length = spec["counts"].get(identifier, 0)
        table = (spec["tab_b"] if tile["f24"] & 1 else spec["tab_a"]) if claim != "light_tables_swapped" \
            else (spec["tab_a"] if tile["f24"] & 1 else spec["tab_b"])
        entries = table.get(identifier, ())
        packed = []
        for entry_index in range(length):
            first, second = entries[entry_index] if entry_index < len(entries) else (0, 0)
            if claim == "sample_axes_swapped":
                first, second = second, first
            cx = wrap(node["xb"] + first * 8)
            cy = wrap(node["yb"] + second * 8)
            events.append(("sample", cx, cy))
            quad = spec["light_out"][sample_at % len(spec["light_out"])]
            sample_at += 1
            packed.append(pack_quad(quad, rotated=claim == "pack_rotated"))

        # the draw: coordinates from the node's bases or the tile's position with the third word
        alpha = tile["ramp"] & 0xFF
        if spec["persp"]:
            cx, cy = (wrap(node["tile"]["px"]), wrap(node["tile"]["py"])) if claim == "persp_coords_from_tile" \
                else (wrap(node["xb"]), wrap(node["yb"]))
        elif claim == "arg2_offsets_swapped":
            cx = wrap(node["tile"]["px"] + wrap(spec["arg2"]["d8"] - spec["arg2"]["d28"]))
            cy = wrap(node["tile"]["py"] + wrap(spec["arg2"]["d4"] - spec["arg2"]["d24"]))
        else:
            cx = wrap(node["tile"]["px"] + wrap(spec["arg2"]["d4"] - spec["arg2"]["d24"]))
            cy = wrap(node["tile"]["py"] + wrap(spec["arg2"]["d8"] - spec["arg2"]["d28"]))
        snapshot = tuple(wrap(value) for value in packed)
        to_nine_c = (alpha == 0xFF) if claim != "draw_slot_swapped" else (alpha != 0xFF)
        if to_nine_c:
            events.append(("draw9c", cx, cy, snapshot))
            answer = spec["ans9c"]
        else:
            events.append(("drawa0", cx, cy, alpha, snapshot))
            answer = spec["ansa0"]
        if (answer != 0) != (claim == "drawn_flag_polarity"):
            tile["f14"] |= DRAWN_FLAG
    return finalize(events, tiles, spec, "returned")


def deadline_of(node):
    return node["tile"]["deadline"]


def tile_orient(tile):
    return wrap(tile["orient"]) & 0xFFFFFFFF


def finalize(events, tiles, spec, reached):
    return list(events), tuple((wrap(tile["f14"]), wrap(tile["f24"]), tile["ramp"] & 0xFF) for tile in tiles), reached


def build(rig, seed, **overrides):
    """A case with random fields; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    count = rng.randrange(0, 4)
    nodes = []
    for _ in range(count):
        nodes.append(mk_node(mk_tile(px=rng.randrange(-512, 4096), py=rng.randrange(-512, 4096),
                                     f14=rng.choice((0, 8, 0x4000, 0x400 | 8, 0x20000)),
                                     idword=rng.randrange(0, 3),
                                     orient=rng.choice((0, 2, 3, 7, 14, 16, 19, 0xF)),
                                     f24=rng.choice((0, 1, 2, 4, 5, 7)),
                                     ramp=rng.randrange(0, 256), frm=rng.randrange(0, 256),
                                     to=rng.randrange(0, 256), deadline=rng.randrange(-500, 1500)),
                             xb=rng.randrange(-256, 1024), yb=rng.randrange(-256, 1024)))
    identifiers = sorted({node["tile"]["idword"] for node in nodes})
    spec = base_case(driver=rng.choice((-1, 0, 2, 3, 4, 5)), tick=rng.randrange(0, 1200),
                     persp=rng.randrange(0, 2), arg1=rng.choice((0, 1)), panel=rng.randrange(0, 4),
                     nodes=nodes,
                     counts={identifier: rng.randrange(0, 3) for identifier in identifiers},
                     tab_a={identifier: [[rng.randrange(-8, 8), rng.randrange(-8, 8)]
                                         for _ in range(spec_count(rng))] for identifier in identifiers},
                     tab_b={identifier: [[rng.randrange(-8, 8), rng.randrange(-8, 8)]
                                         for _ in range(spec_count(rng))] for identifier in identifiers},
                     light_out=[[rng.randrange(0, 256) for _ in range(4)] for _ in range(rng.randrange(1, 3))],
                     ans9c=rng.randrange(0, 2), ansa0=rng.randrange(0, 2))
    spec.update(overrides)
    return spec


def spec_count(rng):
    """How long a random entry list is."""
    return rng.randrange(0, 3)


NAMED_CASES = (
    ("the null list", base_case(nodes=[])),
    ("the software path snaps to the target", base_case()),
    ("an alpha of 0xff goes to the other renderer call",
     base_case(nodes=[mk_node(mk_tile(f24=0, ramp=0xFF, frm=0x80, to=0x10))], ans9c=1)),
    ("an alpha of zero flags the tile and stops it",
     base_case(nodes=[mk_node(mk_tile(f24=2, to=0, deadline=-500))])),
    ("the step runs under a 3D driver before its deadline",
     base_case(driver=4, nodes=[mk_node(mk_tile(f24=2, frm=0xFF, to=0x80, deadline=900))])),
    ("the deadline boundary snaps",
     base_case(driver=5, tick=700, nodes=[mk_node(mk_tile(f24=2, frm=0xFF, to=0x10, deadline=700))])),
    ("a negative step rounds up",
     base_case(driver=4, nodes=[mk_node(mk_tile(f24=2, frm=0xF0, to=0x10, deadline=900))])),
    ("the timer expires at the clock",
     base_case(tick=700, nodes=[mk_node(mk_tile(f24=4, ramp=0x80, deadline=700))])),
    ("a preset hidden tile is skipped",
     base_case(nodes=[mk_node(mk_tile(f14=HIDE_FLAG, f24=0, ramp=0x80))])),
    ("the pass selector skips a matched half",
     base_case(arg1=0, nodes=[mk_node(), mk_node(mk_tile(f14=0x4000))])),
    ("a lifted tile is skipped under the second word",
     base_case(nodes=[mk_node(mk_tile(f14=0x10000)), mk_node()])),
    ("a mid-list tile asserts its line",
     base_case(nodes=[mk_node(), mk_node(mk_tile(orient=BAD_ORIENT))])),
    ("the second word outside zero and one asserts", base_case(arg1=2)),
    ("the driver test is signed",
     base_case(driver=-1, nodes=[mk_node(mk_tile(f24=2, frm=0xFF, to=0x10, deadline=900))])),
    ("perspective takes the node's bases",
     base_case(persp=1, ansa0=1)),
    ("an empty light count still draws", base_case(counts={1: 0})),
    ("the entry table follows bit zero",
     base_case(nodes=[mk_node(mk_tile(f24=1))])),
)

CLAIMS = ("validation_dropped", "driver_unsigned", "no_sign_fixup", "ramp_deadline_inclusive",
          "snap_uses_from", "alpha_flag_polarity", "timer_exclusive", "hide_flag_skipped",
          "pass_select_inverted", "light_tables_swapped", "sample_axes_swapped", "pack_rotated",
          "draw_slot_swapped", "drawn_flag_polarity", "persp_coords_from_tile", "arg2_offsets_swapped",
          "orient_gate_inverted")


def verify(rig, spec):
    """One case against the model."""
    wanted = model(spec)
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the tiles' fields", "the end state")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got!r}, want {wanted!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [base_case(**{**given, "claim": claim}) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = candidates[probe % len(candidates)] if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                try:
                    verify(rig, dict(candidate))
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
"""The unit inventory teardown on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python unit_inventory_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00555ae0

FUN_00555ae0 (`0x555ae0..0x555c72`, ECX a game, EDX a unit, plain RET) walks the
unit's inventory (`unit+0x60`) node by node (collision.md batch 29). The head
comes from `FUN_0063b2c0`; each pass then asks `FUN_0063dfa0` for the node's
successor before reading that node's item through `FUN_0063dfd0`. A null unit
runs the diagnostic triad at line `0x9d6`; a null item does at `0x9e9`, and a
detach that refuses (`FUN_0063ad90` returns 0) at `0xa07`. These three paths
fall through past the exit thunk into the inventory-head reload with EDX left
where the last callee dropped it, so this oracle redirects EDX to a scratch unit
whose inventory is null at each triad: the run then finds an empty list and ends
cleanly, which is what the model expects too.

For each item of type 4 the unequip-stats pass `FUN_0055c730` runs; a grid type
of 3 (`FUN_0063e020`, read on the node) sends the item through `FUN_0063c110` +
`FUN_0063be30`; anything else asks the active-charm test `FUN_0062ff70`, and a
live charm feeds the page (`FUN_00628250`) and an info word (`FUN_00621050`)
into the position switches over the item's path before the debug stub
`FUN_0063bcf0` gets its eight stack words. The item is detached from the
inventory, then freed through `FUN_00555600` when its type is below 6; the
cursor item (`FUN_0063c1e0`) follows the same rule at the end.

Two quirks shape events. The debug path writes one byte (the page) into
`[ebp-0xc]` and reloads EBX as an entire word from that slot, picking up three
bytes of untouched stack: the rig poisons those bytes before each call so both
sides see the same word. And each hook writes only EAX, so events carry the
stack words the target itself assembled — the inventory and node pointers travel
through them in order.

Script letters resolve to scratch addresses the rig allocates per case and
records under `case["_ptr"]`, so the model reads the numbers it expects to see
in the log. Six mutants are planted: `item_type_gate_dropped`,
`gridtype_three_ignored`, `charm_build_skipped`, `cursor_gate_inverted`,
`debug_line_wrong` and `detach_zero_ignored`.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x555AE0
EMPTY_STRING = 0x6CC837
ANSWER = 0xCAFEBABE               # what the caller-address check hands back under the hook
FATAL_RETURN = 0xF00DBEEF
EXIT_THUNK = 0x681E09
ASSERT_LOG = 0x408090
REPORT = 0x408A60
PAGE_SLOT_POISON = 0xDEADBEEF     # the three bytes above the page byte in [ebp-0xc]
DEBUG_LINE = 0xA03                # pushed with DEBUG_FILE for the stub's first two words
DEBUG_FILE = 0x6E10F8             # ".\UNIT\SUnit.cpp"

# each callee of the target: address, stack words its RET pops, answer when unscripted
CALLEES = {
    "first_node":   (0x63B2C0, 1, 0),
    "next_node":    (0x63DFA0, 1, 0),
    "item_of_node": (0x63DFD0, 1, 0),
    "grid_type":    (0x63E020, 1, 0),
    "unequip_pass": (0x55C730, 3, 0),
    "body_loc":     (0x63C110, 2, 0),
    "body_move":    (0x63BE30, 2, 0),
    "charm_active": (0x62FF70, 2, 0),
    "page_fn":      (0x628250, 1, 0),
    "get_info":     (0x621050, 3, 0),
    "path_y":       (0x648900, 1, 0),
    "path_x":       (0x6488C0, 1, 0),
    "detach_item":  (0x63AD90, 2, 1),
    "cursor_item":  (0x63C1E0, 1, 0),
    "debug_stub":   (0x63BCF0, 8, 0),
    "unit_free":    (0x555600, 0, 0),
}


def u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00555ae0 on game.exe with each callee scripted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.scripts = {}
        self.reroute = 0          # scratch unit the triads' fall-through reads
        for name, (addr, _nstack, _default) in CALLEES.items():
            self.machine.hook(addr, lambda e, n=name: self.site(e, n), _nstack)
        self.machine.hook(EXIT_THUNK, self.fatal, 1)
        self.machine.hook(ASSERT_LOG, self.assert_address, 0)
        self.machine.hook(REPORT, self.report, 0)
        # the byte the debug path writes lands in a dword slot EBX later reloads;
        # poison the word so its high bytes are reproducible on both sides
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.machine.mu.mem_write(base - 0x14, PAGE_SLOT_POISON.to_bytes(4, "little"))

    def site(self, e, name):
        _addr, nstack, default = CALLEES[name]
        if name == "unit_free":
            self.events.append((name, u32(e.mu.reg_read(UC_X86_REG_EDX))))
        else:
            esp = e.mu.reg_read(emu.UC_X86_REG_ESP)
            words = [u32(e.r32(esp + 4 + 4 * i)) for i in range(nstack)]
            self.events.append((name, *words))
        queue = self.scripts.get(name)
        return queue.pop(0) if queue else default

    def fatal(self, e):
        self.events.append(("fatal", u32(e.arg(0))))
        # the fall-through after a triad reloads EDX into [EDX+0x60]; hand it an
        # empty scratch unit so the run ends at the epilogue either way
        e.mu.reg_write(UC_X86_REG_EDX, self.reroute)
        return FATAL_RETURN

    def assert_address(self, e):
        self.events.append(("assert", u32(e.arg(0))))
        return ANSWER

    def report(self, e):
        # two words were pushed for this call; the third is this triad's line word,
        # still sitting below on the stack after the check's frame was left up
        self.events.append(("report", u32(e.arg(0)), u32(e.arg(1)), u32(e.arg(2))))
        return 0

    def run_case(self, case):
        m = self.machine
        self.events.clear()
        ptr = {}
        self.reroute = m.alloc(0x80)            # [reroute+0x60] stays 0: an empty inventory
        game = m.alloc(0x80)
        m.w32(game + 0x70, case["game_slot"])
        unit = 0 if case.get("null_unit") else m.alloc(0x80)
        inv = m.alloc(16)
        ptr["GAME"], ptr["UNIT"], ptr["INV"] = game, unit, inv
        for i, spec in enumerate(case["nodes"]):
            node = m.alloc(16)
            item = m.alloc(0x30)              # the target reads [item+0x2c]: keep it in-block
            m.w32(item, u32(spec["type"]))
            if spec.get("path"):
                path = m.alloc(0x18)          # raw reads touch +0xc and +0x10 only
                m.w32(path + 0xC, u32(spec["path"][0]))   # the raw x read on the wide types
                m.w32(path + 0x10, u32(spec["path"][1]))  # the raw y read on the wide types
                m.w32(item + 0x2C, path)
            ptr[f"N{i}"], ptr[f"I{i}"] = node, item
        for i, spec in enumerate(case["nodes"]):
            if spec.get("path"):
                # re-find the path block the loop above wrote beside item+0x2c
                item = ptr[f"I{i}"]
                ptr[f"P{i}"] = u32(m.r32(item + 0x2C))
        if case.get("cursor_type") is not None:
            cursor = m.alloc(16)
            m.w32(cursor, u32(case["cursor_type"]))
            ptr["C"] = cursor
        if unit and not case.get("inv_null"):
            m.w32(unit + 0x60, inv)
        case["_ptr"] = ptr
        self.scripts = {}
        for name, values in case["scripts"].items():
            self.scripts[name] = [u32(ptr[v]) if isinstance(v, str) else u32(v)
                                  for v in values]
        result = m.call(FUNC, ecx=game, edx=unit, limit=400_000)   # a plain RET: no stack args
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events), result


def make_case(scripts, nodes=(), null_unit=False, inv_null=False, cursor_type=None,
              game_slot=0x1234ABCD):
    return {"scripts": dict(scripts), "nodes": list(nodes), "null_unit": null_unit,
            "inv_null": inv_null, "cursor_type": cursor_type, "game_slot": game_slot}


def fixed_cases():
    return [
        # no inventory: straight to the epilogue with EAX untouched (0)
        make_case({}, inv_null=True),
        # an empty list; the walk asks for nothing and the type-8 cursor stays put
        make_case({"first_node": [0], "cursor_item": ["C"]}, cursor_type=8),
        # one type-4 item on grid 3: unequip, body move, detach ok, type 4 frees it
        make_case({"first_node": ["N0"], "next_node": [0], "item_of_node": ["I0"],
                   "unequip_pass": [0], "grid_type": [3], "body_loc": [0x21],
                   "body_move": [0], "detach_item": [1]}, nodes=[{"type": 4}]),
        # a charm is live: page, info word, raw path switches, debug stub, then detach
        make_case({"first_node": ["N0"], "next_node": [0], "item_of_node": ["I0"],
                   "unequip_pass": [0], "grid_type": [7], "charm_active": [1],
                   "page_fn": [0xA5], "get_info": [0x1F], "detach_item": [1]},
                  nodes=[{"type": 4, "path": (3, 4)}]),
        # a charm is inactive: nothing builds; detach frees the type-4 item
        make_case({"first_node": ["N0"], "next_node": [0], "item_of_node": ["I0"],
                   "unequip_pass": [0], "grid_type": [1], "charm_active": [0],
                   "detach_item": [1]}, nodes=[{"type": 4}]),
        # a non-4 type skips the whole middle and stays allocated (7 >= 6);
        # the cursor at type 2 is freed last
        make_case({"first_node": ["N0"], "next_node": [0], "item_of_node": ["I0"],
                   "detach_item": [1], "cursor_item": ["C"]}, nodes=[{"type": 7}],
                  cursor_type=2),
        # the second node's item is null: triad 0x9e9, then the reroute ends the walk
        make_case({"first_node": ["N0"], "next_node": ["N1"], "item_of_node": ["I0", 0]},
                  nodes=[{"type": 4}, {"type": 5}]),
        # detach refuses: triad 0xa07 and the same clean end
        make_case({"first_node": ["N0"], "next_node": [0], "item_of_node": ["I0"],
                   "unequip_pass": [0], "grid_type": [3], "body_loc": [5],
                   "body_move": [0], "detach_item": [0]}, nodes=[{"type": 4}]),
        # a null unit: triad 0x9d6 and the reroute finds nothing to walk
        make_case({}, null_unit=True),
        # a type-6 item with a path on a live charm: the helpers answer x and y,
        # then the stub gets them; type 6 is not below 6, so nothing is freed
        make_case({"first_node": ["N0"], "next_node": [0], "item_of_node": ["I0"],
                   "unequip_pass": [0], "grid_type": [1], "charm_active": [1],
                   "page_fn": [0x11], "get_info": [0x42], "path_y": [0x77],
                   "path_x": [0x22], "detach_item": [1]},
                  nodes=[{"type": 6, "path": (5, 7)}]),
    ]


def random_case(rng):
    n_nodes = rng.randint(0, 2)
    nodes, scripts = [], {"first_node": [f"N{i}" for i in range(n_nodes)],
                          "item_of_node": [], "next_node": []}
    for i in range(n_nodes):
        itype = rng.choice((4, 4, rng.randrange(0, 9)))
        path = (rng.randrange(0, 8), rng.randrange(0, 8)) if itype in (2, 4, 5) else None
        nodes.append({"type": itype, "path": path})
        scripts["next_node"].append(f"N{i + 1}" if i + 1 < n_nodes else 0)
        # the last node occasionally hands a null item, ending the walk on the triad
        scripts["item_of_node"].append(0 if (i == n_nodes - 1 and rng.random() < 0.2)
                                       else f"I{i}")
        if itype == 4:
            scripts.setdefault("unequip_pass", []).append(0)
            grid = 3 if rng.random() < 0.3 else rng.randrange(9)
            scripts.setdefault("grid_type", []).append(grid)
            if grid == 3:
                scripts.setdefault("body_loc", []).append(rng.randrange(0x100))
                scripts.setdefault("body_move", []).append(0)
            elif rng.random() < 0.6:
                live = rng.random() < 0.5
                scripts.setdefault("charm_active", []).append(int(live))
                if live:
                    scripts.setdefault("page_fn", []).append(rng.randrange(256))
                    scripts.setdefault("get_info", []).append(rng.randrange(0x10000))
    cursor_type = rng.choice((None, rng.randrange(9)))
    return make_case(scripts, nodes=nodes, cursor_type=cursor_type)


MUTATIONS = [
    "item_type_gate_dropped",   # the middle block runs for item types other than 4
    "gridtype_three_ignored",   # a grid type of 3 takes the charm branch instead
    "charm_build_skipped",      # a live charm skips the argument build entirely
    "cursor_gate_inverted",     # the cursor is freed when its type is 6 or above
    "debug_line_wrong",         # the debug stub gets another line than 0xa03
    "detach_zero_ignored",      # a refused detach runs on without the triad
]


def position(case, spec):
    """The x/y words the debug path assembles for one item, in call order."""
    type_ = spec["type"]
    if type_ in (2, 4, 5):
        return u32(spec["path"][0]), u32(spec["path"][1])   # raw [path+0xc] / [path+0x10]
    if not spec.get("path"):
        return 0, 0
    # the helpers are hooked, so only their queued answers matter here
    yq = case["_scripts"].get("path_y")
    xq = case["_scripts"].get("path_x")
    y = u32(yq.pop(0)) if yq else 0
    x = u32(xq.pop(0)) if xq else 0
    return x, y


def simulate(case, mutation=None):
    """The expected hook log and return value for one case."""
    events = []
    ptr = case["_ptr"]
    unit = u32(ptr["UNIT"])
    inv = u32(ptr["INV"])
    scripts = {name: [u32(ptr[v]) if isinstance(v, str) else u32(v)
                      for v in values] for name, values in case["scripts"].items()}
    case["_scripts"] = scripts

    def take(name):
        # the rig answers unscripted callees with their default; mirror that
        queue = scripts.get(name)
        if queue:
            return queue.pop(0)
        return CALLEES[name][2]

    def fatal_end(line):
        events.extend([("assert", line), ("report", EMPTY_STRING, ANSWER, line),
                       ("fatal", u32(-1))])

    if case.get("null_unit"):
        fatal_end(0x9D6)
        return events, FATAL_RETURN
    if case.get("inv_null"):
        return [], 0                      # [unit+0x60] is 0: the walk does not start

    node = take("first_node")
    events.append(("first_node", inv))
    index = 0
    while node:
        nxt = take("next_node")
        events.append(("next_node", node))
        item = take("item_of_node")
        events.append(("item_of_node", node))
        if index >= len(case["nodes"]):
            raise SystemExit("the case has no spec for this walk pass")
        spec = case["nodes"][index]
        index += 1
        if not item:
            fatal_end(0x9E9)
            return events, FATAL_RETURN       # the reroute ends the walk here
        type_ = spec["type"]
        gate = (mutation == "item_type_gate_dropped") or type_ == 4
        if gate:
            events.append(("unequip_pass", unit, 0, 1))   # [ebp-8] carries the unit here
            take("unequip_pass")
            grid = take("grid_type")
            events.append(("grid_type", node))
            wide_path = type_ in (2, 4, 5) and spec.get("path")
            if grid == 3 and mutation != "gridtype_three_ignored":
                loc = take("body_loc")
                events.append(("body_loc", inv, item))
                take("body_move")
                events.append(("body_move", inv, loc))
            elif not mutation == "charm_build_skipped":
                charm = take("charm_active")
                # both pushes read [ebp-8], the unit saved at entry; ECX reloads it too
                events.append(("charm_active", item, unit))
                if charm:
                    page = take("page_fn")
                    events.append(("page_fn", item))
                    word = (PAGE_SLOT_POISON & 0xFFFFFF00) | (page & 0xFF)
                    res = take("get_info")
                    events.append(("get_info", unit, word, u32(case["game_slot"])))
                    if wide_path or spec.get("path"):
                        x, y = position(case, spec)
                    else:
                        x = y = 0
                    line = 0x9F9 if mutation == "debug_line_wrong" else DEBUG_LINE
                    events.append(("debug_stub", DEBUG_FILE, line, inv, x, y, res, 0, word))

        detached = take("detach_item")
        events.append(("detach_item", inv, item))
        if not detached:
            if mutation != "detach_zero_ignored":
                fatal_end(0xA07)
                return events, FATAL_RETURN
        elif type_ < 6:
            events.append(("unit_free", item))
        node = nxt

    cursor = take("cursor_item")
    events.append(("cursor_item", inv))
    if cursor and case.get("cursor_type") is not None:
        want = case["cursor_type"] < 6
        if mutation == "cursor_gate_inverted":
            want = not want
        if want:
            events.append(("unit_free", u32(ptr["C"])))
            return events, 0
        return events, u32(cursor)
    return events, 0


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = fixed[number] if number < len(fixed) else random_case(rng)
        try:
            events, value = rig.run_case(case)   # fills case["_ptr"] before the model runs
        except SystemExit as e:
            return f"case {number}: game.exe run gave up ({e})"
        try:
            want_events, want_value = simulate(case, mutation)
        except SystemExit as e:
            # a mutant can steer the model onto a path its scripts do not cover;
            # that divergence is itself a catch
            return f"case {number}: model gave up ({e}) while game.exe returned {events[-1]}"
        if events != want_events:
            return f"case {number}: calls {events} != expected {want_events}"
        if u32(value) != u32(want_value):
            return f"case {number}: EAX = {u32(value):#x} != expected {u32(want_value):#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    total = max(args.count, len(fixed_cases()))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} runs of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
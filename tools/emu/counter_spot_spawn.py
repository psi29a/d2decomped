# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005fd0f0 (counter_spot_spawn) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python counter_spot_spawn.py --exe /path/to/game.exe [--count N] [--mutation-check]

# gaps-runs: FUN_005fd0f0

FUN_005fd0f0 is a fastcall on (ECX p_in, EDX unit) with no caller found in the
binary. It picks the unit's x/y — static path fields at +0xc/+0x10 when *unit is
2, 4 or 5, otherwise d2d_path_get_x/y on the path or 0 with no path — then advances
the unit's counter pair: [u+0x20] := low([u+0x20] * 0x6ac690c5 + [u+0x24]),
[u+0x24] := high(product) plus the carry. The new low bit selects one of two
parameter pairs, (0x2dc, 1) or (0x2db, 7), feeds them with the x/y pair and -1/0
through the free-spot search FUN_0064e7b0(room, &x, 2, 0x100, 0), attempts a spawn
through FUN_005b2f20(p_in, spot answer, x, y, pair-0, pair-1, -1, 0) when the search
answered, ORs bit 0x4000000 into the answer at +0xc4 and finishes with
unit_set_state_checked(answer, 0xb8, 1) (the spawned-unit flag family documented
in ai-control.md). The six callees are hooked with scripted answers over fake
unit/path structs; d2d: no counterpart found yet;
docs/research/re/counter-spot-spawn.md. Without --exe, $D2_MPQ_DIR/bin/game.exe.
`--count N` runs the first N cases (case 0 is a static-type case with a carry-generating
counter pair and a live spawn answer that catches every mutant); `--mutation-check`
breaks the model one defect at a time and requires each to fail.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MAGIC = 0x6AC690C5                           # the counter-pair multiplier in EDX at 0x5fd15d
ROOM_RET = 0x1300                            # scripted answer of unit_roomtype
SPOT_FLAG_INIT = 0x12345678                  # [spot+0xc4] before the OR; 0x52345678 after
STATE_RET = 2                                # unit_set_state_checked's scripted answer: the function returns it
PARITY_TABLES = {0: (0x2DC, 1), 1: (0x2DB, 7)}   # selected by the new counter's low bit
X0, Y0 = 0x111, 0x222                        # static-branch path fields at +0xc/+0x10
PATH_X_RET = 0x1234
PATH_Y_RET = 0x5678
P_IN = 0xB6CD85E2                            # the entry ECX, never dereferenced here
TYPE_ORDER = (4, 2, 5, 0, 1, 3, 6)           # case order matters: the first must catch every mutant
COUNTERS = ((0xFFFFFFFE, 0xFFFFFFF0), (0x00000000, 0x00000000), (0x00000001, 0x00000002))
MUTATIONS = ("counter-stores-dropped", "type-window-off", "xy-swap", "flag-or-skipped", "state-args-swapped")
mutation = None


def static_type(t):
    """*unit selects the static path fields: types 2, 4 and 5."""
    if mutation == "type-window-off":
        return t == 2
    return t == 2 or (3 < t < 6)


def counter_next(u20, u24):
    """The 64-bit multiply-add the prologue performs on the unit's pair; returns (low, high)."""
    product = u20 * MAGIC
    total = (product & 0xFFFFFFFF) + u24
    return total & 0xFFFFFFFF, ((product >> 32) + (total >> 32)) & 0xFFFFFFFF


def model(case, unit, path, spot):
    """FUN_005fd0f0's (events, pair, +0xc4 dword, returned dword) for one case."""
    t = case["type"]
    u20_new, u24_new = counter_next(case["u20"], case["u24"])
    if mutation == "counter-stores-dropped":
        want_pair = (case["u20"], case["u24"])          # the stores never happen
    else:
        want_pair = (u20_new, u24_new)
    events = []
    if static_type(t):
        x, y = X0, Y0                                  # read straight off path +0xc/+0x10
        if mutation == "xy-swap":
            x, y = y, x
    elif case["path"]:
        events += [("getx", path), ("gety", path)]
        x, y = PATH_X_RET, PATH_Y_RET
    else:
        x = y = 0
    events.append(("room", unit))                      # the room call follows the coord block
    pair = PARITY_TABLES[u20_new & 1]                  # AND-ed with the new low word at 0x5fd17d
    events.append(("spot_search", ROOM_RET, case["u24"]))   # EDX holds the old [u+0x24] there
    if not case["spot"]:
        return events, want_pair, SPOT_FLAG_INIT, 0          # a null answer skips the spawn
    first, second = pair
    events.append(("spawn", (x, y, first, second, 0xFFFFFFFF, 0), P_IN, spot))   # EDX := the search answer
    flagged = SPOT_FLAG_INIT if mutation == "flag-or-skipped" else SPOT_FLAG_INIT | 0x4000000
    state_args = (1, 0xB8) if mutation == "state-args-swapped" else (0xB8, 1)
    events.append(("state", spot, *state_args))
    return events, want_pair, flagged, STATE_RET


def cases():
    """The deterministic case list."""
    out = []
    for t in TYPE_ORDER:
        paths = (True,) if t in (2, 4, 5) else (False, True)   # the static branch reads path +0xc unchecked
        for has_path in paths:
            for counters in COUNTERS:
                for spot in (True, False):
                    out.append({"type": t, "path": has_path, "u20": counters[0], "u24": counters[1], "spot": spot})
    return out


def run(exe, count):
    """FUN_005fd0f0 over the case list; returns the number of cases run."""
    machine = emu.Emu(exe)
    unit = machine.alloc(0x40)                    # needs *unit, [u+0x2c] and the pair at +0x20/+0x24
    path = machine.alloc(0x20)                    # needs +0xc/+0x10 for the static branch
    spot_obj = machine.alloc(0xD0)                # returned by FUN_005b2f20; +0xc4 gets OR-ed
    script = {"spot": True}

    def get_x(current):
        """d2d_path_get_x(path): scripted, since the real body raises on a null path."""
        if current.arg(0) != path:
            raise AssertionError("path_get_x not on the fake path")
        events.append(("getx", path))
        return PATH_X_RET

    def get_y(current):
        """d2d_path_get_y(path): scripted, since the real body raises on a null path."""
        if current.arg(0) != path:
            raise AssertionError("path_get_y not on the fake path")
        events.append(("gety", path))
        return PATH_Y_RET

    def room(current):
        """unit_roomtype(unit): one word cleaned up, the four leftovers feed the spot search."""
        if current.arg(0) != unit:
            raise AssertionError("unit_roomtype not on the fake unit")
        events.append(("room", unit))
        return ROOM_RET

    def spot_search(current):
        """FUN_0064e7b0(room, &x, 2, 0x100, 0): the free-spot search (collision.md)."""
        if current.arg(0) != ROOM_RET or current.arg(2) != 2 or current.arg(3) != 0x100 or current.arg(4) != 0:
            raise AssertionError("FUN_0064e7b0 not given (room, &x, 2, 0x100, 0)")
        events.append(("spot_search", ROOM_RET, current.mu.reg_read(UC_X86_REG_ECX)))
        return spot_obj if script["spot"] else 0

    def spawn(current):
        """FUN_005b2f20(p_in, answer, x, y, first, second, -1, 0): the spawn attempt (ai-control.md)."""
        events.append(("spawn", tuple(current.arg(i) for i in range(6)),
                       current.mu.reg_read(UC_X86_REG_ECX), current.mu.reg_read(UC_X86_REG_EDX)))
        return spot_obj

    def state(current):
        """unit_set_state_checked(answer, 0xb8, 1): the spawned-unit flag family (skills.md)."""
        events.append(("state", current.arg(0), current.arg(1), current.arg(2)))
        return STATE_RET

    machine.hook(0x6488C0, get_x, 1)
    machine.hook(0x648900, get_y, 1)
    machine.hook(0x620BB0, room, 1)
    machine.hook(0x64E7B0, spot_search, 5)
    machine.hook(0x5B2F20, spawn, 6)
    machine.hook(0x639DB0, state, 3)

    events = []                                    # the hook closures append to this list
    run_count = 0
    for case in cases()[:count or None]:
        events.clear()
        script["spot"] = case["spot"]
        machine.w32(unit, case["type"])
        machine.w32(unit + 0xC, 0x5151)            # unit[3], unused by this function
        machine.w32(unit + 0x2C, path if case["path"] else 0)
        machine.w32(unit + 0x20, case["u20"])
        machine.w32(unit + 0x24, case["u24"])
        machine.w32(path + 0xC, X0)
        machine.w32(path + 0x10, Y0)
        machine.w32(spot_obj + 0xC4, SPOT_FLAG_INIT)
        seen = machine.call(0x5FD0F0, ecx=P_IN, edx=unit, limit=20000)
        want_events, want_pair, want_flag, want_ret = model(case, unit, path, spot_obj)
        if list(events) != want_events:
            raise AssertionError(f"FUN_005fd0f0 {case}: events game.exe {list(events)}, model {want_events}")
        got_pair = (machine.r32(unit + 0x20), machine.r32(unit + 0x24))
        if got_pair != want_pair:
            raise AssertionError(f"FUN_005fd0f0 {case}: pair is {got_pair}, model {want_pair}")
        got_flag = machine.r32(spot_obj + 0xC4)
        if got_flag != want_flag:
            raise AssertionError(f"FUN_005fd0f0 {case}: spot +0xc4 is {got_flag:#x}, model {want_flag:#x}")
        if seen != want_ret:
            raise AssertionError(f"FUN_005fd0f0 {case}: returns {seen:#x}, model {want_ret:#x}")
        run_count += 1
    return run_count


def main():
    """Parse the arguments, verify game.exe, run and optionally run the mutations."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path(os.environ.get("D2_MPQ_DIR", ".")) / "bin" / "game.exe")
    parser.add_argument("--count", type=int, default=0, help="run only the first N cases (0: all)")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {run(str(args.exe), args.count)} FUN_005fd0f0 cases")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                run(str(args.exe), args.count)
            except AssertionError:
                print(f"caught: {name}")
            else:
                print(f"NOT CAUGHT: {name}")
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
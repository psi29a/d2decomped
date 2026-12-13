# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a3490 (unit_stat_cardinal_placements) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_stat_cardinal_placements.py --exe /path/to/game.exe [--count N] [--mutation-check]

# gaps-runs: FUN_005a3490

FUN_005a3490 takes ECX (kept across the body), EDX (unit) and two never-read stack words. It
zeroes a 92-byte request on its frame through the fill thunk at FUN_00681ef0, writes the header
words {0x21, unit} into it, picks the unit's x/y with the type window of T312/T330/T354 (static
path fields +0xc/+0x10 for types 2/4/5, else d2d_path_get_x/y or 0 with no path) and reads stat
id 12 through FUN_00625480 (unit_stat_value). The stat answer lands in request word 12; its OR'd
form (-1 for any input) becomes two of the eight offset slots, so positions never carry it. Four
rounds then pick each cardinal offset pair (0,-1), (+1,0), (0,+1), (-1,0) off the frame's init
table, add them to the unit coordinates and call FUN_0059fa30 (the missile maker of missiles.md)
twice per round with a request whose words 7/8 are those positions and word 22 alternates 0 and
1; the body stores no answer from that callee. The counter at [ebp-0x4] steps by four per round,
exits at 16 and comes back as EAX through RET 0x8. No caller is found in the binary; the five
callees are hooked with scripted answers over a fake unit/path struct. d2d: no counterpart found
yet; docs/research/re/unit-stat-cardinal-placements.md. Without --exe, $D2_MPQ_DIR/bin/game.exe.
`--count N` runs the first N cases (case 0 is a static-type case whose bases distinguish every
mutant); `--mutation-check` breaks the model one defect at a time and requires each to fail.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUN = 0x5A3490
ZERO_FILL = 0x681EF0            # the fill thunk: dst/val/n, bare RET, caller adds 0xc (nstack 0)
PATH_GET_X, PATH_GET_Y = 0x6488C0, 0x648900    # d2d_path_get_x/y, nstack 1; the real bodies raise on a null path
UNIT_STAT_VALUE = 0x625480      # unit_stat_value(unit, id, layer): three stack words (nstack 3)
MISSILE_MAKER = 0x59FA30        # FUN_0059fa30 (missiles.md "Making it"): fastcall ECX/EDX, no stack words
STAT_ID = 12                    # the pushed id of the stat call (0x5a3520: push 0xc)
FLAGS_WORD, ROW_WORD, CALLBACK_WORD = 0x21, 0x141, 0x5C9290   # request w0 / w4 / w21, written once at entry
FILL_BYTES = 92                 # the fill thunk's n: covers request words 0..21 ([ebp-0x88] + 0x5c)
LAUNCH_ECX = 0xAABBCCDD         # the ECX argument; the body saves it and passes it to every maker call
X0, Y0 = 0x1234, 0x5678         # static-branch path fields at +0xc/+0x10 (distinct bases)
PATH_X_RET, PATH_Y_RET = 0x2222, 0x3333
STATS = (0x0, 0x1234)           # scripted stat answers; word 12 mirrors them and nothing else moves
TYPE_ORDER = (2, 5, 0, 1, 3, 6)            # case order matters: the first must catch every mutant
MUTATIONS = ("orval-from-stat", "offset-rotation", "row-word-dropped", "data-pair-swapped", "window-as-helper")
mutation = None

# request words read back at each maker call, relative to EDX; +0x2c is a word nothing writes
WATCH = (0x0, 0x4, 0x10, 0x14, 0x18, 0x1C, 0x20, 0x2C, 0x30, 0x54, 0x58)


def static_type(t):
    """*unit selects the static path fields: types 2, 4 and 5; 6 and above fall to the helpers."""
    if mutation == "window-as-helper":
        return False
    return t == 2 or 3 < t < 6


def offset_slots(stat):
    """The init table at [ebp-0x1c]/[ebp-0x28] read as (dx, dy) per round.

    Slots: [-0x1c]=0, [-0x18]=1, [-0x14]=0, [-0x10]=OR'd stat (-1 for any answer);
    [-0x2c]=OR'd stat, [-0x28]=0, [-0x24]=1, [-0x20]=0. The OR at 0x5a352b makes the
    stat word -1 whichever way FUN_00625480 answered (measured with a non-zero answer).
    """
    slots = [(0, -1), (1, 0), (0, 1), (-1, 0)]
    if mutation == "orval-from-stat":            # the mutant forgets the OR and feeds the stat answer in
        slots[0] = (slots[0][0], stat & 0xFFFFFFFF)
        slots[3] = (stat & 0xFFFFFFFF, slots[3][1])
    if mutation == "offset-rotation":            # the mutant swaps rounds 1 and 2
        slots[1], slots[2] = slots[2], slots[1]
    return slots


def model(case, unit, path):
    """FUN_005a3490's (events, returned dword)."""
    t = case["type"]
    events = [("zero_fill", 0, FILL_BYTES)]                      # the fill thunk zeroes words 0..21 first
    if static_type(t):
        base_x, base_y = X0, Y0                                 # [path+0xc]/[path+0x10]; the static branch reads path unchecked
    elif case["path"]:
        events += [("getx", path), ("gety", path)]               # the entry window of 0x5a34e0/0x5a350e
        base_x, base_y = PATH_X_RET, PATH_Y_RET
    else:
        base_x = base_y = 0                                      # the null checks answer 0 for both halves
    events.append(("stat", unit, STAT_ID, 0))                    # push (unit, id, 0); the callee rets imm 12
    stat = case["stat"] & 0xFFFFFFFF
    slots = offset_slots(case["stat"])
    counter = 0
    for round_number in range(4):                                # [ebp-0x4] steps by four and exits at 16; no break exists
        if not static_type(t) and case["path"]:
            events += [("getx", path), ("gety", path)]           # the round top re-runs the window (0x5a3584/0x5a35ac)
        dx, dy = slots[round_number]
        x_pos, y_pos = (base_x + dx) & 0xFFFFFFFF, (base_y + dy) & 0xFFFFFFFF
        for data in ((0, 1) if mutation != "data-pair-swapped" else (1, 0)):
            words = (FLAGS_WORD, unit, ROW_WORD if mutation != "row-word-dropped" else 0,
                     base_x, base_y, x_pos, y_pos, 0, stat, CALLBACK_WORD, data)   # the +0x2c word is never written
            events.append(("launch", LAUNCH_ECX, words))
        counter += 4                                             # 0x5a35f2..0x5a35f8 add four each round
    return events, counter


def ordered_cases():
    """Case 0 first (static type, distinct bases), then the sweep; static types keep a valid path."""
    ordered = [{"type": 4, "path": True, "stat": STATS[1]}]
    for t in TYPE_ORDER:
        for has_path in ((True,) if t in (2, 4, 5) else (False, True)):   # the static branch reads path +0xc unchecked
            for stat in STATS:
                ordered.append({"type": t, "path": has_path, "stat": stat})
    return ordered


def run(exe, count):
    """FUN_005a3490 over the case list; returns the number of cases run."""
    machine = emu.Emu(exe)
    unit = machine.alloc(0x40)                   # needs *unit and [unit+0x2c]
    path = machine.alloc(0x60)                   # static types read +0xc/+0x10; the maker never touches it
    script = {"stat": 0}

    def zero_fill(current):
        """FUN_00681ef0 zeroes dst..dst+n; bare RET, so the caller's ADD ESP keeps the balance."""
        if current.arg(1) != 0 or current.arg(2) != FILL_BYTES:
            raise AssertionError("the fill thunk got unexpected val/n")
        events.append(("zero_fill", current.arg(1), current.arg(2)))
        machine.mu.mem_write(current.arg(0), b"\0" * FILL_BYTES)   # the stub performs the fill in Python
        return 0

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

    def stat_value(current):
        """unit_stat_value(unit, id, layer): three stack words; the answer reaches word 12 of the request."""
        if (current.arg(0), current.arg(1), current.arg(2)) != (unit, STAT_ID, 0):
            raise AssertionError("the stat call not on the fake unit with id 12")
        events.append(("stat", unit, STAT_ID, 0))
        return script["stat"]

    def launch(current):
        """FUN_0059fa30: fastcall over ECX (the saved argument) and EDX (&request); the answer is dropped."""
        ecx = current.mu.reg_read(UC_X86_REG_ECX)
        edx = current.mu.reg_read(UC_X86_REG_EDX)
        if ecx != LAUNCH_ECX:
            raise AssertionError("the maker call got an unexpected ECX")
        events.append(("launch", ecx, tuple(machine.r32(edx + off) for off in WATCH)))
        return 0

    machine.hook(ZERO_FILL, zero_fill, 0)
    machine.hook(PATH_GET_X, get_x, 1)
    machine.hook(PATH_GET_Y, get_y, 1)
    machine.hook(UNIT_STAT_VALUE, stat_value, 3)
    machine.hook(MISSILE_MAKER, launch, 0)

    events = []                                   # the hook closures append to this list
    run_count = 0
    for case in ordered_cases()[:count or None]:
        events.clear()
        script["stat"] = case["stat"]
        machine.w32(unit, case["type"])
        machine.w32(unit + 0x2C, path if case["path"] else 0)
        machine.w32(path + 0xC, X0)
        machine.w32(path + 0x10, Y0)
        seen = machine.call(FUN, 0xDEAD, 0xBEEF, ecx=LAUNCH_ECX, edx=unit, limit=400000)
        want_events, want_ret = model(case, unit, path)
        if list(events) != want_events:
            raise AssertionError(f"FUN_005a3490 {case}: events game.exe {list(events)}, model {want_events}")
        if seen != want_ret:
            raise AssertionError(f"FUN_005a3490 {case}: returns {seen:#x}, model {want_ret:#x}")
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
    print(f"ok: {run(str(args.exe), args.count)} FUN_005a3490 cases")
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
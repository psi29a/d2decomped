# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005fd850 (unit_pair_spot_stamp) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_pair_spot_stamp.py --exe /path/to/game.exe [--count N] [--mutation-check]

# gaps-runs: FUN_005fd850

FUN_005fd850 is a fastcall on EDX (unit) plus two never-read stack words. It looks the
unit's room up through d2d_unit_room and bails with 0 when that answer is null, then picks
the unit's x/y — static path fields at +0xc/+0x10 for types 2/4/5, otherwise
d2d_path_get_x/y or 0 with no path. Each of up to ten iterations advances the pair at
unit +0x20/+0x24 through a multiply by 0x6ac690c5 plus an addend, reduces two derived
words mod ten with the 0xCCCCCCCD magic and forms the positions (remainder + base - 0x14),
then tests the spot through FUN_0064d870 (room, x, y, a width word from FUN_00649180, the
collision flag of path.md); those two accessors run once up front. A zero low-word answer
ends the loop in success: the last positions go through FUN_00648ad0(path, x, y), which
stamps words at path +0x10/+0x12 and clears its +0x58. No caller is found in the binary;
the seven callees are hooked with scripted answers over fake unit/path structs. d2d: no
counterpart found yet; docs/research/re/unit-pair-spot-stamp.md. Without --exe,
$D2_MPQ_DIR/bin/game.exe. `--count N` runs the first N cases (case 0 is a static-type case
with an iteration-zero success that catches every mutant); `--mutation-check` breaks the
model one defect at a time and requires each to fail.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MAGIC = 0x6AC690C5                           # the frame multiplier of both blocks (0x5fd902, 0x5fd936)
TEN_MAGIC = 0xCCCCCCCD                      # the mod-ten magic of both blocks (0x5fd916, 0x5fd948)
M32 = 0xFFFFFFFF
ROOM_RET = 0x1300                            # scripted answers; a separate case nulls the room
WIDTH_RET = 3                                # FUN_00649180's answer: the path word fed to FUN_0064d870
FLAG_RET = 0                                 # FUN_00648c10's answer: the mask arg of the spot test
X0, Y0 = 0x64, 0xC8                           # static-branch path fields at +0xc/+0x10 (distinct bases)
PATH_X_RET = 0x2222
PATH_Y_RET = 0x3333
PAIRS = ((0xFFFFFFFF, 0xFFFFFFF8), (0x00000001, 0x00000002))   # one carries through the adds
TYPE_ORDER = (4, 2, 5, 0, 1, 3, 6)           # case order matters: the first must catch every mutant
MUTATIONS = ("pair-stores-dropped", "type-window-off", "bases-swapped", "spot-args-swapped", "tail-args-swapped")
mutation = None


def static_type(t):
    """*unit selects the static path fields: types 2, 4 and 5."""
    if mutation == "type-window-off":
        return t == 2
    return t == 2 or (3 < t < 6)


def reduce_ten(word):
    """The block's own sequence: hi(word * TEN_MAGIC) >> 5, times forty, subtracted back off."""
    q = ((word * TEN_MAGIC) >> 32) >> 5
    return (word - 40 * q) & M32


def iterate(pair):
    """One iteration of the block at 0x5fd900..0x5fd965; returns (new pair, x remainder, y remainder)."""
    a, b = pair
    product = a * MAGIC
    total = (product & M32) + b                       # ADD ECX,[esi+4] at 0x5fd912
    c = total & M32
    d = ((product >> 32) + (total >> 32)) & M32       # ADC EDX,EDI with the carry in at 0x5fd914
    second = c * MAGIC                                # 0x5fd936 multiplies the first remainder again
    total2 = (second & M32) + d                       # ADD ECX,EDI at 0x5fd941
    new_pair = (total2 & M32, ((second >> 32) + (total2 >> 32)) & M32)
    return new_pair, c, total2 & M32                  # remainders come off these two words


def model(case, unit, path):
    """FUN_005fd850's (events, final pair, positions or None, returned dword)."""
    t = case["type"]
    events = [("room", unit)]
    if not case["room"]:
        return events, case["pair"], None, 0                    # a null room answer bails at 0x5fd873
    base_x = base_y = None
    if static_type(t):
        base_x, base_y = X0, Y0                                 # read straight off path +0xc/+0x10
        if mutation == "bases-swapped":
            base_x, base_y = base_y, base_x
    elif case["path"]:
        events += [("getx", path), ("gety", path)]
        base_x, base_y = PATH_X_RET, PATH_Y_RET
    else:
        base_x = base_y = 0
    events.append(("width_get", unit))                           # FUN_00649180(unit), once before the loop
    events.append(("coll_flag", path if case["path"] else 0))    # FUN_00648c10 gets [unit+0x2c], null when there is no path
    pair = case["pair"]
    positions = None
    for round_number in range(1, 11):                             # the counter at [ebp-0xc] caps ten rounds
        new_pair, first_word, second_word = iterate(pair)
        if mutation != "pair-stores-dropped":
            pair = new_pair                                      # 0x5fd945/0x5fd95e store it back each round
        x_pos = (reduce_ten(first_word) + base_x - 0x14) & M32   # 0x5fd930; the second block reuses the same shape
        y_pos = (reduce_ten(second_word) + base_y - 0x14) & M32  # 0x5fd965
        spot_args = (ROOM_RET, x_pos, y_pos, WIDTH_RET, FLAG_RET)
        if mutation == "spot-args-swapped":
            spot_args = (spot_args[0], y_pos, x_pos, spot_args[3], spot_args[4])
        events.append(("spot_test", spot_args))                   # 0x5fd973..0x5fd976 push room first, flag last
        if round_number == 1 and case["outcome"] == "immediate" or round_number == 3 and case["outcome"] == "third":
            positions = (x_pos, y_pos)                            # a zero low-word answer leaves the loop at 0x5fd97c
            break
    if positions is None:
        return events, pair, None, 0                              # ten failures fall through to XOR EAX,EAX
    target = path if case["path"] else 0                          # the callee receives [unit+0x2c]; null skips it
    tail = ((target, *positions) if mutation != "tail-args-swapped" else (target, positions[1], positions[0]))
    events.append(("spot_move", tail))                            # FUN_00648ad0 at 0x5fd9a4
    return events, pair, positions, 1


def ordered_cases():
    """Case 0 first (static type, carry pair, immediate success), then the rest."""
    ordered = [{"type": 4, "path": True, "pair": PAIRS[0], "outcome": "immediate", "room": True}]
    for outcome in ("third", "never"):
        for t in TYPE_ORDER:
            paths = (True,) if t in (2, 4, 5) else (False, True)   # the static branch reads path +0xc unchecked
            for has_path in paths:
                for pair in PAIRS:
                    ordered.append({"type": t, "path": has_path, "pair": pair, "outcome": outcome, "room": True})
    ordered.append({"type": 0, "path": False, "pair": PAIRS[1], "outcome": "never", "room": False})
    return ordered


def run(exe, count):
    """FUN_005fd850 over the case list; returns the number of cases run."""
    machine = emu.Emu(exe)
    unit = machine.alloc(0x40)                    # needs *unit, [u+0x2c] and the pair at +0x20/+0x24
    path = machine.alloc(0x60)                    # FUN_00648ad0 writes words at +0x10/+0x12
    script = {"answers": [], "room": ROOM_RET}

    def room(current):
        """d2d_unit_room(unit): its ret 4 pops the single pushed word."""
        if current.arg(0) != unit:
            raise AssertionError("unit_room not on the fake unit")
        events.append(("room", unit))
        return script["room"]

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

    def width(current):
        """FUN_00649180(unit), the width get of path.md: ret 4 over [unit+0x2c] -> +0x48."""
        if current.arg(0) != unit:
            raise AssertionError("the width get not on the fake unit")
        events.append(("width_get", unit))
        return WIDTH_RET

    def flag(current):
        """FUN_00648c10(path), the collision flag of path.md: a null path would answer 0xffff."""
        events.append(("coll_flag", current.arg(0)))
        return FLAG_RET

    def spot_test(current):
        """FUN_0064d870: five stack args, ret 0x14; the low word of the answer ends the loop when zero."""
        events.append(("spot_test", tuple(current.arg(i) for i in range(5))))
        return script["answers"].pop(0)

    def spot_move(current):
        """FUN_00648ad0(target, x, y): a null target (no path) makes the real callee do nothing."""
        if current.arg(0) not in (path, 0):
            raise AssertionError("the stamp call got an unexpected target")
        events.append(("spot_move", (current.arg(0), current.arg(1), current.arg(2))))
        if current.arg(0) == path:
            # the stub performs the same writes the real callee does, so the stamped words stay observable
            current.mu.mem_write(path + 0x10, (current.arg(1) & 0xFFFF).to_bytes(2, "little"))
            current.mu.mem_write(path + 0x12, (current.arg(2) & 0xFFFF).to_bytes(2, "little"))
            current.w32(path + 0x58, 0)
        return 0

    machine.hook(0x620BB0, room, 1)
    machine.hook(0x6488C0, get_x, 1)
    machine.hook(0x648900, get_y, 1)
    machine.hook(0x649180, width, 1)
    machine.hook(0x648C10, flag, 1)
    machine.hook(0x64D870, spot_test, 5)
    machine.hook(0x648AD0, spot_move, 3)

    events = []                                    # the hook closures append to this list
    run_count = 0
    for case in ordered_cases()[:count or None]:
        events.clear()
        script["room"] = ROOM_RET if case["room"] else 0
        answers = [0x11] * 10                      # nonzero low words: failed rounds
        if case["outcome"] == "immediate":
            answers[0] = 0                         # the zero low word ends the loop at once
        elif case["outcome"] == "third":
            answers[2] = 0
        script["answers"] = answers
        machine.w32(unit, case["type"])
        machine.w32(unit + 0x2C, path if case["path"] else 0)
        machine.w32(unit + 0x20, case["pair"][0])
        machine.w32(unit + 0x24, case["pair"][1])
        machine.w32(path + 0xC, X0)
        machine.w32(path + 0x10, Y0)
        seen = machine.call(0x5FD850, 0, 0, edx=unit, limit=400000)
        want_events, want_pair, want_positions, want_ret = model(case, unit, path)
        if list(events) != want_events:
            raise AssertionError(f"FUN_005fd850 {case}: events game.exe {list(events)}, model {want_events}")
        got_pair = (machine.r32(unit + 0x20), machine.r32(unit + 0x24))
        if got_pair != want_pair:
            raise AssertionError(f"FUN_005fd850 {case}: pair is {got_pair}, model {want_pair}")
        if want_positions is None or not case["path"]:
            # no stamp either way: null-path cases give the callee a null target it skips
            if (machine.r32(path + 0x10) & 0xFFFF, machine.r32(path + 0x12) & 0xFFFF) != (Y0 & 0xFFFF, 0):
                raise AssertionError(f"FUN_005fd850 {case}: the path words moved without a stamp")
        else:
            want_words = (want_positions[0] & 0xFFFF, want_positions[1] & 0xFFFF)
            got_words = (machine.r32(path + 0x10) & 0xFFFF, machine.r32(path + 0x12) & 0xFFFF)
            if got_words != want_words:
                raise AssertionError(f"FUN_005fd850 {case}: stamped words {got_words}, model {want_words}")
        if seen != want_ret:
            raise AssertionError(f"FUN_005fd850 {case}: returns {seen:#x}, model {want_ret:#x}")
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
    print(f"ok: {run(str(args.exe), args.count)} FUN_005fd850 cases")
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
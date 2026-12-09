# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0049fe60 (the scroll panel's message handler consumes the record, toggles UI 0x10 and frees its three D2D objects) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python scroll_message_toggle_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049fe60

`FUN_0049fe60` (0x49fe60..0x49fe8f, 50 bytes) takes one stack argument, a message record, and returns with `ret 4`:

    record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record)   ; handled first, then handed back
    FUN_00455f20(0x10, 2, 0)                                   ; UI 0x10 is the scroll (quests-act1.md:349)
    FUN_0049fe10()                                             ; releases DAT_0x7bf270, 0x7bf26c then 0x7bf274

The three globals hold D2D objects for the scroll's DC6 files (game_all.c: `DATA\GLOBAL\UI\MENU\scroin`, `scroin2` and
`scroin3`), which quests-act1.md:349 describes for that screen. The same `FUN_00455f20(0x10, 2, 0)` sits at the scroll's
open (`FUN_0049ff90`, called at 0x49ffa3) and at its close press (`FUN_0049fea0`, called at 0x49fed4), both documented in
quests-act1.md:349; this handler runs the same steps with the fields written before the notify.

`FUN_0049fe10` is small enough to run for real here: it calls `FUN_00478a00` on each of the three globals and zeroes it,
so the oracle watches that order and the zeroing rather than a trace of the release itself.

```sh
cd tools/emu
.venv/bin/python scroll_message_toggle_release.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x49FE60

NOTIFY = 0x420290             # receives the record pointer (depth 1)
UI_TOGGLE = 0x455F20          # ECX an id, EDX an action, one stack dword cleaned (depth 1)
D2D_OBJECT_FREE = 0x478A00    # ECX the object, nothing cleaned (depth 0)

SCROLL_ID = 0x10              # quests-act1.md:349; UI 0x10 is the scroll panel
TOGGLE_ACTION = 2             # the action both the open and the close press use

OBJECTS = (0x7BF270, 0x7BF26C, 0x7BF274)   # scroin, scroin2, scroin3; FUN_0049fe10 works in this order
HANDLE_VALUE = 0x3000_0000    # stand-ins for the three object pointers

FIELD_FLAG = 0x18             # set to 1 (handled)
FIELD_RESULT = 0x1C           # cleared here
OFFSET_IN_BLOCK = 16          # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                 # watched record size
SENTINEL = 0xFEE1_CEDE        # what each watched word holds before the call


class CaseFailure(Exception):
    pass


def want(live, mutation=None):
    """Which calls run in which order and what the globals hold afterwards."""
    if mutation == "fields_never_written":
        return {"trace": (), "flag": SENTINEL, "result": SENTINEL, "objects_after": {}}

    trace = []
    if not (mutation == "notify_dropped"):
        flag_seen = SENTINEL if mutation == "fields_written_late" else 1
        trace.append(("notify", OFFSET_IN_BLOCK, flag_seen))
    if not (mutation == "toggle_dropped"):
        if mutation == "toggle_id_low":
            ui = SCROLL_ID - 1
        elif mutation == "toggle_id_high":
            ui = SCROLL_ID + 1
        else:
            ui = SCROLL_ID
        action = 0 if mutation == "toggle_action_zero" else TOGGLE_ACTION
        trace.append(("toggle", ui, action))

    order = list(OBJECTS)
    if mutation == "release_order_swapped":
        order = [OBJECTS[1], OBJECTS[0], OBJECTS[2]]
    elif mutation == "release_first_only":
        order = order[:1]
    for obj in order:
        if live.get(obj, 0):
            trace.append(("free", live[obj]))

    after = {}
    for obj in OBJECTS:
        if not live.get(obj, 0):
            continue
        keep = mutation == "objects_not_cleared" or (mutation == "release_first_only" and obj != OBJECTS[0])
        after[obj] = HANDLE_VALUE + OBJECTS.index(obj) if keep else 0
    return {"trace": tuple(trace),
            "flag": SENTINEL if mutation in ("handled_write_dropped", "fields_never_written") else 1,
            "result": SENTINEL if mutation == "fields_never_written" else (1 if mutation == "result_stored_one" else 0),
            "objects_after": after}


def check_case(exe, live, mutation=None):
    machine = emu.Emu(exe)
    trace = []

    def on_notify(e):
        trace.append(("notify", e.arg(0) - block, e.r32(rec + FIELD_FLAG)))
        return 0

    def on_toggle(e):
        trace.append(("toggle", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_free(e):
        trace.append(("free", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    for obj, value in live.items():
        machine.w32(obj, value)
    block = machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
    rec = block + OFFSET_IN_BLOCK
    machine.mu.mem_write(block, SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4))
    for address, handler, depth in ((NOTIFY, on_notify, 1), (UI_TOGGLE, on_toggle, 1), (D2D_OBJECT_FREE, on_free, 0)):
        machine.hook(address, handler, depth)

    live_list = ", ".join(f"{o:#x}" for o in OBJECTS if live.get(o, 0)) or "none"
    label = f"live {live_list}"
    try:
        machine.call(FUNC, rec, limit=400)
    except emu.UcError as err:
        raise CaseFailure(f"{label}: faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: did not return")

    after = {obj: machine.r32(obj) for obj in OBJECTS if live.get(obj, 0)}
    got = {"trace": tuple(trace), "flag": machine.r32(rec + FIELD_FLAG),
           "result": machine.r32(rec + FIELD_RESULT), "objects_after": after}
    expected = want(live, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"{label}: " + "; ".join(problems))


def build_cases():
    """One case per non-empty subset of the three object globals."""
    cases = []
    for mask in range(1, 8):
        state = {}
        for slot, obj in enumerate(OBJECTS):
            if mask & (1 << slot):
                state[obj] = HANDLE_VALUE + slot
        cases.append(state)
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=7)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    cases = build_cases()[:args.count]
    for case in cases:
        check_case(exe, case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} scroll_message_toggle_release")

    if args.mutation_check:
        mutants = [
            ("mutant leaves the handled flag at its sentinel", "handled_write_dropped"),
            ("mutant stores 1 in the result field", "result_stored_one"),
            ("mutant writes the fields after the notify", "fields_written_late"),
            ("mutant writes neither field", "fields_never_written"),
            ("mutant drops the notify call", "notify_dropped"),
            ("mutant toggles one id below 0x10", "toggle_id_low"),
            ("mutant toggles one id above 0x10", "toggle_id_high"),
            ("mutant passes action 0", "toggle_action_zero"),
            ("mutant drops the toggle call", "toggle_dropped"),
            ("mutant releases the objects in another order", "release_order_swapped"),
            ("mutant releases only the first object", "release_first_only"),
            ("mutant leaves the three pointers in place", "objects_not_cleared"),
        ]
        for label, mutation in mutants:
            hit = False
            for case in build_cases():
                try:
                    check_case(exe, case, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    hit = True
                    break
            if not hit:
                raise SystemExit(f"{label} was not caught on any of the 7 sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()
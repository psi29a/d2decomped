# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004a17d0 (a press over the speech box is consumed on its own unit, any other goes to the skip handler) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python speech_box_press_or_skip.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a17d0

`FUN_004a17d0` (0x4a17d0..0x4a1864, 151 bytes) takes one stack argument, a message record, and returns with `ret 4`.
It is rows 1 and 2 of the table the speech box installs (codes 0x204 and 0x201, the two buttons' down messages), and
rows 3 and 4 of that same table point at `FUN_004a1770`, which this function tail-jumps to:

    DAT_0x7bf23f = 1
    if FUN_00467a10() != 0:                                  ; the unit latched under the cursor (cursor-units.md:3-4)
        if DAT_0x7bf20a == 0: goto skip
        u = d2d_client_unit_find(DAT_0x7bf202, 1)            ; frontier-ring.md:100 names FUN_00463990 that way
        if FUN_00467a10() == u: return                       ; nothing happens; DAT_0x7bf23f keeps its 1
        goto skip
    if FUN_00467a10() != 0: goto skip                        ; a second call, only reached when the first was null
    if DAT_0x7bf23a == 0: goto skip                          ; cmp byte [DAT_0x7bf23a], al with al = 0
    u = d2d_client_unit_find(DAT_0x7bf23b, 1)                ; the id hover_unit_set stored (frontier-ring.md:98)
    if u == 0: return
    if u != d2d_client_unit_find(DAT_0x7bf202, 1): return
    record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record) ; consume the press on that unit

`skip` lands in `FUN_004a1770`, which zeroes `DAT_0x7bf1fa`, reads the tick import and, when
`tick - DAT_0x7bf22c < 0x64`, marks the record handled, hands it back and clears `DAT_0x7bf23f`; otherwise it calls
`FUN_004a08c0` (the close dispatcher, ui-small-frontier.md:11) and marks the record handled only when that returns
non-zero. The record reaches both paths through the same `[ebp+0x8]`, since the tail jumps restore ESI/EBP first.

The oracle lets `FUN_004a1770` run for real with the tick import and the dispatcher hooked, so the debounce and the
dispatcher's answer are observed rather than assumed.

```sh
cd tools/emu
.venv/bin/python speech_box_press_or_skip.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A17D0

LATCHED_UNIT = 0x467A10       # no argument, plain ret (depth 0)
UNIT_FIND = 0x463990          # ECX an id, EDX a type (frontier-ring.md:100 calls it d2d_client_unit_find)
NOTIFY = 0x420290             # receives the record pointer (depth 1)
DISPATCH_CLOSE = 0x4A08C0     # FUN_004a08c0, the close dispatcher (no argument)

SKIP_HANDLER = 0x4A1770       # rows 3 and 4 of that table, and this function's tail target
ENTRY_FLAG = 0x7BF23F         # set to 1 on entry; FUN_004a1770 clears it on its fast branch
SPEECH_FIELD = 0x7BF1FA       # zeroed by FUN_004a1770 before it reads the tick
TICK_MARK = 0x7BF22C          # what FUN_004a1770 subtracts from the tick (npc-talk.md:143 calls it a step mark)
UNIT_UNDER_FLAG = 0x7BF20A    # whether DAT_0x7bf202 names a unit (npc-talk.md:147)
UNIT_UNDER_ID = 0x7BF202      # that unit's id, looked up with type 1
HOVER_FLAG = 0x7BF23A         # hover_unit_set's flag (frontier-ring.md:98)
HOVER_ID = 0x7BF23B           # the hovered unit's id, likewise
DEBOUNCE_MS = 0x64            # FUN_004a1770's window on the tick

FIELD_FLAG = 0x18             # the record's handled field
FIELD_RESULT = 0x1C           # its result field
OFFSET_IN_BLOCK = 16          # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                 # watched record size
SENTINEL = 0x4A17_D0DE        # what each watched word holds before the call
START_FLAG = 0x2A             # what DAT_0x7bf23f starts at, so an untouched read is visible
UNIT_A = 0x500000             # stand-in unit pointers, to tell two lookups apart
UNIT_B = 0x501234


class CaseFailure(Exception):
    pass


def want(case, mutation=None):
    """The calls in order and the three globals after it."""
    latched = case["latched"]
    hover_flag = case["hover_flag"]
    flag_on = case["unit_under_flag"]
    first_null = not latched[0]

    def find(unit_id, unit_type):
        return case.get("find", {}).get((unit_id & 0x7F, unit_type), 0)

    def lookup():
        return latched[min(1, len(latched) - 1)]

    outcome = None
    finds = []          # the lookups this path actually performs, in order
    entry_flag_after = 1 if mutation != "entry_flag_not_set" else START_FLAG

    def find_and_trace(unit_id, unit_type):
        finds.append(("find", unit_id & 0x7F, unit_type))
        return find(unit_id, unit_type)

    if first_null:
        if lookup():
            outcome = "skip"
        elif not hover_flag and mutation != "hover_flag_check_dropped":
            outcome = "skip"
        else:
            hovered = find_and_trace(case["hover_id"] if mutation != "hover_id_from_wrong_global"
                                     else case["unit_under_id"],
                                     2 if mutation == "find_type_two" else 1)
            if not hovered:
                outcome = None
            elif hovered != find_and_trace(case["unit_under_id"], 1):
                outcome = None if mutation != "equality_inverted" else "consume"
            else:
                outcome = "consume"
    else:
        if not flag_on:
            outcome = "skip"
        else:
            unit = find_and_trace(case["unit_under_id"], 1)
            outcome = "return" if lookup() == unit else "skip"

    trace = tuple(finds)

    speech_field = SENTINEL
    notified = False

    slow = False
    if outcome == "skip":
        speech_field = 0                      # FUN_004a1770 zeroes it before it reads the tick
        age = case["tick"] - case["last_tick"]
        if age < DEBOUNCE_MS + (1 if mutation == "debounce_wide" else 0):
            notified = True                   # inside the window: handled, and the entry flag drops to 0
            entry_flag_after = 0 if mutation != "fast_branch_keeps_flag" else entry_flag_after
        elif age >= DEBOUNCE_MS:
            slow = True                       # outside it: the close dispatcher decides whether it notifies
            notified = mutation == "dispatcher_result_ignored" or bool(case["dispatcher_value"])
    elif outcome == "consume":
        notified = True

    if notified and mutation in ("notify_dropped", "fields_never_written"):
        notified = False

    flag = 1 if notified else SENTINEL        # every path that notifies writes both fields first
    result = 0 if notified else SENTINEL
    steps = list(trace)
    if slow:
        steps.append(("dispatcher",))
    if notified:
        steps.append(("notify", OFFSET_IN_BLOCK))
    return {"trace": tuple(steps), "entry_flag": entry_flag_after, "speech_field": speech_field,
            "flag": flag, "result": result}


def check_case(exe, case, mutation=None):
    machine = emu.Emu(exe)
    trace = []
    state = {"find_calls": 0}

    def on_latched(e):
        index = min(state["find_calls"], len(case["latched"]) - 1)
        value = case["latched"][index]
        state["find_calls"] += 1
        return value

    def on_find(e):
        unit_id = e.mu.reg_read(UC_X86_REG_ECX)
        unit_type = e.mu.reg_read(UC_X86_REG_EDX)
        trace.append(("find", unit_id & 0x7F, unit_type))
        return case.get("find", {}).get((unit_id & 0x7F, unit_type), 0)

    def on_notify(e):
        trace.append(("notify", e.arg(0) - block))
        return 0

    def on_dispatcher(e):
        trace.append(("dispatcher",))
        return case["dispatcher_value"]

    machine.w32(ENTRY_FLAG, START_FLAG)
    machine.w32(SPEECH_FIELD, SENTINEL)
    machine.w32(TICK_MARK, case["last_tick"])
    machine.w32(UNIT_UNDER_FLAG, case["unit_under_flag"])
    machine.w32(UNIT_UNDER_ID, case["unit_under_id"])
    machine.w32(HOVER_FLAG, case["hover_flag"])
    machine.w32(HOVER_ID, case["hover_id"])
    block = machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
    rec = block + OFFSET_IN_BLOCK
    machine.mu.mem_write(block, SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4))
    for address, handler, depth in ((LATCHED_UNIT, on_latched, 0), (UNIT_FIND, on_find, 0),
                                    (NOTIFY, on_notify, 1), (DISPATCH_CLOSE, on_dispatcher, 0)):
        machine.hook(address, handler, depth)

    label = f"latched {tuple(case['latched'])} hover flag {case['hover_flag']} unit-under flag {case['unit_under_flag']}"
    try:
        machine.call(FUNC, rec, limit=800)
    except emu.UcError as err:
        raise CaseFailure(f"{label}: faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: did not return")

    got = {"trace": tuple(trace), "entry_flag": machine.r32(ENTRY_FLAG), "speech_field": machine.r32(SPEECH_FIELD),
           "flag": machine.r32(rec + FIELD_FLAG), "result": machine.r32(rec + FIELD_RESULT)}
    expected = want(case, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"{label}: " + "; ".join(problems))


def build_cases():
    """Latched-unit shapes, the hover pair on and off, and two tick distances around the 0x64 window."""
    cases = []
    for index, latched in enumerate(((UNIT_A,), (0,), (0, UNIT_B), (UNIT_A, UNIT_A))):
        for hover_flag in (1, 0):
            for flag_on in (1, 0):
                for age in (40, 100):
                    cases.append({"latched": latched, "hover_flag": hover_flag, "unit_under_flag": flag_on,
                                  "hover_id": 0x31, "unit_under_id": 0x52,
                                  "find": {(0x31 & 0x7F, 1): UNIT_B if hover_flag else 0, (0x52 & 0x7F, 1): UNIT_A},
                                  "tick": age, "last_tick": 0,
                                  "dispatcher_value": index % 2})          # both answers appear in the sweep
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=8)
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

    saved = emu.Emu.w_GetTickCount
    fixed = build_cases()                 # every latched shape, hover state and tick distance, at any --count
    cases = [fixed[i % len(fixed)] for i in range(max(args.count, len(fixed)))]
    try:
        for case in cases:
            tick_value = case["tick"]
            emu.Emu.w_GetTickCount = lambda _emu, value=tick_value: (value, 0)
            check_case(exe, case)
        print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} speech_box_press_or_skip")

        if args.mutation_check:
            mutants = [
                ("mutant does not set the entry flag", "entry_flag_not_set"),
                ("mutant drops the hover flag check", "hover_flag_check_dropped"),
                ("mutant takes the hovered id from the other global", "hover_id_from_wrong_global"),
                ("mutant looks the hovered id up with type 2", "find_type_two"),
                ("mutant flips the comparison on the two lookups", "equality_inverted"),
                ("mutant widens the debounce by one millisecond", "debounce_wide"),
                ("mutant keeps the entry flag on the fast branch", "fast_branch_keeps_flag"),
                ("mutant notifies whatever the dispatcher answers", "dispatcher_result_ignored"),
                ("mutant drops the notify of the consume path", "notify_dropped"),
                ("mutant writes neither record field", "fields_never_written"),
            ]
            for label, mutation in mutants:
                hit = False
                for case in build_cases():
                    tick_value = case["tick"]
                    emu.Emu.w_GetTickCount = lambda _emu, value=tick_value: (value, 0)
                    try:
                        check_case(exe, case, mutation=mutation)
                    except CaseFailure as err:
                        print(f"{label}: caught - {err}")
                        hit = True
                        break
                if not hit:
                    raise SystemExit(f"{label} was not caught on any sweep case")
            print("mutants ok")
    finally:
        emu.Emu.w_GetTickCount = saved


if __name__ == "__main__":
    main()

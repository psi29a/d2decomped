# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049da10 (the right-button release over the NPC speech box only marks the record handled) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python speech_right_release_handled.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049da10

`FUN_0049da10` (0x49da10..0x49da2b, 30 bytes) takes one stack argument, a message record, and returns with `ret 4`.
It reads nothing out of that record apart from the two fields it writes:

    record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record)

The message number and wParam never reach a comparison, so this handler absorbs whatever arrived and hands it back
unmarked. Its row in the table that carries it is `{kind 0, code 0x205, handler}` — d2win-messages.md's rows 3-6 put
0x204 and 0x205 on the right button's down and up, and npc-talk.md:190 records that a click or Esc skips the speech;
the press side is `FUN_004a17d0`, which does the work.

```sh
cd tools/emu
.venv/bin/python speech_right_release_handled.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x49DA10

NOTIFY = 0x420290             # receives the record pointer (depth 1)

MESSAGE_FIELD = 0x4           # the record's message number; never read here
WPARAM_FIELD = 0x8            # its wParam, likewise
X_WORD = 0xC                   # the cursor x word of a mouse record
Y_WORD = 0xE                   # and y
FIELD_FLAG = 0x18             # set to 1 (handled)
FIELD_RESULT = 0x1C           # cleared here
OFFSET_IN_BLOCK = 16          # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                 # watched record size
SENTINEL = 0xDABE_EF00        # what each watched word holds before the call


class CaseFailure(Exception):
    pass


def want(message, wparam, x, y, mutation=None):
    """The one call that runs, the fields it sees at that point and the record's after-state."""
    if mutation == "right_release_only" and message != 0x205:
        return {"trace": (), "flag": SENTINEL, "result": SENTINEL}

    trace = []
    if not (mutation == "notify_dropped"):
        flag_seen = SENTINEL if mutation in ("writes_after_notify", "fields_never_written") else 1
        trace.append(("notify", OFFSET_IN_BLOCK, flag_seen))

    if mutation == "field_offsets_swapped":
        return {"trace": tuple(trace), "flag": 0, "result": 1}
    flag = SENTINEL if mutation in ("handled_write_dropped", "fields_never_written") else 1
    result = SENTINEL if mutation == "fields_never_written" else (1 if mutation == "result_stored_one" else 0)
    return {"trace": tuple(trace), "flag": flag, "result": result}


def check_case(exe, message, wparam, x, y, mutation=None):
    machine = emu.Emu(exe)
    trace = []

    def on_notify(e):
        trace.append(("notify", e.arg(0) - block, e.r32(rec + FIELD_FLAG)))
        return 0

    block = machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
    rec = block + OFFSET_IN_BLOCK
    machine.mu.mem_write(block, SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4))
    machine.mu.mem_write(rec + MESSAGE_FIELD, message.to_bytes(4, "little"))
    machine.mu.mem_write(rec + WPARAM_FIELD, wparam.to_bytes(4, "little"))
    machine.mu.mem_write(rec + X_WORD, x.to_bytes(2, "little"))
    machine.mu.mem_write(rec + Y_WORD, y.to_bytes(2, "little"))
    machine.hook(NOTIFY, on_notify, 1)

    label = f"message {message:#x} wParam {wparam:#x} cursor ({x}, {y})"
    try:
        machine.call(FUNC, rec, limit=200)
    except emu.UcError as err:
        raise CaseFailure(f"{label}: faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: did not return")

    got = {"trace": tuple(trace), "flag": machine.r32(rec + FIELD_FLAG), "result": machine.r32(rec + FIELD_RESULT)}
    expected = want(message, wparam, x, y, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"{label}: " + "; ".join(problems))


def build_sweep(count):
    """The two fields this function writes, plus the words a mouse record carries."""
    messages = (0x205, 0x201, 0x1B, 0)
    wparams = (9, 0x73, 0xFFFF_FFFF)
    points = ((0, 0), (0x145 // 2, 12), (0xFFFF, 0xFFFE))
    cases = [(message, wparam, x, y) for message in messages for wparam in wparams for x, y in points]
    return cases[:count], cases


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

    cases, sweep = build_sweep(args.count)
    for case in cases:
        check_case(exe, *case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} speech_right_release_handled")

    if args.mutation_check:
        mutants = [
            ("mutant drops the notify call", "notify_dropped"),
            ("mutant leaves the handled flag at its sentinel", "handled_write_dropped"),
            ("mutant stores 1 in the result field", "result_stored_one"),
            ("mutant writes the fields after the notify", "writes_after_notify"),
            ("mutant writes neither field", "fields_never_written"),
            ("mutant swaps the two fields' values", "field_offsets_swapped"),
            ("mutant acts on right-button up only", "right_release_only"),
        ]
        for label, mutation in mutants:
            hit = False
            for case in sweep:
                try:
                    check_case(exe, *case, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    hit = True
                    break
            if not hit:
                raise SystemExit(f"{label} was not caught on any of the {len(sweep)} sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()
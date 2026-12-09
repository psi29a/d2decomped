# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00489d70 (a key-down record runs the panel routine unless it is a repeat) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python key_down_ui_action.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00489d70

`FUN_00489d70` (0x489d70..0x489d9b) takes one stack argument, a message record, and returns with `ret 4`:

    if (record[0xc] & 0x40000000) == 0:      ; bit 30 is the key's auto-repeat bit (controls.md:196)
        FUN_00468f00()                       ; the argumentless panel routine, unnamed (panel-key-nonrepeat-action.md)
    record[0x18] = 1; record[0x1c] = 0
    FUN_00420290(record)                     ; marks the message handled and hands it on

The two field writes and the notify run whatever bit 30 holds, so a repeat still comes back handled with a zero
result — the same pair `mark_record_handled` (`FUN_00488df0`) writes. `panel_key_nonrepeat_action`
(`FUN_00488ec0`) tests the same bit but adds a panel-mode gate in front of it, and leaves the result field at 1
where this one clears it.

```sh
cd tools/emu
.venv/bin/python key_down_ui_action.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x489D70

CALLEE = 0x468F00                # argumentless panel routine; the caller pops nothing for it
NOTIFY = 0x420290                # receives the record pointer afterwards
REPEAT_BIT = 0x4000_0000         # bit 30 of the record's +0xc dword

FIELD_FLAG = 0x18                # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C              # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16             # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                    # watched record size
REPEAT_WORD = 0xC                # the word whose bit 30 is tested, before that offset
SENTINEL = 0xDEADBEEF            # what each watched word holds before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(CALLEE, self.on_callee, 0)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_callee(self, e):
        self.trace.append(("panel_routine",))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def run(self, repeat_word):
        mu = self.machine.mu
        self.trace = []
        fill = SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4)
        mu.mem_write(self.block, fill)
        self.machine.w32(self.rec + REPEAT_WORD, repeat_word & 0xFFFFFFFF)
        try:
            self.machine.call(FUNC, self.rec, limit=400)
        except emu.UcError as err:
            raise CaseFailure(f"repeat word {repeat_word:#x}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"repeat word {repeat_word:#x}: did not return")
        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "result": self.machine.r32(self.rec + FIELD_RESULT),
        }


def expected(repeat_word, mutation=None):
    """Handled on this record either way; the panel routine only when bit 30 is clear."""
    repeat = bool(repeat_word & REPEAT_BIT)

    trace = [("panel_routine",)] if not repeat or mutation == "repeat_test_dropped" else []
    if mutation != "notify_dropped":
        trace.append(("notify", OFFSET_IN_BLOCK))

    flag = SENTINEL if mutation == "handled_write_dropped" else 1
    result = 1 if mutation == "result_stored_one" else 0
    return {"trace": tuple(trace), "flag": flag, "result": result}


def check_case(rig, repeat_word, mutation=None):
    got = rig.run(repeat_word)
    want = expected(repeat_word, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"repeat word {repeat_word:#x}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=16)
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

    rig = Rig(str(exe))
    words = [0x0, REPEAT_BIT, 0x1 | REPEAT_BIT, SENTINEL & ~REPEAT_BIT, (SENTINEL & ~REPEAT_BIT) | 0x2]
    cases = words * max(1, args.count // len(words))
    for word in cases:
        check_case(rig, word)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} key_down_ui_action")

    if args.mutation_check:
        mutants = [
            ("runs the panel routine on a repeat too", "repeat_test_dropped", REPEAT_BIT),
            ("leaves the handled flag at its sentinel", "handled_write_dropped", 0x0),
            ("stores 1 in the result field", "result_stored_one", 0x0),
            ("drops the notify call", "notify_dropped", 0x0),
        ]
        for name, mutation, word in mutants:
            try:
                check_case(rig, word, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on repeat word {word:#x}")
        print("mutants ok")


if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 1 of the object dispatch table: FUN_004bdb90, a bare `mov al, 1`.

Run: cd tools/emu && .venv/bin/python clientfn_answer_one.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bdb90

`FUN_004bdb90` (3 bytes, 0x4bdb90..0x4bdb92) is the ClientFn 1 entry of the
19-slot table at `0x7277f0` (function-ids.md, objects.md "ClientFn").

    004bdb90  MOV AL,0x1
    004bdb92  RET

It reads no field of the object in `ECX`, calls nothing and writes no
memory: the answer is 1 and nothing else changes. The oracle runs the body
over objects whose fields all differ from the defaults, so it compares the
answer in `AL`, the captured fields and the call log; a read that leaves all
three unchanged would not show, and a write outside the captured fields
would not either. The mutants answer 0, answer 2 and touch `+0x10`, each of
which a case catches.
Checks game.exe only.
"""
import argparse
import hashlib
import os
from pathlib import Path

import _clientfn_rig as rig

FUNC = 0x4BDB90
NAME = "clientfn_answer_one"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("answers_zero", "answers_two", "answers_word")


class Model(rig.Model):
    """Answer 1; mutate to answer 0, answer 2 or to stamp the state word."""

    defect = None

    def body(self, case):
        if self.defect == "answers_zero":
            return 0
        if self.defect == "answers_two":
            return 2
        if self.defect == "answers_word":
            self.state = 1
        return 1


def mutate(model, name, on):
    model.defect = name if on else None


def cases(count):
    """Objects that differ in every field the handler could reach."""
    fixed = [
        rig.Case(label="zeroed object"),
        rig.Case(label="busy object", state=3, seed=(0xDEADBEEF, 0x12345678), oneshot=0,
                 deadline=0x7FFFFFFF, compare=0x8984, handle=0x6000, free_ptr=0x2C2C,
                 record={0x129: 0x11, 0x12A: 0x22, 0x12E: 0x33}, time=123456),
    ]
    for index in range(max(0, count - len(fixed))):
        fixed.append(rig.Case(label=f"random {index}", state=index % 5,
                              seed=((index * 0x9E3779B1) & 0xFFFFFFFF, (index * 0x85EBCA77) & 0xFFFFFFFF),
                              oneshot=index & 1, deadline=index * 0x111, compare=index,
                              handle=0x4000 + index, free_ptr=index * 4,
                              record={0x129: index & 0xFF, 0x12A: (index * 3) & 0xFF,
                                      0x12E: (index * 5) & 0xFF}, time=1000 + index))
    return fixed


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    emu_obj = rig.emu.Emu(exe=exe)
    model = Model()
    all_cases = cases(options.count)
    message = rig.check(emu_obj, FUNC, model, all_cases)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {len(all_cases)} cases for FUN_{FUNC:08x} {NAME}")
    if options.mutation_check:
        uncaught = []
        for name in MUTATIONS:
            defect = Model()
            defect.defect = name
            if not rig.check(emu_obj, FUNC, defect, all_cases):
                uncaught.append(name)
            else:
                print(f"caught FUN_{FUNC:08x}.{name}")
        if uncaught:
            raise SystemExit(f"MUTATION NOT CAUGHT: {', '.join(uncaught)}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()

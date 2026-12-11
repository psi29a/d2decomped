# SPDX-License-Identifier: GPL-3.0-or-later
"""The realm_count getter of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python realm_count.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00430b40

`FUN_00430b40` (6 bytes, 0x00430b40..0x00430b45, no callees) loads the global
`0x77998c` into `EAX` and returns:

    00430b40  MOV EAX,[0x77998c]   ; a18c997700
    00430b45  RET                    ; c3

`XrefsTo 0x00430b40` lists 8 direct calls in the image: `0x437a00`, `0x437a23`, `0x437cc0`, `0x43a2cc`, `0x43a3e5`, `0x43a8f0`, `0x43b0c5`, `0x43b38e`. What the
word holds is not established from the image, so the oracle claims the load and
nothing about its meaning.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x77998c` (the word and its
neighbours), the 0x40 bytes below and at the entry `ESP` (the return word and
the caller's words, untouched), the seven registers after the return and a heap
buffer the function must not touch. `EAX` is the answer; the other six registers
keep what came in.

The fixed cases walk twelve values (0, 1, -1, the word edges, the float patterns
1.0 and 2.0 and mixed byte patterns), each pre-loaded into the global with its
own registers and seed; the random cases draw any dword. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only: d2d has no counterpart of this getter (not compared).
"""
from _getter_rig import main

FUNC = 0x00430b40
NAME = "realm_count"
WORD = 0x77998c

if __name__ == "__main__":
    main(FUNC, NAME, WORD, bytes.fromhex("a18c997700c3"))

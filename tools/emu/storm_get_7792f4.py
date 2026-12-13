# SPDX-License-Identifier: GPL-3.0-or-later
"""The storm_get_7792f4 getter of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python storm_get_7792f4.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00420310

`FUN_00420310` (6 bytes, 0x00420310..0x00420315, no callees) loads the global
`0x7792f4` into `EAX` and returns:

    00420310  MOV EAX,[0x7792f4]   ; a1f4927700
    00420315  RET                    ; c3

`XrefsTo 0x00420310` lists 1 direct call in the image: `0x41cee2`. What the
word holds is not established from the image, so the oracle claims the load and
nothing about its meaning.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x7792f4` (the word and its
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

FUNC = 0x00420310
NAME = "storm_get_7792f4"
WORD = 0x7792f4

if __name__ == "__main__":
    main(FUNC, NAME, WORD, bytes.fromhex("a1f4927700c3"))

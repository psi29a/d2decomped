# SPDX-License-Identifier: GPL-3.0-or-later
"""The renderer_mode getter of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python renderer_mode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f5140

`FUN_004f5140` (6 bytes, 0x004f5140..0x004f5145, no callees) loads the global
`0x7c8cb0` into `EAX` and returns:

    004f5140  MOV EAX,[0x7c8cb0]   ; a1b08c7c00
    004f5145  RET                    ; c3

`XrefsTo 0x004f5140` lists 10 direct calls in the image: `0x45b8b0`, `0x472fb7`, `0x477a8c`, `0x47d2f7`, `0x497043`, `0x497094`, `0x4971b8`, `0x4971e9`, `0x499453`, `0x501e0b`. What the
word holds is not established from the image, so the oracle claims the load and
nothing about its meaning.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x7c8cb0` (the word and its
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

FUNC = 0x004f5140
NAME = "renderer_mode"
WORD = 0x7c8cb0

if __name__ == "__main__":
    main(FUNC, NAME, WORD, bytes.fromhex("a1b08c7c00c3"))

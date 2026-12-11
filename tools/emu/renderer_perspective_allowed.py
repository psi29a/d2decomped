# SPDX-License-Identifier: GPL-3.0-or-later
"""The renderer_perspective_allowed getter of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python renderer_perspective_allowed.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f5170

`FUN_004f5170` (6 bytes, 0x004f5170..0x004f5175, no callees) loads the global
`0x72da4c` into `EAX` and returns:

    004f5170  MOV EAX,[0x72da4c]   ; a14cda7200
    004f5175  RET                    ; c3

`XrefsTo 0x004f5170` lists 3 direct calls in the image: `0x470f6d`, `0x471678`, `0x47d199`. What the
word holds is not established from the image, so the oracle claims the load and
nothing about its meaning.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x72da4c` (the word and its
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

FUNC = 0x004f5170
NAME = "renderer_perspective_allowed"
WORD = 0x72da4c

if __name__ == "__main__":
    main(FUNC, NAME, WORD, bytes.fromhex("a14cda7200c3"))

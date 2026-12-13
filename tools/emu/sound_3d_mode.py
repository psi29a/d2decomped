# SPDX-License-Identifier: GPL-3.0-or-later
"""The sound_3d_mode getter of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python sound_3d_mode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00513b90

`FUN_00513b90` (6 bytes, 0x00513b90..0x00513b95, no callees) loads the global
`0x881774` into `EAX` and returns:

    00513b90  MOV EAX,[0x881774]   ; a174178800
    00513b95  RET                    ; c3

`XrefsTo 0x00513b90` lists 4 direct calls in the image: `0x5154b3`, `0x5157e8`, `0x515ac5`, `0x515b82`. What the
word holds is not established from the image, so the oracle claims the load and
nothing about its meaning.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x881774` (the word and its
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

FUNC = 0x00513b90
NAME = "sound_3d_mode"
WORD = 0x881774

if __name__ == "__main__":
    main(FUNC, NAME, WORD, bytes.fromhex("a174178800c3"))

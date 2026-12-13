# SPDX-License-Identifier: GPL-3.0-or-later
"""The launch_expansion getter of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python launch_expansion.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00513ae0

`FUN_00513ae0` (6 bytes, 0x00513ae0..0x00513ae5, no callees) loads the global
`0x881790` into `EAX` and returns:

    00513ae0  MOV EAX,[0x881790]   ; a190178800
    00513ae5  RET                    ; c3

`XrefsTo 0x00513ae0` lists 3 direct calls in the image: `0x514723`, `0x514885`, `0x514ace`. What the
word holds is not established from the image, so the oracle claims the load and
nothing about its meaning.

No callee runs and the function touches no stack beyond its own `RET`: the
observables of a case are the 32 bytes around `0x881790` (the word and its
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

FUNC = 0x00513ae0
NAME = "launch_expansion"
WORD = 0x881790

if __name__ == "__main__":
    main(FUNC, NAME, WORD, bytes.fromhex("a190178800c3"))

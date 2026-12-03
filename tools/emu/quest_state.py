# SPDX-License-Identifier: GPL-3.0-or-later
"""A quest record's state write, as the oracle: FUN_00544350.

    uv run python quest_state.py > ../../tests/quest_state_cases.inc

Every quest record moves its state (+0xc) through FUN_00544350 (ECX the
record, EDX the state, then the source file and line pushed: ret 8). Run
for real, wsprintfA included, on a record of 0x100 marker bytes: only +0xc
changes, to EDX's low byte (`mov byte ptr [esi + 0xc], dl` at 0x544373),
whatever EDX holds. Its "changing state to %d" chat goes out (FUN_0054a930,
hooked here) only when 0x8846dc is nonzero; nothing in game.exe writes it,
so the oracle sets it once to show the branch, then puts it back. The
values: every byte, then 2000 random 32-bit words from a fixed seed. Prints
one `{state passed, byte kept}` line each, the file d2d's test reads.
"""
import random

import emu

FUNCTION = 0x544350
DEBUG_FLAG = 0x8846DC
RECORD_SIZE = 0x100


def run(e, record, value):
    e.mu.mem_write(record, bytes((0xA5,)) * RECORD_SIZE)
    e.call(FUNCTION, 0x6E1BE4, 0x123, ecx=record, edx=value)
    after = e.read(record, RECORD_SIZE)
    changed = [offset for offset in range(RECORD_SIZE) if after[offset] != 0xA5 and offset != 0xC]
    if changed:
        raise SystemExit(f"quest_state: {value:#x} changed offsets {changed}")
    return after[0xC]


def main():
    e = emu.Emu()
    assert e.read(0x544373, 3) == bytes((0x88, 0x56, 0x0C)), "no mov [esi + 0xc], dl"
    assert e.r32(DEBUG_FLAG) == 0, "the debug flag starts set"
    record = e.alloc(RECORD_SIZE)
    said = []

    def chat(h):
        said.append(h.cstr(h.mu.reg_read(emu.UC_X86_REG_EDX)))
        return 0

    e.hook(0x54A930, chat, 1)
    run(e, record, 3)
    assert not said, "the chat went out with the flag clear"
    e.w32(DEBUG_FLAG, 1)
    run(e, record, 3)
    e.w32(DEBUG_FLAG, 0)
    assert said == ["changing state to 3\n"], said
    rng = random.Random(0x544350)
    values = list(range(256)) + [rng.getrandbits(32) for _ in range(2000)]
    print("// tools/emu/quest_state.py: {state passed (EDX), the record's +0xc byte after FUN_00544350}")
    for value in values:
        print(f"{{{value:#x}u, {run(e, record, value)}}},")


if __name__ == "__main__":
    main()

# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004117d0 of game.exe 1.14d, which releases the Storm block lock an index
cell names and marks the cell released, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python storm_block_lock_release.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004117d0

`FUN_004117d0` is 31 bytes. `DumpBytes 0x4117d0 0x4117f0 16` on 2026-12-10:

    004117d0: 8b 06 83 f8 ff 74 17 8d 04 40 8d 0c c5 c0 6c 77 00 51 ff 15 14 c2
    004117e6: 6c 00 c7 06 ff ff ff ff c3 cc

    004117d0  MOV EAX,dword ptr [ESI]
    004117d2  CMP EAX,-0x1
    004117d5  JZ 0x004117ee
    004117d7  LEA EAX,[EAX + EAX*0x2]              ; index * 3
    004117da  LEA ECX,[EAX*0x8 + 0x776cc0]         ; the lock of that index
    004117e1  PUSH ECX
    004117e2  CALL dword ptr [0x006cc214]          ; LeaveCriticalSection
    004117e8  MOV dword ptr [ESI],0xffffffff
    004117ee  RET

So `ESI` points at a cell holding a block index, or `-1` for "nothing held".
Anything else names the lock `0x776cc0 + index * 0x18`, which is released and
the cell then set to `-1`. `0x776cc0 + index * 0x18` is the same expression
`FUN_00411710` (`storm_handle_lock`, names.tsv) enters: `Disasm 0x411710
0x411740 16` on 2026-12-10 shows it taking the block base from
`(handle->+4 as a word) << 16`, reading the index at `base + 8`, entering that
lock, storing the index through its stack word and returning the base.
`XrefsTo 0x4117d0` on 2026-12-10 lists one call, `0041339f` in `FUN_00413310`.

Neither `EAX` nor `ECX` is put back: at the return `EAX` holds `index * 3` and
`ECX` the lock address. On the `-1` path neither instruction runs, so `EAX`
still holds `-1` and `ECX` is what it came in as.

The import stand-in hands a known value back, so `EAX` at the return shows the
call happened; the record carries `EAX` as the thunk left it going in.

Observables: the record of the hooked import, the answer, the registers at the
return, the 0x10 bytes at the cell and the stack windows under and above the
entry `ESP`. `--mutation-check` plants one defect at a time in the model: the
test and the address (`cell_read_offset`, `released_test_ignored`,
`scale_is_eight`, `scale_is_three`, `table_offset_wrong`), the record
(`event_not_recorded`, `event_esp_delta_zero`, `event_return_word_zero`), the
answer and the registers (`ecx_is_incoming`, `esi_clobbered`,
`edx_clobbered`, `ebx_clobbered`, `edi_clobbered`, `ebp_is_zero`), memory it
would write (`cell_not_reset`, `cell_window_written`, `below_written`,
`above_written`, `pushed_word_missing`) and an `ESP` off by four or by eight.

`d2d` has no counterpart of this release (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004117D0
NAME = "storm_block_lock_release"
SLOT = "LeaveCriticalSection"
TABLE = 0x00776CC0                          # the block locks, 0x18 bytes each
STRIDE = 0x18
RELEASED = 0xFFFFFFFF                       # the cell value meaning "nothing held"
SENTINEL = 0x5EED0000                       # the EAX the stub hands back
RETURN_SITE = 0x004117E8                    # the word the CALL pushes
CELL = emu.HEAP + 0x9000                    # where the index cell lives
STOCK = ((FUNC, "8b0683f8ff74178d04408d0cc5c06c770051ff1514c26c00"
                 "c706ffffffffc3", "body"),
         (FUNC + 31, "cc", "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
CELL_WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                     # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4
EVENT_DELTA = -8                            # the argument, then the word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed, index):
    """The registers the thunk is entered with; ESI is the cell and the rest one
    distinct value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": CELL, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low, "index": index}


def memory_of(seed):
    """The 0x10 bytes at the cell as they go in."""
    return pattern(CELL_WINDOW, seed)


def lock_of(index, mutation):
    """The lock address the cell names."""
    if mutation == "scale_is_eight":
        return (TABLE + index * 8) & M32
    if mutation == "scale_is_three":
        return (TABLE + index * 3) & M32
    if mutation == "table_offset_wrong":
        return (TABLE + STRIDE + index * STRIDE) & M32
    return (TABLE + index * STRIDE) & M32


def runs(index, mutation):
    """Whether the lock is released: the cell holds something other than -1."""
    if mutation == "released_test_ignored":
        return True
    return index != RELEASED


def cell_read(index, mutation):
    """The offset the model reads the cell from."""
    return 4 if mutation == "cell_read_offset" else 0


def fixed_cases():
    """(seed, index): five entry states, the last two with the cell released."""
    return ((0, 0x0000), (1, 0x0001), (2, 0x007B), (3, RELEASED), (4, 0xDEADBEEF))


def random_case(rng):
    """A seed and an index of its own."""
    return (rng.getrandbits(24), rng.getrandbits(32))


def event_of(lock, held, mutation):
    """The record of the hooked import, from the case inputs alone."""
    site, delta = RETURN_SITE, EVENT_DELTA
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    entered = held if mutation == "eax_is_index" else (held * 3) & M32
    if mutation == "eax_not_recorded":
        entered = 0
    return (SLOT, lock, delta, site, entered)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    release the lock the cell names unless the cell reads -1, then set it."""
    (seed, index) = case
    incoming = incoming_of(seed, index)
    block = bytearray(memory_of(seed))
    block[0:4] = dword(index)
    held = int.from_bytes(bytes(block)[cell_read(index, mutation):][:4], "little")
    registers = {name: incoming[name] for name in REGISTERS}
    called = runs(held, mutation)
    lock = lock_of(held, mutation)
    registers["eax"] = SENTINEL if called else RELEASED
    if mutation == "ecx_is_incoming" or not called:
        registers["ecx"] = incoming["ecx"]
    else:
        registers["ecx"] = lock
    for name, mutation_name in (("esi", "esi_clobbered"), ("edx", "edx_clobbered"),
                                ("ebx", "ebx_clobbered"), ("edi", "edi_clobbered"),
                                ("ebp", "ebp_is_zero")):
        if mutation == mutation_name:
            registers[name] = 0
    events = ()
    if called and mutation != "event_not_recorded":
        events = (event_of(lock, held, mutation),)
    cell = bytearray(memory_of(seed))
    cell[0:4] = dword(RELEASED)
    if mutation == "cell_not_reset":
        cell = bytearray(memory_of(seed))
    if mutation == "cell_window_written":
        cell = bytearray(pattern(CELL_WINDOW, seed))
    cell = bytes(cell)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if called:
        below[24:28] = dword(RETURN_SITE)
        below[28:32] = dword(lock)
        if mutation == "pushed_word_missing":
            below[28:32] = dword(0)
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP - 4
    return {"event": events, "esp": esp, "cell": cell, "below": below,
            "above": above, **registers}


OBSERVABLES = ("event", "esp", "cell", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("cell_read_offset", "released_test_ignored", "scale_is_eight",
             "scale_is_three", "table_offset_wrong", "event_not_recorded",
             "event_esp_delta_zero", "event_return_word_zero", "eax_is_index",
             "eax_not_recorded", "ecx_is_incoming", "esi_clobbered",
             "edx_clobbered", "ebx_clobbered",
             "edi_clobbered", "ebp_is_zero", "cell_not_reset",
             "cell_window_written", "below_written", "above_written",
             "pushed_word_missing", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "cell"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the section import replaced; each case refills the
    windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        for slot, (name, _) in list(machine.slots.items()):
            if name == SLOT:
                machine.slots[slot] = (name, self.on_leave)
        self.events = ()

    def on_leave(self, machine):
        """The section stand-in: record the lock it is handed."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((SLOT, machine.arg(0), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_EAX)),)
        return SENTINEL, 1

    def run(self, case):
        """(seed, index): run the thunk and read back what it left."""
        (seed, index) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed, index)
        self.events = ()
        block = bytearray(memory_of(seed))
        block[0:4] = dword(index)
        mu.mem_write(CELL, bytes(block))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "cell": bytes(mu.mem_read(CELL, CELL_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006be300 of game.exe 1.14d, a bare return, against a model written from
its disassembly.

Run: cd tools/emu && .venv/bin/python qs_stub_6be300.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006be300

`FUN_006be300` is one byte. `DumpBytes 0x6be2f0 0x6be310 32` on 2026-12-09:

    006be300: c3 cc cc cc cc cc cc cc cc cc cc cc cc cc cc cc   | the body and the filler

so the body is the single `RET` and the fifteen `cc` bytes after it are the
padding that ends the function (`game-functions.tsv` lists its size as 1).
There is no stack word cleaned and no register or memory write.

The call sites read the convention the callers use, and the word count varies.
`0x6be657` (inside `d2d_qs_client_free`, `FUN_006be650`) and `0x6bf935` (inside
`FUN_006bf760`, the server) push three words, `0x6bfcb1` (inside
`d2d_qs_add_client`, `FUN_006bfb70`) pushes four and clears them with
`ADD ESP,0x14`; `d2d_qs_remove_client` (`FUN_006bfcd0`) and `d2d_qsnt_pump`
(`FUN_006c2d70`) hold the remaining five sites. The first word is the channel
`QSRV` at `0x6fc47c`, the second a format: "  ptClient->ptNextClient =  %08X" at
`0x6fc484`, "[QSInit]       Allocated TQSERVER = 0x%08X" at `0x6fc548` and
"[QSrvAddClient]  Added client %d %s on socket %d" at `0x6fc574`. So the entry
takes a channel, a format and a variable tail of words that the caller cleans,
and returns without doing anything.

The observables of a case: the 16 bytes under the entry ESP (a sentinel the
function must leave alone), the 16 bytes at and above it (`RET_MAGIC` and the
three words, which nothing writes), the seven general registers it must keep,
and the ESP the bare `RET` leaves, with `EIP == emu.RET_MAGIC`. ESP ends at
`SP_INIT`, the return word popped and the three words left for the caller.
`--mutation-check` plants one defect at a time in the model: a cleanup the
function does not perform (`cleans_three_words`, `cleans_one_word`,
`off_by_four`), a register it would clear (`eax_cleared` through `ebp_cleared`)
and a store it would make (`first_word_written`, `frame_written`).

`d2d` has no counterpart of this entry point (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6BE300
NAME = "qs_stub_6be300"
STOCK = ((FUNC, "c3", "body"), (FUNC + 1, "cc" * 15, "padding"))
ARGC = 3
M32 = 0xFFFFFFFF
CLEANED = 4 * ARGC
CALL_LIMIT = 1000
WINDOW = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC then the words
ESP_AFTER_RET = SP_INIT - 4 * ARGC        # the bare RET pops the return word only
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CHANNEL = 0x6FC47C                        # "QSRV", the first word at the sites checked
FORMAT = 0x6FC548                         # the format the site at 0x6bf940 pushes second


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def words_of(seed, kind):
    """The three stack words: a format, the channel, and the value the case names."""
    value = 0x51000000 + (seed * 31) & M32
    if kind == "zero":
        value = 0
    elif kind == "wrap":
        value = M32                    # the dword boundary
    elif kind == "low":
        value = 0x510000FF             # a low byte of its own
    return (CHANNEL, FORMAT, value)


def fixed_cases():
    """(seed, word set): the seed of the first call site, one whose value word
    is zero, one near the dword wrap and one whose low byte differs."""
    return ((0, "site"), (1, "zero"), (2, "wrap"), (3, "low"))


def random_case(rng):
    """A seed and a word set built from it."""
    return (rng.getrandbits(16), "random")


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    seed, kind = case
    incoming = incoming_of(seed)
    words = words_of(seed, kind)
    cleaned = {"cleans_three_words": CLEANED, "cleans_one_word": 4}.get(mutation, 0)
    delta = -4 if mutation == "off_by_four" else cleaned
    if mutation == "first_word_written":
        above = dword(0) + dword(words[0]) + dword(words[1]) + dword(words[2])
    else:
        above = dword(emu.RET_MAGIC) + dword(words[0]) + dword(words[1]) + dword(words[2])
    frame = pattern(WINDOW, seed)
    if mutation == "frame_written":
        frame = dword(0) + frame[4:]
    kept = {name: 0 if mutation == name + "_cleared" else value
            for name, value in incoming.items()}
    return {"frame": frame, "above": above, "esp": ESP_AFTER_RET + delta, **kept}


OBSERVABLES = ("frame", "above", "esp", "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("cleans_three_words", "cleans_one_word", "off_by_four", "eax_cleared",
             "ebx_cleared", "ecx_cleared", "edx_cleared", "esi_cleared",
             "edi_cleared", "ebp_cleared", "first_word_written", "frame_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case refills the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, kind): call the entry and read back what it left."""
        seed, kind = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        machine.call(FUNC, *words_of(seed, kind), regs=incoming, limit=CALL_LIMIT)
        result = {"frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
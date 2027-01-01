# SPDX-License-Identifier: GPL-3.0-or-later
"""The mutation check some oracles share: flip one condition (or a given byte)
inside a listed function's own body in the emulator's memory and see the
oracle's comparison fail. Not run by itself:

    branch_mutants.check(e, ((0x5eb7f0, 187), ...), differs)

`differs(start)` runs the oracle's comparison again and says whether any case
came out different; a mutant that only crashes game.exe doesn't count.
"""
import contextlib
import io

from capstone import CS_ARCH_X86, CS_MODE_32, Cs
from unicorn import UcError


def branches(e, start, size):
    """The conditional jumps of a function: the address of each one's condition byte."""
    for insn in Cs(CS_ARCH_X86, CS_MODE_32).disasm(bytes(e.mu.mem_read(start, size)), start):
        if 0x70 <= insn.bytes[0] <= 0x7f: yield insn.address
        elif insn.bytes[0] == 0x0f and 0x80 <= insn.bytes[1] <= 0x8f: yield insn.address + 1


def flip(e, at):
    """Flip bit 0 of the byte at `addr` in the emulator's game.exe."""
    old = bytes(e.mu.mem_read(at, 1))
    e.mu.mem_write(at, bytes([old[0] ^ 1]))
    e.mu.ctl_remove_cache(at, at + 1)


def check(e, targets, differs, bytes_at=()):
    """One caught mutant per (entry, size) of `targets`; `bytes_at` {entry: address} names the byte
    to flip for a body with no branch. Returns how many functions had none."""
    given, missed = dict(bytes_at), 0
    for start, size in targets:
        for at in ((given[start],) if start in given else branches(e, start, size)):
            flip(e, at)
            try:
                with contextlib.redirect_stdout(io.StringIO()):     # the mutant's mismatches are expected
                    caught = differs(start)
            except (UcError, RuntimeError, IndexError, KeyError, TypeError, ValueError):
                caught = False
            finally:
                flip(e, at)
            if caught:
                print(f"mutant {start:08x} (bit 0 of {at:08x} flipped): caught")
                break
        else:
            print(f"mutant {start:08x}: none caught")
            missed += 1
    return missed

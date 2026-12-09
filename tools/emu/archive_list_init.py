# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00517546, a list-node initializer in the 0x517xxx cluster, in
stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python archive_list_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00517546

FUN_00517546 (thiscall, `ret 4`, 22 bytes 0x517546..0x51755b): this = ECX
(the node), arg = the one stack argument.  It writes three dwords of the
node: `[this] = arg`, `[this + 4] = this + 4` (the address of the second
field itself) and `[this + 8] = ~(this + 4)`; EAX leaves holding `~(this +
4)`, ECX keeps `this`, the five remaining registers keep the values they went
in with and the only memory the function reads is the argument word.
`PUSH EBP` / `POP EBP` keep `EBP` and the `RET 0x4` leaves `ESP` 8 bytes
above the entry `ESP`.  `XrefsTo 0x517546` on 2026-12-09 lists no reference.

    00517546  PUSH EBP                        ; 55
    00517547  MOV EBP,ESP                     ; 8b ec
    00517549  MOV EAX,[EBP + 0x8]             ; 8b 45 08      arg
    0051754c  MOV [ECX],EAX                   ; 89 01         [this] = arg
    0051754e  LEA EAX,[ECX + 0x4]             ; 8d 41 04      this + 4
    00517551  MOV [EAX],EAX                   ; 89 00         [this+4] = this+4
    00517553  NOT EAX                         ; f7 d0         ~(this + 4)
    00517555  MOV [ECX + 0x8],EAX             ; 89 41 08      [this+8] = ~(this+4)
    00517558  POP EBP                         ; 5d
    00517559  RET 0x4                         ; c2 04 00

The oracle runs game.exe's own code: each case allocates a fresh 16-byte
node filled with a pattern, drives the function with the node in ECX and
compares the node's 16 bytes, the seven registers, the 0x40 bytes below and
at the entry `ESP` and the stack the function left with a model written from
the disassembly.  The fixed cases walk twelve arg values (0, 1, -1, the word
edges, the float patterns 1.0 and 2.0 and mixed byte patterns) with distinct
registers; the random cases draw any dword and carry a zero arg now and
then.  `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.  No callee is simulated.  Checks
game.exe only: d2d has no counterpart.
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

FUNC = 0x517546
NAME = "list_node_init"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec8b450889018d41048900f7d08941085dc20400")
MASK = 0xFFFFFFFF
NODE_SIZE = 16
WINDOW = 0x40
CALL_LIMIT = 100_000
REGISTERS = ("eax", "ebx", "edx", "esi", "edi", "ebp")
ARGS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
        0x00800000, 0x3F800000, 0x40000000, 0xDEADBEEF, 0x12345678,
        0x55555555, 0x00000999)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, arg):
    """The registers the case hands the function apart from the argument: one
    distinct value per register."""
    return {"eax": (arg ^ 0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "edx": 0x60000000 + index,
            "esi": 0x40000000 + index, "edi": 0x10000000 + index,
            "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve arg values from the boundary patterns, each with its own seed
    and registers."""
    return [(arg, incoming_of(index, arg), index + 5)
            for index, arg in enumerate(ARGS)]


def random_case(rng):
    """A random arg word and registers, a zero arg now and then."""
    arg = 0 if rng.random() < 0.1 else rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (arg ^ rng.getrandbits(32)) & MASK
    return (arg, incoming, rng.getrandbits(8))


def model(case, node, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the node address is an input of the model, never a value read back
    from the run."""
    (arg, incoming, seed) = case
    next_word = (node + 4) & MASK
    complement = MASK ^ next_word
    words = [arg, next_word, complement, None]
    if mutation == "first_word_is_zero":
        words[0] = 0
    elif mutation == "arg_word_not_stored":
        words[0] = None
    elif mutation == "next_is_node":
        words[1] = node
    elif mutation == "next_is_zero":
        words[1] = 0
    elif mutation == "next_word_not_stored":
        words[1] = None
    elif mutation == "third_is_next":
        words[2] = next_word
    elif mutation == "third_complements_node":
        words[2] = MASK ^ node
    elif mutation == "third_off_by_one":
        words[2] = MASK ^ ((node + 5) & MASK)
    elif mutation == "third_off_by_four":
        words[2] = MASK ^ ((node + 8) & MASK)
    elif mutation == "third_word_not_stored":
        words[2] = None
    elif mutation == "node_extra_written":
        words[3] = arg
    clean = pattern(NODE_SIZE, seed)
    node_bytes = bytearray(clean)
    for index, word in enumerate(words):
        if word is not None:
            node_bytes[index * 4:index * 4 + 4] = dword(word)
    node_image = bytes(node_bytes)

    kept = dict(incoming)
    kept["eax"] = complement
    kept["ecx"] = node
    if mutation == "eax_keeps_arg":
        kept["eax"] = arg
    elif mutation == "eax_is_zero":
        kept["eax"] = 0
    elif mutation == "eax_is_node4":
        kept["eax"] = next_word
    elif mutation == "ecx_clobbered":
        kept["ecx"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "edx_not_kept":
        kept["edx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0

    entry_esp = emu.STACK + emu.STACK_SIZE - 0x1000 - 8
    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 4:WINDOW] = dword(incoming["ebp"])     # the PUSH EBP word
    if mutation == "saved_ebp_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_written":
        below[WINDOW - 4:WINDOW] = dword(arg)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(arg)
    if mutation == "above_caller_written":
        above[8:12] = dword(arg)

    esp = entry_esp + 8        # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"node": node_image, "below": bytes(below), "above": bytes(above),
              "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("node", "below", "above", "esp") + \
              ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("first_word_is_zero", "arg_word_not_stored", "next_is_node",
             "next_is_zero", "next_word_not_stored", "third_is_next",
             "third_complements_node", "third_off_by_one", "third_off_by_four",
             "third_word_not_stored", "node_extra_written", "eax_keeps_arg",
             "eax_is_zero", "eax_is_node4", "ecx_clobbered", "ebx_not_kept",
             "edx_not_kept", "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "saved_ebp_missing", "below_written", "above_caller_written",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("node", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case allocates a fresh node and re-rolls the
    argument, the registers and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.entry_esp = self.base - 8          # the return word plus the one argument
        self.node = None

    def run(self, case):
        """(arg, incoming, seed): set the state, call the function with the
        node in ECX, and return what it did and left behind."""
        (arg, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.node = machine.alloc(NODE_SIZE)
        mu.mem_write(self.node, pattern(NODE_SIZE, seed))
        mu.mem_write(self.entry_esp - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(self.entry_esp, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, arg, ecx=self.node, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"node": bytes(mu.mem_read(self.node, NODE_SIZE)),
                  "below": bytes(mu.mem_read(self.entry_esp - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(self.entry_esp, WINDOW)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.node, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != rig.base:
            return (f"case {number} FUN_{FUNC:08x} left the stack dirty: "
                    f"esp={got['esp']:08x} want={rig.base:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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


if __name__ == "__main__":
    main()
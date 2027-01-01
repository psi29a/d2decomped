# SPDX-License-Identifier: GPL-3.0-or-later
r"""net_server_on_connect against game.exe (FUN_0052b720).

    cd tools/emu
    .venv/bin/python -u net_server_on_connect.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0052b720

FUN_0052B720 (0x52b720..0x52b744, 37 bytes) is the connect callback the
server installs (net-join.md "Server side": FUN_006bf760 stores it; on a
client connecting it sends `[AF 01]` raw - mode 0 with an 0xAF id is sent
without header or compression, seen on the wire 2026-09-30). It takes two
stack words it never reads (`RET 8`) and the client in EDX; the body:

    the frame holds two bytes; [EBP-4] := 0xAF, [EBP-3] := 1
    FUN_0052B330(0, EDX, the two bytes, 2)   ; send: mode, client, buffer, length;
                                              ; stdcall, pops its four words
    EAX := 1                                 ; whatever the send answered is dropped
    returns

The observables are the call log (the send's four arguments, with the buffer
read at the pointer handed over), the final EAX (always 1 here) and the
frame: the run returns to the sentinel with ESP at its base. The send's body
does not run here.

Six mutants - the greeting's first byte changed, its second changed, the
length becoming 3, the mode pushed as 1, ECX pushed instead of EDX and the
buffer pointer shifted one byte - each diverges on a fixed case (the
self-check below proves it) and are caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x52B720
NAME = "net_server_on_connect"
SEND_F = 0x52B330                  # send(mode, client, buf, len); stdcall RET 0x10
GREETING = b"\xAF\x01"             # the raw [AF 01] on-connect greeting

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("greeting_first_byte_changed", 0x52B730, 0xAF, 0xB0),  # the id becomes 0xb0
    ("greeting_second_byte_two", 0x52B734, 0x01, 0x02),     # the payload becomes 2
    ("length_is_three", 0x52B725, 0x02, 0x03),              # one byte more sent
    ("mode_is_one", 0x52B72C, 0x00, 0x01),                  # not the raw mode 0
    ("client_from_ecx", 0x52B72A, 0x52, 0x51),              # ECX pushed instead of EDX
    ("buffer_ptr_shifted", 0x52B728, 0xFC, 0xFD),           # the buffer one byte up
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the raw greeting, then 1 whatever happened."""
    return {"log": [("send", 0, cfg["client"], GREETING)], "eax": 1}


class Rig:
    """One emulator; the send is a recorder that leaves registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(SEND_F, self._send, 4)   # the real callee pops its four words

    def _send(self, machine):
        mode = _u32(machine.arg(0))
        client = _u32(machine.arg(1))
        buf = _u32(machine.arg(2))
        length = _u32(machine.arg(3))
        self.log.append(("send", mode, client, bytes(machine.read(buf, length))))
        return 0


def verify(rig, case):
    """One real call against the model."""
    cfg = {"client": 0x1234, **case}
    machine = rig.machine
    rig.log.clear()
    machine.call(FUNC, cfg.get("arg_a", 0xAAAA), cfg.get("arg_b", 0xBBBB),
                 edx=cfg["client"], regs={"ecx": cfg.get("ecx_in", 0xE51E51E5)})
    want = plan(cfg)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    got_eax = _u32(machine.mu.reg_read(UC_X86_REG_EAX))
    if got_eax != want["eax"]:
        raise CaseFailure(f"eax: got {got_eax:#x} want {want['eax']:#x}")


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        import pefile
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:02x} — the mutation table is stale")


# One run with a recognisable client and stack words, one whose EDX differs
# from its ECX (so a swapped register shows), and one whose client is zero -
# together every mutant diverges on one of these (fixed cases first so
# `--count 1` reaches each catch).
FIXED = [
    ("a_client_connects", {}),
    ("edx_differs_from_ecx", {"client": 0x4321, "ecx_in": 0xDEAD}),
    ("zero_client", {"client": 0}),
]


def random_case(rng):
    """Two stack words and a client of any shape, ECX unrelated."""
    return {"arg_a": rng.randrange(1 << 32), "arg_b": rng.randrange(1 << 32),
            "client": rng.choice([0, rng.randrange(1, 1 << 32)]),
            "ecx_in": rng.randrange(1 << 32)}


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        verify(mrig, case)
        return False
    except (CaseFailure, RuntimeError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    rig = Rig(exe)

    for name, case in FIXED:
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        case = random_case(rng)
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()
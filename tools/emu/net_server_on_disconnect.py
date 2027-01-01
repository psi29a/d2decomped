# SPDX-License-Identifier: GPL-3.0-or-later
r"""net_server_on_disconnect against game.exe (FUN_0052b750).

    cd tools/emu
    .venv/bin/python -u net_server_on_disconnect.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0052b750

FUN_0052B750 (0x52b750..0x52b775, 38 bytes) is the disconnect callback the
QServer setup stores in the handle at DAT_00882d08 (net-join.md: "On
disconnect ... injects a 1-byte C->S packet [70] for that client through
the local path"). The client arrives in EDX; its own two stack words are
unread:

    ECX = the QServer handle read from DAT_00882d08
    a one-byte frame slot is set to 0x70 (the packet id)
    FUN_006BF370(handle, &byte, 1, client)   ; qs_inject (qserver.md:105),
                                              ; its answer is discarded
    EAX = 1

The observables are the inject call's log - the handle read from the
global, the byte(s) at the buffer for the announced length, and the client
passed through - and the returned value with the frame: the run returns to
the sentinel with ESP at its base.

Six mutants - the injected id set to 0x71, the announced length two so a
stack word rides along, the handle pushed in place of the client, the
handle read from DAT_00882d0c, the answer set to two and `ret` popping
four - each diverges on the first fixed case (the self-check below proves
it) and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x52B750
NAME = "net_server_on_disconnect"
QS_INJECT = 0x6BF370                # qs_inject(qs, data, len, client)
DAT_QS = 0x882D08                   # the QServer handle global
PACKET_ID = 0x70                    # net-join.md: the C->S packet [70]

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("packet_id_is_71", 0x52B765, 0x70, 0x71),          # mov byte [ebp-1], 0x71
    ("announced_len_is_two", 0x52B75C, 0x01, 0x02),    # push 2 instead of 1
    ("client_taken_from_ecx", 0x52B75A, 0x52, 0x51),   # pushes the handle value
    ("handle_global_shifted", 0x52B756, 0x08, 0x0C),   # reads DAT_00882d0c
    ("result_is_two", 0x52B76C, 0x01, 0x02),           # mov eax, 2
    ("ret_pops_four", 0x52B774, 0x08, 0x04),           # ret 4
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The inject log: the handle from the global, one byte 0x70, the client."""
    return {"log": [("inject", cfg["handle"], bytes([PACKET_ID]), cfg["client"])]}


class Rig:
    """One emulator; qs_inject is a recorder that leaves registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(QS_INJECT, self._inject, 4)

    def _inject(self, machine):
        handle, pointer, length, client = (machine.arg(i) for i in range(4))
        self.log.append(("inject", handle, bytes(machine.read(pointer, length)),
                         client))
        return 0                                # discarded; the answer is 1


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    machine.w32(DAT_QS, case["handle"])
    rig.log.clear()
    machine.call(FUNC, 0xAAAA, 0xBBBB, edx=case["client"])
    want = plan(case)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != 1:
        raise CaseFailure(f"EAX came back {eax}, want 1")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")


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


# A client id and a distinct handle, another pair in the other order of
# magnitude, and a zero client - together every mutant diverges on one of
# these (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("client_disconnects", {"handle": 0xC0FFEE01, "client": 7}),
    ("another_client", {"handle": 0x55AA1234, "client": 0x1234}),
    ("zero_client", {"handle": 0xDEADBEEF, "client": 0}),
]


def random_case(rng):
    """Any handle and client."""
    return {"handle": rng.getrandbits(32), "client": rng.getrandbits(32)}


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
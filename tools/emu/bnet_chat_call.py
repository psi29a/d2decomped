# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the SOURCE/SBMP.CPP register-arg table-call twins in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_chat_call.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c7960 006c7980 006c79a0

Each twin (T48–T50) is a stdcall wrapper, `ret 0xc`, with three stack
arguments (a0, a1, a2).  It reads a0 = [ebp+8], a1 = [ebp+0xc], a2 =
[ebp+0x10]; sets EAX = a2, EDX = a1, EBX = a0 and EDI = a table constant;
calls FUN_006c78c0 and returns its EAX unchanged.  The callee takes all of
its arguments in registers (EAX, EDX, EBX, EDI), so the twin must restore
EBX / EDI / EBP and clean up its three stack arguments (`ret 0xc`).  The
twins differ only in the table constant they load into EDI:

    FUN_006c7960 -> 0x6fcdc0
    FUN_006c7980 -> 0x6fcfc0
    FUN_006c79a0 -> 0x6fd1c0

The oracle hooks FUN_006c78c0 with a random return value per case, records
the callee's incoming EAX / EDX / EBX / EDI, and requires each twin to hand
it (a2, a1, a0, table), to return the callee's EAX, to restore EBX / EDI /
EBP to their incoming values, and to leave the stack as it found it.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EDX, UC_X86_REG_EBX,
                               UC_X86_REG_EDI, UC_X86_REG_EBP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALLEE = 0x6C78C0
M32 = 0xFFFFFFFF
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000

# One entry per twin committed so far: (address, name, table constant).
TWINS = [
    (0x6C7960, "bnet_chat_call", 0x6FCDC0),
    (0x6C7980, "bnet_chat_call_2", 0x6FCFC0),
    (0x6C79A0, "bnet_chat_call_3", 0x6FD1C0),
]


def want(twin, a0, a1, a2, callee_ret, ebx_in, edi_in, mutation):
    """The model for one twin, with an optional planted defect.

    Returns (ret, callee_eax_in, callee_edx_in, callee_ebx_in, callee_edi_in,
    ebx_after, edi_after, ebp_after, esp_after) — what the twin must return,
    what it must hand to the callee, and the register/stack state it must
    leave behind.
    """
    addr, name, table = twin
    # correct: ret = the callee's EAX; callee got (eax=a2, edx=a1, ebx=a0, edi=table);
    # EBX/EDI restored to their incoming values, EBP restored to 0, stack cleaned (ret 0xc)
    ret, c_eax, c_edx, c_ebx, c_edi = callee_ret, a2, a1, a0, table
    ebx_after, edi_after, ebp_after, esp_after = ebx_in, edi_in, 0, BASE_SP
    if mutation == "wrong_table":
        c_edi = (table ^ 0xDEADBEEF) & M32        # bug: wrong table constant
    elif mutation == "drop_a0":
        c_ebx = 0                                  # bug: passes 0 instead of a0
    elif mutation == "drop_a2":
        c_eax = 0                                  # bug: passes 0 instead of a2
    elif mutation == "drop_a1":
        c_edx = 0                                  # bug: passes 0 instead of a1
    elif mutation == "drop_return":
        ret = 0                                    # bug: returns 0, not the callee's
    elif mutation == "swap_a0_a2":
        c_eax, c_ebx = a0, a2                       # bug: a0 and a2 swapped
    elif mutation == "ebx_not_restored":
        ebx_after = a0                             # bug: leaves EBX as a0 (no pop)
    elif mutation == "edi_not_restored":
        edi_after = table                          # bug: leaves EDI as table (no pop)
    elif mutation == "ebp_not_restored":
        ebp_after = (BASE_SP - 0x14) & M32         # bug: leaves EBP at the frame (no pop)
    elif mutation == "ret_no_cleanup":
        esp_after = (BASE_SP - 12) & M32           # bug: ret 0, leaves the three args
    return (ret, c_eax, c_edx, c_ebx, c_edi, ebx_after, edi_after, ebp_after, esp_after)


def check_case(machine, twin, a0, a1, a2, callee_ret, ebx_in, edi_in, mutation):
    """Hook FUN_006c78c0 to return `callee_ret` and record its register args,
    call the twin, and return (got, want)."""
    addr = twin[0]
    captured = {}

    def hook_fn(e):
        captured["eax"] = e.mu.reg_read(UC_X86_REG_EAX)
        captured["edx"] = e.mu.reg_read(UC_X86_REG_EDX)
        captured["ebx"] = e.mu.reg_read(UC_X86_REG_EBX)
        captured["edi"] = e.mu.reg_read(UC_X86_REG_EDI)
        return callee_ret                         # EAX; nstack=0 (register args)

    machine.hook(CALLEE, hook_fn, 0)
    got_ret = machine.call(addr, a0, a1, a2, limit=100_000,
                           regs={"EBX": ebx_in, "EDI": edi_in})
    got = (got_ret, captured["eax"], captured["edx"], captured["ebx"], captured["edi"],
           machine.mu.reg_read(UC_X86_REG_EBX),
           machine.mu.reg_read(UC_X86_REG_EDI),
           machine.mu.reg_read(UC_X86_REG_EBP),
           machine.mu.reg_read(UC_X86_REG_ESP))
    want_ret, want_eax, want_edx, want_ebx, want_edi, want_ebx_after, want_edi_after, \
        want_ebp_after, want_esp_after = want(
        twin, a0, a1, a2, callee_ret, ebx_in, edi_in, mutation)
    return got, (want_ret, want_eax, want_edx, want_ebx, want_edi,
                 want_ebx_after, want_edi_after, want_ebp_after, want_esp_after)


def fixed_cases():
    # (a0, a1, a2, callee_ret, ebx_in, edi_in): distinct non-zero values so each
    # planted defect is caught on the first fixed case.
    return [
        (0x12345678, 0x99999999, 0xABCDEF01, 0xDEADBEEF, 0x11111111, 0x22222222),
        (0x00000001, 0x00000002, 0x00000003, 0xCAFEBABE, 0x44444444, 0x55555555),
        (0xFFFFFFFF, 0x80000000, 0x40000000, 0x11111111, 0x77777777, 0x88888888),
    ]


def random_cases(rng, n):
    return [(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
             rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
            for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    for number, (a0, a1, a2, callee_ret, ebx_in, edi_in) in enumerate(cases):
        for twin in TWINS:
            got, want = check_case(machine, twin, a0, a1, a2, callee_ret,
                                   ebx_in, edi_in, None)
            if got != want:
                raise SystemExit(
                    f"case {number} {twin[1]} a0={a0:#x} a1={a1:#x} "
                    f"a2={a2:#x} got={got} want={want}")
    print(f"ok: {len(cases)} cases of the SOURCE/SBMP.CPP register-arg table-call twins "
          f"({len(TWINS)} twin(s))")
    if args.mutation_check:
        for mutation in (
            "wrong_table", "drop_a0", "drop_a2", "drop_a1",
            "drop_return", "swap_a0_a2", "ebx_not_restored",
            "edi_not_restored", "ebp_not_restored", "ret_no_cleanup"):
            first_bad = None
            for number, (a0, a1, a2, callee_ret, ebx_in, edi_in) in enumerate(cases):
                for twin in TWINS:
                    got, want = check_case(machine, twin, a0, a1, a2, callee_ret,
                                           ebx_in, edi_in, mutation)
                    if got != want:
                        first_bad = (number, twin[1], a0, a1, got, want)
                        break
                if first_bad is not None:
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, name, a0, a1, got, want = first_bad
            print(
                f"caught {mutation}: case {number} {name} a0={a0:#x} "
                f"a1={a1:#x} got={got} want={want}")


if __name__ == "__main__":
    main()

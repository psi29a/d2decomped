#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005286d0 (srp_client_start): the SRP client step of a logon.

    cd tools/emu && .venv/bin/python srp_client_start.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x5286d0 0x528756`, 2026-12-17) is: ECX the SRP
context — both callers load `MOV ECX,0x88273c` — and three stack words,
record, user and password, `ret 0xc`. The body copies the user into the
record's `+0` and the password into `+0x20` with `FUN_004135d0` (size
0x7fffffff), takes 32 pool bytes of a into `+0x40` (`FUN_00527e70`, ECX the
context), imports a as a number (`FUN_0052a270`), makes an empty one
(`FUN_0052a240` with ECX 0), runs `FUN_0052a590` so that the empty number
holds g^a mod N (g and N are the words `+4` and `+8` of the structure the
context's first word points at), deletes a (`FUN_0052a600`), exports the
result 32 bytes into `+0x60` (`FUN_0052a2a0`) and deletes that too. The
answer is what the second `FUN_0052a600` returned. srp-sha.md "The client"
names this step; the callers are `FUN_005221f0` (`bnet_logon_srp_send`,
`0x5222ba`) and `FUN_00521f60` (`0x521ff6`, the 0x53 logon). Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5286d0 0x528756 /tmp/d.txt

# gaps-runs: 005286d0

The oracle hooks the seven callees as recorders: the SBig wrappers allocate
through Storm memory and the pool needs `FUN_00527dd0` to seed it, so the
model computes A = g^a mod N in Python and the hooks answer with fake handles
and case-controlled bytes. Each case checks the ordered events (with the
values the model computes), the 0x200-byte record span against the writes the
model applies in the same order, EAX (the second delete's answer), ECX and
EDX (the last values the body set), EBX/ESI/EDI/EBP (restored to 0), ESP (the
`ret 0xc` balance) and EIP == RET_MAGIC. Fixed cases cover a plain account,
empty user, empty password, both empty, a user and a password past the 0x20-byte
credential slots (the copy has no cap, so they overflow into the next fields), a
user overlapping the a slot, high bytes, a of zero, g of 1, N of 1, a of 0xff
bytes and matching texts. Twenty-five planted bugs are checked: the two copies
dropped, their size wrong, their destinations swapped, a 0x100 truncation
planted, the pool call dropped, its count and its out wrong, the import count
wrong and read big-endian, the empty number dropped and its u wrong, the
power dropped, its base and modulus swapped and its math wrong, each delete
dropped and the two swapped, the export dropped, its out and count wrong and
written big-endian, the `ret` word off, EAX wrong and ESI left unrestored.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "user_copy_dropped",
    "pass_copy_dropped",
    "copy_size_wrong",
    "copy_dst_swapped",
    "copy_truncated",
    "rng_dropped",
    "rng_n_wrong",
    "rng_out_wrong",
    "import_n_wrong",
    "import_big_endian",
    "new_dropped",
    "new_u_wrong",
    "powmod_dropped",
    "powmod_base_wrong",
    "powmod_math_wrong",
    "free_a_dropped",
    "free_b_dropped",
    "free_order_swapped",
    "export_dropped",
    "export_out_wrong",
    "export_n_wrong",
    "export_endian_wrong",
    "ret_word_wrong",
    "eax_wrong",
    "esi_not_restored",
)

FUNC = 0x5286D0
NAME = "srp_client_start"
COPY = 0x4135D0               # FUN_004135d0 (dst, src, size), ret 0xc
RNG = 0x527E70                # FUN_00527e70 (ECX &state, out, n), ret 8
BN_FROM_BYTES = 0x52A270      # a new number from n bytes (ECX the bytes, EDX n)
BN_NEW = 0x52A240             # a new number set to u (ECX)
BN_POWMOD = 0x52A590          # (ECX out, EDX base, stack exp, stack mod)
BN_EXPORT = 0x52A2A0          # (ECX number, EDX out, stack n)
BN_FREE = 0x52A600            # sbig_delete (ECX)
COPY_SIZE = 0x7FFFFFFF        # the size the body gives both copies
A_SIZE = 0x20
USER_OFF = 0x00               # the record's fields, as srp-sha.md lists them
PASS_OFF = 0x20
A_OFF = 0x40                  # a (32 pool bytes)
BIG_A_OFF = 0x60              # A = g^a mod N (32 exported bytes)
REC_SPAN = 0x200              # the record plus room for the overflowing copies
HANDLE_BASE = 0x31000000      # the fake SBig handles the hooks hand out
G_HANDLE = 0x3100F000         # the words the context structure holds
N_HANDLE = 0x3100F001
N_MOD = (1 << 256) - 59       # a 32-byte modulus for the fixed cases
LIMIT = 0x400
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _pattern(size):
    return bytes(((i * 29 + 7) & 0xFF) for i in range(size))


PATTERN = _pattern(REC_SPAN)


def _cstr(machine, ptr):
    if ptr == 0:
        return b""
    return bytes(machine.read(ptr, LIMIT)).split(b"\0")[0]


def entry_stack():
    """The ESP machine.call starts the function at (before its argument words)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def simulate(world, case, claim=None):
    """The events, the record span, EAX and ESI the run should produce; a claim
    plants one wrong rule the real code has to break."""
    events = []
    rec = bytearray(PATTERN)
    h_import, h_new = HANDLE_BASE, HANDLE_BASE + 4

    a = int.from_bytes(case.a_bytes, "little")
    if claim == "import_big_endian":
        a = int.from_bytes(case.a_bytes, "big")
    power = pow(case.g_val, a, case.n_val)
    if claim == "powmod_math_wrong":
        power = (case.g_val * a) % case.n_val

    def put(off, data):
        rec[off:off + len(data)] = data

    def copy(off, text, ptr, dropped, swapped_to):
        if claim == dropped:
            return
        dst = off if claim != "copy_dst_swapped" else swapped_to
        take = text[:0x100] if claim == "copy_truncated" else text
        size = 0x100 if claim == "copy_size_wrong" else COPY_SIZE
        events.append(("copy", world.record + dst, ptr, size, len(take)))
        put(dst, take + b"\0")

    copy(USER_OFF, case.user_text, case.user_ptr, "user_copy_dropped", PASS_OFF)
    copy(PASS_OFF, case.pass_text, case.pass_ptr, "pass_copy_dropped", USER_OFF)

    if claim != "rng_dropped":
        out = A_OFF + 4 if claim == "rng_out_wrong" else A_OFF
        count = 0x1F if claim == "rng_n_wrong" else A_SIZE
        events.append(("rng", world.state, world.record + out, count))
        put(out, case.a_bytes[:count])

    count = 0x10 if claim == "import_n_wrong" else A_SIZE
    events.append(("import", world.record + A_OFF, count, a))

    if claim != "new_dropped":
        events.append(("new", 1 if claim == "new_u_wrong" else 0))

    if claim != "powmod_dropped":
        base, mod = G_HANDLE, N_HANDLE
        value = power
        if claim == "powmod_base_wrong":
            base, mod = N_HANDLE, G_HANDLE
            value = pow(case.n_val, a, case.g_val)
        events.append(("powmod", h_new, base, h_import, mod, value))

    if claim != "free_a_dropped":
        events.append(("free", h_import))

    if claim != "export_dropped":
        out = BIG_A_OFF + 4 if claim == "export_out_wrong" else BIG_A_OFF
        count = 0x1F if claim == "export_n_wrong" else A_SIZE
        events.append(("export", h_new, world.record + out, count, power))
        data = power % 256 ** count
        put(out, data.to_bytes(count, "big" if claim == "export_endian_wrong" else "little"))

    if claim != "free_b_dropped":
        events.append(("free", h_new))

    if claim == "free_order_swapped":
        where = [i for i, e in enumerate(events) if e[0] == "free"]
        if len(where) == 2:
            events[where[0]], events[where[1]] = events[where[1]], events[where[0]]

    eax = 0 if claim == "eax_wrong" else case.free_answer
    esi = world.record + BIG_A_OFF if claim == "esi_not_restored" else 0
    return events, bytes(rec), eax, esi


class World:
    """The rig: the seven callees hooked as recorders, one record and one
    context for the run; the fake SBig handles live in numbers."""

    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(REC_SPAN)
        self.state = machine.alloc(0x60)
        self.sub = machine.alloc(0x10)
        self.events = []
        self.numbers = {}
        self.next_handle = HANDLE_BASE
        self.case = None
        m = machine
        m.hook(COPY, self.on_copy, 3)
        m.hook(RNG, self.on_rng, 2)
        m.hook(BN_FROM_BYTES, self.on_import, 0)
        m.hook(BN_NEW, self.on_new, 0)
        m.hook(BN_POWMOD, self.on_powmod, 2)
        m.hook(BN_EXPORT, self.on_export, 1)
        m.hook(BN_FREE, self.on_free, 0)

    def reset(self, case):
        self.events = []
        self.numbers = {}
        self.next_handle = HANDLE_BASE
        self.case = case
        m = self.machine
        m.mu.mem_write(self.record, PATTERN)
        m.w32(self.state, self.sub)
        m.w32(self.sub, 1)
        m.w32(self.sub + 4, G_HANDLE)
        m.w32(self.sub + 8, N_HANDLE)
        self.numbers[G_HANDLE] = case.g_val
        self.numbers[N_HANDLE] = case.n_val

    def _handle(self, value):
        handle = self.next_handle
        self.next_handle += 4
        self.numbers[handle] = value
        return handle

    def on_copy(self, m):
        dst, src, size = _u32(m.arg(0)), _u32(m.arg(1)), _u32(m.arg(2))
        if src == 0 or size == 0:
            self.events.append(("copy", dst, src, size, 0))
            return 0
        take = _cstr(m, src)[:max(0, size - 1)]
        m.mu.mem_write(dst, take + b"\0")
        self.events.append(("copy", dst, src, size, len(take)))
        return len(take)

    def on_rng(self, m):
        state = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        out, count = _u32(m.arg(0)), _u32(m.arg(1))
        m.mu.mem_write(out, self.case.a_bytes[:count])
        self.events.append(("rng", state, out, count))
        return 0

    def on_import(self, m):
        ptr = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        count = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        value = int.from_bytes(m.read(ptr, count), "little")
        self.events.append(("import", ptr, count, value))
        return self._handle(value)

    def on_new(self, m):
        u = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        self.events.append(("new", u))
        return self._handle(u)

    def on_powmod(self, m):
        out = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        base = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        exp, mod = _u32(m.arg(0)), _u32(m.arg(1))
        value = pow(self.numbers[base], self.numbers[exp], self.numbers[mod])
        self.numbers[out] = value
        self.events.append(("powmod", out, base, exp, mod, value))
        return 0

    def on_export(self, m):
        num = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        out, count = _u32(m.mu.reg_read(UC_X86_REG_EDX)), _u32(m.arg(0))
        value = self.numbers[num]
        m.mu.mem_write(out, (value % 256 ** count).to_bytes(count, "little"))
        self.events.append(("export", num, out, count, value))
        return count

    def on_free(self, m):
        handle = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        self.events.append(("free", handle))
        return self.case.free_answer


class Case:
    """One call: the two strings, the 32 pool bytes and the context's numbers."""

    def __init__(self, machine, user, password, a_bytes, g_val, n_val, free_answer):
        self.user_text = bytes(user)
        self.pass_text = bytes(password)
        self.a_bytes = bytes(a_bytes)
        self.g_val = g_val
        self.n_val = n_val
        self.free_answer = free_answer & 0xFFFFFFFF
        self.user_ptr = _u32(machine.alloc(LIMIT + 8))
        self.pass_ptr = _u32(machine.alloc(LIMIT + 8))
        machine.mu.mem_write(self.user_ptr, self.user_text + b"\0")
        machine.mu.mem_write(self.pass_ptr, self.pass_text + b"\0")


def show(events):
    return "[" + ", ".join("(" + ", ".join(v if isinstance(v, str) else f"{v:#x}"
                                           for v in event) + ")"
                           for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_rec, want_eax, want_esi = simulate(world, case, claim)
    diffs = []
    answer = machine.call(FUNC, world.record, case.user_ptr, case.pass_ptr,
                          ecx=world.state, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_eax:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_eax:#x} "
                     f"(the value the second sbig_delete answered)")
    got_rec = machine.read(world.record, REC_SPAN)
    if got_rec != want_rec:
        bad = next(i for i in range(REC_SPAN) if got_rec[i] != want_rec[i])
        diffs.append(f"the record differs at index {bad:#x}: it holds {got_rec[bad]:#x}, "
                     f"the model wants {want_rec[bad]:#x}")
    for name, register, want in (("EBX", UC_X86_REG_EBX, 0), ("ESI", UC_X86_REG_ESI, want_esi),
                                 ("EDI", UC_X86_REG_EDI, 0), ("EBP", UC_X86_REG_EBP, 0),
                                 ("ECX", UC_X86_REG_ECX, HANDLE_BASE + 4),
                                 ("EDX", UC_X86_REG_EDX, world.record + BIG_A_OFF)):
        got = mu.reg_read(register)
        if got != want:
            diffs.append(f"{name} left at {got:#x}, the model wants {want:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine, rng):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, b"yannick", b"secret", bytes(range(1, 33)), 7, N_MOD,
             rng.randrange(1, 1 << 30)),
        Case(machine, b"", b"x", bytes(rng.randrange(256) for _ in range(32)), 2, N_MOD,
             rng.randrange(1, 1 << 30)),
        Case(machine, b"u", b"", bytes(rng.randrange(256) for _ in range(32)), 2, N_MOD,
             rng.randrange(1, 1 << 30)),
        Case(machine, b"", b"", bytes(32), 2, N_MOD, rng.randrange(1, 1 << 30)),
        Case(machine, b"u" * 0x140, b"p", bytes(rng.randrange(256) for _ in range(32)), 2,
             N_MOD, rng.randrange(1, 1 << 30)),
        Case(machine, b"u", b"p" * 0x160, bytes(rng.randrange(256) for _ in range(32)), 2,
             N_MOD, rng.randrange(1, 1 << 30)),
        Case(machine, b"u" * 0x58, b"p", bytes(range(0x40, 0x60)), 2, N_MOD,
             rng.randrange(1, 1 << 30)),
        Case(machine, b"caf\xe9\x80\xff", b"\xff\xe9", bytes(31) + b"\x80", 3, N_MOD,
             rng.randrange(1, 1 << 30)),
        Case(machine, b"a", b"b", bytes(32), 7, N_MOD, rng.randrange(1, 1 << 30)),
        Case(machine, b"a", b"b", bytes(rng.randrange(256) for _ in range(32)), 1, N_MOD,
             rng.randrange(1, 1 << 30)),
        Case(machine, b"a", b"b", bytes(rng.randrange(256) for _ in range(32)), 2, 1,
             rng.randrange(1, 1 << 30)),
        Case(machine, b"a", b"b", b"\xff" * 32, 2, N_MOD, rng.randrange(1, 1 << 30)),
        Case(machine, b"same", b"same", bytes(range(32)), 5, N_MOD, rng.randrange(1, 1 << 30)),
        Case(machine, b"u", b"p", bytes(31) + b"\x02", 2, N_MOD, rng.randrange(1, 1 << 30)),
    ]


def random_cases(rng, machine, count):
    """Strings of other lengths, other pool bytes, other context numbers."""
    alphabet = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-.\xe9\x80"
    cases = []
    for _ in range(count):
        def text():
            return bytes(rng.choice(alphabet) for _ in range(rng.choice(
                (0, 1, 2, 0x1F, 0x20, 0x21, 0x40, 0xFF, 0x100, 0x140, 0x160))))
        a_bytes = bytes(rng.randrange(256) for _ in range(32))
        g_val = rng.choice((2, 3, 7, rng.randrange(2, 1 << 32)))
        n_val = rng.randrange(1 << 200, 1 << 256) | 1
        cases.append(Case(machine, text(), text(), a_bytes, g_val, n_val,
                          rng.randrange(1, 1 << 30)))
    return cases[:count]


def self_check(machine):
    """The copy rule the hooks use, against game.exe's own FUN_004135d0."""
    src = machine.alloc(LIMIT + 8)
    dst = machine.alloc(LIMIT + 8)
    for text, size in ((b"hello", COPY_SIZE), (b"", COPY_SIZE), (b"n" * 0x140, COPY_SIZE),
                       (b"abc", 3), (b"abc", 2), (b"abc", 0)):
        machine.mu.mem_write(src, text + b"\0")
        machine.mu.mem_write(dst, b"\0" * (LIMIT + 8))
        got = machine.call(COPY, dst, src, size, limit=CALL_LIMIT)
        take = text[:max(0, size - 1)] if size else b""
        left = bytes(machine.read(dst, LIMIT))
        if got != len(take) or left[:len(take) + 1] != take + b"\0":
            raise SystemExit(f"the copy model is wrong for {text!r} size {size}")


def describe(case):
    return f"user {case.user_text[:12]!r}, pass {case.pass_text[:12]!r}, g {case.g_val:#x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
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
    self_check(machine)
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases(machine, rng)
    cases += random_cases(rng, machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()

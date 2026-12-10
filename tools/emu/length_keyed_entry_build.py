# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051dfc0 (length_keyed_entry_build) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python length_keyed_entry_build.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051dfc0

FUN_0051dfc0 builds one entry of the registered-string family from a single string and
two pass-through dwords. Its inputs: the string in EDI, the output struct pointer in ESI,
one stack dword S (the callers push it; the selector in slot-string-pair-check.md hands
values around the same way) and EBX. The real strlen measures EDI first — a null string
reaches the invalid-parameter reporter FUN_0041c340 with code 0x57 and answers zero —
and the length picks a route:

* 0x10: the hex fill FUN_0051ddd0 runs over two frame locals; a nonzero answer packs
  {len, fill local at ESI+4, fill local at ESI+8, 0} into ESI and registers it through
  FUN_005209d0 with tag 0x18; a zero answer returns 0 with no registration.
* 0x1a with a non-null EDI: the residue decode FUN_00522ae0 runs (no success test on
  its answer); it packs {len, decode local at ESI+4, decode local at ESI+8, 0} and
  registers through FUN_0051dc80 with tag 0x1a.
* anything else: returns 0 leaving the output struct alone.

Both registration helpers take ECX = ESI+0x10 (the entry body), EDX = a frame pair
holding {S, EBX} and the tag on the stack; each ends `RET 4`. Callers: FUN_0051e340 and
three sites inside FUN_0051e0b0, the pair checker's twin family.

## The oracle

The strlen runs for real on controlled buffers, so the route choice is genuine; the two
locals helpers and both registration helpers are hooked. Each helper records its ECX /
EDX plus stack arguments and writes one distinctive pattern into each pointer argument
it holds, so verify can pin which frame local ends up in which output slot. Cases cycle
hex success, hex failure, decode, an unrelated length and a null EDI; the pass-throughs
S / EBX must arrive intact at the pair handed to the registration helper. Mutants
`tag_swapped`, `fields_swapped`, `null_builds_entry` and `fail_returns_one` plant the
two tags exchanged, the +4/+8 slots exchanged, an entry built for a null string and a
zero fill answering one; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x51DFC0
BAD_ARG = 0x41C340       # invalid-parameter reporter (stores the code, then an import)
DECODE = 0x522AE0        # residue decode over frame locals + the string in ecx
HEXFILL = 0x51DDD0       # hex fill over two frame locals; its answer gates the route
REG_1A = 0x51DC80        # registers an entry with tag 0x1a (RET 4)
REG_18 = 0x5209D0        # registers an entry with tag 0x18 (RET 4)

PAT_A = 0x11111111       # patterns the hooked helpers drop into their pointer args
PAT_B = 0x22222222
PAT_C = 0x33333333
PASS_S = 0xABCD1234      # the stack dword S and EBX, both distinctive
PASS_EBX = 0x0F1E2D3C

KINDS = ("hex_ok", "hex_fail", "decode", "other_len", "null_edi")


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def put_string(machine, length):
    """A NUL-terminated buffer of exactly `length` bytes."""
    a = _u32(machine.alloc(length + 1))
    machine.mu.mem_write(a, b"\x41" * length + b"\x00")
    return a


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.errors = []            # codes seen through FUN_0041c340
        self.decode_calls = []      # (arg0 local, arg1 local) per decode
        self.fill_calls = []        # (ecx local, edx local) per hex fill
        self.registrations = []     # (helper, ecx entry ptr, edx pair ptr, tag)
        self.hex_answers = []       # queued answers for the next hex fill

    def install(self):
        m = self.machine

        def on_decode(e):
            from unicorn.x86_const import UC_X86_REG_EDX
            edx = _u32(e.mu.reg_read(UC_X86_REG_EDX))
            self.decode_calls.append((_u32(e.arg(0)), _u32(e.arg(1)), edx))
            m.mu.mem_write(_u32(e.arg(0)), struct.pack("<I", PAT_A))   # the -0x24 local (last pushed)
            m.mu.mem_write(_u32(e.arg(1)), struct.pack("<I", PAT_B))   # the -0x10 local
            m.mu.mem_write(edx, struct.pack("<I", PAT_C))              # the -0x18 local
            return 0

        def on_hexfill(e):
            from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
            ecx = _u32(e.mu.reg_read(UC_X86_REG_ECX))
            edx = _u32(e.mu.reg_read(UC_X86_REG_EDX))
            self.fill_calls.append((ecx, edx))
            m.mu.mem_write(ecx, struct.pack("<I", PAT_A))              # the -0x34 local
            m.mu.mem_write(edx, struct.pack("<I", PAT_C))              # the -0x24 local
            answer = self.hex_answers.pop(0) if self.hex_answers else 1
            return _u32(answer)

        def registration(addr):
            def handler(e):
                from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
                self.registrations.append((addr,
                                           _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                           _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                                           _u32(e.arg(0))))
                return 0
            return handler

        def bad_arg(e):
            self.errors.append(_u32(e.arg(0)))
            return 0

        m.hook(DECODE, on_decode, 2)
        m.hook(HEXFILL, on_hexfill, 2)
        m.hook(REG_1A, registration(REG_1A), 1)
        m.hook(REG_18, registration(REG_18), 1)
        m.hook(BAD_ARG, bad_arg, 1)


def build_case(machine, kind):
    """One case of the chosen route; returns the pointers verify needs."""
    lengths = {"hex_ok": 0x10, "hex_fail": 0x10, "decode": 0x1a,
               "other_len": 0x20, "null_edi": 0}
    string_addr = put_string(machine, lengths[kind]) if lengths[kind] else 0
    out = _u32(machine.alloc(0x20))
    machine.mu.mem_write(out, b"\xA5\xA5\xA5\xA5" * 8)   # poisoned entry
    return dict(kind=kind, string=_u32(string_addr), out=out)


def verify(machine, rig, cfg, claim=None):
    from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
    rig.errors.clear()
    rig.decode_calls.clear()
    rig.fill_calls.clear()
    rig.registrations.clear()
    if cfg["kind"] == "hex_fail":
        rig.hex_answers.append(0)                       # the queued answer gates the route

    got = _u32(machine.call(FUNC, _u32(PASS_S), limit=4000,
                            regs={"edi": cfg["string"], "ebx": PASS_EBX,
                                  "esi": cfg["out"]}))
    kind = cfg["kind"]

    if kind in ("other_len", "null_edi"):               # no route runs
        want_reg = 0
        if claim == "null_builds_entry" and kind == "null_edi":
            want_reg = 1                                # plant: a null string still builds
        if len(rig.registrations) != want_reg:
            raise CaseFailure(f"{kind}: {len(rig.registrations)} registration(s), "
                              f"want {want_reg}")
        if kind == "null_edi" and (not rig.errors or _u32(rig.errors[0]) != 0x57):
            raise CaseFailure(f"null string reported {rig.errors}, want [0x57]")
        slot = _u32(machine.r32(cfg["out"]))
        if slot != 0xA5A5A5A5:
            raise CaseFailure(f"{kind}: output struct moved to 0x{slot:08x}")
        return

    exp_helper, exp_tag = (REG_18, 0x18) if kind in ("hex_ok", "hex_fail") else (REG_1A, 0x1a)
    if claim == "tag_swapped":                          # plant the two helpers exchanged
        exp_helper, exp_tag = (REG_1A, 0x1a) if exp_helper == REG_18 else (REG_18, 0x18)

    want_reg = 1 if kind in ("hex_ok", "decode") else 0
    want_got = _u32(1) if kind != "hex_fail" else _u32(0)
    if claim == "fail_returns_one" and kind == "hex_fail":
        want_reg = 1                                    # plant: the zero fill still registers
        want_got = _u32(1)

    if len(rig.registrations) != want_reg:
        raise CaseFailure(f"{kind}: {len(rig.registrations)} registration(s), want {want_reg}")
    if got != want_got:
        raise CaseFailure(f"{kind}: returned 0x{got:08x}, want 0x{want_got:08x}")
    if want_reg == 0:
        return                                        # the fill failed; nothing was registered

    helper, ecx, edx, tag = rig.registrations[0]
    entry = _u32(cfg["out"]) + 0x10
    if helper != exp_helper:
        raise CaseFailure(f"{kind}: registered via 0x{helper:x}, want 0x{exp_helper:x}")
    if _u32(tag) != exp_tag:
        raise CaseFailure(f"{kind}: tag 0x{tag:x}, want 0x{exp_tag:x}")
    if ecx != entry:
        raise CaseFailure(f"{kind}: entry pointer 0x{ecx:08x}, want 0x{entry:08x}")

    s_val, ebx_val = struct.unpack("<II", machine.read(_u32(edx), 8))
    if (s_val, ebx_val) != (_u32(PASS_S), PASS_EBX):
        raise CaseFailure(f"{kind}: pass-through pair {s_val:#010x}/{ebx_val:#010x}")

    lens, p4, p8, zero = struct.unpack("<IIII", machine.read(_u32(cfg["out"]), 16))
    exp_len = 0x10 if kind in ("hex_ok", "hex_fail") else 0x1a
    if claim == "fields_swapped":                       # plant +4 and +8 exchanged
        p4, p8 = p8, p4
    first = PAT_A if kind == "hex_ok" else PAT_C       # hexfill -0x34 / decode -0x18 -> +4
    second = PAT_C if kind == "hex_ok" else PAT_A      # decode's -0x24 local is arg0 here
    if lens != _u32(exp_len):
        raise CaseFailure(f"{kind}: len field 0x{lens:x}, want 0x{exp_len:x}")
    if p4 != first or p8 != second:
        raise CaseFailure(f"{kind}: slots 0x{p4:08x}/0x{p8:08x}, "
                          f"want {first:#010x}/{second:#010x}")
    if zero != 0:
        raise CaseFailure(f"{kind}: +0xc is 0x{zero:08x}, want 0")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261281)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    while made < args.count:
        kind = KINDS[(args.seed + made) % len(KINDS)]
        cfg = build_case(machine, kind)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (kind {kind}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0051dfc0 length_keyed_entry_build")

    if args.mutation_check:
        # each mutant has its own applicable kind, so one probe per claim suffices
        probes = (("tag_swapped", "hex_ok"), ("fields_swapped", "decode"),
                  ("null_builds_entry", "null_edi"), ("fail_returns_one", "hex_fail"))
        for claim, kind in probes:
            cfg = build_case(machine, kind)
            try:
                verify(machine, rig, cfg, claim=claim)
            except CaseFailure:
                print(f"caught FUN_0051dfc0.{claim}")
                continue
            raise SystemExit(f"mutant {claim} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()
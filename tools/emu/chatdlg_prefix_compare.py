# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_0043e6e0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python chatdlg_prefix_compare.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0043e6e0

`FUN_0043e6e0` (0x43e6e0..0x43e777, `RET 4`, one stack word), the chat
screen's command-word test (`chatdlg_prefix_compare`), the twin of
chat-commands.md's `FUN_0047b3b0` (`chat_prefix_compare`): the two bodies
are the same code, and the only byte differences are the rel32 encodings of
the two `CALL 0x685385` (toupper), which sits at the same target in both
(measured 2026-12-16 with the Emu harness over both ranges):

    PUSH EBP ; MOV EBP,ESP ; PUSH EBX ; MOV EBX,EAX   ; EBX = prefix
    MOV EAX,[EBP+0x8]                                 ; EAX = line
    PUSH ESI
    (strlen walks: EAX = length of the line)
    (strlen walks: ECX = length of the prefix)
    CMP EAX,ECX ; JNC same        ; line shorter: OR EAX,0xffffffff -> -1
    same: (EAX = the prefix length again) ; EDI = it ; JZ zero   ; empty prefix: 0
    loop: MOVSX ECX,byte[line[i]] ; PUSH ; CALL 0x685385  ; toupper(line[i])
          MOVSX EDX,byte[prefix[i]] ; PUSH ; CALL 0x685385 ; toupper(prefix[i])
          ADD ESP,8 ; SUB ESI,EAX                      ; difference
          JNZ diff ; advance both, loop while EDI
    diff: SETG AL from the signed difference ; LEA EAX,[EAX+EAX-1]  ; 1 -> 1, 0 -> -1
    zero: XOR EAX,EAX
    RET 4

So EAX is the prefix and the stack word the line, both NUL-terminated. A
line shorter than the prefix answers -1; an empty prefix answers 0;
otherwise the first position where toupper of the sign-extended bytes
differs answers 1 when the line's byte is the larger and -1 when smaller
(0 when the prefix matches throughout). XrefsTo 0x43e6e0 on 2026-12-16
lists 14 calls: FUN_0043e780 twice (0x43e7a2, 0x43e7c1, `/d2notify`),
FUN_00442180 once (0x4421a2, `/r` and `/reply`) and FUN_004423b0 eleven
times (the command ladder of chatdlg.md "The commands a typed line runs").

The CRT's toupper (0x685385) runs for real straight off the image's static
ctype table (checked 2026-12-16: 'a' -> 'A', 'z' -> 'Z', 0x80 unchanged), so no
`crt_init` is needed; the case writes the two strings into one scratch
buffer and compares the signed and raw EAX plus the scratch window (the
function writes nothing). `--mutation-check` plants one defect at a time in
the model, or in the compared answers.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x43E6E0
MASK = 0xFFFFFFFF
LIMIT = 200_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LINE_OFF = 0x100
PREFIX_OFF = 0x200
WINDOW = 0x210


def signed_byte(value):
    """A byte as MOVSX sees it."""
    return value - 256 if value >= 128 else value


def upper(value):
    """The CRT's toupper in the C locale on a sign-extended byte: a..z change."""
    return value - 32 if ord("a") <= value <= ord("z") else value


def model(line, prefix, mutation=None):
    """What the disassembly says the case answers, with one defect planted.
    line and prefix are NUL-free bytes."""
    if mutation == "empty_prefix_neg" and not prefix:
        return -1
    gate = len(line) <= len(prefix) if mutation == "len_gate_le" \
        else len(line) < len(prefix)
    if gate:
        return 0 if mutation == "shorter_zero" else -1
    diffs = []
    for i in range(len(prefix)):
        a, b = signed_byte(line[i]), signed_byte(prefix[i])
        if mutation == "toupper_skipped":
            pass
        elif mutation == "toupper_line_only":
            a = upper(a)
        elif mutation == "upper_lower_wrong":
            a = a - 32 if ord("A") <= a <= ord("Z") else a
            b = b - 32 if ord("A") <= b <= ord("Z") else b
        else:
            a, b = upper(a), upper(b)
        if a != b:
            diffs.append(a - b)
    if mutation == "last_diff_only":
        chosen = diffs[-1] if diffs else 0
    elif mutation == "first_diff_ignored":
        chosen = diffs[1] if len(diffs) > 1 else 0
    else:
        chosen = diffs[0] if diffs else 0
    if chosen == 0:
        return 0
    if mutation == "diff_sign_flip":
        chosen = -chosen
    return 1 if chosen > 0 else -1


def expected_mem(line, prefix):
    """The scratch window after the run: the two strings, nothing else."""
    buf = bytearray(WINDOW)
    buf[LINE_OFF:LINE_OFF + len(line) + 1] = line + b"\0"
    buf[PREFIX_OFF:PREFIX_OFF + len(prefix) + 1] = prefix + b"\0"
    return bytes(buf)


class Rig:
    """One emulator with the CRT up; each case writes the two strings and
    calls FUN_0043e6e0 with the prefix in EAX and the line on the stack."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.scratch = self.machine.alloc(0x400)

    def run(self, case):
        """(line, prefix): call and return the signed and raw EAX plus the
        scratch window."""
        line, prefix = case
        machine = self.machine
        line_at = self.scratch + LINE_OFF
        prefix_at = self.scratch + PREFIX_OFF
        machine.mu.mem_write(self.scratch, b"\0" * WINDOW)
        machine.mu.mem_write(line_at, line + b"\0")
        machine.mu.mem_write(prefix_at, prefix + b"\0")
        answer = machine.call(FUNC, line_at, regs={"eax": prefix_at},
                              limit=LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        answer &= MASK
        signed = answer - (1 << 32) if answer & 0x80000000 else answer
        return {"eax": signed, "raw": answer,
                "mem": bytes(machine.read(self.scratch, WINDOW))}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


CHECK_MUTATIONS = ("eax_off", "result_mask", "zero_becomes_one", "mem_corrupt")

MUTATIONS = (
    "len_gate_le",
    "shorter_zero",
    "empty_prefix_neg",
    "toupper_skipped",
    "toupper_line_only",
    "upper_lower_wrong",
    "last_diff_only",
    "first_diff_ignored",
    "diff_sign_flip",
    "eax_off",
    "result_mask",
    "zero_becomes_one",
    "mem_corrupt",
)


def fixed_cases():
    """The twelve hand-picked cases: a match, a short line, case folding on
    both sides, an empty prefix, the two-position difference that tells the
    first from the last, the lower-casing trap, high bytes and the real
    command words."""
    return [
        (b"/players", b"/pl"),         # prefix match: 0
        (b"/p", b"/pl"),               # line shorter: -1
        (b"/PLAYERS", b"/players"),    # folded match: 0
        (b"ba", b"ab"),                # +1 then -1: first wins
        (b"", b""),                    # empty prefix: 0
        (b"x", b""),                   # empty prefix, longer line: 0
        (b"Ab", b"aB"),                # fold-equal pair: 0
        (b"aC", b"Ab"),                # lower-casing would flip: -1
        (b"/msg hi", b"/msg"),         # command plus tail: 0
        (b"/ignore", b"/ignore "),     # command without its space: -1
        (b"\xc9\xfe", b"\xc9\xff"),    # high bytes, signed: -1
        (b"/d2notify x", b"/d2notify"),  # the notify command: 0
    ]


def random_case(rng):
    alphabet = list(b"aAbBzZ/ *!@?09_") + [0x80, 0xC9, 0xE9, 0xFF]

    def text(most):
        return bytes(rng.choice(alphabet) for _ in range(rng.randint(0, most)))

    prefix = rng.choice([b"/r", b"/reply", b"/d2notify", b"/ignore ",
                         b"/msg", b"/w", b"/help", b"/?"]) \
        if rng.random() < 0.5 else text(10)
    line = (prefix if rng.random() < 0.4 else b"") + text(12)
    if rng.random() < 0.3:
        line = bytes(upper(signed_byte(b)) & 0xFF if rng.random() < 0.5
                     else b for b in line)
    return (line, prefix)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        line, prefix = case
        bent = None if mutation in CHECK_MUTATIONS else mutation
        answer = model(line, prefix, bent)
        want = {"eax": answer, "raw": answer & MASK,
                "mem": expected_mem(line, prefix)}
        if mutation == "eax_off":
            want["eax"] += 1
        elif mutation == "result_mask":
            want["eax"] &= 0xFFFF
        elif mutation == "zero_becomes_one":
            want["eax"] = 1 if want["eax"] == 0 else want["eax"]
        elif mutation == "mem_corrupt":
            mem = bytearray(want["mem"])
            mem[LINE_OFF] ^= 0xFF
            want["mem"] = bytes(mem)
        for key in ("eax", "raw", "mem"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} chatdlg_prefix_compare")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
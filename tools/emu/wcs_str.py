# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00526940 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python wcs_str.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00526940

`FUN_00526940` (0x526940..0x5269cb, a 140-byte range, plain `RET`, no stack
words), the wcsstr of names.tsv (`wcs_str`):

    MOV EAX,ECX ; TEST EAX,EAX ; JZ null    ; a null side answers 0
    TEST EDX,EDX ; JZ null
    PUSH ESI ; PUSH EDI
    scan: MOVZX ESI,word ptr [EDX]          ; the needle's first character
          MOVZX ECX,word ptr [EAX] ; MOVZX EDI,SI ; CMP CX,DI ; JZ found
          TEST CX,CX ; JZ no                ; the haystack's NUL ends it
          MOVZX ECX,word ptr [EAX + 0x2] ; ADD EAX,0x2 ; CMP CX,DI ; JNZ scan
    found: MOVZX ECX,word ptr [EAX] ; TEST CX,CX ; JZ no   ; both NUL: no match
          XOR EDI,EDI                  ; DI = the matched count
          CMP CX,SI ; JNZ restart
    match: TEST CX,CX ; JZ restart        ; the haystack's NUL
           TEST SI,SI ; JZ yes            ; the needle's NUL
           MOVZX ECX,word ptr [EAX + 0x2] ; MOVZX ESI,word ptr [EDX + 0x2]
           ADD EAX,0x2 ; ADD EDX,0x2 ; ADD EDI,0x1 ; CMP CX,SI ; JZ match
    restart: CMP word ptr [EDX],0 ; JZ yes       ; the needle ran out: match
           CMP word ptr [EAX],0 ; JZ no          ; the haystack ran out
           LEA ECX,[EDI + EDI*0x1] ; MOV ESI,0x2 ; SUB ESI,ECX
           ADD EAX,ESI ; SUB EDX,ECX ; JMP scan   ; the needle rewinds and the
                                          ; haystack resumes one character
                                          ; past the match start
    yes: LEA ECX,[EDI + EDI*0x1] ; POP EDI ; SUB EAX,ECX ; POP ESI ; RET
                                          ; the pointer to the match start
    no: POP EDI ; XOR EAX,EAX ; POP ESI ; RET
    null: XOR EAX,EAX ; RET

So ECX is the haystack, EDX the needle, both NUL-terminated runs of u16, and
the answer is the absolute pointer to the first character of the first match
or 0. A failed comparison rewinds the needle and resumes the scan at the
character after the match start (EAX gains 2 - 2*DI over a position DI
characters past it). ESI and EDI are callee-saved and come back as they went
in; the null arm touches no registers. XrefsTo 0x526940 on 2026-12-16 lists
nine calls in five functions: `FUN_005269d0`, `FUN_00446a90` (two),
`FUN_0044b230` (two), `FUN_0048be00` (two) and `chat_strip_token`
(`FUN_00452300`, two); names.tsv lists the first two as ported callers
(unnamed-frontier.md).

The function calls nothing, so no hook is needed: the case writes both strings
into fresh buffers, calls with the ESI/EDI values to preserve, and reads back
EAX, the two saved registers and the two buffers (the function writes
nothing). The model works on unit lists with the NUL appended. The fixed
cases put both null sides, one null side, matches at the start, middle and
end, a needle longer than the haystack, a resume-after-failure match, an
empty needle, an empty haystack, a repeated needle and the NUL-at-both-ends
success. `--mutation-check` plants one defect at a time in the model.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESI

import emu

FUNC = 0x526940
MASK = 0xFFFFFFFF
CALL_LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def encode(units):
    """The NUL-terminated u16 buffer bytes for a list of characters."""
    return b"".join(u.to_bytes(2, "little") for u in list(units) + [0])


def model(hay, ned, hay_ptr, mutation=None):
    """What the disassembly says the case answers, with one defect planted.
    The strings are character lists; the NUL is appended here."""
    if hay is None or ned is None:
        return {"eax": 1 if mutation == "null_side_one" else 0}
    H = list(hay) + [0]
    N = list(ned) + [0]
    fail = 0xFFFFFFFF if mutation == "result_minus_one" else 0
    result = None
    k = 0
    while True:
        # scan for the needle's first character
        found = False
        while True:
            if H[k] == N[0]:
                found = True
                break
            if H[k] == 0:
                break
            k += 1
        if not found:
            if mutation == "last_match" and result is not None:
                return {"eax": hay_ptr + 2 * result}
            return {"eax": fail}
        # H[k] == N[0]; a NUL here is the empty-needle case
        if H[k] == 0:
            if mutation == "nul_match_success":
                return {"eax": hay_ptr + 2 * k}
            return {"eax": fail}
        # match phase: H[k..] against N[0..] until a difference or a NUL
        h = k
        n = 0
        while H[h] != 0 and N[n] != 0 and H[h] == N[n]:
            h += 1
            n += 1
        # restart checks
        if mutation == "mismatch_order_swapped":
            # the planted model tests the haystack exit before the needle exit
            if H[h] == 0:
                return {"eax": fail}
            if N[n] == 0:
                return {"eax": hay_ptr + 2 * k}
            k += 1
            continue
        if N[n] == 0:
            # the needle ran out: a match at k
            if mutation == "last_match":
                result = k
                k += 1
                continue
            return {"eax": hay_ptr + 2 * k}
        if H[h] == 0:
            if mutation == "haystack_nul_success":
                return {"eax": hay_ptr + 2 * k}
            return {"eax": fail}
        # rewind the needle and resume one past the match start
        k += 2 if mutation == "resume_k_plus_2" else 1


class Rig:
    """One emulator; each case writes the two strings and calls with the ESI
    and EDI values the case asks to preserve."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def buffer_for(self, units):
        data = encode(units)
        buf = self.machine.alloc(len(data) + 16)
        self.machine.mu.mem_write(buf, data)
        return buf, data

    def run(self, case):
        """(hay, ned, esi_in, edi_in): call FUN_00526940 and return the answer,
        the two saved registers and the two buffers read back."""
        hay, ned, esi_in, edi_in = case
        machine = self.machine
        if hay is None:
            hay_buf, hay_data = 0, None
        else:
            hay_buf, hay_data = self.buffer_for(hay)
        if ned is None:
            ned_buf, ned_data = 0, None
        else:
            ned_buf, ned_data = self.buffer_for(ned)
        answer = machine.call(FUNC, ecx=hay_buf, edx=ned_buf, limit=CALL_LIMIT,
                              regs={"esi": esi_in, "edi": edi_in})
        answer &= MASK
        esi_out = machine.mu.reg_read(UC_X86_REG_ESI)
        edi_out = machine.mu.reg_read(UC_X86_REG_EDI)
        memory = (bytes(machine.read(hay_buf, len(hay_data))) if hay_data
                  is not None else None,
                  bytes(machine.read(ned_buf, len(ned_data))) if ned_data
                  is not None else None)
        return {"eax": answer, "esi": esi_out, "edi": edi_out, "memory": memory,
                "hay_ptr": hay_buf, "hay_data": hay_data, "ned_data": ned_data}


def describe(key, got, want):
    if key == "memory":
        for index, (left, right) in enumerate(zip(got, want)):
            if left != right:
                return f"buffer[{index}] changed"
        return f"memory got={got!r} want={want!r}"
    return f"got={got!r} want={want!r}"


MUTATIONS = (
    "null_side_one",
    "result_minus_one",
    "nul_match_success",
    "resume_k_plus_2",
    "mismatch_order_swapped",
    "haystack_nul_success",
    "last_match",
    "pointer_off_by_two",
    "esi_clobbered",
    "edi_clobbered",
    "esi_edi_swapped",
    "memory_written",
)


def fixed_cases(rig):
    """The twelve hand-picked cases; the null sides first, then the match
    shapes, the resume-after-failure and the empty strings."""
    a, b, c = 0x61, 0x62, 0x63
    return [
        (None, None, 0x11111111, 0x22222222),
        ([a, b], None, 0x11111111, 0x33333333),
        (None, [a, b], 0x22222222, 0x22222222),
        ([a, b, c], [b], 0x11111111, 0x22222222),
        ([a, b, c], [c], 0x33333333, 0x11111111),
        ([a, b, c], [a, b, c], 0x11111111, 0x11111111),
        ([a, b], [a, b, c], 0x22222222, 0x33333333),
        ([a, a, b], [a, b], 0x11111111, 0x22222222),
        ([a, b], [], 0x33333333, 0x33333333),
        ([], [a], 0x11111111, 0x22222222),
        ([a, b, a], [a], 0x22222222, 0x11111111),
        ([a, b], [a, b], 0x11111111, 0x33333333),
    ]


def random_case(rng, rig):
    alphabet = [0x61, 0x62, 0x58, 0xE9]             # a, b, X, é
    hay = [rng.choice(alphabet)
           for _ in range(rng.randrange(0, 11))]
    if rng.randrange(2) and hay:
        start = rng.randrange(0, len(hay))
        ned = hay[start:start + rng.randrange(0, 4)]
    else:
        ned = [rng.choice(alphabet) for _ in range(rng.randrange(0, 5))]
    esi_in = rng.choice([0x11111111, 0x22222222, 0x33333333, 0x44444444])
    edi_in = rng.choice([0x11111111, 0x22222222, 0x55555555])
    return (hay, ned, esi_in, edi_in)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        hay, ned, esi_in, edi_in = case
        want = model(hay, ned, got["hay_ptr"], mutation)
        if mutation == "pointer_off_by_two" and want["eax"]:
            want = dict(want, eax=want["eax"] + 2)
        if mutation == "esi_clobbered":
            want["esi"] = 0
        elif mutation == "esi_edi_swapped":
            want["esi"], want["edi"] = edi_in, esi_in
        if mutation == "edi_clobbered":
            want["edi"] = 0
        if mutation == "memory_written":
            want["memory"] = (None if got["memory"][0] is None
                              else b"\0\0" + got["memory"][0][2:],
                              None if got["memory"][1] is None
                              else b"\0\0" + got["memory"][1][2:])
        want["esi"] = want.get("esi", esi_in)
        want["edi"] = want.get("edi", edi_in)
        want["memory"] = want.get("memory", (got["hay_data"], got["ned_data"]))
        for key in ("eax", "esi", "edi", "memory"):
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} wcs_str")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
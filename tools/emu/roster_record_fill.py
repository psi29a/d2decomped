# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_004793c0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python roster_record_fill.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004793c0

`FUN_004793c0` (0x4793c0..0x479462, 0xa3 bytes, RET 0x1c — seven stack
arguments; the record arrives in **EAX**, the first string in **EDI**, the
second in **EBX**; `FUN_0047a6f0` calls it from 0x47a75d and 0x47a822 to
fill a party-roster record, party.md "S->C 0x5b player joins"):

    PUSH EBP ; MOV EBP,ESP ; PUSH ESI
    MOV ESI,EAX ; MOV ECX,EDI ; SUB ESI,EDI      ; ESI = record - string 1
  loop:  MOV DL,[ECX] ; MOV [ESI+ECX],DL ; ADD ECX,1
         TEST DL,DL ; JNZ loop                   ; record+0 = string 1 (inline copy)
    MOV ECX,[EBP+8]  ; MOV [EAX+0x10],ECX        ; arg 1 -> +0x10 (dword)
    MOV EDX,[EBP+0xc] ; MOV [EAX+0x1c],EDX       ; arg 2 -> +0x1c (dword)
    MOV CX,[EBP+0x10] ; MOV [EAX+0x20],CX        ; arg 3 -> +0x20 (word)
    MOV DX,[EBP+0x14] ; MOV [EAX+0x22],DX        ; arg 4 -> +0x22 (word)
    MOV ECX,[EBP+0x18] ; MOV [EAX+0x30],ECX      ; arg 5 -> +0x30 (dword)
    MOV DX,[EBP+0x1c] ; MOV [EAX+0x44],DX        ; arg 6 -> +0x44 (word)
    MOV ECX,EBX ; ... same copy loop ...         ; record+0x46 = string 2
    MOV ECX,[EBP+0x20] ; ... same copy loop ...  ; record+0x4a = string 3 (arg 7)
    CMP byte ptr [EBX],DL                        ; DL is 0: the copy loops end
    JZ 0x47944c                                  ; on the NUL they copied
    PUSH EBX ; PUSH EDI ; ADD EAX,0x66
    PUSH 0x6d4e34 ; PUSH EAX ; CALL 0x6823fd     ; sprintf(record+0x66,
    ADD ESP,0x10 ; POP EBP ; RET 0x1c            ;   "%s {%s}", string 1, string 2)
  0x47944c:
    ... copy loop into record+0x66 ...           ; record+0x66 = string 1 as is
    POP EBP ; RET 0x1c                           ; EAX = record with AL forced to 0

So the record takes the name at +0 and six fields, two short strings at
+0x46/+0x4a, and at +0x66 either the name alone (when string 2 is empty)
or `sprintf("%s {%s}", name, string 2)` — party.md reads +0x66 as the
name, or the name with the account in braces. The answer is what the
sprintf stand-in returns on the formatted path, and the record pointer
with its low byte cleared on the plain path (the copy loop's last byte,
the NUL, lands in AL).

Oracle: hook the CRT's sprintf at 0x6823fd (the caller pops its four
stack arguments itself), place the record at a deliberately unaligned
address, dirty-fill it, pass three NUL-terminated strings, run the
function, then compare the answer, the sprintf trace and the record
snapshot (fields at +0x10/+0x1c/+0x20/+0x30/+0x44, the strings at
+0/+0x46/+0x4a and the buffer at +0x66) against a model built from the
inputs alone. Twelve planted model faults must each be caught.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x4793C0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
LIMIT = 200_000

SPRINTF = 0x6823FD             # the CRT's sprintf; the caller pops its arguments
FMT = 0x6D4E34                 # "%s {%s}"
STUB_ANSWER = 0x5A5A           # what the sprintf stand-in answers
BUF66 = 0x66                   # the formatted-name buffer inside the record
SPAN = 0x140                   # record bytes the function may touch
SENTINEL = 0xDEADBEEF


def model(case, world, mutation=None):
    """What the disassembly says the case produces: (answer token, calls,
    record snapshot). case = (s1, s2, s3, f10, f1c, w20, w22, f30, w44);
    world = {"dest", "s1", "s2", "s3"} pointers the rig handed the call."""
    s1, s2, s3, f10, f1c, w20, w22, f30, w44 = case
    dest = world["dest"]
    plain = (s2 == "")
    if mutation == "empty_test_on_s1":
        plain = (s1 == "")
    elif mutation == "branch_inverted":
        plain = (s2 != "")
    if plain:
        answer = format(dest & 0xFFFFFF00, "#x")   # the record, AL forced to 0
        if mutation == "jz_answer_not_masked":
            answer = format(dest, "#x")
        calls = []
        buf = s1
        if mutation == "buf66_takes_s2":
            buf = s2
    else:
        answer = "S"                                # the sprintf stand-in's answer
        fmt = FMT
        first, second = world["s1"], world["s2"]
        if mutation == "sprintf_args_swapped":
            first, second = second, first
        if mutation == "sprintf_fmt_wrong":
            fmt = FMT + 1
        calls = [("sprintf", dest + BUF66, fmt, first, second)]
        # the stand-in writes nothing: the dirty fill shows through, and
        # +0x66 sits two bytes into a sentinel word, so it reads rotated
        buf = ((SENTINEL >> 16) | (SENTINEL << 16)) & MASK
    name = s1
    if mutation == "name_copy_skipped":
        name = ""
    at46, at4a = s2, s3
    if mutation == "s2_target_swapped":
        at46, at4a = at4a, at46
    if mutation == "s3_copy_skipped":
        at4a = ""
    d20 = ((w22 & 0xFFFF) << 16) | (w20 & 0xFFFF)  # the two word stores back to back
    if mutation == "w22_write_skipped":
        d20 = (SENTINEL << 16) | (w20 & 0xFFFF)
    if mutation == "fields_20_22_swapped":
        d20 = ((w20 & 0xFFFF) << 16) | (w22 & 0xFFFF)
    f10e = f10 & MASK
    if mutation == "f10_masked":
        f10e &= 0xFFFF
    record = {"f10": f10e, "f1c": f1c & MASK, "d20": d20, "f30": f30 & MASK,
              "w44": w44 & 0xFFFF, "name": name, "s46": at46, "s4a": at4a,
              "buf66": buf}
    return (answer, calls, record)


MUTATIONS = (
    "name_copy_skipped",
    "s2_target_swapped",
    "s3_copy_skipped",
    "buf66_takes_s2",
    "empty_test_on_s1",
    "branch_inverted",
    "sprintf_args_swapped",
    "sprintf_fmt_wrong",
    "w22_write_skipped",
    "f10_masked",
    "fields_20_22_swapped",
    "jz_answer_not_masked",
)


def fixed_cases():
    """The twelve hand-picked cases: the plain buffer path, the formatted
    path, the empty string trio, wide fields, words over 0xffff, short and
    equal strings, and the two answers with a high-bit +0x10."""
    return [
        ("hero", "", "gld", 0x11, 0x22, 0x33, 0x44, 0x55, 0x66),
        ("hero", "acc", "gld", 0x11, 0x22, 0x33, 0x44, 0x55, 0x66),
        ("", "", "", 0, 0, 0, 0, 0, 0),
        ("a", "b", "", 1, 2, 3, 4, 5, 6),
        ("name", "acc", "clh", 0x12345678, 0x9abcdef0, 0x11112222,
         0x33334444, 0x55556666, 0x77778888),
        ("x", "y", "z", 0xffff0000, 0x0000ffff, 0x0000ffff, 0xffff0000,
         0xdeadbeef, 0xcafebabe),
        ("lo", "ac", "", 0, 0, 0, 0, 0, 0),
        ("hero", "acc", "guild", 7, 8, 9, 10, 11, 12),
        ("abcd", "abc", "abc", 0x80000000, 0x7fffffff, 0xbeef, 0xbeef, 0, 0),
        ("p", "q", "r", 0xffffffff, 0, 0x1234, 0x5678, 0x1, 0x2),
        ("solo", "", "", 0x55555555, 0xaaaaaaaa, 1, 2, 3, 4),
        ("team", "ac2", "abc", 6, 7, 8, 9, 10, 11),
    ]


def random_case(rng):
    alphabet = "abcXYZ09_ "

    def text(maxlen):
        return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, maxlen)))

    def field():
        return rng.choice([rng.randint(0, 0xFF), rng.randint(0, 0xFFFF),
                           rng.randint(0, 0x123456), rng.randint(0, MASK)])

    return (text(8), text(3), text(3), field(), field(), field(),
            field(), field(), field())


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
        answer, calls, record = model(case, rig.world, mutation)
        want = {"answer": answer, "calls": calls, "record": record}
        for key in ("answer", "calls", "record"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


class Rig:
    """Place the record at an unaligned, dirty-filled address, pass the
    three strings, hook the CRT's sprintf, and call FUN_004793c0 with the
    record in EAX, string 1 in EDI, string 2 in EBX and the seven stack
    arguments."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(SPRINTF, self.on_sprintf, 0)
        self.calls = []
        self.world = {}

    def on_sprintf(self, e):
        self.calls.append(("sprintf", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return STUB_ANSWER

    def put(self, text):
        return self.machine.put(text.encode("latin-1") + b"\0")

    def run(self, case):
        m = self.machine
        self.calls = []
        s1, s2, s3, f10, f1c, w20, w22, f30, w44 = case
        p1, p2, p3 = self.put(s1), self.put(s2), self.put(s3)
        block = m.alloc(SPAN + 0x40, zero=False)
        dest = block + 0x15                       # low byte non-zero on purpose
        for off in range(0, SPAN, 4):
            m.w32(dest + off, SENTINEL)
        self.world = {"dest": dest, "s1": p1, "s2": p2, "s3": p3}
        answer = m.call(FUNC, f10, f1c, w20, w22, f30, w44, p3,
                        regs={"eax": dest, "edi": p1, "ebx": p2},
                        limit=LIMIT)
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        answer &= MASK
        plain = (s2 == "")
        record = {"f10": m.r32(dest + 0x10), "f1c": m.r32(dest + 0x1c),
                  "d20": m.r32(dest + 0x20), "f30": m.r32(dest + 0x30),
                  "w44": m.r32(dest + 0x44) & 0xFFFF,
                  "name": m.cstr(dest), "s46": m.cstr(dest + 0x46),
                  "s4a": m.cstr(dest + 0x4a),
                  "buf66": m.cstr(dest + BUF66) if plain else m.r32(dest + BUF66)}
        token = "S" if answer == STUB_ANSWER else format(answer, "#x")
        return {"answer": token, "calls": list(self.calls), "record": record}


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} roster_record_fill")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
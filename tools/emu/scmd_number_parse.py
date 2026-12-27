# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006c3d20 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scmd_number_parse.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c3d20

`scmd_number_parse` (0x6c3d20..0x6c3d94, 116 bytes, EAX a CMDDEF record,
EDI the text, one stack word a consumed-count output pointer, RET 4;
storm-cmd.md: "number: strtol with flag bit 0, else strtoul, base 0"):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH EBX ; PUSH ESI
    MOV ESI,EAX                      ; the record
    TEST byte ptr [ESI+0x8],0x1      ; the record's signed flag (bit 0)
    MOV dword ptr [EBP-0x4],0        ; the end-pointer local (over saved ECX)
    LEA EBX,[ESI+0x3c]               ; &record->value (+0x3c)
    PUSH 0                           ; base 0, pushed before the branch
    JZ unsigned:
      LEA EAX,[EBP-0x4] ; PUSH EAX ; PUSH EDI ; CALL 0x68676e   ; strtol(text,&end,0)
      JMP done
    unsigned:
      LEA ECX,[EBP-0x4] ; PUSH ECX ; PUSH EDI ; CALL 0x6867b2   ; strtoul(text,&end,0)
    done:
      MOV [EBX],EAX                  ; record->value = the answer (a dword)
      MOV EAX,[EBP-0x4]              ; the end pointer
      ADD ESP,0xc
      TEST EAX,EAX ; JZ fallback     ; no test input takes this branch; it answers
        MOV EDX,[EBP+0x8]            ; strlen(text) through 0x413750 - kept per
        SUB EAX,EDI ; MOV [EDX],EAX  ; the disassembly, never exercised here
        JMP stored
      fallback:                      ; (measured: every tested input leaves a
        PUSH EDI ; CALL 0x413750     ; non-null end pointer; see below)
        MOV ECX,[EBP+0x8] ; MOV [ECX],EAX
    stored:
      MOV EAX,[ESI+0x2c]             ; the record's variable (or 0)
      TEST EAX,EAX ; JZ out
      MOV ESI,[ESI+0x30]             ; its size
      CMP ESI,4 ; JBE ok ; MOV ESI,4 ; ok:
      PUSH ESI ; PUSH EBX ; PUSH EAX ; CALL 0x41d2a0   ; memcpy(var,&value,min(size,4))
    out: POP ESI ; POP EBX ; MOV ESP,EBP ; POP EBP ; RET 4

The only caller is FUN_006c4820 at 0x6c485f (Ghidra XrefsTo 2026-12-24),
the value applier storm-cmd.md describes. The base-0 behaviour was measured
on this function: "42" -> 42/2, "-7" -> 0xfffffff9/2 under strtoul (wrapped)
and the same under strtol, "0x1f" -> 31/4, "010" -> 8/3, "-5x" -> -5/2,
"xx" and "" -> 0/0 (no conversion: the end pointer stays at the start),
" 3" -> 3/2 (whitespace skipped), "+9" -> 9/2, "123456789" -> that value/9.
Prefix edges measured too: "0x", "0X" and "-0x" answer 0 with nothing
consumed (the C99 retry-on-"0" fallback is NOT taken), "08" and "-08" answer
0 consuming the lone zero only, "0o5" answers 0/1.
A signed answer over LONG_MAX ("2147483648", "0xFFFFFFFF") never returns on
the bare emulator - it enters the CRT errno machinery and stops around
0x688d97 inside 3,000,000 instructions; that input class is therefore not
tested here (a full crt_init needs the MPQs this machine lacks).

The oracle leaves every thunk as game.exe's code and reads the three things
the function writes: record->value (+0x3c), *out and the variable bytes.
Records are 0x60-byte blocks pre-filled with 0x11223344 XOR their offset, so
an unclamped copy past +0x40 has a predictable content; variable buffers are
pre-filled 0xF7. Every mutant is caught by a fixed case, so `--count 1`
proves the same as the full run. The mutants: base_ten_always,
octal_treated_decimal, sign_ignored, size_clamp_never, size_clamp_always_4,
value_not_stored, out_not_written, consumed_off_by_one, copy_source_wrong,
copy_skipped, whitespace_not_skipped.

`d2d` has no port of this yet (0 porté); storm-cmd.md traces the module.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C3D20                   # scmd_number_parse
RECORD_SIZE = 0x60                # the probe's record block (over +0x40 too, for mutants)
FILL = 0x11223344                 # record pre-fill: FILL XOR the offset
VAR_FILL = 0xF7F7F7F7             # variable buffer pre-fill
OUT_FILL = 0xDEADBEEF             # the consumed-count word's pre-fill
SIGNED_FLAG = 0x1                 # record +8 bit 0
CALL_LIMIT = 20000

MUTATIONS = ("base_ten_always", "octal_treated_decimal", "sign_ignored",
             "size_clamp_never", "size_clamp_always_4", "value_not_stored",
             "out_not_written", "consumed_off_by_one", "copy_source_wrong",
             "copy_skipped", "whitespace_not_skipped")

OBSERVABLES = ("value", "consumed", "var")
WHITESPACE = " \t\n\v\f\r"


def fill_at(offset):
    """The record's pre-filled dword at a byte offset."""
    return (FILL ^ offset) & 0xFFFFFFFF


VALID_DIGITS = {10: "0123456789", 8: "01234567", 16: "0123456789abcdef"}


def parse(text, mutation=None):
    """C base-0 strtoul/strtol semantics as measured on game.exe: returns
    (value32, end index). No conversion leaves the end at the start (0)."""
    index = 0
    if mutation != "whitespace_not_skipped":
        while index < len(text) and text[index] in WHITESPACE:
            index += 1
    sign = 1
    if mutation != "sign_ignored" and index < len(text) and text[index] in "+-":
        sign = -1 if text[index] == "-" else 1
        index += 1

    def scan(start, base):
        taken = 0
        while start + taken < len(text) \
                and text[start + taken].lower() in VALID_DIGITS[base]:
            taken += 1
        return taken

    base, prefix_len = 10, 0
    if mutation not in ("base_ten_always", "octal_treated_decimal"):
        if text[index:index + 2].lower() == "0x":
            base, prefix_len = 16, 2
        elif text[index:index + 1] == "0":
            base, prefix_len = 8, 1
    taken = scan(index + prefix_len, base)
    if taken == 0 and prefix_len == 2:
        return 0, 0                    # no hex digit after "0x": nothing converts,
                                       # the end stays at the text start ("-0x" -> 0)
    if taken == 0 and prefix_len == 1:
        return 0, index + 1            # a lone "0" converts to zero ("08" -> 0/1,
                                       # "-08" -> 0/2, both measured)
    if taken == 0:
        return 0, 0                    # no conversion at all ("xx", "", "-" too)
    digits = text[index + prefix_len:index + prefix_len + taken]
    value = int(digits, base) * sign
    end = index + prefix_len + taken
    return value & 0xFFFFFFFF, end


class Rig:
    """One emulator; each case builds its record, text and buffers, calls the
    function once and reads back what it wrote."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def setup(self, case):
        m = self.machine
        rec = m.alloc(RECORD_SIZE)
        for offset in range(0, RECORD_SIZE, 4):
            m.w32(rec + offset, fill_at(offset))
        m.w32(rec + 0x8, case["flags"])
        var = m.alloc(16) if case["variable"] else 0
        if var:
            for index in range(4):
                m.w32(var + index * 4, VAR_FILL)
        m.w32(rec + 0x2C, var)
        m.w32(rec + 0x30, case["size"])
        txt = m.alloc(64)
        m.mu.mem_write(txt, case["text"].encode() + b"\0" + bytes(60))
        out = m.alloc(16)
        m.w32(out, OUT_FILL)
        return rec, var, txt, out

    def run(self, rec, var, txt, out):
        m = self.machine
        m.call(FUNC, out, regs={"eax": rec, "edi": txt}, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000       # its RET 4 drops the word
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")

    def observe(self, rec, var, out, size):
        m = self.machine
        return {"value": m.r32(rec + 0x3C),
                "consumed": m.r32(out) if size else None,
                "var": bytes(m.read(var, max(size, 4))) if var else None}


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    value, end = parse(case["text"], mutation)
    if mutation == "consumed_off_by_one" and end:
        end += 1                                       # this mutant counts one more
    stored = fill_at(0x3C) if mutation == "value_not_stored" else value
    consumed = OUT_FILL if mutation == "out_not_written" else end
    var = None
    if case["variable"]:
        count = min(case["size"], 4)                   # the CMP and MOV at 0x6c3d7a
        if mutation == "size_clamp_never":
            count = case["size"]                       # this mutant drops the clamp
        elif mutation == "size_clamp_always_4":
            count = 4                                  # this mutant always takes four
        if mutation == "copy_skipped":
            count = 0                                  # this mutant skips the copy
        recmem = bytearray()                           # the record's memory as it is
        for offset in range(0, RECORD_SIZE, 4):
            recmem += fill_at(offset).to_bytes(4, "little")
        if mutation != "value_not_stored":
            recmem[0x3C:0x40] = value.to_bytes(4, "little")
        start_off = 0x38 if mutation == "copy_source_wrong" else 0x3C
        copied = bytes(recmem[start_off:start_off + count])   # an unclamped copy runs
                                                       # over the pre-filled tail
        window = max(case["size"], 4)
        var = bytearray((VAR_FILL).to_bytes(4, "little") * 4)[:window]
        for index in range(len(copied)):
            var[index] = copied[index]
        var = bytes(var)
    return {"value": stored & 0xFFFFFFFF, "consumed": consumed & 0xFFFFFFFF,
            "var": var}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = []
    cases.append({"text": "42", "flags": SIGNED_FLAG, "size": 4, "variable": True})
    cases.append({"text": "-7", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": "+9", "flags": SIGNED_FLAG, "size": 4, "variable": True})
    cases.append({"text": "0x1f", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": "010", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": "xx", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": " 3", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": "5", "flags": SIGNED_FLAG, "size": 4, "variable": False})
    cases.append({"text": "75", "flags": 0, "size": 1, "variable": True})
    cases.append({"text": "123456789", "flags": SIGNED_FLAG, "size": 8,
                  "variable": True})
    cases.append({"text": "", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": "-", "flags": SIGNED_FLAG, "size": 4, "variable": True})
    cases.append({"text": "-5x", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": "0x", "flags": 0, "size": 4, "variable": True})
    cases.append({"text": "-08", "flags": SIGNED_FLAG, "size": 4, "variable": True})
    return cases


def random_case(rng):
    """A random in-range number text with a random record shape."""
    signed = bool(rng.randrange(2))
    style = rng.choice(("dec", "dec", "hex", "oct"))
    magnitude = rng.randrange(0, 1 << (28 if signed else 30))
    digits = {"dec": str(magnitude), "hex": hex(magnitude)[2:],
              "oct": oct(magnitude)[2:]}[style]
    prefix = {"dec": "", "hex": "0x", "oct": "0"}[style]
    sign = rng.choice(("", "-", "+")) if magnitude or rng.randrange(2) else ""
    text = rng.choice(("", " ")) + sign + prefix + digits + rng.choice(("", "x"))
    return {"text": text, "flags": (SIGNED_FLAG if signed else 0) |
            rng.choice((0, 0x30000, 0x100)),
            "size": rng.randrange(1, 9), "variable": bool(rng.randrange(2))}


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rec, var, txt, out = rig.setup(case)
            rig.run(rec, var, txt, out)
            got = rig.observe(rec, var, out, case["size"])
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} scmd_number_parse")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
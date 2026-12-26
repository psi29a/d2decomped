# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0043e900 (product_code_scan) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python product_code_scan.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043e900

FUN_0043e900 (`0x43e900..0x43e9c6`, one stack argument, `RET 4`) is the scan
chatdlg.md:91 describes. It measures its argument with `strlen`
(FUN_00413750), then walks the bytes collecting letters and digits into a
16-byte frame buffer at EBP-0x40C: '-' (0x2d) and space (0x20) are skipped
without breaking the run, any other non-alphanumeric resets it, and the
remaining-length gate (`len − index` against `16 − count`) ends the scan
early once fewer bytes stay than the buffer still needs. A full buffer gets
a NUL at +0x10 and goes to the decoder FUN_00449920 (ECX the buffer, one
stack word; chatdlg.md names its alphabet at 0x6d59f0 and the checksum): a
nonzero answer whose dword beside the stack word is 6, 7, 0xA or 0xC returns
1 from the function, anything else resets the run and the scan continues to
the end, which returns 0. An empty or all-skipped input never decodes.

## The oracle

The argument string is planted per case in an allocated block, `strlen` is
answered by reading it back, and the decoder is hooked: it records the buffer
string and its frame offset, writes the case's product dword beside its stack
word and answers with the scripted ok flag, so the game's own reads decide
the return value. The expected trace is a Python scan that mirrors the byte
comparisons of the disasm (signed ranges included).

Fixed cases cover a plain 16-letter run, a longer string whose first run
decodes to a non-matching product, dashes and spaces inside a run, lowercase
and digits, the product 0xC matching, a failed decode followed by a matching
one, an exactly-16-byte input (the length-gate boundary), the empty string
and a short one. Random cases re-roll lengths, alphabets (including '.', '#'
and '/' as reset characters) and decoder answers.

`--mutation-check` flips one expectation per defect; some case catches each:
`dash_reset`, `space_not_skipped`, `upper_only`, `boundary_off_by_one`,
`products_missing_0xc`, `products_add_extra`, `decode_ptr_wrong`,
`early_stop_on_first_decode`, `last_char_dropped`, `scan_skips_first`.

d2d has no counterpart: the check runs in the Battle.net chat dialog
(chatdlg.md), which d2d does not implement.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43E900
STRLEN = 0x413750             # measures the argument; one stack word, self-cleaning
DECODE = 0x449920             # ECX the buffer, one stack word; answers ok + product
BUF_AT = -0x40C               # the 16-byte frame buffer by its EBP offset
RUN_LEN = 16
PRODUCTS = (6, 7, 0xA, 0xC)

CALL_LIMIT = 4000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Answers strlen and records the buffer strings the decoder receives."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.decodes = []

        machine.hook(STRLEN, self.on_strlen, 1)
        machine.hook(DECODE, self.on_decode, 1)

    def reset(self, case):
        self.events = []
        self.decodes = list(case["decodes"])

    def on_strlen(self, m):
        text = m.cstr(m.arg(0))
        self.events.append(("len", _u32(m.arg(0))))
        return len(text)

    def on_decode(self, m):
        ecx = _u32(self.m.mu.reg_read(emu.UC_X86_REG_ECX))
        ebp = _u32(self.m.mu.reg_read(emu.UC_X86_REG_EBP))
        self.events.append(("decode", m.cstr(ecx), ecx - ebp))
        ok, product = self.decodes.pop(0) if self.decodes else (True, 5)
        if ok:
            self.m.w32(_u32(m.arg(0)) + 4, product)
        return 1 if ok else 0


def prepare(machine, case):
    """Plant the argument string; nothing else is global here."""
    addr = _u32(machine.alloc(len(case["text"]) + 8))
    machine.mu.mem_write(addr, case["text"].encode("latin-1") + b"\0")
    case["_addr"] = addr


def simulate(case, mutation=None):
    """(events, expected EAX); the walk of the disasm with one bent expectation."""
    text = case["text"]
    if mutation == "last_char_dropped":
        text = text[:-1]
    start = 1 if mutation == "scan_skips_first" else 0
    decodes = list(case["decodes"])

    events = [("len", case["_addr"])]
    count = len(text)
    if count <= 0:
        return events, 0

    buffer = []
    remaining = count
    index = start
    answer = 0
    while True:
        if index >= count:                       # the walk ends where the string does
            break
        need = RUN_LEN - len(buffer)
        gate = remaining - (1 if mutation == "boundary_off_by_one" else 0)
        if gate < need:
            break
        char = text[index]
        full = False
        if ("A" <= char <= "Z" or "0" <= char <= "9"
                or ("a" <= char <= "z" and mutation != "upper_only")):
            buffer.append(char)
            full = len(buffer) == RUN_LEN
        elif char == "-" and mutation != "dash_reset":
            pass                                 # a skipped byte keeps the run
        elif char == " " and mutation != "space_not_skipped":
            pass
        else:
            buffer = []                          # any other byte resets the run

        if full:
            events.append(("decode", "".join(buffer),
                           -0x40B if mutation == "decode_ptr_wrong" else BUF_AT))
            ok, product = decodes.pop(0) if decodes else (True, 5)
            products = PRODUCTS
            if mutation == "products_missing_0xc":
                products = (6, 7, 0xA)
            elif mutation == "products_add_extra":
                products = PRODUCTS + (5,)
            if ok and product in products:
                answer = 1
                break
            buffer = []
            if mutation == "early_stop_on_first_decode":
                break

        remaining -= 1
        index += 1
        if index >= count:
            break
    return events, answer


def describe(case):
    return f"text={case['text'][:24]!r} decodes={case['decodes']}"


def fixed_cases():
    """One shape per branch; the strings are what each gate needs."""
    def case(text, decodes=()):
        return {"text": text, "decodes": list(decodes)}

    return [
        case("ABCDEFGHIJKLMNOP", [(True, 7)]),           # a plain 16-letter run matches
        case("ABCDEFGHIJKLMNOPQRSTU", [(True, 5)]),      # a product outside the set resets
        case("AB-CD EF GHIJK L MN OPQRSTUV", []),        # dashes and spaces inside the run
        case("abcdefghijklmnop", [(True, 6)]),          # lowercase alone still fills it
        case("0123456789abcdEFgh", [(True, 0xC)]),       # digits then letters, product 0xC
        case("ABCDEFGHIJKLMNOP" "qrstuvwxyz012345",      # a failed decode, then a match
             [(False, 5), (True, 6)]),
        case("QRSTUVWXYZabcdef", []),                    # exactly 16 bytes: the gate boundary
        case("", []),                                    # nothing to scan
        case("ABC"),                                     # shorter than the buffer
    ]


def random_case(rng):
    alphabet = [chr(code) for code in range(32, 127)]
    length = rng.randrange(0, 41)
    text = "".join(rng.choice(alphabet) for _ in range(length))
    decodes = []
    for _ in range(rng.randrange(0, 3)):
        decodes.append((rng.randrange(4) != 0,
                        rng.choice(PRODUCTS + (5, 5))))
    return {"text": text, "decodes": decodes}


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    prepare(machine, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")

    want_events, want_eax = simulate(case, mutation)
    eax = machine.call(FUNC, case["_addr"], limit=CALL_LIMIT,
                       regs={"esi": 0xE51E51E5, "edi": 0xED1ED1ED,
                             "ebx": 0xEB3EB3EB})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    for reg, keep in ((UC_X86_REG_ESI, 0xE51E51E5), (UC_X86_REG_EDI, 0xED1ED1ED),
                      (UC_X86_REG_EBX, 0xEB3EB3EB)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if _u32(eax) != want_eax & 0xFFFFFFFF:
        raise CaseFailure(f"{label}: EAX {eax:#x}, the model says {want_eax:#x}")
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 8   # RET_MAGIC plus one argument
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 8:                               # RET 4 pops the return word too
        raise CaseFailure(f"{label}: ESP {sp:#x}, the stub wants {entry_sp + 8:#x}")


CLAIMS = (
    "dash_reset",
    "space_not_skipped",
    "upper_only",
    "boundary_off_by_one",
    "products_missing_0xc",
    "products_add_extra",
    "decode_ptr_wrong",
    "early_stop_on_first_decode",
    "last_char_dropped",
    "scan_skips_first",
)


def main():
    parser = argparse.ArgumentParser(description="the chat product-code scan")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} product_code_scan")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
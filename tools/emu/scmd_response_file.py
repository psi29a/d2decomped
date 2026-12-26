# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify scmd_response_file (FUN_006c3f50) against game.exe.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u scmd_response_file.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 006c3f50

FUN_006c3f50 (0x6c3f50..0x6c4010, 191 bytes) is the Storm response file
reader of storm-cmd.md:158 - the `@` token that is not quoted hands its rest
here (storm-cmd.md:95; SOURCE/SCMD.CPP). Sole caller FUN_006c4bc0. EAX the
file name, stack the state, the cursor's address and the extra and error
callbacks; RET 0x10 (the disassembly is 0x6c3f50..0x6c400c):

- CreateFileA (IAT 0x6cc19c) with name, GENERIC_READ 0x80000000,
  FILE_SHARE_READ 1, a null security attribute, OPEN_EXISTING 3 and
  0x8000000; -1 is the only tested failure. With a null error callback
  nothing is reported and the function returns 0; otherwise FUN_006c3e10
  runs first (EDI 0x6e, EBX the name, stack the error callback).
- GetFileSize (IAT 0x6cc2f0), then SMemAlloc(size + 1, ".\SOURCE\SCMD.CPP"
  at 0x6fcc30, line 0x153, flags 0) whose null answer is not checked;
  ReadFile (IAT 0x6cc1a4: the handle, the block, the whole size, the byte
  count out-pointer and no overlap) whose result is not checked either;
  CloseHandle (IAT 0x6cc134).
- The block gets a NUL at the byte count ReadFile wrote - not at the size -
  and FUN_006c4ec0 tokenises it in the same state (ECX the address of the
  block-pointer local, EDX the state, stack the cursor address, the extra
  and error callbacks). SMemFree(block, tag, line 0x164, 0) runs through
  FUN_00412650 and the process answer is EAX.

The oracle hooks the four imports through their IAT slots and the four code
callees, fills every allocated block with a pattern so a misplaced NUL shows,
and compares the event trace, the block contents, the final EAX and kept
EBX/ESI/EDI plus ESP against the model. Ten mutants - `fail_report_skipped`,
`fail_code_wrong`, `null_cb_reported`, `open_flags_bent`, `alloc_size_off`,
`read_count_is_nread`, `nul_skipped`, `short_nul_position`,
`process_args_rotated` and `result_not_forwarded` - each diverge on a fixed
case (the self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EDX, UC_X86_REG_ECX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C3F50                 # scmd_response_file: EAX the name, RET 0x10

IAT_CREATE = 0x6CC19C           # CreateFileA(name, ..., template), ret 0x1c
IAT_FILE_SIZE = 0x6CC2F0        # GetFileSize(handle, high), ret 8
IAT_READ = 0x6CC1A4             # ReadFile(h, block, size, &count, 0), ret 0x14
IAT_CLOSE = 0x6CC134            # CloseHandle, ret 4

SMEM_ALLOC = 0x413020           # (size, tag, line, flags), ret 0x10
SMEM_FREE = 0x412650            # (block, tag, line, flags), ret 0x10
ERROR_REPORT = 0x6C3E10         # (EDI code, EBX text, stack callback), ret 4
TOKENISE = 0x6C4EC0             # (ECX &block_ptr, EDX state; 3 words), ret 0xc

TAG = b".\\SOURCE\\SCMD.CPP"    # the string at 0x6fcc30
LINE_ALLOC = 0x153              # storm-cmd.md:162 "the whole file is read"
LINE_FREE = 0x164               # storm-cmd.md:162 "and freed"
OPEN_ARGS = (0x80000000, 1, 0, 3, 0x8000000, 0)   # access..template
FAIL_CODE = 0x6E                # the code FUN_006c3e10 reports on -1

FILL = 0xB7                     # what every allocated block is pre-filled with

MASK = 0xFFFFFFFF
PROC_SENTINEL = 0x5A5A0001      # a process answer that shows in EAX

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# call() writes the return word plus four stack arguments; RET 0x10 pops all
# five, so the function leaves ESP at the entry value plus 4 + 0x10.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 20
EXIT_ESP = ENTRY_SP + 4 + 0x10

CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def cstr_bytes(machine, addr):
    """Emu.cstr decodes latin-1; the model compares bytes."""
    return machine.cstr(addr).encode("latin-1")


def model(case, defect=None):
    """The events, the final EAX and the block contents; a claim bends one."""
    flags = 0x4000000 if defect == "open_flags_bent" else OPEN_ARGS[4]
    events = [("open", case["name"], *OPEN_ARGS[:4], flags, OPEN_ARGS[5])]
    if not case["open_ok"]:
        reported = case["errcb"] != 0
        if defect == "null_cb_reported":
            reported = True
        if defect == "fail_report_skipped":
            reported = False
        if reported:
            code = 0x6F if defect == "fail_code_wrong" else FAIL_CODE
            events.append(("report", code, case["errcb"]))
        return events, 0, None

    size = case["size"]
    written = min(size, case["nread"], len(case["text"]))
    events.append(("size_query", case["handle"], 0))
    alloc_size = size if defect == "alloc_size_off" else size + 1
    count = written if defect == "read_count_is_nread" else size
    events.append(("alloc", case["block"], alloc_size, TAG, LINE_ALLOC, 0))
    events.append(("read", case["handle"], case["block"], count, written))
    events.append(("close", case["handle"]))

    text = case["text"][:written]
    if defect == "process_args_rotated":
        forwarded = (case["extra"], case["errcb"], case["cursor"])
    else:
        forwarded = (case["cursor"], case["extra"], case["errcb"])
    events.append(("process", case["state"], *forwarded, text))
    events.append(("free", case["block"], TAG, LINE_FREE, 0))

    data = case["text"][:written]
    filler = bytes([FILL])
    if defect == "nul_skipped":
        want = data + filler * (size + 1 - written)
    elif defect == "short_nul_position":
        want = data + filler * (size - written) + b"\0"
    else:
        want = data + b"\0" + filler * (size - written)
    eax = 0 if defect == "result_not_forwarded" else case["proc_ret"]
    return events, eax, want


def prepare(machine, case):
    """Fresh blocks per run; the defaults fill in what a case leaves open."""
    if "size" not in case:
        case["size"] = len(case["text"])
    if "nread" not in case:
        case["nread"] = len(case["text"])
    name_block = machine.alloc(0x40)
    machine.mu.mem_write(name_block, case["name"] + b"\0")
    case["name_ptr"] = name_block
    case["state"] = machine.alloc(0x20)
    case["cursor"] = machine.alloc(0x20)
    case["extra"] = machine.alloc(0x20)
    case["errcb"] = 0 if case.get("null_cb") else machine.alloc(0x20)
    case["block"] = machine.alloc(case["size"] + 0x40)


def describe(case):
    return (f"name={case['name']!r} open={case['open_ok']} "
            f"nread={case['nread']}/{case['size']}")


class Rig:
    """Feeds the file knobs to the four imports and records every call."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.blocks = []
        self.handle = 0
        self.open_ok = True
        self.size = 0
        self.text = b""
        self.nread = 0
        self.proc_ret = 0

        machine.hook(SMEM_ALLOC, self.alloc, 4)
        machine.hook(SMEM_FREE, self.free_block, 4)
        machine.hook(ERROR_REPORT, self.report, 1)
        machine.hook(TOKENISE, self.process, 3)
        for iat, name, handler in (
                (IAT_CREATE, "CreateFileA", self.create),
                (IAT_FILE_SIZE, "GetFileSize", self.size_query),
                (IAT_READ, "ReadFile", self.read),
                (IAT_CLOSE, "CloseHandle", self.close)):
            machine.slots[machine.r32(iat)] = (name, handler)

    def reset(self, case):
        self.events = []
        self.blocks = [case["block"]]
        self.handle = case["handle"]
        self.open_ok = case["open_ok"]
        self.size = case["size"]
        self.text = case["text"]
        self.nread = case["nread"]
        self.proc_ret = case["proc_ret"]

    def create(self, c):
        name = cstr_bytes(c, c.arg(0))
        self.events.append(("open", name, *(c.arg(i) & MASK for i in range(1, 7))))
        return (self.handle if self.open_ok else 0xFFFFFFFF), 7

    def size_query(self, c):
        self.events.append(("size_query", c.arg(0) & MASK, c.arg(1) & MASK))
        return self.size, 2

    def alloc(self, m):
        size = m.arg(0) & MASK
        block = self.blocks.pop(0)
        m.mu.mem_write(block, bytes([FILL]) * size)
        self.events.append(("alloc", block, size, cstr_bytes(m, m.arg(1)),
                            m.arg(2) & MASK, m.arg(3) & MASK))
        return block

    def free_block(self, m):
        self.events.append(("free", m.arg(0) & MASK, cstr_bytes(m, m.arg(1)),
                            m.arg(2) & MASK, m.arg(3) & MASK))
        return 0

    def report(self, m):
        code = m.mu.reg_read(UC_X86_REG_EDI) & MASK
        self.events.append(("report", code, m.arg(0) & MASK))
        return 0

    def process(self, m):
        block = m.r32(m.mu.reg_read(UC_X86_REG_ECX) & MASK)
        state = m.mu.reg_read(UC_X86_REG_EDX) & MASK
        self.events.append(("process", state, m.arg(0) & MASK, m.arg(1) & MASK,
                            m.arg(2) & MASK, cstr_bytes(m, block)))
        return self.proc_ret

    def read(self, c):
        data = self.text[:min(c.arg(2) & MASK, self.nread)]
        block = c.arg(1) & MASK
        c.mu.mem_write(block, data)
        c.w32(c.arg(3), len(data))
        self.events.append(("read", c.arg(0) & MASK, block,
                            c.arg(2) & MASK, len(data)))
        return 1, 5

    def close(self, c):
        self.events.append(("close", c.arg(0) & MASK))
        return 1, 1


def fixed_cases():
    """The failure and edge runs; the rest varies per case."""
    base = {"name": b"-switches.cfg", "text": b"-enc4\r\n-x y\r\n"}

    def make(**over):
        case = dict(base)
        defaults = {"open_ok": True, "handle": 0x1234, "proc_ret": PROC_SENTINEL}
        for key, value in defaults.items():
            case.setdefault(key, value)
        case.update(over)
        return case

    return [
        make(seed=0),
        make(seed=1, name=b"empty.cfg", text=b"", size=0, nread=0),
        make(seed=2, open_ok=False),
        make(seed=3, open_ok=False, null_cb=True),
        make(seed=4, text=b"-enc8\r\n-longer line here\r\n", nread=9),
        make(seed=5, proc_ret=0),
    ]


def random_case(rng):
    length = rng.randrange(0, 64)
    name = bytes(rng.choice(b"abcdefgh-.") for _ in range(rng.randrange(3, 20)))
    text = bytes(rng.choice(b"abc -/\t\r\n;\"") for _ in range(length))
    return {"seed": rng.getrandbits(31), "name": name, "text": text,
            "open_ok": rng.randrange(8) != 0,
            "null_cb": rng.randrange(4) == 0,
            "handle": 0x100 + rng.randrange(0x400),
            "proc_ret": rng.choice((0, PROC_SENTINEL, rng.getrandbits(31) | 1)),
            "size": len(text),
            "nread": len(text) if rng.randrange(4) else rng.randrange(0, length + 1)}


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    prepare(machine, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_block = model(case, mutation)

    eax = machine.call(FUNC, case["state"], case["cursor"], case["extra"],
                       case["errcb"], limit=CALL_LIMIT,
                       regs={"eax": case["name_ptr"], "esi": ESI_KEEP,
                             "edi": EDI_KEEP, "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
    if want_block is not None:
        got = bytes(machine.read(case["block"], case["size"] + 1))
        if got != want_block:
            raise CaseFailure(
                f"{label}: block {got!r}, model says {want_block!r}")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, RET 0x10 wants {EXIT_ESP:#x}")


CLAIMS = (
    "fail_report_skipped",
    "fail_code_wrong",
    "null_cb_reported",
    "open_flags_bent",
    "alloc_size_off",
    "read_count_is_nread",
    "nul_skipped",
    "short_nul_position",
    "process_args_rotated",
    "result_not_forwarded",
)


def main():
    parser = argparse.ArgumentParser(description="the Storm response file")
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} scmd_response_file")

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
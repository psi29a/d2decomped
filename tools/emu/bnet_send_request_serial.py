# SPDX-License-Identifier: GPL-3.0-or-later
r"""bnet_send_request_serial against game.exe (FUN_0044a4e0).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u bnet_send_request_serial.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0044a4e0

FUN_0044a4e0 (bnet_send_request_serial) packs and sends one MCP request on two
strings and a request id: `__fastcall` (ECX the first string, EDX the second),
one stack word (the id, used as a word) and `RET 4`. Both call sites raise the
serial word DAT_0070cd60 past it (wrap-skip loop) and push it - FUN_00405C30's
neighbour at 0x440066 and the bn-poll handshake at 0x4417e7 with client +0x1f
and client +0x245 (bn-poll.md "State 1"). Flow from the disassembly
(0x44a4e0..0x44a580):

- publish_arg_79929c FUN_00449bf0(0) runs first (one stack word).
- A frame goes up at [EBP-0x408]: byte 0x4, the id's word after it, and the id
  also lands in DAT_00798f8c; a length dword at [EBP-4] starts at zero. The
  string copier FUN_0044a170 (mcp-connect.md: ECX string, EDX the length
  pointer, destination in EDI, the limit 0x400 on the stack, `ret 4`) appends
  the first string to the frame and then the second at the returned end.
- When [EBP-4] + 3 reaches 0xFFFF or more (unsigned, carry of CMP against
  0xffff) the line 0xe9 report runs: assert_caller_address FUN_00408090, then
  the report FUN_00408a60 with the empty string 0x6cc837 and that address,
  then exit -1 through FUN_00681e09.
- Otherwise (and after the exit stub returns in emulation) the packet goes out
  through FUN_006bc8a0([0x798fb4], frame, total length) (`ret 0xc`, same shape
  as bnet_send_request_ladder_data.md), whose answer is the final EAX.

The copier is hooked with per-case string sizes and applies them to the length
slot itself, so game.exe's own bound check runs on the modelled totals; every
other callee is a recording stub. The observables are the call trace, the frame
header and the length slot read back after the call, DAT_00798f8c (word write,
high half kept), the final EAX/EIP/ESP and the kept ESI/EDI sentinels. Ten
mutants - `publish_skipped`, `frame_id_not_stored`, `opcode_wrong`,
`copy_limit_wrong`, `copy_dest_chain_broken`, `len_check_ignores_header`,
`boundary_strict`, `exit_word_wrong`, `send_len_missing_header` and
`send_ret_clobbered` - each diverge on a fixed case (the self-check proves it)
and are caught at the default count and at `--count 1`. Checks game.exe only:
d2d has no counterpart of this sender yet.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44A4E0                 # bnet_send_request_serial: ECX, EDX + id word, RET 4
PUBLISH = 0x449BF0              # publish_arg_79929c: one stack word (names.tsv)
COPY = 0x44A170                 # the string copier: ECX, EDX length pointer, EDI dst, ret 4
SEND = 0x6BC8A0                 # FUN_006bc8a0(object, frame, length): ret 0xc
ASSERT_RET = 0x408090           # assert_caller_address: returns its own call site
REPORT = 0x408A60               # the report callee; the caller clears its words itself
EXIT_STUB = 0x681E09            # exit(-1); one stack word

G_ID = 0x798F8C                 # the request id the replies compare against
G_CTX = 0x798FB4                # the object the send takes as its first word
REPORT_STRING = 0x6CC837        # the empty string; line number 0xe9
ASSERT_SITE = 0x44A554          # the address assert_caller_address hands back
OPCODE = 0x04                   # this function's packet byte; its sibling sends 0x6
LIMIT = 0x400

MASK = 0xFFFFFFFF
ESI_KEEP = 0xE51E51E5           # the function saves and restores both registers
EDI_KEEP = 0xED1ED1ED
FRAME_PRESET = 0x1DE00000       # preset over the frame word; its top byte must survive

CALL_LIMIT = 2000               # no loops in the frame code; slack for the stubs

# call() with one stack word leaves the return word at BASE - 8, so EBP sits
# twelve bytes under the stack top and every frame slot is a fixed offset.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 8             # the return word above the one argument
EBP_VALUE = ENTRY_SP - 4        # the function's own EBP once it pushed it
FRAME_ADDR = EBP_VALUE - 0x408  # byte OPCODE, then the id word
DEST_ONE = EBP_VALUE - 0x405    # where the copier puts the first string
LEN_SLOT = EBP_VALUE - 0x4      # the running length


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks every callee; the copier applies its case's sizes to the length slot."""

    def __init__(self, machine):
        self.events = []
        self.sizes = (0, 0)     # the two string lengths of the case in flight
        self.cursor = 0
        self.send_ret = 0
        machine.hook(PUBLISH, self.publish, 1)
        machine.hook(COPY, self.copy, 1)
        machine.hook(SEND, self.send, 3)
        machine.hook(ASSERT_RET, self.assert_ret, 0)
        machine.hook(REPORT, self.report, 0)
        machine.hook(EXIT_STUB, self.exit_stub, 1)

    def publish(self, machine):
        self.events.append(("publish", machine.arg(0)))
        return 0

    def copy(self, machine):
        size = self.sizes[self.cursor]
        self.cursor += 1
        src = machine.mu.reg_read(UC_X86_REG_ECX)
        dest = machine.mu.reg_read(UC_X86_REG_EDI)
        len_ptr = machine.mu.reg_read(UC_X86_REG_EDX)
        machine.w32(len_ptr, (machine.r32(len_ptr) + size + 1) & MASK)
        self.events.append(("copy", src, dest, machine.arg(0)))
        return (dest + size + 1) & MASK      # "returns the byte after it"

    def send(self, machine):
        self.events.append(("send", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.send_ret

    def assert_ret(self, machine):
        self.events.append(("assert",))
        return ASSERT_SITE

    def report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1)))
        return 0                             # the caller clears its own words

    def exit_stub(self, machine):
        self.events.append(("exit", machine.arg(0)))
        return 0


def model(case, defect=None):
    """The events and the final EAX; a claim bends this prediction."""
    str1 = case["str1"] & MASK
    str2 = case["str2"] & MASK
    s1 = case["s1_len"] & MASK
    s2 = case["s2_len"] & MASK
    events = []
    if defect != "publish_skipped":
        events.append(("publish", 0))
    dest_two = (DEST_ONE + s1 + 1) & MASK
    if defect == "copy_dest_chain_broken":
        dest_two = DEST_ONE
    limit = 0x3FF if defect == "copy_limit_wrong" else LIMIT
    events.append(("copy", str1, DEST_ONE, limit))
    events.append(("copy", str2, dest_two, limit))
    total = (s1 + s2 + 2) & MASK             # the length slot after both copies
    packet = (total + 3) & MASK              # with the three header bytes
    if defect == "len_check_ignores_header":
        fatal = total >= 0xFFFF
    elif defect == "boundary_strict":
        fatal = packet > 0xFFFF
    else:
        fatal = packet >= 0xFFFF             # CMP against 0xffff, carry skipped
    send_len = 0 if defect == "send_len_missing_header" else packet
    if fatal:
        events.append(("assert",))
        events.append(("report", REPORT_STRING, ASSERT_SITE))
        events.append(("exit", (0 if defect == "exit_word_wrong" else MASK) & MASK))
        send_len = 0                         # the exit stub's answer rides along
    events.append(("send", case["obj"] & MASK, FRAME_ADDR, send_len & MASK))
    eax = case["send_ret"] & MASK
    if defect == "send_ret_clobbered":
        eax = 0
    return events, eax


def fixed_cases():
    """The normal path, a deep over-run, the exact 0xffff boundary and the word
    below it; ids exercise both halves of DAT_00798f8c."""
    return [
        {"str1": 0x401000, "str2": 0x401100, "s1_len": 3, "s2_len": 5,
         "req_id": 0x2F1A, "obj": 0xBEEFCAFE, "send_ret": 0x77},
        {"str1": 0x401200, "str2": 0x401300, "s1_len": 0x9000, "s2_len": 0x8000,
         "req_id": 1, "obj": 0x790F00, "send_ret": MASK},
        {"str1": 0x401400, "str2": 0x401500, "s1_len": 0x7FFD, "s2_len": 0x7FFD,
         "req_id": 0xBEEF, "obj": 0x123456, "send_ret": 9},
        {"str1": 0x401600, "str2": 0x401700, "s1_len": 0x7FFC, "s2_len": 0x7FFD,
         "req_id": 0xDEADBEEF, "obj": MASK ^ 1, "send_ret": 0},
    ]


def random_case(rng):
    pool = [0, 1, 3, 0x7FFC, 0x7FFD, 0x8000, rng.getrandbits(16), rng.getrandbits(32)]
    return {
        "str1": rng.choice([rng.getrandbits(24) | 0x400000, rng.getrandbits(32)]),
        "str2": rng.choice([rng.getrandbits(24) | 0x500000, rng.getrandbits(32)]),
        "s1_len": rng.choice(pool),
        "s2_len": rng.choice(pool),
        "req_id": rng.choice([rng.getrandbits(32), 1, 0xFFFF, 0x10000]),
        "obj": rng.choice([rng.getrandbits(32), 0xBEEFCAFE]),
        "send_ret": rng.choice([rng.getrandbits(32), 1, 0]),
    }


def describe(case):
    return (f"lens=({case['s1_len'] & MASK},{case['s2_len'] & MASK}) "
            f"id={case['req_id'] & MASK:#x}")


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    machine.w32(G_ID, 0x9F3C0000)            # the high half must survive a word write
    machine.w32(G_CTX, case["obj"] & MASK)
    machine.w32(FRAME_ADDR, FRAME_PRESET)
    rig.events = []
    rig.sizes = (case["s1_len"] & MASK, case["s2_len"] & MASK)
    rig.cursor = 0
    rig.send_ret = case["send_ret"] & MASK
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax = model(case, mutation)

    eax = machine.call(FUNC, case["req_id"], ecx=case["str1"], edx=case["str2"],
                       regs={"esi": ESI_KEEP, "edi": EDI_KEEP}, limit=CALL_LIMIT)
    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")

    total = (case["s1_len"] + case["s2_len"] + 2) & MASK
    if machine.r32(LEN_SLOT) != total:
        raise CaseFailure(f"{label}: the length slot is {machine.r32(LEN_SLOT):#x},"
                          f" want {total:#x}")
    id_word = case["req_id"] & 0xFFFF
    stored = machine.r32(G_ID)
    if stored != ((stored & 0xFFFF0000) | (id_word if mutation != "frame_id_not_stored"
                                          else 0)):
        raise CaseFailure(f"{label}: DAT_00798f8c is {stored:#x},"
                          f" want the id word {id_word:#x} over a kept high half")
    if machine.r32(G_ID) >> 16 != 0x9F3C:
        raise CaseFailure(f"{label}: DAT_00798f8c's high half moved")
    opcode = 0x06 if mutation == "opcode_wrong" else OPCODE
    header = (FRAME_PRESET & 0xFF000000) | ((id_word << 8) & 0xFFFF00) | opcode
    if machine.r32(FRAME_ADDR) != header:
        raise CaseFailure(f"{label}: the frame header is {machine.r32(FRAME_ADDR):#x},"
                          f" want {header:#x}")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != ENTRY_SP + 4 + 4:
        raise CaseFailure(f"{label}: ESP {sp:#x}, RET 4 wants {ENTRY_SP + 8:#x}")


CLAIMS = (
    "publish_skipped",
    "frame_id_not_stored",
    "opcode_wrong",
    "copy_limit_wrong",
    "copy_dest_chain_broken",
    "len_check_ignores_header",
    "boundary_strict",
    "exit_word_wrong",
    "send_len_missing_header",
    "send_ret_clobbered",
)


def main():
    parser = argparse.ArgumentParser(description="the MCP serial request sender")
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
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} bnet_send_request_serial")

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
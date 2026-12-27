# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044a380 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_send_charlogon.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044a380

`bnet_send_charlogon` (the gap map's 125 bytes at 0x44a380, last instruction
the bare RET at 0x44a3fc; ECX the character name string, no stack argument):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x408 ; PUSH ESI ; PUSH EDI ; PUSH 0x0
    ESI := ECX ; CALL 0x449bf0                    ; the publish helper, one word 0
    PUSH 0x400 ; LEA EDX,[EBP-0x4]                ; the limit and the length local
    MOV ECX,ESI ; LEA EDI,[EBP-0x407]             ; the packet starts at EBP-0x408
    MOV dword [EBP-0x4],0                         ; the length starts at 0
    MOV byte [EBP-0x408],0x7                      ; the CHARLOGON opcode (battlenet.md:149)
    CALL 0x44a170                                 ; append the string, NUL included
                                                  ; (mcp-connect.md:148; runs as real code)
    EAX := [EBP-0x4] + 1                          ; the packet size with its opcode byte
    CMP EAX,0xffff ; JC send                      ; over it: the line-0x26 assert pair
                                                  ; (0x408090, 0x408a60, string 0x6cc837) and exit(-1)
 send: ECX := [0x798fb4]                          ; the realm connection
    PUSH EAX ; LEA EAX,[EBP-0x408] ; PUSH EAX ; PUSH ECX
    CALL 0x6bc8a0                                 ; the MCP send thunk (bnet-send-request-ladder-data.md)
    MOV ESP,EBP ; POP EBP ; RET                   ; its answer is this function's answer

So it builds a 2-byte-plus-string packet: the opcode 0x07 at [EBP-0x408],
the name string with its NUL appended by the real FUN_0044a170, and hands
the realm connection, the packet and its total length (string size + 2) to
the send thunk, whose answer it returns. Its one caller is FUN_00449e10 at
0x449e16 (XrefsTo on 2026-12-24), the CHARLOGON entry point mcp-connect.md:143
documents ("FUN_0044a380 (ECX a), the 0x07 CHARLOGON sender"); battlenet.md:149
lists this function for opcode 07.

The oracle runs the append as game.exe's own code; both helpers are hooked -
FUN_00449bf0 (nstack 1, its answer unused) and FUN_006bc8a0 (nstack 3: the
connection, the packet pointer and the length on the stack), whose handler
copies the packet bytes out before answering a scripted value. Each case
writes the connection global 0x798fb4 and places one string; the observables
are the event log (the publish word and the send's connection, packet bytes
and length) and the answer. Strings stay under the two fatal limits (the
append's 0x400 line-0x26 limit and this function's 0xffff check), so neither
assert path is exercised. Every mutant is caught by a fixed case, so
`--count 1` proves the same as the full run. The mutants: opcode_wrong,
opcode_missing, publish_skipped, publish_arg_wrong, send_len_off_by_one,
send_len_zero, conn_global_wrong, string_dropped, nul_missing, answer_zeroed.

Re-check: Ghidra headless `Disasm 0x44a380 0x44a400`, `XrefsTo 0x44a380` and
`Disasm 0x44a170 0x44a1d0`.

The Battle.net client itself is out of scope (out-of-scope.tsv:333); this
sender belongs to the MCP layer that connects to it, like the senders with
oracles already in tools/emu (bnet_send_request_ladder_data.py).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44A380                  # bnet_send_charlogon
PUBLISH = 0x449BF0               # the publish helper, hooked here
SEND_THUNK = 0x6BC8A0            # the MCP send thunk, hooked here
CONN_GLOBAL = 0x798FB4           # the realm connection the send is handed
OPCODE = 0x07                    # CHARLOGON (battlenet.md:149)
STRING_AREA = 0x500
CALL_LIMIT = 4000

MUTATIONS = ("opcode_wrong", "opcode_missing", "publish_skipped",
             "publish_arg_wrong", "send_len_off_by_one", "send_len_zero",
             "conn_global_wrong", "string_dropped", "nul_missing",
             "answer_zeroed")

OBSERVABLES = ("events", "answer")


class Rig:
    """One emulator; each case sets the connection global and places one
    string, then calls the sender once. The append runs as game.exe code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.send_ret = 0
        self.publish_ret = 0
        self.string_addr = 0                 # this case's name string
        self.machine.hook(PUBLISH, self.on_publish, 1)
        self.machine.hook(SEND_THUNK, self.on_send, 3)

    def on_publish(self, c):
        """The publish helper: logs its one stack word; the caller ignores
        the answer."""
        self.events.append(("publish", c.arg(0)))
        return self.publish_ret

    def on_send(self, c):
        """The send thunk: ECX/arg(0) the connection, arg(1) the packet
        pointer, arg(2) its length; logs all three and answers the scripted
        value."""
        conn = c.arg(0)
        length = c.arg(2) & MASK
        buffer = bytes(c.mu.mem_read(c.arg(1), min(length, STRING_AREA)))
        self.events.append(("send", conn & MASK, length, buffer))
        return self.send_ret

    def setup(self, case):
        self.events = []
        self.machine.w32(CONN_GLOBAL, case.get("conn", 0x0AABBCCD) & MASK)
        self.publish_ret = case.get("publish_ret", 0) & MASK
        self.send_ret = case.get("send_ret", 0) & MASK
        text = case.get("string", b"")
        area = self.machine.alloc(len(text) + 1)
        self.machine.mu.mem_write(area, text + b"\x00")
        self.string_addr = area

    def run(self):
        machine = self.machine
        answer = machine.call(FUNC, ecx=self.string_addr)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        # no stack argument, bare RET: the frame unwinds back to m.call's base
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer

    def observe(self, answer):
        return {"events": list(self.events), "answer": answer & MASK}


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    if mutation != "publish_skipped":
        events.append(("publish",
                       1 if mutation == "publish_arg_wrong" else 0))
    text = case.get("string", b"")
    packet = bytearray()
    if mutation != "opcode_missing":
        packet += bytes([0x11 if mutation == "opcode_wrong" else OPCODE])
    if mutation != "string_dropped":
        packet += text
    if mutation != "nul_missing":
        packet += b"\x00"
    conn = case.get("conn", 0x0AABBCCD) & MASK
    if mutation == "conn_global_wrong":
        conn = (conn + 4) & MASK
    length = len(text) + 2
    if mutation == "send_len_off_by_one":
        length -= 1
    elif mutation == "send_len_zero":
        length = 0
    events.append(("send", conn, length, bytes(packet)))
    answer = 0 if mutation == "answer_zeroed" else case.get("send_ret", 0) & MASK
    return {"events": events, "answer": answer}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = [
        {"string": b"Hero", "conn": 0x0AABBCCD, "send_ret": 1},   # the whole walk:
        #                                                   a 7-byte packet, answer 1
        {"string": b"", "conn": 0, "send_ret": 0},                # an empty name:
        #                                            [0x07, NUL], length 2, conn 0
        {"string": bytes(range(1, 64)), "conn": 0xDEADBEEF,       # a long name:
         "send_ret": 0x5A},                                       # 65-byte packet
        {"string": b"A\xFF\x7f z", "conn": 0x123,                 # high and control bytes
         "send_ret": 7},                                          # copied verbatim
        {"string": b"x" * 0x3FD, "conn": 5, "send_ret": 2},       # just under the
        #                                              append's 0x400 line-0x26 limit
    ]
    return cases


def random_case(rng):
    """A random name string, connection value and answers."""
    size = rng.choice((0, rng.randrange(1, 8), rng.randrange(1, 64),
                       rng.randrange(0xC0, 0x3FE)))
    allowed = bytes(b for b in range(1, 256) if b != 0)
    case = {"string": bytes(rng.choice(allowed) for _ in range(size)),
            "conn": rng.getrandbits(32),
            "send_ret": rng.getrandbits(32)}
    return case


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
            rig.setup(case)
            answer = rig.run()
            got = rig.observe(answer)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} bnet_send_charlogon")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
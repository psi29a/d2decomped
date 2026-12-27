# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044aae0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python mcp_send_0x16.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044aae0

`mcp_send_0x16` (the gap map's 144 bytes at 0x44aae0, last instruction
RET at 0x44ab6d; ECX the name string, EDX a value, one stack word the
flag):

    PUSH EBP/ESI/EDI ; SUB ESP,0x410        ; a 0x410-byte stack frame
    PUSH 0 ; CALL FUN_00449bf0              ; DAT_0079929c := 0 (publish)
    ESI := EDX ; EDI := ECX                 ; the value and the name pointer
    EAX := [stack flag]
    buffer := [EBP-0x410]; [EBP-4] := 0
    buffer[0] := 0x16                       ; the MCP opcode
    buffer[+1..+5) := EDX                   ; the value
    buffer[+5..+9) := flag                  ; the stack word
    CALL FUN_0044a170 (ECX the name, [EBP-4] a length word it grows by the
                      string's size with its NUL, EDI buffer+9, 0x400 the
                      limit: past it its own assert at line 0x26 is fatal)
    EAX := [EBP-4] + 9 ; CMP EAX,0xffff ; JC send
      (no carry) -> PUSH 0x27b ; CALL FUN_00408090 ; PUSH its answer ;
                   PUSH DAT_0x6cc837 ; CALL FUN_00408a60 ; ADD ESP,0xc ;
                   PUSH -1 ; CALL FUN_00681e09   ; unreachable: the 0x400
                   limit inside FUN_0044a170 bounds [EBP-4] well below it
    send: EDX := [DAT_00798fb4] (the realm connection); PUSH EAX (the size,
          len+9 with len the string's size with its NUL) ; ECX the buffer ;
          PUSH ECX ; PUSH EDX ; CALL FUN_006bc8a0    ; conn, buffer, size
    MOV ESP,EBP ; POP EBP/ESI/EDI ; RET 4            ; EAX is the answer

chatdlg.md:323 documents its only caller per XrefsTo on 2026-12-24
(FUN_0043ec60 at 0x43ecbd): "sends FUN_0044aae0(name, EDX, flag) (MCP 0x16)".
bnet-send-request-ladder-data.md shows the sibling sender: the frame goes to
`FUN_006bc8a0([0x798fb4], &frame, len)` and DAT_00798fb4 is the realm
connection (mcp-connect-wait.md). FUN_00449bf0 is `publish_arg_79929c`
(source-leaf-routines.md): it copies its stack argument to DAT_0079929c and
returns it. The three assert helpers are the ones account_list_entry_add.py
documents; FUN_0044a170's own assert uses them too (mcp-connect.md:148).

Hook rationale: FUN_006bc8a0 is hooked because its own behaviour is another
claim's - it logs the connection word, the buffer bytes and the size, and
answers a scripted value, which becomes this function's answer. The three
assert helpers are hooked as in that oracle; they are unreachable from here
(the 0x400 limit inside FUN_0044a170 fires first) but kept for faithfulness.
FUN_00449bf0 runs natively so its write to DAT_0079929c is observable. The
name lives at a planted heap address; the connection word and a sentinel are
planted in .data before each case. Observables: the send log, the result word
at DAT_0079929c after the call (the model expects 0), and the answer. Fixed
cases cover a short name, the empty name, a long one, high bytes and value
and flag equal; random cases vary every planted value. Every mutant is
caught by a fixed case, so `--count 1` proves the same as the full run. The
mutants: opcode_wrong, value_and_flag_swapped, size_off_by_one,
publish_skipped, connection_zeroed, header_value_from_name_pointer,
name_not_copied, send_called_twice, ret_zeroed, flag_zeroed.

Re-check: Ghidra headless `Disasm 0x44aae0 0x44ab80`, `XrefsTo 0x44aae0`,
`Disasm 0x44a170 0x44a1d0`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44AAE0                  # mcp_send_0x16
MCP_SEND = 0x6BC8A0              # the packet sender, another claim's code
G_MCP_CTX = 0x798FB4             # the realm connection word it reads
RESULT_WORD = 0x79929C           # DAT_0079929c, publish_arg_79929c's target
SENTINEL = 0xFACEFACE            # planted over RESULT_WORD before each case
SITE_HELPER = 0x408090           # answers with the address its CALL left
DIAGNOSTIC = 0x408A60            # logs the site, the string and the line
FATAL_EXIT = 0x681E09            # exits(-1); raises through the emulation here
OPCODE = 0x16                    # the MCP opcode this function packs
CALL_LIMIT = 20000

MUTATIONS = ("opcode_wrong", "value_and_flag_swapped", "size_off_by_one",
             "publish_skipped", "connection_zeroed",
             "header_value_from_name_pointer", "name_not_copied",
             "send_called_twice", "ret_zeroed", "flag_zeroed")

OBSERVABLES = ("events", "result", "ret")


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    value, flag = case["value"], case["flag"]
    if mutation == "value_and_flag_swapped":
        value, flag = flag, value
    if mutation == "header_value_from_name_pointer":
        value = case["name_addr"] & MASK
    if mutation == "flag_zeroed":
        flag = 0
    opcode = 0x17 if mutation == "opcode_wrong" else OPCODE
    name = case["name"]
    payload = bytes([opcode]) + value.to_bytes(4, "little") \
        + flag.to_bytes(4, "little") + name + b"\x00"
    if mutation == "name_not_copied":
        payload += b"\x00" * len(name)
    size = len(name) + 10
    if mutation == "size_off_by_one":
        size -= 1
    conn = 0 if mutation == "connection_zeroed" else case["conn"] & MASK
    sends = [("send", (conn, size, payload))]
    if mutation == "send_called_twice":
        sends.append(sends[0])
    result = case["sentinel"] if mutation == "publish_skipped" else 0
    ret = 0 if mutation == "ret_zeroed" else case["send_ret"] & MASK
    return {"events": tuple(sends), "result": result & MASK, "ret": ret & MASK}


def plan(base, name_addr, name, value, flag, conn, send_ret):
    """Plant one shape and return the case."""
    return {"record": base, "name_addr": name_addr, "name": name,
            "value": value & MASK, "flag": flag & MASK, "conn": conn & MASK,
            "send_ret": send_ret & MASK, "sentinel": SENTINEL}


def fixed_cases(base):
    """The covering configurations; see the module docstring."""
    return [
        plan(base, base + 0x40, b"Hero", 0x11223344, 5, base + 0x10, 1),
        plan(base, base + 0x48, b"", 0, 0, 0x999, 0),          # the empty name
        plan(base, base + 0x50, b"X" * 200, 7, 0xFF, base + 0x18, 0xABCD),
        plan(base, base + 0xF4, b"Zoe", 1, 0, base + 0x14, 0),
        plan(base, base + 0xFC, b"Ai", 9, 9, base + 0x1C, 3),  # value == flag
        plan(base, base + 0x104, b"\xC9\xFF\x80", 0xFFFFFFFE, 2,
             base + 0x20, 0xFFFFFFFC),                         # high bytes
        plan(base, base + 0x10C, b"Player Two", 0x8000_0000, 1,
             base + 0x24, 0x5A5A),                             # a spaced name
    ]


def random_case(rng, base):
    """A random shape within the bounds the fixed cases cover."""
    length = rng.randrange(0, 81)
    name = bytes(rng.choice(b"abcXYZ _-.\xc9\xff") for _ in range(length))
    name_addr = (base + 0x40 + rng.randrange(0, 20) * 0x10) & MASK
    return plan(base, name_addr, name, rng.getrandbits(32),
                rng.getrandbits(32),
                base + rng.randrange(0x10, 0x40) if rng.random() < 0.5
                else rng.getrandbits(32),
                rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class Rig:
    """One emulator; each case plants its words and its name. The packet
    sender is hooked with three stack words (its caller pushes connection,
    buffer and size); the three assert helpers as in account_list_entry_add;
    FUN_00449bf0 runs natively so its write shows in the result word."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        machine = self.machine
        machine.hook(MCP_SEND, self.on_send, 3)
        machine.hook(SITE_HELPER, self.on_address, 0)
        machine.hook(DIAGNOSTIC, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        self.base = machine.alloc(0x400) & MASK

    def on_send(self, c):
        """The packet sender: log the connection word, the buffer bytes and
        the size; answer the script."""
        size = c.arg(2) & MASK
        payload = bytes(c.mu.mem_read(c.arg(1) & MASK, min(size, 0x440)))
        self.events.append(("send", (c.arg(0) & MASK, size, payload)))
        return self.script["send_ret"]

    def on_address(self, c):
        """The site helper: answer with the address its CALL left."""
        site = c.r32(c.mu.reg_read(UC_X86_REG_ESP)) & MASK
        self.events.append(("address", (c.arg(0) & MASK, site)))
        return site

    def on_report(self, c):
        """The diagnostic: log the string, the site and the line; answer 0."""
        self.events.append(("report", tuple(c.arg(i) & MASK for i in range(3))))
        return 0

    def on_exit(self, c):
        """The fatal exit, which only an over-long name reaches, inside
        FUN_0044a170."""
        self.events.append(("exit", (c.arg(0) & MASK,)))
        raise Fatal(c.arg(0) & MASK)

    def setup(self, case):
        """Zero the arena region this case plants, plant its words and name,
        and cover the result word with the sentinel."""
        machine = self.machine
        self.events = []
        self.script = case
        for offset in range(0, 0x400, 4):
            machine.w32(self.base + offset, 0)
        machine.mu.mem_write(case["name_addr"],
                             case["name"] + b"\x00" * (4 - len(case["name"]) % 4))
        machine.w32(G_MCP_CTX, case["conn"])
        machine.w32(RESULT_WORD, case["sentinel"])

    def run(self, case):
        """Call FUN_0044aae0 with the name in ECX, the value in EDX and the
        flag on the stack; report how it ended."""
        machine = self.machine
        ended = "return"
        eax = None
        try:
            eax = machine.call(FUNC, case["flag"], ecx=case["name_addr"],
                               edx=case["value"], limit=CALL_LIMIT)
        except Fatal:
            ended = "exit"
        if ended == "return":
            if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise RuntimeError("did not return")
            esp = machine.mu.reg_read(UC_X86_REG_ESP)
            expected = emu.STACK + emu.STACK_SIZE - 0x1000
            if esp != expected:
                raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ended": ended,
                "result": machine.r32(RESULT_WORD) & MASK,
                "ret": (eax & MASK) if eax is not None else None}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} mcp_send_0x16")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's chat packet assembler and sender (FUN_004787b0).

Run: cd tools/emu && .venv/bin/python chat_packet_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004787b0

FUN_004787b0 (fastcall, ECX = the caller's record struct, plain `ret`, 126
bytes 0x4787b0..0x47882d) assembles a C->S chat packet into its own frame and
hands it to the packet sender FUN_00478350 (EDI the length, the record on the
stack; names.tsv "net_send_0x66" describes that sender).  The struct: bytes
+0..+2 a three-byte header the caller fills (a chat line goes as 0x15 type 1
the install's language, an "!text" shout as 0x14 type 0 - chat_parse.py's
docstring; d2d builds the same frame inline in c2s::chat), a message string
at +3 (the box text, at most 255 bytes: chat-commands.md "copied (255 bytes
at most) and sent by FUN_004787b0") and a second string at +0x103 (a
whisper's target; d2d's c2s::chat puts its NUL after the target plus one more
NUL, "no more bytes").

    004787bc  MOV AL,[ESI] / CL,[ESI+1] / DL,[ESI+2]; stores them at [EBP-0x204..-0x202]
    004787cb  PUSH 0x100; LEA EAX,[ESI+3]; PUSH EAX; LEA ECX,[EBP-0x201]; PUSH ECX
    004787e7  CALL 0x4135D0                ; strlcpy-family, ret 0xc: min(strlen(src), size-1)
    004787ec  LEA EDI,[EBP+EAX-0x200]      ; one past the message's NUL
    004787f3  LEA EAX,[ESI+0x103]; TEST EAX,EAX; JE   ; an address compared to 0: never taken,
    004787fd  PUSH 0x10 ... CALL 0x4135D0  ; the target copy always runs (cap 16)
    00478806  LEA EDI,[EDI+EAX+1]          ; one past the target's NUL
    00478818  MOV BYTE PTR [EDI],0         ; the count byte, 0 ("no more bytes")
    0047881b  SUB EDI,EDX; ADD EDI,1       ; length = end offset + 1
    00478822  PUSH EAX (record); CALL 0x478350

So the record is: header(3) + message[:n1] + NUL + target[:n2] + NUL + NUL,
with n1 = min(len(message), 0xff) and n2 = min(len(target), 0xf); the length
in EDI is that byte count (6 + n1 + n2 at most 276, inside the sender's fatal
0x200 bound).  FUN_004135d0's return convention was probed on this exe: it
returns min(strlen(src), size-1) and writes the NUL at that index (size 0
writes nothing, returns 0); both calls here pass live stack/struct pointers,
so neither hits its null/negative guard at line 0x57.

chat_parse.py hooks 0x4787b0 as SEND_CHAT but never runs its body (the parser
is stopped at the hook), so this frame had no oracle; the sender FUN_00478350
is hooked here to keep the assembled record, exactly as c2s_builders.py does.
No MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP

FUNC = 0x4787B0
SEND = 0x478350
NAME = "chat_packet_send"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALL_LIMIT = 100_000
STRUCT_SIZE = 0x140          # header + message field to +0x103 + target field
MESSAGE_FIELD = 3            # the message string starts at struct +3
TARGET_FIELD = 0x103         # the second string starts there (chat_parse.py: the box text)


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the boundaries (255 / 15 characters), a message long enough to run
    past its own field into the target's, empty strings and the base case."""
    return [
        {"header": b"\x15\x01\x09", "message": b"hello world", "target": b"Bob"},
        {"header": b"\x14\x00\x07", "message": b"", "target": b""},
        {"header": b"\x14\x02\x03", "message": b"x" * 255, "target": b"y" * 15},
        {"header": b"\x15\x01\x0a", "message": b"z" * 300, "target": b"target-name-0123"},
        {"header": b"\x15\x02\x09", "message": b"", "target": b"Solo"},
    ]


def random_case(rng):
    """A random header and strings; the message may run past 255 bytes, the
    target past 15 now and then."""
    opcodes = (0x14, 0x15)
    header = bytes((rng.choice(opcodes), rng.randrange(3), rng.getrandbits(8)))
    alphabet = [rng.randrange(1, 256) for _ in range(rng.randrange(1, 9))]
    message = bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, 301)))
    target = bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, 21)))
    return {"header": header, "message": message, "target": target}


def model(case, mutation=None):
    """The record game.exe should hand the sender: header, message capped at
    255 characters, NUL, target capped at 15 characters, NUL, then the count
    byte (0).  Mutants bend one detail each."""
    header = case["header"]
    message_cap, target_cap = 0xFF, 0xF
    second = case["target"]
    if mutation == "message_cap_no_minus_one":
        message_cap = 0x100
    elif mutation == "target_cap_is_d2ds":
        target_cap = 0x31                       # d2d's c2s::chat keeps 49 characters
    elif mutation == "target_source_is_message":
        second = case["message"]
    if mutation == "header_reversed":
        record = bytearray(header[::-1])
    else:
        record = bytearray(header)
    n1 = min(len(case["message"]), message_cap)
    record += case["message"][:n1]
    if mutation != "message_not_terminated":
        record.append(0)
    n2 = min(len(second), target_cap)
    record += second[:n2]
    record.append(0)
    if mutation != "count_byte_dropped":
        record.append(0)
    return bytes(record)


MUTATIONS = ("message_cap_no_minus_one", "target_cap_is_d2ds", "target_source_is_message",
             "header_reversed", "message_not_terminated", "count_byte_dropped")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return f"first difference at byte {index}: got=0x{got[index]:02x} want=0x{want[index]:02x}"
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator; each case writes the caller's struct and calls
    FUN_004787b0, whose send is hooked to keep the assembled record."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.param = machine.alloc(STRUCT_SIZE)
        self.sent = []

        def sender(current):
            """FUN_00478350 (the record on the stack, EDI its length)."""
            length = current.mu.reg_read(UC_X86_REG_EDI)
            self.sent.append((current.arg(0), length))
            return 0

        machine.hook(SEND, sender, 1)

    def run(self, case):
        """Write the struct (the message may overflow its field; the target is
        written after it so it survives), call FUN_004787b0 and read back what
        the sender was handed."""
        machine = self.machine
        block = bytearray(STRUCT_SIZE)
        block[0:3] = case["header"]
        message = case["message"] + b"\0"
        target = case["target"] + b"\0"
        block[MESSAGE_FIELD:MESSAGE_FIELD + len(message)] = message
        block[TARGET_FIELD:TARGET_FIELD + len(target)] = target
        machine.mu.mem_write(self.param, bytes(block))
        self.sent.clear()
        machine.call(FUNC, ecx=self.param, limit=CALL_LIMIT)
        require(len(self.sent) == 1, f"FUN_{FUNC:08x} sent {len(self.sent)} records, want 1")
        address, length = self.sent[0]
        return {"record": bytes(machine.mu.mem_read(address, length)), "length": length,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        if got["record"] != want:
            return (f"case {number} FUN_{FUNC:08x} header={case['header'].hex()} "
                    f"message={len(case['message'])} target={len(case['target'])}: "
                    f"{describe(got['record'], want)}")
        if got["length"] != len(want) or got["length"] >= 0x200:
            return (f"case {number} FUN_{FUNC:08x} EDI: got={got['length']} "
                    f"want={len(want)} (the sender is fatal at 0x200)")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
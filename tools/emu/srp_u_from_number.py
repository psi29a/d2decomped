# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00528030 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python srp_u_from_number.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00528030

`srp_u_from_number` (the gap map's 130 bytes at 0x528030, last instruction the
RET 0x8 at 0x5280af; two stack words - a pointer to an SBig handle and an
output pointer - EAX afterwards is leftover, neither caller reads it):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x94
    [EBP-4] := [0x749de0] ^ EBP           ; the security canary
    EAX := [EBP+8] ; ECX := [EAX]         ; the SBig handle behind &number
    PUSH ESI/EDI ; ESI := [EBP+0xc]       ; the output pointer
    PUSH 0x20 ; LEA EDX,[EBP-0x38] ; CALL 0x52a2a0
                                          ; sbig_export_padded(handle, buf, 32):
                                          ; at most n bytes out, zero-fills the
                                          ; rest, answers the count (srp-sha.md:47)
    EDI := EAX                            ; the count written
    LEA ECX,[EBP-0x94] ; CALL 0x529f50    ; sha1_init_b at the context local
    PUSH EDI ; LEA EDX,[EBP-0x38] ; LEA ECX,[EBP-0x94] ; CALL 0x529f80
                                          ; the update hashes exactly that count
    LEA EDX,[EBP-0x94] ; LEA ECX,[EBP-0x18] ; CALL 0x52a040
                                          ; sha1_final_b: the 20-byte digest at
                                          ; [EBP-0x18], right below the canary
    EAX := [EBP-0x18]<<24 | [EBP-0x17]<<16 | [EBP-0x16]<<8 | [EBP-0x15]
    [ESI] := EAX                          ; u, big-endian of the first four bytes
    cookie check ; MOV ESP,EBP ; POP EBP ; RET 0x8

So it derives the SRP multiplier u from a number: the first four bytes of
SHA-1 of the number's exported 32 bytes, read big-endian into *out
(srp-sha.md:104 "&number, out; ret 8): u = the first four bytes of SHA-1 of
the number's 32 bytes, big-endian"). Its two callers per XrefsTo on
2026-12-24 are FUN_005280c0 at 0x5280fa (the client's S, srp-sha.md:105) and
FUN_005281d0 at 0x5281e1 (the server's S, srp-sha.md:106); the NLS SRP
exchange docs/design/battlenet.md describes is out of scope as a layer, like
the senders and helpers with oracles already in tools/emu (srp_client_start.py).

The oracle hooks only sbig_export_padded (nstack 1: ECX the handle, EDX the
buffer, one stack word the count; the handler logs the handle and the count,
writes the scripted payload zero-padded to 32 bytes and answers a scripted
count); sha1_init_b, the update and sha1_final_b run as game.exe's own code -
tools/emu/sha1_pool_helpers.py already proved all three agree with hashlib on
this binary. The model hashes the padded buffer up to the answered count with
hashlib and reads the first digest bytes big-endian. Each case re-plants the
handle slot (one sentinel word) and a 16-byte canary output area; the
observables are the event log (the export's handle and count words) and the
output window, so the dereference, the hashed length, the byte order, the
digest offset and the store are all checked. Every mutant is caught by a
fixed case, so `--count 1` proves the same as the full run. The mutants:
export_size_word, deref_skipped, hash_length_is_request_n, byte_order_le,
digest_start_one_late, digest_start_one_early, store_skipped,
store_width_two_bytes, hash_twice, count_off_by_one.

Re-check: Ghidra headless `Disasm 0x528030 0x5280b4`, `XrefsTo 0x528030`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x528030                  # srp_u_from_number
EXPORT = 0x52A2A0                # sbig_export_padded, hooked here
SHA1_INIT = 0x529F50             # runs as game.exe code
SHA1_UPDATE = 0x529F80           # runs as game.exe code
SHA1_FINAL = 0x52A040            # runs as game.exe code
EXPORT_SIZE = 0x20               # the stack word the code pushes
OUT_WINDOW = 16                  # canary bytes watched around *out
FILL = 0xC3                      # the guard byte of untouched areas
HANDLE_SENTINEL = 0x5A5A5A5A     # the handle word behind &number
CALL_LIMIT = 40000

MUTATIONS = ("export_size_word", "deref_skipped", "hash_length_is_request_n",
             "byte_order_le", "digest_start_one_late", "digest_start_one_early",
             "store_skipped", "store_width_two_bytes", "hash_twice",
             "count_off_by_one")

OBSERVABLES = ("events", "out")


class Rig:
    """One emulator; each case re-plants the handle slot and a canary output
    area, then calls once. The SHA-1 helpers run as game.exe code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.payload = b""                   # this case's exported bytes
        self.count = 0                       # the answered count written
        self.handle_slot = 0
        self.out_addr = 0
        self.machine.hook(EXPORT, self.on_export, 1)

    def on_export(self, c):
        """sbig_export_padded: logs the handle (ECX) and the stack count word,
        writes the scripted payload zero-padded to the buffer size and answers
        the scripted count."""
        handle = c.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("export", handle & MASK, c.arg(0) & MASK))
        buffer_addr = c.mu.reg_read(UC_X86_REG_EDX)
        padded = self.payload + b"\x00" * (EXPORT_SIZE - len(self.payload))
        c.mu.mem_write(buffer_addr, padded[:EXPORT_SIZE])
        return self.count

    def setup(self, case):
        self.events = []
        self.payload = case["payload"]
        self.count = case.get("count", len(self.payload))
        machine = self.machine
        self.handle_slot = machine.alloc(8)
        machine.w32(self.handle_slot, HANDLE_SENTINEL)
        self.out_addr = machine.alloc(OUT_WINDOW + 8)
        machine.mu.mem_write(self.out_addr, bytes([FILL]) * (OUT_WINDOW + 8))

    def run(self):
        machine = self.machine
        machine.call(FUNC, self.handle_slot, self.out_addr, limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        # the callee pops both stack words (RET 8): the frame unwinds to the base
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")


def model(case, ctx, mutation=None):
    """The observables from the case and the disassembly alone."""
    payload = case["payload"]
    count = case.get("count", len(payload))
    padded = payload + b"\x00" * (EXPORT_SIZE - len(payload))

    handle = HANDLE_SENTINEL if mutation != "deref_skipped" else ctx["handle_slot"]
    size_word = EXPORT_SIZE + 4 if mutation == "export_size_word" else EXPORT_SIZE
    events = [("export", handle & MASK, size_word & MASK)]

    # The update hashes the padded buffer up to the answered count.
    hashed = padded[:EXPORT_SIZE]            # hash_length_is_request_n covers all
    effective = count + 1 if mutation == "count_off_by_one" else count
    if mutation != "hash_length_is_request_n":
        hashed = padded[:effective]
    digest = hashlib.sha1(hashed).digest()
    if mutation == "hash_twice":
        digest = hashlib.sha1(digest).digest()

    # The first four digest bytes, big-endian into *out.
    if mutation == "digest_start_one_late":
        picked = digest[1:5]
    elif mutation == "digest_start_one_early":
        picked = padded[-1:] + digest[:3]    # the byte below the digest local
    else:
        picked = digest[:4]
    value = int.from_bytes(picked, "little" if mutation == "byte_order_le"
                           else "big")

    window = bytearray([FILL]) * OUT_WINDOW
    if mutation != "store_skipped":
        stored = (value & MASK).to_bytes(4, "little")
        if mutation == "store_width_two_bytes":
            stored = stored[:2]              # only the low half lands
        window[:len(stored)] = stored
    return {"events": events, "out": bytes(window)}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    return [
        {"payload": bytes(range(0x10, 0x30)), "count": 0x20},   # the whole walk:
                                                                # 32 distinct bytes
        {"payload": bytes(range(0x40, 0x45)), "count": 5},      # a short export:
                                                                # only the prefix is
                                                                # hashed
        {"payload": b"", "count": 0},                            # an empty number:
                                                                # SHA-1 of nothing
        {"payload": bytes((i * 7 + 3) & 0xFF for i in range(17)), "count": 17},
        {"payload": b"\xAA\xBB\xCC\xDD\x01\x02\x03", "count": 7},   # byte-order and
                                                                # digest-offset cases
    ]


def random_case(rng):
    """A random payload length, content and answered count."""
    size = rng.choice((0, rng.randrange(1, 8), rng.randrange(1, 33)))
    payload = bytes(rng.getrandbits(8) for _ in range(size))
    case = {"payload": payload}
    if size:
        case["count"] = rng.randrange(0, size + 1)      # sometimes short of full
    else:
        case["count"] = 0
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
            rig.run()                               # the leftover EAX is not read
            got = {"events": list(rig.events),
                   "out": bytes(rig.machine.mu.mem_read(rig.out_addr, OUT_WINDOW))}
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, {"handle_slot": rig.handle_slot}, mutation)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} srp_u_from_number")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
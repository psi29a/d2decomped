# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00449b30 of game.exe 1.14d, the realm connection check that asks the
socket for its peer's name, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python realm_peer_name.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00449b30

`FUN_00449b30` is 50 bytes. `DumpBytes 0x449b30 0x449b62 16` on 2026-12-19:

    00449b30: 55 8b ec a1 b4 8f 79 00 83 ec 14 50 e8 cf 2c 27 00 85 c0 75 04 8b
    00449b46: e5 5d c3 8d 4d fc 51 8d 55 ec 8b c8 c7 45 fc 10 00 00 00 e8 82 43
    00449b5c: fc ff 8b e5 5d c3

    00449b30  PUSH EBP
    00449b31  MOV EBP,ESP
    00449b33  MOV EAX,[0x00798fb4]           ; the realm connection (chatdlg.md:179)
    00449b38  SUB ESP,0x14
    00449b3b  PUSH EAX
    00449b3c  CALL 0x006bc810                ; object_field_110_get: [word+0x110], 0 for a null word
    00449b41  TEST EAX,EAX
    00449b43  JNZ 0x00449b49
    00449b45  MOV ESP,EBP
    00449b47  POP EBP
    00449b48  RET                            ; the answer stands: 0
    00449b49  LEA ECX,[EBP - 0x4]
    00449b4c  PUSH ECX
    00449b4d  LEA EDX,[EBP - 0x14]
    00449b50  MOV ECX,EAX
    00449b52  MOV dword ptr [EBP - 0x4],0x10 ; the sockaddr's size word
    00449b59  CALL 0x0040dee0                ; getpeername under the lock; whether it worked
    00449b5e  MOV ESP,EBP
    00449b60  POP EBP
    00449b61  RET

The frame is 0x14 bytes: `EBP-0x14` is a 16-byte `sockaddr` and `EBP-0x4` the
size word `FUN_0040dee0` is given as its one stack argument, through the
address `LEA ECX,[EBP-0x4]` pushes. `FUN_0040dee0` (safesock.md line 70)
takes the record in `ECX`, the `sockaddr` in `EDX` and the size pointer in
the word, and ends on `RET 0x4` at `0x40df17`, so it reads and cleans that
word; its answer is 1 unless `getpeername` gave -1. The null arm leaves the
frame alone and returns the 0 `FUN_006bc810` gave.

`XrefsTo 0x449b30` on 2026-12-19 lists 30 call sites in 22 callers
(`game-calls.tsv`): `frontend_net_check`, `frontend_mcp_check`,
`frontend_char_enter`, `record_realm_gate`, `bnet_poll`,
`create_game_activate` and 16 sites Ghidra holds no function for.
`mcp-connect.md` line 22 calls the answer "the realm connection is down".

The oracle hooks both callees, so what this claims is the check itself: the
word pushed to `FUN_006bc810`, the three arguments and the size word of the
`FUN_0040dee0` call, which arm runs, the answer, the seven registers at the
return, the `ESP` the bare `RET` leaves, the 0x120 bytes of the connection
block, the dword at `DAT_00798fb4` and the 0x40-byte stack window under the
entry `ESP`, which holds the two return addresses the `CALL`s leave, the size
pointer, the saved `EBP` and the size word. `--mutation-check` plants one
defect at a time in the model: the arms (`null_arm_skipped`,
`live_arm_skipped`), the records (`field_event_missing`,
`peer_event_missing`, `field_site_zero`, `peer_site_zero`,
`field_word_is_object_field`, `peer_record_is_connection`,
`peer_record_is_zero`, `peer_name_is_size_word`, `peer_name_is_frame_base`,
`size_word_wrong`, `size_word_not_written`), the answers
(`peer_answer_dropped`, `peer_answer_is_one`, `null_answer_is_one`,
`null_answer_is_connection`), registers it would clobber (`ecx_is_incoming`,
`edx_is_incoming`, `esi_clobbered`, `edi_clobbered`, `ebx_clobbered`,
`ebp_not_restored`), memory it would write (`object_written`,
`global_cleared`, `size_word_missing`, `saved_ebp_missing`, `below_written`,
`above_written`) and an `ESP` off by four or by none.

`d2d` has no counterpart of this check (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00449B30
NAME = "realm_peer_name"
FIELD_GET = 0x006BC810                     # object_field_110_get, one stack word
PEER = 0x0040DEE0                          # fastcall ECX/EDX plus one stack word
CONNECTION = 0x00798FB4                    # DAT_00798fb4, the realm connection
FIELD_SITE = 0x00449B41                    # the word the CALL at 0x449b3c pushes
PEER_SITE = 0x00449B5E                     # the word the CALL at 0x449b59 pushes
SIZE_WORD = 0x10                           # what the frame's size word holds
OBJECT = emu.HEAP + 0x4000                 # the connection block when it is not null
FIELD_OBJECT = emu.HEAP + 0x4800           # a second block, for the field word
OBJECT_WINDOW = 0x120
STOCK = ((FUNC, "558beca1b48f790083ec1450e8cf2c270085c075048b"
                 "e55dc38d4dfc518d55ec8bc8c745fc10000000e88243"
                 "fcff8be55dc3", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x40
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # the return word, no stack argument
FRAME = ENTRY_ESP - 4                      # EBP from PUSH EBP
NAME_AT = FRAME - 0x14                     # the sockaddr the LEA at 0x449b4d takes
SIZE_AT = FRAME - 0x4                      # the size word the LEA at 0x449b49 takes
HOOK_ESP = FRAME - 0x1C                    # ESP inside either hooked callee
FIELD_DELTA = HOOK_ESP - ENTRY_ESP         # -0x20
PEER_DELTA = HOOK_ESP - ENTRY_ESP          # -0x20
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(index):
    """The registers the check is entered with, one distinct value per register
    so a dropped one shows."""
    low = index & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, connection, field, answer): the null connection, a live
    connection with a null field and a live one, and the peer's answer 0, 1
    and -1 against a field the check drops."""
    return ((0, 0, 0, 0), (1, OBJECT, 0, 0x11110000), (2, OBJECT, FIELD_OBJECT, 1),
            (3, OBJECT, FIELD_OBJECT, 0), (4, OBJECT, 0, M32))


def random_case(rng):
    """A seed, a connection and a field that are null a third of the time and
    an answer of its own."""
    index = rng.getrandbits(24)
    return (index, 0 if rng.getrandbits(2) == 0 else OBJECT,
            0 if rng.getrandbits(2) == 0 else FIELD_OBJECT, rng.getrandbits(32))


def live(seed, field, mutation):
    """Whether the peer call runs for this case: the field nonzero."""
    taken = field != 0
    if mutation == "null_arm_skipped":
        taken = True
    if mutation == "live_arm_skipped":
        taken = False
    return taken


def field_event(seed, connection, mutation):
    """The record of the `FUN_006bc810` call: its site, the `ESP` inside it and
    the word pushed."""
    site, delta, word = FIELD_SITE, FIELD_DELTA, connection
    if mutation == "field_site_zero":
        site = 0
    if mutation == "field_word_is_object_field":
        word = FIELD_OBJECT
    if mutation == "field_word_is_zero":
        word = 0
    return (site, delta, word)


def peer_event(seed, connection, field, mutation):
    """The record of the `FUN_0040dee0` call: its site, the `ESP` inside it,
    the record in `ECX`, the `sockaddr` in `EDX` and the size word."""
    site, delta = PEER_SITE, PEER_DELTA
    ecx, edx, size = field, NAME_AT, SIZE_WORD
    if mutation == "peer_site_zero":
        site = 0
    if mutation == "peer_record_is_connection":
        ecx = connection
    if mutation == "peer_record_is_zero":
        ecx = 0
    if mutation == "peer_name_is_size_word":
        edx = SIZE_AT
    if mutation == "peer_name_is_frame_base":
        edx = FRAME
    if mutation == "size_word_wrong":
        size = 0x18
    if mutation == "size_word_not_written":
        size = pattern(STACK_WINDOW, seed)[0x38]
    return (site, delta, ecx, edx, SIZE_AT, size)


def frame_of(seed, connection, field, mutation):
    """The 0x40 bytes under the entry `ESP` after the run: the two return
    addresses the `CALL`s leave in one slot, the size pointer, the untouched
    `sockaddr`, the size word and the saved `EBP`."""
    incoming = incoming_of(seed)
    runs = live(seed, field, mutation)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[0x20:0x24] = dword(PEER_SITE if runs else FIELD_SITE)
    below[0x24:0x28] = dword(SIZE_AT if runs else connection)
    if runs:
        below[0x38:0x3C] = dword(SIZE_WORD)
    below[0x3C:0x40] = dword(incoming["ebp"])
    if mutation == "size_word_missing":
        below[0x38:0x3C] = pattern(STACK_WINDOW, seed)[0x38:0x3C]
    if mutation == "saved_ebp_missing":
        below[0x3C:0x40] = pattern(STACK_WINDOW, seed)[0x3C:0x40]
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + pattern(STACK_WINDOW, seed)[4:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    return (below, above)


def registers_of(seed, connection, field, answer, mutation):
    """The seven registers at the return."""
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    if live(seed, field, mutation):
        registers["eax"] = answer
        registers["ecx"] = field
        registers["edx"] = NAME_AT
    else:
        registers["eax"] = 0
    if mutation == "peer_answer_dropped":
        registers["eax"] = 0
    if mutation == "peer_answer_is_one":
        registers["eax"] = 1
    if mutation == "null_answer_is_one" and not live(seed, field, mutation):
        registers["eax"] = 1
    if mutation == "null_answer_is_connection" and not live(seed, field, mutation):
        registers["eax"] = connection
    if mutation == "ecx_is_incoming" and live(seed, field, mutation):
        registers["ecx"] = incoming["ecx"]
    if mutation == "edx_is_incoming" and live(seed, field, mutation):
        registers["edx"] = incoming["edx"]
    for name, mutation_name in (("esi", "esi_clobbered"), ("edi", "edi_clobbered"),
                                ("ebx", "ebx_clobbered")):
        if mutation == mutation_name:
            registers[name] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    return registers


def model(case, mutation):
    """What the check should do, from the disassembly and the case inputs only:
    the connection's socket through `getpeername`, or 0 with no connection."""
    (seed, connection, field, answer) = case
    runs = live(seed, field, mutation)
    events = ()
    if mutation != "field_event_missing":
        events += (field_event(seed, connection, mutation),)
    if runs and mutation != "peer_event_missing":
        events += (peer_event(seed, connection, field, mutation),)
    (below, above) = frame_of(seed, connection, field, mutation)
    object_memory = pattern(OBJECT_WINDOW, seed)
    if mutation == "object_written":
        object_memory = object_memory[:0x110] + dword(0) + object_memory[0x114:]
    global_word = 0 if mutation == "global_cleared" else connection
    esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP
    if mutation == "esp_off_by_zero":
        esp = ENTRY_ESP - 4
    return {"events": events, "object": bytes(object_memory), "global": global_word,
            "esp": esp, "below": below, "above": above,
            **registers_of(seed, connection, field, answer, mutation)}


OBSERVABLES = ("events", "object", "global", "esp", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("null_arm_skipped", "live_arm_skipped", "field_event_missing",
             "peer_event_missing", "field_site_zero", "peer_site_zero",
             "field_word_is_object_field", "field_word_is_zero",
             "peer_record_is_connection", "peer_record_is_zero",
             "peer_name_is_size_word", "peer_name_is_frame_base",
             "size_word_wrong", "size_word_not_written", "peer_answer_dropped",
             "peer_answer_is_one", "null_answer_is_one",
             "null_answer_is_connection", "ecx_is_incoming", "edx_is_incoming",
             "esi_clobbered", "edi_clobbered", "ebx_clobbered",
             "ebp_not_restored", "object_written", "global_cleared",
             "size_word_missing", "saved_ebp_missing", "below_written",
             "above_written", "esp_off_by_four", "esp_off_by_zero")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "object"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        return f"got={len(got)} records want={len(want)}; got={got!r}"[:200]
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with both callees replaced; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(FIELD_GET, self.on_field_get, 1)
        machine.hook(PEER, self.on_peer, 1)
        self.events = ()
        self.field = 0
        self.answer = 0

    def on_field_get(self, machine):
        """The `object_field_110_get` stand-in: the record of how it is entered
        with, then the field this case gives."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.arg(0)),)
        return self.field

    def on_peer(self, machine):
        """The `getpeername` stand-in: the record of how it is entered with,
        then the answer this case gives."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        size_at = machine.arg(0)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         size_at, machine.r32(size_at)),)
        return self.answer

    def run(self, case):
        """(seed, connection, field, answer): run the check and read back what
        it left."""
        (seed, connection, field, answer) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.events = ()
        self.field = field
        self.answer = answer
        mu.mem_write(CONNECTION, dword(connection))
        mu.mem_write(OBJECT, pattern(OBJECT_WINDOW, seed))
        mu.mem_write(FIELD_OBJECT, pattern(OBJECT_WINDOW, seed ^ 0x5A))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"events": self.events,
                  "object": bytes(mu.mem_read(OBJECT, OBJECT_WINDOW)),
                  "global": machine.r32(CONNECTION),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW, STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print("mutants ok")


if __name__ == "__main__":
    main()
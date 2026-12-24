# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x45c850 client system-packet dispatch of game.exe 1.14d, against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python client_system_packet_dispatch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0045c850

`FUN_0045c850` (0x45c850..0x45c8d9 of code, table included) takes ECX as a
packet buffer and EDX as its length. net-join.md documents the protocol table
for this entry ("Other system packets (S->C, client FUN_0045c850)": AF connect
accepted setting DAT_007a0618, B0 refused or leave done clearing it, B3 the save
chunk reassembly into DAT_007a5224, B4 `[B4, u32 reason]` disconnecting through
FUN_0044e380), and unnamed-frontier.md:65 already describes its gate and range
check from its caller's side. XrefsTo on 2026-12-19 lists three call sites: one
in the connect loop FUN_0044bad0, one in net_watchdog_check (names.tsv) and one
in d2d's own net_drain code path (FUN_0044c6e0, names.tsv) — the last passes the
queue read's answer as the length, so -1 is the no-packet value.

The entry compares EDX with -1 and answers with the incoming buffer pointer
unchanged when it matches; otherwise it reads the first byte, subtracts 0xaf,
and a value above 5 falls to a shared bare RET as well. In range, a jump table
at 0x45c894 runs: 0xaf stores 1 at DAT_007a0618, 0xb0 stores 0 there, 0xb1 and
0xb2 reach the shared return, 0xb3 tail-calls the chunk reassembler FUN_0045c620
with the buffer in ESI (plain RET measured, so the hook pops nothing and its
answer becomes the function's answer), and 0xb4 tail-jumps the reason dispatch
at 0x45c6d0, which reads a u32 at buffer+1 — it carries no RET of its own and
tail-chains into FUN_0044e380, so that hook answers whatever EAX should hold.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu


FUNC = 0x45C850
NAME = "client_system_packet_dispatch"
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CALL_LIMIT = 10_000
FLAG_WORD = 0x007A0618               # DAT_007a0618: 0xAF sets 1, 0xB0 clears (net-join.md)
FLAG_TWIN = FLAG_WORD - 4            # the neighbour word probed beside it
SAVE_CHUNK = 0x45C620                # the B3 reassembler: plain RET measured
DISCONNECT = 0x45C6D0                # the B4 reason dispatch: no RET of its own
NO_PACKET = 0xFFFF_FFFF              # -1 as unsigned: the callers' "no packet" length
OP_LOW = 0xAF
OP_HIGH = 0xB4
BUF_FILL = b"\xC7"                   # untouched buffer bytes keep this
TWIN_MARK = 0xC0DE_F00D              # planted at FLAG_TWIN per run
IN_EBX = 0xE0DE_00B1                 # incoming EBX the function leaves alone
IN_ESI = 0xE0DE_00E2                 # incoming ESI: B3 overwrites it and POPs it back
IN_EDI = 0xE0DE_00E3                 # incoming EDI likewise
SAVE_ANSWER = 0x51A7_E00D            # the scripted reassembler answer
DISC_ANSWER = 0xD15C_A7E0            # the scripted disconnect-tail answer
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def u32(value):
    return value & 0xFFFF_FFFF


def fixed_cases():
    """Shapes over the gate, the range check and the five table cases."""
    cases = []

    def add(note, **kw):
        kw.setdefault("packet", b"\x00")
        kw.setdefault("length", None)       # None means len(packet)
        kw.setdefault("flag", 0)
        kw.setdefault("save_answer", SAVE_ANSWER)
        kw.setdefault("disc_answer", DISC_ANSWER)
        index = len(cases)
        cases.append(dict(index=index, note=note, canary=u32(0xE0DE_C0DE + index), **kw))

    add("a length of -1 is the no-packet gate", packet=b"\xaf\x01", length=-1)
    add("0xaf sets the connect flag", packet=b"\xaf\x01", flag=0)
    add("0xb0 clears a set flag", packet=b"\xb0\x2f", flag=1)
    add("0xb0 on a clear flag leaves it clear", packet=b"\xb0", flag=0)
    add("0xb1 reaches the shared bare return", packet=b"\xb1", flag=1)
    add("0xb2 shares that return", packet=b"\xb2\x03", flag=1)
    add("0xb3 hands the buffer to the chunk reassembler",
        packet=b"\xb3\x0a\x01\x00\x10\x00\x00" + b"\x42" * 8, length=9)
    add("0xb4 reads its reason word and tail-chains to the disconnect",
        packet=b"\xb4\x1a\xf3\xd9\x00\x9e")
    add("a first byte below the range fails the unsigned test", packet=b"\x00\xaf", flag=1)
    add("the byte just above the range is refused too", packet=b"\xb5", flag=0)
    add("a length of zero still dispatches on the first byte", packet=b"\xaf", length=0)
    add("a length of -2 passes the gate and dispatches",
        length=-2, packet=b"\xb0", flag=1)
    return cases


def random_case(rng, index):
    if rng.random() < 0.15:
        first = rng.choice((OP_LOW, OP_LOW + 1, OP_HIGH + 1, rng.randrange(0x1_00)))
    else:
        first = rng.randrange(OP_LOW, OP_HIGH + 1)
    packet = bytes([first]) + bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 9)))
    length = rng.choice((len(packet), len(packet), -2, NO_PACKET, rng.getrandbits(32)))
    return dict(index=index, note="random", canary=u32(0xE0DE_C0DE + index),
                packet=packet, length=length, flag=rng.randrange(2),
                save_answer=rng.choice((SAVE_ANSWER, 0)),
                disc_answer=rng.choice((DISC_ANSWER, 0)))


class Rig:
    """One emulator with the two table targets hooked and the flag word seeded."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.script = {}
        machine.hook(SAVE_CHUNK, self.on_save_chunk, 0)      # plain RET measured
        machine.hook(DISCONNECT, self.on_disconnect, 0)      # no RET of its own

    def on_save_chunk(self, e):
        esi = u32(e.mu.reg_read(x86_const.UC_X86_REG_ESI))
        self.log.append(("SAVE_CHUNK", esi))
        return u32(self.script["save_answer"])

    def on_disconnect(self, e):
        eax = u32(e.mu.reg_read(x86_const.UC_X86_REG_EAX))
        reason = u32(self.m.r32(u32(eax + 1)))
        self.log.append(("REASON", reason))
        return u32(self.script["disc_answer"])

    def plant(self, case):
        """The buffer with its packet and the flag word pair; returns nothing."""
        m = self.m
        buf = u32(m.alloc(len(case["packet"]) + 32))
        m.mu.mem_write(buf, BUF_FILL * (len(case["packet"]) + 32))
        m.mu.mem_write(buf, bytes(case["packet"]))
        m.w32(FLAG_WORD, u32(case["flag"]))
        m.w32(FLAG_TWIN, TWIN_MARK)
        self.log.clear()
        self.script = {"save_answer": case["save_answer"],
                       "disc_answer": case["disc_answer"]}
        case["buf"] = buf


def simulate(case, rig, mutation):
    """What the run should leave: the log, the state probes and the registers."""
    m = rig.m
    buf = u32(case["buf"])
    length = u32(case["length"]) if case["length"] is not None else len(case["packet"])
    gate_length = 0 if mutation == "no_packet_gate_zero" else NO_PACKET
    gated = length == gate_length if mutation != "gate_never_taken" else False
    log = []
    esi = IN_ESI
    store_word = FLAG_TWIN if mutation == "flag_word_off_by_four" else FLAG_WORD
    stores = {}                                   # the words this run stores

    def put(word, value):
        stores[word] = u32(value)

    answer_base = 0 if mutation == "mov_eax_ecx_dropped" else buf
    eax = answer_base
    ecx = buf                                     # the MOV EAX,ECX entry runs first
    edx = length
    if not gated:
        read_offset = 1 if mutation == "first_byte_read_one_over" else 0
        first = u32(m.r32(buf + read_offset)) & 0xFF   # the byte the dispatch reads
        index = u32(first - OP_LOW)
        ecx = first                               # MOVZX destroyed ECX before the test
        edx = index                               # the LEA's wrapped value survives RET
        if index <= 5:                            # the unsigned range test on EDX
            flag_value = {0: 1, 1: 0}.get(index)
            if mutation == "flag_store_value_swapped":
                flag_value = {0: 0, 1: 1}.get(index)
            if flag_value is not None and mutation != "flag_never_stored":
                put(store_word, flag_value)
            elif index in (2, 3) and mutation == "shared_return_stores_zero":
                put(store_word, 0)                # the shared return clears it too
            if index == 4:
                log.append(("SAVE_CHUNK", buf))
                esi = buf if mutation == "b3_esi_clobbered" else IN_ESI
                eax = 0 if mutation == "save_chunk_answer_zeroed" \
                    else u32(case["save_answer"])
            elif index == 5:
                reason_off = 2 if mutation == "reason_read_two_over" else 1
                log.append(("REASON", u32(m.r32(buf + reason_off))))
                eax = 0 if mutation == "b4_answer_zeroed" \
                    else u32(case["disc_answer"])
    state = {FLAG_WORD: u32(stores[FLAG_WORD]) if FLAG_WORD in stores
             else u32(case["flag"]),
             FLAG_TWIN: u32(stores[FLAG_TWIN]) if FLAG_TWIN in stores else TWIN_MARK}
    return {"log": tuple(log), "state": state,
            "registers": {"eax": eax, "ecx": u32(ecx), "edx": u32(edx),
                          "ebx": IN_EBX, "esi": esi, "edi": IN_EDI}}


def describe_log(got, want):
    """A short line naming the first differing log entry."""
    for number, (g, w) in enumerate(zip(got, want, strict=False)):
        if g != w:
            return f"entry {number}: got={g!r} want={w!r}"
    return f"{len(got)} logged calls, want {len(want)}"


def describe_state(got, want):
    """A short line naming the first differing state probe."""
    for address in sorted(want):
        if got.get(address) != want[address]:
            return (f"word at 0x{address:08x}: got=0x{got.get(address, 0):08x} "
                    f"want=0x{want[address]:08x}")
    return "the state probes agree"


def check(seed, count, machine, rig, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng, len(cases)))
    for number, case in enumerate(cases):
        rig.plant(case)
        want = simulate(case, rig, mutation)
        length = u32(case["length"]) if case["length"] is not None else len(case["packet"])
        machine.call(FUNC, limit=CALL_LIMIT, ecx=u32(case["buf"]), edx=length,
                     regs={"ebx": IN_EBX, "esi": IN_ESI, "edi": IN_EDI})
        got_log = tuple(tuple(entry) for entry in rig.log)
        rig.log.clear()
        want_log = tuple(want["log"])
        if got_log != want_log:
            return (f"case {number} {case['note']}: log: "
                    f"{describe_log(got_log, want_log)}")
        got_state = {address: u32(machine.r32(address)) for address in want["state"]}
        if got_state != want["state"]:
            return (f"case {number} {case['note']}: state: "
                    f"{describe_state(got_state, want['state'])}")
        for name, value in want["registers"].items():
            got = u32(machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            if got != value:
                return (f"case {number} {case['note']}: {name}: got=0x{got:08x} "
                        f"want=0x{value:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != BASE:
            return f"case {number}: final ESP is 0x{esp:08x}, want 0x{BASE:08x}"
    return None


MUTATIONS = (
    "no_packet_gate_zero",           # a length of zero counts as the no-packet gate
    "gate_never_taken",              # the -1 comparison stops gating anything
    "mov_eax_ecx_dropped",           # the entry leaves EAX alone instead of the buffer
    "first_byte_read_one_over",      # the dispatch reads buffer[1] instead
    "flag_store_value_swapped",      # 0xAF stores 0 and 0xB0 stores 1
    "flag_never_stored",             # neither store runs
    "flag_word_off_by_four",         # the store lands at 0x7a0614 instead
    "shared_return_stores_zero",     # the no-op returns clear the flag too
    "save_chunk_answer_zeroed",      # EAX takes 0 where the reassembler answered
    "b3_esi_clobbered",              # the B3 case leaves its buffer in ESI
    "reason_read_two_over",          # the reason word is read at +2 instead of +1
    "b4_answer_zeroed",              # EAX takes 0 where the disconnect tail answered
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2_GAME_EXE")
                              or Path(emu.data_path()) / "bin" / "game.exe")
    if not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    message = check(options.seed, options.count, machine, rig)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(options.seed, options.count, machine, rig, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()
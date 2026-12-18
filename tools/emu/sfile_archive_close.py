# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00418a50 (sfile_archive_close) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_archive_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418a50

FUN_00418a50 (`0x418a50..0x418b1f`, fastcall ECX the archive, plain `ret`)
closes an archive record:

    00418a50  PUSH ESI / MOV ESI,ECX
    00418a53  TEST ESI,ESI / JZ 0x418a64          ; a null archive only skips the +0x150 test
    00418a57  CMP dword ptr [ESI+0x150],0 / JNZ 0x418aef   ; the skip word: on to the unlink
    00418a64  MOV EAX,[ESI+0x10c]                 ; the archive handle
    00418a6a  CMP EAX,-1 / JZ 0x418a7f            ; -1: no handle of its own
    00418a6f  CMP dword ptr [ESI+0x14c],0 / JNZ 0x418a7f   ; the gate at +0x14c
    00418a78  PUSH EAX / CALL dword ptr [0x6cc134]        ; the CloseHandle import
    00418a7f..00418aea  the blocks at +0x128, +0x138, +0x13c and +0x140,
                     each when not 0, go through the Storm free FUN_00412650
                     with the file .\SOURCE\SFILE.CPP (0x6cf084) and the lines
                     0x260, 0x261, 0x269 and 0x26a, flags 0
    00418aef  the unlink: EDX = the node after at +0; when it is 0 the call
                     returns with the record's two fields left alone. ECX =
                     the node before at +4, taken as the NOT of the stored
                     word when that word is negative, otherwise added to
                     ESI - [EDX+4]; the slot it decodes to takes EDX, the
                     successor takes the record's before word as stored
                     (re-read after the first store), and the record's two
                     fields go to 0.

A null record is not run: the null gate at 0x418a53 only skips the +0x150
test, and the next read `[0+0x10c]` at 0x418a64 faults.

Callers (XrefsTo): sfile_handle_teardown `FUN_00419070` at 0x4190e7 when the
archive reference count drops to zero (names.tsv:123), sfile_close
`FUN_00419a80` at 0x419afe and 0x419b5b, `FUN_00418b20` at 0x418b26,
`FUN_00418e90` at 0x418ea0 (the reference-count lower, storm-file.md:284) and
`FUN_0041b6b0` at 0x41b777.

## The oracle

The free helper and the import are hooked and logged. The record, its two list
neighbours and the four blocks are planted in the shapes the list linker
`FUN_00417b80` produces (three nodes, the record alone between the header and
itself, and a record whose successor slot is 0), the before word plain and
negated, the call runs, and the model replays the skip word, the handle gate,
the four frees and the unlink in order against the dwords the call leaves
behind.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x418A50
FREE = 0x412650           # the Storm free (pointer, file, line, flags), ret 0x10
CLOSE_HANDLE_SLOT = 0x6CC134   # the import slot the close calls through
FILE_SFILE = 0x6CF084     # .\SOURCE\SFILE.CPP
FILE_DELETE = 0x6CC824    # delete
NO_HANDLE = -1            # +0x10c: the mark for an archive without its own handle
HANDLE = 0x10C
NEIGHBOUR = 0x110         # a word the close leaves alone (the offset mutant reads it)
BLOCK_A = 0x128           # freed with the line 0x260
SPARE = 0x12C             # a word the close leaves alone (the offset mutant reads it)
BLOCK_B = 0x138           # freed with the line 0x261
BLOCK_C = 0x13C           # freed with the line 0x269
BLOCK_D = 0x140           # freed with the line 0x26a
GATE = 0x14C
SKIP = 0x150
LINE_A = 0x260
LINE_B = 0x261
LINE_C = 0x269
LINE_D = 0x26A
NEXT_FIELD = 0x0          # the node after this one
BEFORE_FIELD = 0x4        # the node before this one, negated outside the heap
CALL_LIMIT = 20000

BLOCK_ORDER = (("a", BLOCK_A, LINE_A), ("b", BLOCK_B, LINE_B),
               ("c", BLOCK_C, LINE_C), ("d", BLOCK_D, LINE_D))
WRONG_LINE = {"a": LINE_B, "b": LINE_A, "c": LINE_D, "d": LINE_C}


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _signed(v):
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                   # (kind, arguments) in call order

    def install(self):
        m = self.machine

        def free(e):
            self.log.append(("free", _u32(e.arg(0)), _u32(e.arg(1)),
                             _signed(e.arg(2)), _u32(e.arg(3))))
            return 1

        def close_handle(e):
            self.log.append(("close", _u32(e.arg(0))))
            return 1

        m.hook(FREE, free, 4)
        slot = _u32(m.r32(CLOSE_HANDLE_SLOT))
        if m.slots.get(slot, ("", None))[0] != "CloseHandle":
            raise CaseFailure(f"the slot {CLOSE_HANDLE_SLOT:#x} does not hold the CloseHandle import")
        m.slots[slot] = ("CloseHandle", lambda e: (close_handle(e), 1))


def watched(cfg):
    """The dwords the model compares: the two list nodes and the record's words."""
    record = _u32(cfg["record"])
    header = _u32(cfg["header"])
    after = _u32(cfg["after"])
    addresses = [header, header + BEFORE_FIELD, record, record + NEXT_FIELD,
                 record + BEFORE_FIELD, record + HANDLE, record + NEIGHBOUR,
                 record + SPARE, record + BLOCK_A, record + BLOCK_B,
                 record + BLOCK_C, record + BLOCK_D, record + GATE, record + SKIP]
    if after:
        addresses += [after, after + BEFORE_FIELD]
    return addresses


def build(machine, seed, **overrides):
    """An archive record in one of the three list shapes, with its blocks."""
    rng = random.Random(seed)
    cfg = {"shape": rng.choice(("circle3", "circle3", "alone", "gone")), "bias": "plain",
           "has_a": rng.random() < 0.75, "has_b": rng.random() < 0.75,
           "has_c": rng.random() < 0.75, "has_d": rng.random() < 0.75,
           "handle": rng.choice((0x104, 0x2C0, NO_HANDLE)),
           "gate": rng.choice((0, 0, 0, 1)), "skip": rng.random() < 0.2}
    cfg.update(overrides)

    record = _u32(machine.alloc(0x200))
    header = _u32(machine.alloc(0x20))
    shape = cfg["shape"]
    after = header if shape == "alone" else (
        _u32(machine.alloc(0x20)) if shape == "circle3" else 0)
    blocks = [machine.alloc(0x40) for _ in range(4)]
    spare = _u32(machine.alloc(0x40))

    if shape == "circle3":                      # header, record, successor, back to header
        machine.w32(header + NEXT_FIELD, record)
        machine.w32(header + BEFORE_FIELD, after)
        machine.w32(record + NEXT_FIELD, after)
        machine.w32(record + BEFORE_FIELD, header)
        machine.w32(after + NEXT_FIELD, header)
        machine.w32(after + BEFORE_FIELD, record)
    elif shape == "alone":                      # the record between the header and itself
        machine.w32(header + NEXT_FIELD, record)
        machine.w32(header + BEFORE_FIELD, record)
        machine.w32(record + NEXT_FIELD, header)
        machine.w32(record + BEFORE_FIELD, header)
    else:                                       # gone: the successor slot already 0
        machine.w32(header + NEXT_FIELD, header)
        machine.w32(header + BEFORE_FIELD, header)
        machine.w32(record + NEXT_FIELD, 0)
        machine.w32(record + BEFORE_FIELD, header)
    if cfg["bias"] == "encoded":
        machine.w32(record + BEFORE_FIELD, _u32(~_u32(header)))

    machine.w32(record + HANDLE, _u32(cfg["handle"]))
    machine.w32(record + NEIGHBOUR, 0)
    machine.w32(record + BLOCK_A, _u32(blocks[0]) if cfg["has_a"] else 0)
    machine.w32(record + SPARE, spare)
    machine.w32(record + BLOCK_B, _u32(blocks[1]) if cfg["has_b"] else 0)
    machine.w32(record + BLOCK_C, _u32(blocks[2]) if cfg["has_c"] else 0)
    machine.w32(record + BLOCK_D, _u32(blocks[3]) if cfg["has_d"] else 0)
    machine.w32(record + GATE, _u32(cfg["gate"]))
    machine.w32(record + SKIP, 1 if cfg["skip"] else 0)
    return dict(cfg, record=record, header=header, after=after,
                blocks=tuple(blocks), spare=spare)


def expected(cfg, claim, state):
    """Replay the steps over the dwords the planted state holds, one defect planted."""
    log = []
    record = _u32(cfg["record"])

    # 1 the skip word at +0x150 sends the call straight to the unlink
    if claim == "skip_gate_offset_wrong":
        skip_word = state[record + GATE]
    else:
        skip_word = state[record + SKIP]
    if claim == "skip_gate_ignored":
        skipping = False
    elif claim == "skip_gate_inverted":
        skipping = skip_word == 0
    else:
        skipping = skip_word != 0

    # 2 the handle at +0x10c, unless the archive marks it -1 or the gate at +0x14c is set
    if claim == "handle_gate_offset_wrong":
        handle = _u32(state[record + NEIGHBOUR])
    else:
        handle = _u32(state[record + HANDLE])
    if claim == "gate_word_ignored":
        gate_ok = True
    else:
        gate_ok = state[record + GATE] == 0
    marked = handle == _u32(NO_HANDLE)
    if claim == "handle_gate_dropped":
        closed = gate_ok
    elif claim == "handle_gate_inverted":
        closed = marked and gate_ok
    else:
        closed = (not marked) and gate_ok

    if not skipping:
        if closed and claim != "close_after_frees":
            log.append(("close", 0 if claim == "handle_arg_zeroed" else handle))
        order = BLOCK_ORDER[::-1] if claim == "frees_reversed" else BLOCK_ORDER
        for kind, field, line in order:
            if kind == "a" and claim == "free_a_offset_wrong":
                ptr = _u32(state[record + SPARE])
            else:
                ptr = _u32(state[record + field])
            if not ptr or claim == f"free_{kind}_dropped":
                continue
            log.append(("free", ptr,
                        FILE_DELETE if claim == f"free_{kind}_file_wrong" else FILE_SFILE,
                        WRONG_LINE[kind] if claim == f"free_{kind}_line_wrong" else line,
                        1 if claim == "free_flags_one" else 0))
        if closed and claim == "close_after_frees":
            log.append(("close", handle))

    # 3 the unlink
    if claim != "unlink_dropped":
        succ = state[record + NEXT_FIELD]
        if succ:
            bias = _signed(state[record + BEFORE_FIELD])
            if bias >= 0:
                target = _u32(bias + record - state[succ + BEFORE_FIELD])
            elif claim == "negative_bias_not_decoded":
                target = _u32(bias)               # the raw negative word, without the NOT
            elif claim == "negative_bias_decode_wrong":
                target = -bias
            else:
                target = _u32(~bias)              # NOT of the stored word
            state[target] = succ
            succ = state[record + NEXT_FIELD]    # the second read, after that store
            bias = _signed(state[record + BEFORE_FIELD])
            if claim != "unlink_successor_bias_kept":
                state[succ + BEFORE_FIELD] = (
                    _u32(target) if claim == "unlink_bias_decoded_written" else _u32(bias))
            if claim == "unlink_fields_kept":
                return log                       # the port leaves the two links in the record
            state[record + NEXT_FIELD] = 0
            state[record + BEFORE_FIELD] = 0
        elif claim == "unlink_null_successor_clears":
            state[record + NEXT_FIELD] = 0
            state[record + BEFORE_FIELD] = 0
    return log


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    record = _u32(cfg["record"])
    addresses = watched(cfg)
    before = {a: machine.r32(a) for a in addresses}
    machine.call(FUNC, ecx=record, limit=CALL_LIMIT)

    state = dict(before)
    want = expected(cfg, claim, state)
    if rig.log != want:
        raise CaseFailure(f"call log: got {rig.log} want {want}")
    for address in addresses:
        got = machine.r32(address)
        if got != state[address]:
            raise CaseFailure(f"word {address:08x}: got {got:08x} want {state[address]:08x}")
    return record


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("full_archive", {"shape": "circle3", "has_a": True, "has_b": True, "has_c": True,
                      "has_d": True, "handle": 0x104, "gate": 0, "skip": False}),
    ("no_handle", {"shape": "circle3", "has_a": True, "has_b": True, "has_c": True,
                   "has_d": True, "handle": NO_HANDLE, "gate": 0, "skip": False}),
    ("gate_set", {"shape": "circle3", "has_a": True, "has_b": True, "has_c": True,
                  "has_d": True, "handle": 0x2C0, "gate": 1, "skip": False}),
    ("skip_set", {"shape": "circle3", "has_a": True, "has_b": True, "has_c": True,
                  "has_d": True, "handle": 0x104, "gate": 0, "skip": True}),
    ("alone_record", {"shape": "alone", "has_a": True, "has_b": True, "has_c": True,
                      "has_d": True, "handle": NO_HANDLE, "gate": 0, "skip": False}),
    ("gone_node", {"shape": "gone", "has_a": True, "has_b": True, "has_c": True,
                   "has_d": True, "handle": 0x104, "gate": 0, "skip": False}),
    ("encoded_bias", {"shape": "circle3", "bias": "encoded", "has_a": True, "has_b": True,
                      "has_c": True, "has_d": True, "handle": 0x2C0, "gate": 0, "skip": False}),
    ("bare_record", {"shape": "gone", "has_a": False, "has_b": False, "has_c": False,
                     "has_d": False, "handle": NO_HANDLE, "gate": 0, "skip": False}),
    ("only_first_block", {"shape": "circle3", "has_a": True, "has_b": False, "has_c": False,
                          "has_d": False, "handle": 0x104, "gate": 0, "skip": False}),
    ("last_block_gated", {"shape": "circle3", "has_a": False, "has_b": False, "has_c": False,
                          "has_d": True, "handle": 0x2C0, "gate": 1, "skip": False}),
    ("all_quiet", {"shape": "gone", "has_a": False, "has_b": False, "has_c": False,
                   "has_d": False, "handle": NO_HANDLE, "gate": 0, "skip": True}),
    ("odd_gate_word", {"shape": "gone", "has_a": True, "has_b": False, "has_c": False,
                       "has_d": False, "handle": 0x2C0, "gate": 0x80000000, "skip": False}),
)

CLAIMS = ("skip_gate_ignored", "skip_gate_inverted", "skip_gate_offset_wrong",
          "handle_gate_dropped", "handle_gate_inverted", "gate_word_ignored",
          "handle_arg_zeroed", "close_after_frees",
          "free_a_dropped", "free_b_dropped", "free_c_dropped", "free_d_dropped",
          "free_a_line_wrong", "free_b_line_wrong", "free_c_line_wrong", "free_d_line_wrong",
          "free_a_file_wrong", "free_b_file_wrong", "free_c_file_wrong", "free_d_file_wrong",
          "free_flags_one", "frees_reversed", "free_a_offset_wrong",
          "handle_gate_offset_wrong",
          "unlink_dropped", "unlink_fields_kept", "unlink_null_successor_clears",
          "unlink_successor_bias_kept", "unlink_bias_decoded_written",
          "negative_bias_not_decoded", "negative_bias_decode_wrong")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 517_233 + index * 97, **over)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00418a50 sfile_archive_close")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 517_233 + probe * 97, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {517_233 + probe * 97})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, 517_233 + probe * 97, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00418a50.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
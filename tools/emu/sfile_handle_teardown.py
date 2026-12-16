# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00419070 (sfile_handle_teardown) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_handle_teardown.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00419070

FUN_00419070 (`0x419070..0x419148`, fastcall ECX the record, plain `ret`) tears
an open file record down. In order:

1. the OS handle at `rec+0x110`, when it is not -1, goes to the import the slot
   `0x6cc134` holds; the slot is the `CloseHandle` stub and -1 is what the
   record constructor `FUN_00418f20` leaves there for a member of an archive,
   which has no handle of its own;
2. the archive pointer at `rec+0x114`, when set, gets its `+0x11c` dword
   cleared;
3. the sector table at `rec+0x12c` and the cache buffer at `rec+0x138` go
   through the Storm free `FUN_00412650` with the file `.\\SOURCE\\SFILE.CPP`
   and the lines 0x14b and 0x14c;
4. the archive reference count at `+0x148` drops by one, and at zero the
   archive goes through `FUN_00418a50` and is freed with the file `delete`
   and the line -1;
5. the name duplicate at `rec+0x10c` goes through the same free with the line
   0x14e;
6. the record leaves its list. A node holds the node after it at `+0` and the
   node before it at `+4`, the before value written negated when it sits
   outside the heap. The slot the two decode to takes the successor, the
   successor takes the record's before value as written, and the record's two
   fields go to 0.

`SFileCloseFile` (`FUN_004198d0`) reaches it through `FUN_00419150`
(storm-file.md).

## The oracle

The import, the free helper and the archive close are hooked and logged. The
record, its two list neighbours, the header and the archive are planted in the
shapes the list linker `FUN_00417b80` produces (three nodes, the record alone
between the header and itself, and a record whose successor slot is 0), the
call runs, and the model replays the six steps in order against the dwords the
call leaves behind.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.

d2d reads archives through StormLib, so there is nothing to diff (storm-file.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x419070
FREE = 0x412650           # the Storm free (pointer, file, line, flags), ret 0x10
ARCHIVE_CLOSE = 0x418A50  # the archive close, fastcall on the archive
CLOSE_HANDLE_SLOT = 0x6CC134   # the import slot the teardown calls through
FILE_SFILE = 0x6CF084     # .\SOURCE\SFILE.CPP
FILE_DELETE = 0x6CC824    # delete
LINE_SECTOR = 0x14B       # the sector table
LINE_BUFFER = 0x14C       # the cache buffer
LINE_NAME = 0x14E         # the name duplicate
LINE_DELETE = -1          # the archive record
NO_HANDLE = -1            # rec+0x110: the constructor's mark for an archive member
ARCHIVE_FIELD = 0x11C     # the archive dword the teardown clears
ARCHIVE_REFS = 0x148      # the archive reference count
REC_NAME = 0x10C
REC_HANDLE = 0x110
REC_ARCHIVE = 0x114
REC_SECTOR = 0x12C
REC_BUFFER = 0x138
NEXT_FIELD = 0x0          # the node after this one
BEFORE_FIELD = 0x4        # the node before this one, negated outside the heap
CALL_LIMIT = 20000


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
            self.log.append(("free", _u32(e.arg(0)), _u32(e.arg(1)), _signed(e.arg(2))))
            return 1

        def archive_close(e):
            self.log.append(("archive_close", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
            return 1

        def close_handle(e):
            self.log.append(("close", _u32(e.arg(0))))
            return 1

        m.hook(FREE, free, 4)
        m.hook(ARCHIVE_CLOSE, archive_close, 0)
        slot = _u32(m.r32(CLOSE_HANDLE_SLOT))
        if m.slots.get(slot, ("", None))[0] != "CloseHandle":
            raise CaseFailure(f"the slot {CLOSE_HANDLE_SLOT:#x} does not hold the CloseHandle import")
        m.slots[slot] = ("CloseHandle", lambda e: (close_handle(e), 1))


def watched(cfg):
    """The dwords the model compares: the two list nodes, the record's links, the archive."""
    record = _u32(cfg["record"])
    header = _u32(cfg["header"])
    after = _u32(cfg["after"])
    archive = _u32(cfg["archive"])
    addresses = [header, header + BEFORE_FIELD, record, record + NEXT_FIELD, record + BEFORE_FIELD]
    if after:
        addresses += [after, after + BEFORE_FIELD]
    if archive:
        addresses += [archive + ARCHIVE_FIELD, archive + ARCHIVE_REFS]
    return addresses


def build(machine, seed, **overrides):
    """A record in one of the three list shapes, with its archive and its blocks."""
    rng = random.Random(seed)
    cfg = {"shape": rng.choice(("circle3", "circle3", "alone", "gone")), "bias": "plain",
           "has_name": rng.random() < 0.8, "has_sector": rng.random() < 0.8,
           "has_buffer": rng.random() < 0.8, "has_archive": rng.random() < 0.85,
           "handle": rng.choice((0x104, 0x2C0, NO_HANDLE)),
           "refs": rng.choice((1, 1, 2, 3))}
    cfg.update(overrides)

    record = _u32(machine.alloc(0x200))
    archive = _u32(machine.alloc(0x200)) if cfg["has_archive"] else 0
    header = _u32(machine.alloc(0x20))
    shape = cfg["shape"]
    after = header if shape == "alone" else (
        _u32(machine.alloc(0x20)) if shape == "circle3" else 0)
    blocks = [machine.alloc(0x40) for _ in range(3)]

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

    machine.w32(record + REC_NAME, _u32(blocks[0]) if cfg["has_name"] else 0)
    machine.w32(record + REC_HANDLE, _u32(cfg["handle"]))
    machine.w32(record + REC_ARCHIVE, archive)
    machine.w32(record + REC_SECTOR, _u32(blocks[1]) if cfg["has_sector"] else 0)
    machine.w32(record + REC_BUFFER, _u32(blocks[2]) if cfg["has_buffer"] else 0)
    if archive:
        machine.w32(archive + ARCHIVE_FIELD, rng.choice((1, 0x2000, 0x200000)))
        machine.w32(archive + ARCHIVE_REFS, _u32(cfg["refs"]))
    return dict(cfg, record=record, archive=archive, header=header,
                after=after, blocks=tuple(blocks))


def expected(cfg, claim, state):
    """Replay the six steps over the dwords the planted state holds, one defect planted."""
    log = []
    record = _u32(cfg["record"])
    archive = _u32(cfg["archive"])
    handle = _u32(cfg["handle"])

    # 1 the OS handle, unless the record belongs to an archive
    marked = handle == _u32(NO_HANDLE)
    if claim == "handle_gate_dropped":
        closed = False
    elif claim == "handle_gate_inverted":
        closed = marked
    else:
        closed = not marked
    if closed:
        log.append(("close", 0 if claim == "handle_arg_zeroed" else handle))

    # 2 the archive's own field
    if archive and claim not in ("archive_field_kept", "archive_field_offset_wrong"):
        state[archive + ARCHIVE_FIELD] = 0      # the offset mutant lands outside the watched words

    # 3 the two blocks
    def free(ptr, line, kind):
        if not ptr or claim == f"{kind}_free_dropped":
            return
        wrong_line = {"sector": LINE_BUFFER, "buffer": LINE_SECTOR, "name": LINE_SECTOR}[kind]
        log.append(("free", ptr, FILE_DELETE if claim == f"{kind}_free_file_wrong" else FILE_SFILE,
                    wrong_line if claim == f"{kind}_free_line_wrong" else line))

    order = [("sector", _u32(cfg["blocks"][1]) if cfg["has_sector"] else 0, LINE_SECTOR),
             ("buffer", _u32(cfg["blocks"][2]) if cfg["has_buffer"] else 0, LINE_BUFFER)]
    if claim == "buffer_before_sector":
        order = order[::-1]
    for kind, ptr, line in order:
        free(ptr, line, kind)

    # 4 the archive reference count, the close and the free of the archive
    if archive:
        refs = _u32(cfg["refs"])
        after = refs if claim == "refcount_not_dropped" else (
            _u32(refs - 2) if claim == "refcount_dropped_twice" else _u32(refs - 1))
        state[archive + ARCHIVE_REFS] = after
        if after == 0 or claim == "archive_close_always":
            log.append(("archive_close", archive))
            if claim != "archive_free_missing":
                log.append(("free", archive,
                            FILE_SFILE if claim == "archive_free_file_wrong" else FILE_DELETE,
                            0 if claim == "archive_free_line_wrong" else LINE_DELETE))

    # 5 the name duplicate
    free(_u32(cfg["blocks"][0]) if cfg["has_name"] else 0, LINE_NAME, "name")

    # 6 the list unlink
    if claim != "unlink_dropped":
        succ = state[record + NEXT_FIELD]
        bias = _signed(state[record + BEFORE_FIELD])
        if succ:
            if bias >= 0:
                target = bias + record - state[succ + BEFORE_FIELD]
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
        if succ:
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
    ("loose_file", {"has_archive": False, "handle": 0x104, "shape": "circle3",
                    "has_name": True, "has_sector": True, "has_buffer": True}),
    ("archive_member", {"handle": NO_HANDLE, "refs": 2, "shape": "circle3"}),
    ("archive_closes", {"refs": 1, "shape": "circle3"}),
    ("archive_live", {"refs": 3, "shape": "circle3"}),
    ("encoded_bias", {"bias": "encoded", "shape": "circle3"}),
    ("alone_record", {"shape": "alone", "has_archive": False}),
    ("gone_node", {"shape": "gone", "has_archive": False}),
    ("no_blocks", {"has_name": False, "has_sector": False, "has_buffer": False}),
    ("no_sector_table", {"has_sector": False}),
    ("no_buffer", {"has_buffer": False}),
    ("no_name", {"has_name": False}),
    ("all_null", {"has_archive": False, "has_name": False, "has_sector": False,
                  "has_buffer": False, "handle": NO_HANDLE, "shape": "gone"}),
)

CLAIMS = ("handle_gate_dropped", "handle_gate_inverted", "handle_arg_zeroed",
          "archive_field_kept", "archive_field_offset_wrong",
          "sector_free_dropped", "sector_free_line_wrong", "sector_free_file_wrong",
          "buffer_free_dropped", "buffer_free_line_wrong", "buffer_free_file_wrong",
          "buffer_before_sector", "name_free_dropped", "name_free_line_wrong",
          "name_free_file_wrong", "refcount_not_dropped", "refcount_dropped_twice",
          "archive_close_always", "archive_free_missing", "archive_free_line_wrong",
          "archive_free_file_wrong", "unlink_dropped", "unlink_null_successor_clears",
          "unlink_successor_bias_kept", "unlink_fields_kept", "unlink_bias_decoded_written",
          "negative_bias_not_decoded", "negative_bias_decode_wrong")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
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
        cfg = build(machine, 428_407 + index * 89, **over)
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
    print(f"ok: {made} cases for FUN_00419070 sfile_handle_teardown")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 428_407 + probe * 89, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {428_407 + probe * 89})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, 428_407 + probe * 89, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00419070.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
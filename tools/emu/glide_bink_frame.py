# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0050fd10 (glide_bink_frame) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python glide_bink_frame.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050fd10

FUN_0050fd10 (`0x50fd10..0x50fdec`, 221 bytes; no arguments, a plain
`RET`) shows one frame of the Bink film the Glide driver is playing:

    0050fd16  CMP dword [0x7c9140],0 / JZ 0x50fde9
              ; the window flag: FUN_00509bc0 (the Glide window open) writes
              ; it at 0x509c64, FUN_00509aa0 (the close) zeroes it at
              ; 0x509b40; 0 returns at once
    0050fd23  MOV EAX,[0x880c0c] / PUSH EAX / CALL [0x6cc5c4]
              ; _BinkDoFrame@4 on the film handle DAT_00880c0c
    0050fd2f  MOV EAX,[0x7c9134] / TEST EAX,EAX / JNZ 0x50fd54
              ; the Glide critical section; 0 takes the abort trio with the
              ; internal error 0x39
    0050fd55  PUSH EAX / CALL [0x6cc218]   ; EnterCriticalSection
    0050fd5d..0050fd7b ; the 20-byte local {0x14, 0, 0, 0, 0} at EBP-0x14;
              ; grLfbLock(1, 0, 5, 0, 0, &local) through the slot 0x87eadc
              ; (glide3x's table FUN_00508970 fills, video-drivers.md:304);
              ; a nonzero answer leaves the surface words at local +4/+8,
              ; the same two FUN_00509210 reads for its pixels and stride
              ; (video-drivers.md:336)
    0050fd81  TEST EAX,EAX / JZ 0x50fdbb   ; a 0 lock answer skips the copy
    0050fdab  CALL [0x6cc5c0]              ; _BinkCopyToBuffer@28 with
              ; (handle, local+4, local+8, [handle+4], DAT_00880c08,
              ; DAT_00880c04, DAT_00880c14)
    0050fdb5  CALL [0x87ead8]              ; grLfbUnlock(1, 0)
    0050fdc1  CALL [0x6cc214]              ; LeaveCriticalSection
    0050fdcc  MOV ECX,[EAX+0xc] / CMP ECX,[EAX+0x8] / JNZ 0x50fde2
              ; the last frame (handle +0xc equals +8): DAT_00880c18 = 1,
              ; otherwise _BinkNextFrame@4 through 0x6cc5bc
    ; the abort trio: PUSH 0x39, FUN_00408090 (which hands back its call
    ; site 0x50fd3f), FUN_00408a60 with DAT_006cc837 (the empty string),
    ; then FUN_00681e09(-1); the code 0x39 rides the address log entry

Callers (`XrefsTo 0x50fd10` on 2026-12-18): one call site, FUN_0050fdf0 at
0x50ffc0 — the playback loop video.md:34 describes ("Playback
(`FUN_0050fdf0`, one frame `FUN_0050fd10`)"): it calls this one when
`_BinkWait@4` (0x6cc5c8) answers 0, and sleeps 1 ms otherwise. The loop
zeroes DAT_00880c18 at its start, sets DAT_00880c14 to 2 (0x50fe26) and
centres the film: DAT_00880c08 the x offset from the window width
DAT_007c9138 minus the handle's +0, DAT_00880c04 the y offset from
DAT_007c913c minus the handle's +4.

## The oracle

The globals are planted per run: the flag, the section pointer, the fake
Bink handle record (width +0, height +4, frame +8, frame count +0xc) and
the copy's three words. The abort trio's three callees are hooked as
recorders; the five imports the function calls (_BinkDoFrame@4,
_BinkCopyToBuffer@28, _BinkNextFrame@4, EnterCriticalSection,
LeaveCriticalSection) get recorder stubs in place of the harness's, and
the two glide3x slots 0x87eadc / 0x87ead8 are planted with recorders that
fill the local's +4/+8 words and answer the configured lock value. The
call runs and the model replays the flag gate, the fatal path, the lock
split, the copy's seven arguments and the last-frame tail against the
ordered call log, the EAX, the done flag DAT_00880c18 and the watched
words, which the function leaves alone.

`--mutation-check` flips one expectation per defect, walking the fixed
list first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x50FD10
STOCK = bytes.fromhex("558bec83ec14833d40917c00000f84c6000000"
                      "a10c0c880050ff15c4c56c00a134917c")
assert len(STOCK) == 35, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
ADDRESS_CALL = 0x408090       # FUN_00408090: hands back the call site that pushed it
REPORT = 0x408A60             # FUN_00408a60: the diagnostic
TEXT = 0x6CC837               # DAT_006cc837, the empty string the diagnostic takes
FATAL_EXIT = 0x681E09         # FUN_00681e09, exit(-1)
REPORT_SITE = 0x50FD3F        # the site FUN_00408090 hands back on the fatal path
CS_CODE = 0x39                # the internal error without the critical section
DOFRAME_IAT = 0x6CC5C4        # binkw32 _BinkDoFrame@4
COPY_IAT = 0x6CC5C0           # binkw32 _BinkCopyToBuffer@28
NEXT_IAT = 0x6CC5BC           # binkw32 _BinkNextFrame@4
ENTERCS_IAT = 0x6CC218        # KERNEL32 EnterCriticalSection
LEAVECS_IAT = 0x6CC214        # KERNEL32 LeaveCriticalSection
LFBLOCK_SLOT = 0x87EADC       # the glide3x grLfbLock slot (video-drivers.md:304)
LFBUNLOCK_SLOT = 0x87EAD8     # the glide3x grLfbUnlock slot
FLAG_G = 0x7C9140             # the window flag the function gates on
SECTION_G = 0x7C9134          # the Glide critical section
HANDLE_G = 0x880C0C           # DAT_00880c0c, the Bink handle
YOFF_G = 0x880C04             # DAT_00880c04, the copy's y offset
XOFF_G = 0x880C08             # DAT_00880c08, the copy's x offset
COPY_FLAG_G = 0x880C14        # DAT_00880c14, the playback's copy word (2)
DONE_G = 0x880C18             # DAT_00880c18, the done flag
HANDLE_MEM = emu.HEAP + 0x10000   # the fake Bink handle record
HANDLE_SIZE = 0x20
CS1 = emu.HEAP + 0x20000      # a first fake section pointer
CS2 = emu.HEAP + 0x30000      # a second, for the distinct-value cases
BINK_W = 0x0                  # the handle's width word
BINK_H = 0x4                  # the handle's height word
BINK_FRAME = 0x8              # the handle's current frame
BINK_FRAMES = 0xC             # the handle's frame count


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""

    def __init__(self, code):
        super().__init__(f"exit {code:#x}")
        self.code = code


def _u32(v):
    return v & MASK


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator running the function with the abort trio hooked, the five
    imports it calls answered by recorders, and the two glide3x slots planted
    with recorders that fill the lock's local."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        machine.hook(ADDRESS_CALL, self._address, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(FATAL_EXIT, self._exit, 0)
        for iat, name, handler in ((DOFRAME_IAT, "_BinkDoFrame@4", self._doframe),
                                   (COPY_IAT, "_BinkCopyToBuffer@28", self._copy),
                                   (NEXT_IAT, "_BinkNextFrame@4", self._nextframe),
                                   (ENTERCS_IAT, "EnterCriticalSection", self._entercs),
                                   (LEAVECS_IAT, "LeaveCriticalSection", self._leavecs)):
            slot = machine.r32(iat)
            machine.slots[slot] = (name, handler)
        machine.w32(LFBLOCK_SLOT, self._slot(machine, "grLfbLock", self._lfblock))
        machine.w32(LFBUNLOCK_SLOT, self._slot(machine, "grLfbUnlock", self._lfbunlock))

    def _slot(self, machine, name, handler):
        """A free stub slot, the way Emu.hook lays them out."""
        a = emu.STUB
        while a == emu.RET_MAGIC or a in machine.slots:
            a += 16
        machine.slots[a] = (name, handler)
        return a

    def _address(self, e):
        """FUN_00408090: the pushed code and the call site it hands back."""
        site = _u32(e.r32(e.mu.reg_read(UC_X86_REG_ESP)))
        self.log.append(("address", _u32(e.arg(0)), site))
        return site

    def _report(self, e):
        """FUN_00408a60: the text and the site, and 0."""
        self.log.append(("report", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def _exit(self, e):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.log.append(("exit", _u32(e.arg(0))))
        raise Fatal(_u32(e.arg(0)))

    def _doframe(self, e):
        self.log.append(("doframe", _u32(e.arg(0))))
        return self.cfg["doframe_ret"], 1

    def _entercs(self, e):
        self.log.append(("entercs", _u32(e.arg(0))))
        return 0, 1

    def _lfblock(self, e):
        """grLfbLock: the five words and the local's first word; a nonzero
        answer fills local +4/+8, the surface the copy receives."""
        buf = _u32(e.arg(5))
        self.log.append(("lfblock", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                         _u32(e.arg(3)), _u32(e.arg(4)), _u32(e.r32(buf))))
        if self.cfg["lock_ret"]:
            e.w32(buf + 4, _u32(self.cfg["lock_buf"]))
            e.w32(buf + 8, _u32(self.cfg["lock_pitch"]))
        return self.cfg["lock_ret"], 6

    def _copy(self, e):
        """_BinkCopyToBuffer@28: the handle, the two lock words by value
        (the call pushes the local's +4/+8 contents), the handle's +4 and
        the function's three words."""
        self.log.append(("copy", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                         _u32(e.arg(3)), _u32(e.arg(4)), _u32(e.arg(5)), _u32(e.arg(6))))
        return self.cfg["copy_ret"], 7

    def _lfbunlock(self, e):
        self.log.append(("lfbunlock", _u32(e.arg(0)), _u32(e.arg(1))))
        return self.cfg["unlock_ret"], 2

    def _leavecs(self, e):
        self.log.append(("leavecs", _u32(e.arg(0))))
        return 0, 1

    def _nextframe(self, e):
        self.log.append(("nextframe", _u32(e.arg(0))))
        return self.cfg["next_ret"], 1


def watched():
    """The dwords the model reads and the post-call compare covers."""
    return [FLAG_G, SECTION_G, HANDLE_G, YOFF_G, XOFF_G, COPY_FLAG_G]


def untouched():
    """The words the post-call compare holds to their planted value; the
    done flag DAT_00880c18 answers to the model on its own."""
    return watched() + [DONE_G]


def build(machine, rig, seed, **overrides):
    """Plant the globals and the fake Bink handle record."""
    rng = random.Random(seed)
    cfg = {"flag": rng.choice((0, 1)),
           "cs": rng.choice((0, CS1, CS2, emu.HEAP + 0x40000)),
           "lock_ret": rng.choice((0, 1, 1, 2)),
           "frame": rng.choice((0, 1, 2, 3, 9)),
           "frames": rng.choice((0, 1, 3, 9)),
           "w": rng.choice((640, 800, 100, 0x400)),
           "h": rng.choice((480, 600, 200, 0x300)),
           "xoff": rng.choice((0, 8, 0x20, 0x111)),
           "yoff": rng.choice((0, 4, 0x10, 0x222)),
           "copy_flag": rng.choice((0, 2, 0x33)),
           "lock_buf": rng.choice((0x12345000, 0xBEEF0000, 0x1000)),
           "lock_pitch": rng.choice((0x280, 0x777, 64)),
           "next_ret": rng.choice((0, 1, 7, 0x5A5A)),
           "doframe_ret": rng.choice((0, 1)),
           "copy_ret": rng.choice((0, 1)),
           "unlock_ret": rng.choice((0, 1)),
           "done0": rng.choice((0, 0, 5))}
    cfg.update(overrides)
    mu = machine.mu
    mu.mem_write(HANDLE_MEM, pattern(HANDLE_SIZE, seed))
    machine.w32(HANDLE_MEM + BINK_W, _u32(cfg["w"]))
    machine.w32(HANDLE_MEM + BINK_H, _u32(cfg["h"]))
    machine.w32(HANDLE_MEM + BINK_FRAME, _u32(cfg["frame"]))
    machine.w32(HANDLE_MEM + BINK_FRAMES, _u32(cfg["frames"]))
    machine.w32(FLAG_G, _u32(cfg["flag"]))
    machine.w32(SECTION_G, _u32(cfg["cs"]))
    machine.w32(HANDLE_G, HANDLE_MEM)
    machine.w32(YOFF_G, _u32(cfg["yoff"]))
    machine.w32(XOFF_G, _u32(cfg["xoff"]))
    machine.w32(COPY_FLAG_G, _u32(cfg["copy_flag"]))
    machine.w32(DONE_G, _u32(cfg["done0"]))
    return dict(cfg)


def expected(cfg, claim, state):
    """Replay the flag gate, the fatal path, the lock split, the copy and
    the tail, one defect planted. Returns (log, eax, exit_code, done): the
    eax on the return paths, the exit code on the fatal one (the internal
    error code rides the address log entry), and the done flag's value
    after the call."""
    log = []
    handle = state[HANDLE_G]
    if state[FLAG_G] == 0 and claim != "flag_zero_runs":
        return log, 0, None, state[DONE_G]
    if claim != "doframe_skipped":
        log.append(("doframe", 0 if claim == "doframe_arg_wrong" else handle))
    cs = state[SECTION_G]
    if cs == 0 and claim != "cs_null_ignored":
        code = 0x3D if claim == "cs_code_wrong" else CS_CODE
        site = 0x50FD45 if claim == "report_site_wrong" else REPORT_SITE
        text = 0 if claim == "report_text_wrong" else TEXT
        exit_code = 0 if claim == "fatal_exit_code_wrong" else MASK
        return (log + [("address", code, site), ("report", text, site), ("exit", exit_code)],
                None, MASK, state[DONE_G])
    if claim != "entercs_missing":
        log.append(("entercs", cs))
    if claim == "lock_args_wrong":
        lock_args = (0, 1, 0xFF, 0, 0, 0x14)
    elif claim == "lock_struct_word_wrong":
        lock_args = (1, 0, 5, 0, 0, 0)
    else:
        lock_args = (1, 0, 5, 0, 0, 0x14)
    log.append(("lfblock",) + lock_args)
    if cfg["lock_ret"] or claim == "lock_zero_copies":
        if claim == "lock_output_wrong":
            buf = pitch = 0
        else:
            buf, pitch = _u32(cfg["lock_buf"]), _u32(cfg["lock_pitch"])
        height = _u32(cfg["w"]) if claim == "handle_height_wrong" else _u32(cfg["h"])
        xoff, yoff = state[XOFF_G], state[YOFF_G]
        if claim == "offsets_swapped":
            xoff, yoff = yoff, xoff
        flag14 = 2 if claim == "copy_flag_wrong" else state[COPY_FLAG_G]
        log.append(("copy", handle, buf, pitch, height, xoff, yoff, flag14))
        if claim != "unlock_missing":
            log.append(("lfbunlock", 0, 1) if claim == "unlock_args_wrong" else ("lfbunlock", 1, 0))
    if claim != "leavecs_missing":
        log.append(("leavecs", cs))
    last = _u32(cfg["frames"]) == _u32(cfg["frame"])
    done = state[DONE_G] if claim == "done_flag_missing" else (1 if last else state[DONE_G])
    if claim == "last_frame_ignored":
        run_next = True
    elif claim == "nextframe_missing":
        run_next = False
    else:
        run_next = not last
    if run_next:
        log.append(("nextframe", 0 if claim == "nextframe_arg_wrong" else handle))
        eax = 0 if claim == "eax_nextframe_wrong" else cfg["next_ret"]
    else:
        eax = 0 if claim == "eax_last_frame_wrong" else handle
    return log, eax, None, done


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.cfg = cfg
    addresses = watched()
    before = {a: machine.r32(a) for a in untouched()}
    handle_before = bytes(machine.read(HANDLE_MEM, HANDLE_SIZE))
    ended, code, eax = "return", None, None
    try:
        eax = machine.call(FUNC, limit=CALL_LIMIT)
    except Fatal as err:
        ended, code = "exit", err.code
    want_log, want_eax, want_code, want_done = expected(cfg, claim, before)
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")
    if ended == "exit":
        if want_code is None:
            raise CaseFailure(f"the run exited ({code:#x}) but the model answers {want_eax}")
        if code != want_code:
            raise CaseFailure(f"exit code: got {code:#x} want {want_code:#x}")
    else:
        if want_code is not None:
            raise CaseFailure(f"the model exits ({want_code:#x}) but the run answers {_u32(eax):#x}")
        if _u32(eax) != want_eax:
            raise CaseFailure(f"eax: got {_u32(eax):#x} want {want_eax:#x}")
    if machine.r32(DONE_G) != want_done:
        raise CaseFailure(f"done flag: got {machine.r32(DONE_G)} want {want_done}")
    for address in addresses:
        if machine.r32(address) != before[address]:
            raise CaseFailure(f"word {address:08x}: the call changed it")
    if bytes(machine.read(HANDLE_MEM, HANDLE_SIZE)) != handle_before:
        raise CaseFailure("the Bink handle changed")
    return cfg


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("inactive_flag", {"flag": 0, "cs": CS1, "lock_ret": 1, "frame": 1, "frames": 3,
                       "done0": 0}),
    ("cs_null_fatal", {"flag": 1, "cs": 0, "lock_ret": 1, "frame": 1, "frames": 3,
                       "done0": 0}),
    ("last_frame_lock_ok", {"flag": 1, "cs": CS1, "lock_ret": 1, "frame": 3, "frames": 3,
                            "w": 640, "h": 480, "xoff": 0x20, "yoff": 0x10, "copy_flag": 2,
                            "lock_buf": 0x12345000, "lock_pitch": 0x280, "next_ret": 7,
                            "done0": 0}),
    ("mid_frame_lock_ok", {"flag": 1, "cs": CS1, "lock_ret": 1, "frame": 1, "frames": 3,
                           "w": 640, "h": 480, "xoff": 0x20, "yoff": 0x10, "copy_flag": 2,
                           "lock_buf": 0x12345000, "lock_pitch": 0x280, "next_ret": 7,
                           "done0": 0}),
    ("lock_fail_mid", {"flag": 1, "cs": CS1, "lock_ret": 0, "frame": 1, "frames": 3,
                       "next_ret": 7, "done0": 0}),
    ("lock_fail_last", {"flag": 1, "cs": CS1, "lock_ret": 0, "frame": 9, "frames": 9,
                        "done0": 0}),
    ("copy_arg_distinct", {"flag": 1, "cs": CS1, "lock_ret": 1, "frame": 2, "frames": 5,
                           "w": 0x400, "h": 0x300, "xoff": 0x111, "yoff": 0x222,
                           "copy_flag": 0x33, "lock_buf": 0x12345678, "lock_pitch": 0x777,
                           "next_ret": 3, "done0": 0}),
    ("cs_distinct", {"flag": 1, "cs": CS2, "lock_ret": 1, "frame": 1, "frames": 4,
                     "done0": 0}),
    ("next_ret_distinct", {"flag": 1, "cs": CS1, "lock_ret": 1, "frame": 0, "frames": 1,
                           "next_ret": 0x5A5A, "done0": 0}),
    ("copy_flag_zero", {"flag": 1, "cs": CS1, "lock_ret": 1, "frame": 1, "frames": 2,
                        "copy_flag": 0, "done0": 0}),
    ("handle_distinct", {"flag": 1, "cs": CS1, "lock_ret": 1, "frame": 0, "frames": 1,
                         "w": 100, "h": 200, "xoff": 0, "yoff": 0, "done0": 3}),
    ("mid_frame_alt", {"flag": 1, "cs": CS2, "lock_ret": 2, "frame": 4, "frames": 9,
                       "w": 800, "h": 600, "xoff": 8, "yoff": 4, "copy_flag": 2,
                       "lock_buf": 0xBEEF0000, "lock_pitch": 64, "next_ret": 1,
                       "done0": 0}),
)

CLAIMS = ("flag_zero_runs", "doframe_skipped", "doframe_arg_wrong", "cs_null_ignored",
          "cs_code_wrong", "fatal_exit_code_wrong", "report_text_wrong",
          "report_site_wrong", "entercs_missing", "lock_args_wrong",
          "lock_struct_word_wrong", "lock_zero_copies", "lock_output_wrong",
          "unlock_missing", "unlock_args_wrong", "handle_height_wrong",
          "offsets_swapped", "copy_flag_wrong", "last_frame_ignored",
          "done_flag_missing", "nextframe_missing", "nextframe_arg_wrong",
          "eax_last_frame_wrong", "eax_nextframe_wrong", "leavecs_missing")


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

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, rig, 500_470 + index * 83, **over)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, rig, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0050fd10 glide_bink_frame")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_470 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {500_470 + probe * 83})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_470 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0050fd10.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
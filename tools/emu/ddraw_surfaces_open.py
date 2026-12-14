# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00511210 (ddraw_surfaces_open) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ddraw_surfaces_open.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00511210

FUN_00511210 opens the DirectDraw window's surfaces. It takes the mode flag in
EAX and returns 1 once the driver is up, 0 when a step answered with an error,
and it never returns at all when DAT_0x881264 is already nonzero (that gate
runs the internal-error block and then the abort). With the gate at 0 it picks
the buffer size globals DAT_0x7c9138/DAT_0x7c913c (640x480 for a zero flag,
800x600 otherwise), calls FUN_00511df0 with the flag in ECX, loads the two mode
tables at 0x72f7a8 and 0x72f7b8 into DAT_0x881258/DAT_0x881254, then drives the
driver interface at DAT_0x881270 and the primary surface at DAT_0x881278
through vtable slots: +0x50 with (driver, DAT_0x7c9140, 0x11), +0x54 with
(driver, width, height, 8), +0x18 up to four times with (driver, a 0x6c byte
stack descriptor, an out pointer and 0), the surface's +0x30 with
(surface, &4, &DAT_0x88127c), its +0x58 with (surface, the descriptor) and its
+0x7c with (surface, DAT_0x881290). A nonzero answer from the cooperative
call (slot +0x50) is logged with FUN_005103b0 and the function returns 0,
except the busy answer it tolerates, which falls through to the display-mode
setup. A nonzero answer at any step after that is reported with FUN_005103b0
and then FUN_00410610, and the function returns 0. The success path stores 1
at DAT_0x881264 and 0 at DAT_0x881268.

The oracle hooks the five helpers the body calls (0x408090, 0x408a60,
0x681e09, 0x681ef0, 0x5103b0, 0x410610) and plants stubs in the vtable slots of
two stand-in objects behind DAT_0x881270 and DAT_0x881278. FUN_00511df0 runs
for real. Each case scripts the answers of the six interface calls; the
expected records and globals come from the case alone, never from the hook
log. The abort hook rewrites its own return address so the run stops where
game.exe stops. `--mutation-check` plants one defect at a time in the model and
requires a fixed case to catch it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x511210
NAME = "ddraw_surfaces_open"
LIMIT = 20_000

# Globals the body reads or writes.
G_ACTIVE = 0x881264          # the driver gate: nonzero on entry aborts, 1 on success
G_CLEAR2 = 0x881268          # zeroed next to the gate on success
G_BUFFER_W = 0x7C9138        # the window buffer width
G_BUFFER_H = 0x7C913C        # the window buffer height
G_HWND = 0x7C9140            # the window handle, handed to vtable slot +0x50
G_MODE_H = 0x881254          # the second mode table entry
G_MODE_W = 0x881258          # the first mode table entry
G_ATTEMPT = 0x881294         # which descriptor round is running, 2 then 1 then 0
G_PALETTE = 0x881290         # the palette pointer, handed to vtable slot +0x7c
G_MODE_ZERO = 0x88129C       # written by FUN_00511df0
G_MODE_WIDE = 0x8812A0       # written by FUN_00511df0
G_DRIVER = 0x881270          # the driver interface: slots +0x18, +0x50, +0x54
G_PRIMARY = 0x881278         # the primary surface: slots +0x30, +0x58, +0x7c
G_BACK = 0x88127C            # the back buffer the surface's +0x30 fills in
G_RENDER = 0x881280          # the render surface the fourth +0x18 fills in

TABLE_W = 0x72F7A8           # mode table, width
TABLE_H = 0x72F7B8           # mode table, height
TABLE_ROWS = 4

ASSERT_FILE = 0x6CC837       # the file argument of the internal-error block
ASSERT_LINE_GATE = 0x142     # the line number when the gate is already set
ASSERT_LINE_DRIVER = 0x1DA   # the line number when DAT_0x881270 is null (unreachable)
COOP_FLAGS = 0x11            # the flags argument of vtable slot +0x50
COOP_BUSY = 0x88760245       # the one nonzero answer slot +0x50 tolerates

LINE_HOOK = 0x408090         # cdecl, returns the value pushed into the next call
FILE_HOOK = 0x408A60         # cdecl with three arguments the caller pops
ABORT_HOOK = 0x681E09        # cdecl with one argument: game.exe never comes back
MEMSET_HOOK = 0x681EF0       # cdecl (destination, value, length)
LOG_HOOK = 0x5103B0          # cdecl: ECX the message, EDX the answer
FATAL_HOOK = 0x410610        # cdecl with one argument the caller pops
MODE_HELPER = 0x511DF0       # FUN_00511df0, runs for real

MSG_COOP = "SetCooperativeLevel failed!"
MSG_MODE = "SetDisplayMode failed!"
MSG_PRIMARY = "CreateSurface (primary single buffered) failed!"
MSG_ATTACH = "GetAttachedSurface (backbuffer) failed!"
MSG_DESC = "GetSurfaceDesc (primary) failed!"
MSG_RENDER = "CreateSurface (render) failed!"
MSG_PALETTE = "SetPalette failed!"
MSG_FATAL = "Opening DirectDraw window failed!"

BUF_SIZE = 0x6C              # the stack descriptor the body fills in
BUF_DWORDS = BUF_SIZE // 4
IDX_SIZE = 0                 # its first dword, the size
IDX_CAPS = 1                 # its second dword, the caps word
IDX_ATTEMPT = 5              # the dword the attempt counter mirrors
IDX_LAST = 26                # the last dword of the descriptor

SENTINEL = 0xC1C2C3C4        # what the globals start at, so a missing write shows
ABORT_RET = 0xBADADD10       # what the abort stub leaves in EAX
ABORT_ARG = 0xFFFFFFFF

WATCHED = (G_ACTIVE, G_CLEAR2, G_BUFFER_W, G_BUFFER_H, G_MODE_W, G_MODE_H,
           G_ATTEMPT, G_PRIMARY, G_BACK, G_RENDER, G_MODE_ZERO, G_MODE_WIDE)

# The three primary-surface descriptors, in the order the body tries them:
# the attempt counter it mirrors, the caps word and the last dword.
ROUNDS = ((2, 0x21, 0x4218), (1, 0x21, 0x4218), (0, 1, 0x4200))


def preset(spec):
    """The globals as the case leaves them before the call."""
    return {
        G_ACTIVE: spec["gate"] & 0xFFFFFFFF,
        G_CLEAR2: SENTINEL,
        G_BUFFER_W: SENTINEL + 1,
        G_BUFFER_H: SENTINEL + 2,
        G_MODE_W: SENTINEL + 3,
        G_MODE_H: SENTINEL + 4,
        G_ATTEMPT: SENTINEL + 5,
        G_PRIMARY: 0,
        G_BACK: 0,
        G_RENDER: 0,
        G_MODE_ZERO: SENTINEL + 6,
        G_MODE_WIDE: SENTINEL + 7,
    }


def descriptor(attempt, caps, last, size=BUF_SIZE):
    """The 0x6c byte descriptor as the body leaves it for one round."""
    buf = [0] * BUF_DWORDS
    buf[IDX_SIZE] = size
    buf[IDX_CAPS] = caps
    buf[IDX_ATTEMPT] = attempt
    buf[IDX_LAST] = last
    return tuple(buf)


def report(calls, message, answer, after, mutation=None, closing=True):
    """What a failing step does before returning 0: the log call, and on the
    paths past the mode call the closing message as well."""
    if mutation == "log_message_wrong":
        message = MSG_COOP
    calls.append(("log", message, answer))
    if closing:
        calls.append(("fatal", MSG_PALETTE if mutation == "fatal_message_wrong" else MSG_FATAL))
    return calls, after, 0


def model(spec, tables, objects, mutation=None):
    """The records, the globals and the return value one case should produce,
    built from the case's inputs alone."""
    calls = []
    before = preset(spec)
    after = dict(before)

    if spec["gate"] != 0 and mutation != "gate_ignored":
        line = ASSERT_LINE_GATE + 1 if mutation == "assert_line_wrong" else ASSERT_LINE_GATE
        calls.append(("line", line))
        calls.append(("file", ASSERT_FILE, 0, line))
        calls.append(("abort", ABORT_ARG))
        return calls, after, ABORT_RET

    wide = spec["flag"] != 0
    if mutation == "flag_test_inverted":
        wide = not wide
    if mutation == "buffer_width_zeroed":
        after[G_BUFFER_W] = 0
    else:
        after[G_BUFFER_W] = 0x320 if wide else 0x280
    if mutation != "buffer_height_skipped":
        after[G_BUFFER_H] = 0x258 if wide else 0x1E0

    if mutation != "mode_helper_skipped":            # FUN_00511df0 runs for real
        after[G_MODE_ZERO] = 0
        after[G_MODE_WIDE] = 0x320 if wide else 0x280
        if mutation == "mode_helper_width_swapped":
            after[G_MODE_WIDE] = 0x280 if wide else 0x320

    if mutation == "mode_tables_swapped":
        after[G_MODE_W] = tables[1][spec["flag"]]
        after[G_MODE_H] = tables[0][spec["flag"]]
    else:
        after[G_MODE_W] = tables[0][spec["flag"]]
        after[G_MODE_H] = tables[1][spec["flag"]]

    if mutation == "coop_arguments_swapped":
        calls.append(("coop", "driver", COOP_FLAGS, spec["hwnd"]))
    else:
        calls.append(("coop", "driver", spec["hwnd"],
                      COOP_FLAGS - 1 if mutation == "coop_flags_wrong" else COOP_FLAGS))
    answer = spec["coop"]
    if mutation == "coop_result_ignored":
        accepted = True
    elif mutation == "busy_result_rejected":
        accepted = answer == 0
    else:
        accepted = answer in (0, COOP_BUSY)
    if not accepted:
        return report(calls, MSG_COOP, answer, after, mutation, closing=False)

    if mutation != "mode_call_skipped":
        bpp = 7 if mutation == "mode_bpp_wrong" else 8
        calls.append(("mode", "driver", after[G_MODE_W], after[G_MODE_H], bpp))
    answer = 0 if mutation == "mode_result_ignored" else spec["mode"]
    if answer != 0:
        return report(calls, MSG_MODE, answer, after, mutation)

    plan = list(spec["creates"])
    created = 0
    made = 0                       # how many create calls the driver has answered
    previous = None
    for index, (attempt, caps, last) in enumerate(ROUNDS):
        if index == 2 and mutation == "third_round_skipped":
            break
        if mutation == "round_attempt_off_by_one":
            attempt += 1
        if mutation == "round_caps_zeroed":
            caps = 0
        if mutation == "round_last_zeroed":
            last = 0
        size = 0 if mutation == "round_size_dropped" else BUF_SIZE
        if mutation == "memset_not_modelled" and index:
            buf = list(descriptor(previous[IDX_ATTEMPT], previous[IDX_CAPS],
                                  previous[IDX_LAST], previous[IDX_SIZE]))
            buf[IDX_ATTEMPT] = attempt
        else:
            buf = list(descriptor(attempt, caps, last, size))
        previous = buf
        calls.append(("memset", BUF_SIZE))
        after[G_ATTEMPT] = SENTINEL + 5 if mutation == "attempt_global_dropped" else attempt
        out = G_PRIMARY
        if mutation == "primary_out_swapped":
            out = G_RENDER
        calls.append(("create", "driver", tuple(buf), out, 0))
        made = index + 1
        answer = 0 if mutation == "create_result_ignored" else plan[index]
        if answer == 0:
            created = 0 if mutation == "created_flag_dropped" else 1
            after[out] = objects["primary" if out == G_PRIMARY else "render"]
            if mutation == "out_not_written":
                after[out] = before[out]
            break
        if index == len(ROUNDS) - 1:
            return report(calls, MSG_PRIMARY, answer, after, mutation)

    if (after[G_ATTEMPT] == 0) if mutation == "attach_gate_inverted" else (after[G_ATTEMPT] != 0):
        if mutation != "attach_skipped":
            caps = 0x40 if mutation == "attach_caps_wrong" else 4
            out = G_PRIMARY if mutation == "attach_out_wrong" else G_BACK
            calls.append(("attach", "surface", caps, out))
            answer = 0 if mutation == "attach_result_ignored" else spec["attach"]
            if answer != 0:
                return report(calls, MSG_ATTACH, answer, after, mutation)
            if mutation != "back_not_written":
                after[G_BACK] = objects["back"]

    calls.append(("memset", BUF_SIZE))
    buf = descriptor(0, 0, 0, 0 if mutation == "desc_size_dropped" else BUF_SIZE)
    calls.append(("desc", "surface", buf))
    answer = 0 if mutation == "desc_result_ignored" else spec["desc"]
    if answer != 0:
        return report(calls, MSG_DESC, answer, after, mutation)

    if mutation != "render_skipped":
        caps = 6 if mutation == "render_caps_wrong" else 7
        last = 0 if mutation == "render_last_wrong" else 0x840
        size = 0 if mutation == "render_size_dropped" else BUF_SIZE
        out = G_PRIMARY if mutation == "render_out_swapped" else G_RENDER
        calls.append(("create", "driver", descriptor(0, caps, last, size), out, 0))
        answer = 0 if mutation == "render_result_ignored" else plan[min(made, len(plan) - 1)]
        if answer != 0:
            return report(calls, MSG_RENDER, answer, after, mutation)
        if mutation != "render_out_not_written":
            after[out] = objects["primary" if out == G_PRIMARY else "render"]

    if mutation != "palette_skipped":
        calls.append(("palette", "surface", 0 if mutation == "palette_arg_zeroed" else spec["pal"]))
        answer = 0 if mutation == "palette_result_ignored" else spec["palette"]
        if answer != 0:
            return report(calls, MSG_PALETTE, answer, after, mutation)

    if mutation != "active_not_set":
        after[G_ACTIVE] = created
    if mutation != "clear2_kept":
        after[G_CLEAR2] = 0
    return calls, after, 0 if mutation == "success_returns_zero" else created


MUTATIONS = (
    "gate_ignored",            # runs the body when the driver gate is already set
    "assert_line_wrong",       # reports the wrong internal-error line
    "flag_test_inverted",      # picks the 800x600 buffer for a zero flag
    "buffer_width_zeroed",     # leaves DAT_0x7c9138 at 0
    "buffer_height_skipped",   # leaves DAT_0x7c913c untouched
    "mode_helper_skipped",     # FUN_00511df0's two globals stay as they were
    "mode_helper_width_swapped",  # DAT_0x8812a0 gets the other width
    "mode_tables_swapped",     # the two mode tables feed the globals the other way
    "coop_arguments_swapped",  # the flags word goes first
    "coop_flags_wrong",        # 0x10 instead of 0x11
    "coop_result_ignored",     # any answer from slot +0x50 is accepted
    "busy_result_rejected",    # the tolerated answer is treated as a failure
    "mode_call_skipped",       # vtable slot +0x54 never runs
    "mode_bpp_wrong",          # 7 instead of 8 bits per pixel
    "mode_result_ignored",     # slot +0x54's answer is dropped
    "round_attempt_off_by_one",  # the mirrored attempt counter is one too high
    "round_caps_zeroed",       # the caps word of every round is 0
    "round_last_zeroed",       # the last descriptor dword is 0
    "round_size_dropped",      # the descriptor's size dword stays 0
    "memset_not_modelled",     # the descriptor keeps the previous round's words
    "attempt_global_dropped",  # DAT_0x881294 is never written
    "third_round_skipped",     # the third descriptor is never tried
    "create_result_ignored",   # every descriptor is taken to have worked
    "created_flag_dropped",    # the success flag stays 0
    "primary_out_swapped",     # the primary descriptor writes DAT_0x881280
    "out_not_written",         # the model forgets the surface the driver stored
    "attach_gate_inverted",    # the back buffer is attached only after round three
    "attach_skipped",          # vtable slot +0x30 never runs
    "attach_caps_wrong",       # 0x40 instead of 4 as the caps argument
    "attach_out_wrong",        # the back buffer pointer recorded at DAT_0x881278
    "attach_result_ignored",   # slot +0x30's answer is dropped
    "back_not_written",        # the model forgets DAT_0x88127c
    "desc_size_dropped",       # the descriptor handed to slot +0x58 has size 0
    "desc_result_ignored",     # slot +0x58's answer is dropped
    "render_skipped",          # the render surface is never created
    "render_caps_wrong",       # 6 instead of 7 as the caps word
    "render_last_wrong",       # the render descriptor's last dword is 0
    "render_size_dropped",     # the render descriptor's size dword stays 0
    "render_out_swapped",      # the render descriptor writes DAT_0x881278
    "render_result_ignored",   # the fourth +0x18's answer is dropped
    "render_out_not_written",  # the model forgets DAT_0x881280
    "palette_skipped",         # vtable slot +0x7c never runs
    "palette_arg_zeroed",      # 0 instead of DAT_0x881290
    "palette_result_ignored",  # slot +0x7c's answer is dropped
    "active_not_set",          # DAT_0x881264 keeps its entry value
    "clear2_kept",             # DAT_0x881268 keeps its sentinel
    "success_returns_zero",    # the success path returns 0
    "fatal_message_wrong",     # the closing message is the palette one
    "log_message_wrong",       # the mode failure logs the cooperative-level text
)


def happy(**changes):
    """One case with every step answering success."""
    spec = {"gate": 0, "flag": 1, "hwnd": 0x000A0001, "pal": 0x00B00001,
            "coop": 0, "mode": 0, "creates": (0, 0, 0, 0), "attach": 0,
            "desc": 0, "palette": 0}
    spec.update(changes)
    return spec


def fixed_cases():
    """The cases that pin one behaviour each; they catch every mutation."""
    cases = [happy(), happy(gate=1), happy(gate=0x80000000), happy(hwnd=0, pal=0)]
    cases += [happy(flag=flag) for flag in range(TABLE_ROWS)]
    cases += [happy(coop=COOP_BUSY), happy(coop=0x88760001), happy(coop=0x80070005)]
    cases += [happy(mode=0x88760001), happy(mode=0x80070005)]
    cases += [happy(creates=(1, 0, 0, 0)), happy(creates=(2, 3, 0, 0)),
              happy(creates=(4, 5, 6, 0)), happy(creates=(7, 8, 9, 10)),
              happy(creates=(2, 0, 5, 0)), happy(creates=(0, 0, 0, 6))]
    cases += [happy(attach=0x88760001), happy(creates=(1, 0, 0, 0), attach=1),
              happy(desc=1), happy(creates=(1, 0, 0, 0), desc=2),
              happy(creates=(1, 2, 0, 0), desc=3), happy(palette=1),
              happy(creates=(1, 0, 0, 0), palette=2),
              happy(creates=(1, 2, 3, 0), palette=3)]
    cases += [happy(flag=3, creates=(1, 0, 0, 0), attach=1, desc=1, palette=1),
              happy(gate=0, flag=2, coop=COOP_BUSY, creates=(5, 6, 0, 0)),
              happy(flag=0, creates=(1, 2, 0, 0), attach=0x88760001)]
    return cases


def random_case(rng):
    """A case with random answers and random inputs."""
    pick = lambda: rng.choice((0, 0, rng.getrandbits(32)))       # noqa: E731
    return happy(gate=pick(), flag=rng.randrange(TABLE_ROWS), hwnd=pick(),
                 pal=pick(), coop=rng.choice((0, 0, COOP_BUSY, rng.getrandbits(32))),
                 mode=pick(), creates=tuple(pick() for _ in range(4)),
                 attach=pick(), desc=pick(), palette=pick())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    tables = (tuple(machine.r32(TABLE_W + 4 * i) for i in range(TABLE_ROWS)),
              tuple(machine.r32(TABLE_H + 4 * i) for i in range(TABLE_ROWS)))
    state = {"calls": [], "creates": [], "coop": 0, "mode": 0, "attach": 0,
             "desc": 0, "palette": 0}

    def stub_line(e):                 # 0x408090: the line number goes in, a value comes out
        state["calls"].append(("line", e.arg(0)))
        return 0

    def stub_file(e):                 # 0x408a60: file, value and line, the caller pops them
        state["calls"].append(("file", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def stub_abort(e):                # 0x681e09: game.exe stops here for good
        state["calls"].append(("abort", e.arg(0)))
        e.w32(e.mu.reg_read(emu.UC_X86_REG_ESP), emu.RET_MAGIC)
        return ABORT_RET

    def stub_memset(e):               # 0x681ef0: the descriptor helper
        destination, value, length = e.arg(0), e.arg(1), e.arg(2)
        machine.mu.mem_write(destination, bytes([value & 0xFF]) * length)
        state["calls"].append(("memset", length))
        return 0

    def stub_log(e):                  # 0x5103b0: ECX the message, EDX the answer
        state["calls"].append(("log", e.cstr(e.mu.reg_read(emu.UC_X86_REG_ECX)),
                               e.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFFFFFF))
        return 0

    def stub_fatal(e):                # 0x410610: the closing message
        state["calls"].append(("fatal", e.cstr(e.arg(0))))
        return 0

    machine.hook(LINE_HOOK, stub_line, 0)
    machine.hook(FILE_HOOK, stub_file, 0)
    machine.hook(ABORT_HOOK, stub_abort, 1)
    machine.hook(MEMSET_HOOK, stub_memset, 0)   # the caller pops the three arguments
    machine.hook(LOG_HOOK, stub_log, 0)
    machine.hook(FATAL_HOOK, stub_fatal, 0)

    objects = {"primary": machine.alloc(4), "back": machine.alloc(4),
               "render": machine.alloc(4)}      # the interfaces the stubs hand out
    driver = machine.alloc(4)         # the driver and surface stand-ins
    surface, back, render = objects["primary"], objects["back"], objects["render"]

    def receiver(ptr):
        if ptr == driver:
            return "driver"
        if ptr == surface:
            return "surface"
        return f"other:{ptr:#x}"
    driver_table = machine.alloc(4 * 0x80)
    surface_table = machine.alloc(4 * 0x80)
    stubs = {slot: machine.alloc(8) for slot in (0x18, 0x30, 0x50, 0x54, 0x58, 0x7C)}
    machine.w32(driver, driver_table)
    for _name, obj in (("surface", surface), ("back", back), ("render", render)):
        machine.w32(obj, surface_table)
    machine.w32(driver_table + 0x18, stubs[0x18])
    machine.w32(driver_table + 0x50, stubs[0x50])
    machine.w32(driver_table + 0x54, stubs[0x54])
    machine.w32(surface_table + 0x30, stubs[0x30])
    machine.w32(surface_table + 0x58, stubs[0x58])
    machine.w32(surface_table + 0x7C, stubs[0x7C])

    def stub_create(e):               # vtable slot +0x18: the descriptor, an out pointer and 0
        words = tuple(e.r32(e.arg(1) + 4 * i) for i in range(BUF_DWORDS))
        out = e.arg(2)
        state["calls"].append(("create", receiver(e.arg(0)), words, out, e.arg(3)))
        answer = state["creates"].pop(0)
        if answer == 0:
            machine.w32(out, objects["primary" if out == G_PRIMARY else "render"])
        return answer

    def stub_attach(e):               # vtable slot +0x30: the caps word and an out pointer
        out = e.arg(2)
        state["calls"].append(("attach", receiver(e.arg(0)), e.r32(e.arg(1)), out))
        if state["attach"] == 0:
            machine.w32(out, objects["back"])
        return state["attach"]

    def stub_desc(e):                 # vtable slot +0x58: the descriptor comes back filled
        words = tuple(e.r32(e.arg(1) + 4 * i) for i in range(BUF_DWORDS))
        state["calls"].append(("desc", receiver(e.arg(0)), words))
        return state["desc"]

    def stub_palette(e):              # vtable slot +0x7c
        state["calls"].append(("palette", receiver(e.arg(0)), e.arg(1)))
        return state["palette"]

    def stub_coop(e):                 # vtable slot +0x50: the handle and the flags
        state["calls"].append(("coop", receiver(e.arg(0)), e.arg(1), e.arg(2)))
        return state["coop"]

    def stub_mode(e):                 # vtable slot +0x54: width, height and bpp
        state["calls"].append(("mode", receiver(e.arg(0)), e.arg(1), e.arg(2), e.arg(3)))
        return state["mode"]

    machine.hook(stubs[0x18], stub_create, 4)
    machine.hook(stubs[0x30], stub_attach, 3)
    machine.hook(stubs[0x50], stub_coop, 3)
    machine.hook(stubs[0x54], stub_mode, 4)
    machine.hook(stubs[0x58], stub_desc, 2)
    machine.hook(stubs[0x7C], stub_palette, 2)

    def describe(spec):
        return (f"gate={spec['gate']:#x} flag={spec['flag']} coop={spec['coop']:#x} "
                f"mode={spec['mode']:#x} creates={[hex(c) for c in spec['creates']]} "
                f"attach={spec['attach']:#x} desc={spec['desc']:#x} palette={spec['palette']:#x}")

    def check(spec, mutation, number):
        state["calls"] = []
        state["creates"] = list(spec["creates"])
        for key in ("coop", "mode", "attach", "desc", "palette"):
            state[key] = spec[key]
        for addr, value in preset(spec).items():
            machine.w32(addr, value)
        machine.w32(G_HWND, spec["hwnd"])
        machine.w32(G_PALETTE, spec["pal"])
        machine.w32(G_DRIVER, driver)
        got = machine.call(ADDR, regs={"eax": spec["flag"]}, limit=LIMIT)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"case {number} ({describe(spec)}): did not return")
        got_ret = got & 0xFFFFFFFF
        got_calls, got_globals = list(state["calls"]), tuple(machine.r32(a) for a in WATCHED)
        want_calls, want_globals, want_ret = model(spec, tables, objects, mutation)
        want_tuple = tuple(want_globals[addr] & 0xFFFFFFFF for addr in WATCHED)
        if got_ret != want_ret:
            raise SystemExit(f"case {number} ({describe(spec)}): returns {got_ret:#x}, want {want_ret:#x}")
        if len(got_calls) != len(want_calls):
            raise SystemExit(f"case {number} ({describe(spec)}): {len(got_calls)} calls, want "
                             f"{len(want_calls)}: got {got_calls!r}")
        for i, (got, want) in enumerate(zip(got_calls, want_calls, strict=True)):
            if got != want:
                raise SystemExit(f"case {number} ({describe(spec)}): call {i} differs: "
                                 f"got {got!r}, want {want!r}")
        if got_globals != want_tuple:
            raise SystemExit(f"case {number} ({describe(spec)}): globals differ: "
                             f"got {tuple(hex(v) for v in got_globals)}, "
                             f"want {tuple(hex(v) for v in want_tuple)}")

    fixed = fixed_cases()
    rng = random.Random(args.seed)
    randoms = [random_case(rng) for _ in range(max(args.count - len(fixed), 1))]

    check_cases = fixed + randoms
    for number, spec in enumerate(check_cases):
        check(spec, None, number)
    print(f"ok: {len(check_cases)} cases of FUN_00511210 ({NAME})")

    if args.mutation_check:
        for mutation in MUTATIONS:
            try:
                for number, spec in enumerate(fixed):
                    check(spec, mutation, number)
            except SystemExit as err:
                print(f"caught {mutation}: {err}")
            else:
                try:
                    for number, spec in enumerate(check_cases):
                        check(spec, mutation, number)
                except SystemExit as err:
                    print(f"caught {mutation} (random case {number}): {err}")
                else:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()
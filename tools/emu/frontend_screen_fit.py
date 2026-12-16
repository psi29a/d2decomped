# SPDX-License-Identifier: GPL-3.0-or-later
"""The frontend screen fit on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python frontend_screen_fit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f5bc0

FUN_004f5bc0 (`0x4f5bc0..0x4f5d4b`, stack arg1, `RET 4`) fits the game screen
window to the desktop for the frontend: its callers are d2d_frontend_screen_run
(at two sites) and FUN_004f9cc0. When [0x7c8cc0] is zero it first runs a
diagnostic block — FUN_00408090 (a caller-address check, unnamed in names.tsv)
with 0x232 pushed, then FUN_00408a60 with the empty string at 0x6cc837 and that
result, ADD ESP clears the three dwords, a -1 goes into the exit thunk
FUN_00681e09, which does not return; a non-zero pointer in [0x7c8cc0] skips
the block. Then arg1 goes into [0x7c8cb8] and [0x7c8cb4] is compared against 1: unless
it equals exactly 1 the function returns there. Otherwise it asks GetClientRect for
the window handle from [0x7c8cbc], and when the client area exceeds 800×600 in
either axis (signed) leaves the window alone; otherwise SystemParametersInfoA
(SPI_GETWORKAREA) gives the desktop work area, `renderer_resolution_size`
(0x4f5570, arg1 plus two output pointers) supplies a window size whose words land
in a stack rect with zero left/top, AdjustWindowRectEx expands that rect by
per-side margins, and the position comes out of the same numbers: half of each
axis difference, rounded through the CDQ/SUB/SAR pair, added to the work area's
left/top and clamped at zero from below. SetWindowPos then places [0x7c8cbc] with
those coordinates and sizes under flag 0x14, and the tail calls
`renderer_resolution_size` again for arg1 (its two answers landing at
[0x7c9168]/[0x7c916c]) and GetWindowRect on the saved handle into [0x7c9160]. The
window-height delta ends up stored in [0x7c9270].

## The oracle

Each import is scripted by the rig with per-case values — GetClientRect,
SystemParametersInfoA and GetWindowRect write case rects through their output
pointers, AdjustWindowRectEx grows right/bottom by two margin knobs, and
`renderer_resolution_size` writes two words per call — so the function's own
arithmetic is the claim: it runs under game.exe with each callee hooked, and the
model rebuilds the gate decisions, the CDQ/SUB/SAR clamping pair and each store.
Store targets are preset dirty before each run; a global the target leaves alone
must keep its dirty fill, and the observable is the ordered hook log (registers
plus stack words at the import slots) together with those globals.

`--mutation-check` plants defects in the model: `diag_report_args_wrong`,
`size_gate_off`, `flag_gate_inverted`, `xy_swapped`, `delta_store_omitted` and
`xy_clamp_dropped`.

d2d has no counterpart of this function (the window manager is the launcher's;
not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F5BC0            # the fit itself; stack arg1, RET 4
DIAG_PTR = 0x7C8CC0        # zero: caller-address-check triad, then fall through
FIT_FLAG = 0x7C8CB4       # compared against 1; non-zero stores arg1 and returns
HWND_G = 0x7C8CBC          # the window handle GetClientRect / SetWindowPos use
ARG1_G = 0x7C8CB8          # where arg1 lands
RES_SIZE = 0x4F5570        # renderer_resolution_size: (handle, out a, out b)
EXIT_THUNK = 0x681E09      # the exit thunk (nstack 1 over its -1)
ASSERT_LOG = 0x408090      # the caller-address check; hands back the fake address
REPORT = 0x408A60          # records the report arguments
EMPTY_STRING = 0x6CC837
FATAL_RETURN = 0xF00DBEEF
RES_GLOBAL_A = 0x7C9168    # renderer_resolution_size tail answers land here...
RES_GLOBAL_B = 0x7C916C    # ...and here
WINRECT_GLOBAL = 0x7C9160  # the saved handle's rect from the tail GetWindowRect
RES_HEIGHT_DELTA = 0x7C9270

DIRTY = 0xDEADBEEF         # the fill each store target carries into a run
M32 = 0xFFFFFFFF


def u32(v):
    return v & M32


def s32(v):
    v &= M32
    return v - (1 << 32) if v & 0x80000000 else v


def cdq_sub(v):
    """The bit pattern of `v minus its sign`, the CDQ/SUB pair before the SAR."""
    return u32(v + 1) if s32(v) < 0 else u32(v)


def sar_half_bits(bits):
    """SAR on a u32 bit pattern: an arithmetic shift right by one."""
    return (s32(bits) >> 1) & M32


PRESET_ADDRESSES = (DIAG_PTR, FIT_FLAG, HWND_G, ARG1_G, RES_HEIGHT_DELTA,
                    RES_GLOBAL_A, RES_GLOBAL_B,
                    WINRECT_GLOBAL, WINRECT_GLOBAL + 4, WINRECT_GLOBAL + 8, WINRECT_GLOBAL + 12)


class Fatal(Exception):
    """The exit thunk FUN_00681e09 does not return in the oracle."""


class Rig:
    """Runs FUN_004f5bc0 on game.exe with the imports and helper scripted."""

    def import_stub(self, name, handler, nstack):
        """Install a handler on the stub the IAT slot for `name` points at.

        The WinAPI entries are data pointers into the stub region, so this goes
        through the slot table rather than over an IAT address."""
        slots = self.machine.slots
        match = [a for a, (n, _) in slots.items() if n == name]
        if len(match) != 1:
            raise SystemExit(f"expected one import stub named {name!r}, found {len(match)}")
        slots[match[0]] = (name, lambda e: (handler(e), nstack))

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case
        self.case = {}             # the current case's knobs (set before each run)
        self.machine.hook(EXIT_THUNK, self.fatal, 1)
        self.machine.hook(ASSERT_LOG, self.assert_address, 0)
        self.machine.hook(REPORT, self.report, 0)
        self.import_stub("GetClientRect", self.get_client_rect, 2)
        self.import_stub("SystemParametersInfoA", self.sys_params, 4)
        self.import_stub("GetWindowRect", self.get_window_rect, 2)
        self.import_stub("AdjustWindowRectEx", self.adjust_window_rect, 4)
        self.import_stub("SetWindowPos", self.set_window_pos, 7)
        self.machine.hook(RES_SIZE, self.res_size, 3)

    def assert_address(self, e):
        self.events.append(("assert", u32(e.arg(0))))
        return 0xCAFEBABE

    def report(self, e):
        # two words were pushed for this call; the third is the earlier line
        # number still sitting below on the stack once that call's frame was left up
        self.events.append(("report", u32(e.arg(0)), u32(e.arg(1)), u32(e.arg(2))))
        return 0

    def fatal(self, e):
        self.events.append(("fatal", u32(e.arg(0))))
        raise Fatal(u32(e.arg(0)))

    def get_client_rect(self, e):
        rect = u32(e.arg(1))
        for offset, value in enumerate(self.case["client"]):
            self.machine.w32(rect + 4 * offset, u32(value))
        self.events.append(("get_client_rect", u32(e.arg(0))))
        return 1

    def sys_params(self, e):
        action = u32(e.arg(0))
        if action != 0x30:
            raise SystemExit(f"SystemParametersInfoA got action {action:#x}, not SPI_GETWORKAREA")
        rect = u32(e.arg(2))
        for offset, value in enumerate(self.case["workarea"]):
            self.machine.w32(rect + 4 * offset, u32(value))
        self.events.append(("sys_params", action))
        return 1

    def get_window_rect(self, e):
        rect = u32(e.arg(1))
        for offset, value in enumerate(self.case["window"]):
            self.machine.w32(rect + 4 * offset, u32(value))
        self.events.append(("get_window_rect", u32(e.arg(0))))
        return 1

    def adjust_window_rect(self, e):
        rect = u32(e.arg(0))
        knobs = self.case["margins"]           # right/bottom grow by these; left/top stay
        r, b = e.r32(rect + 8), e.r32(rect + 12)
        self.machine.w32(rect + 8, u32(r + knobs[0]))
        self.machine.w32(rect + 12, u32(b + knobs[1]))
        self.events.append(("adjust_window_rect", u32(e.arg(1))))
        return 1

    def set_window_pos(self, e):
        esp = e.mu.reg_read(UC_X86_REG_ESP)
        args = [u32(e.r32(esp + 4 + 4 * i)) for i in range(7)]
        self.events.append(("set_window_pos", *args))
        return 1

    def res_size(self, e):
        knob = self.case["res_size"]
        self.machine.w32(u32(e.arg(1)), u32(knob[0]))
        self.machine.w32(u32(e.arg(2)), u32(knob[1]))
        self.events.append(("res_size", u32(e.arg(0))))
        return 1

    def run_case(self, case):
        """Preset the globals, script this case's imports and call."""
        m = self.machine
        self.case = case
        self.events.clear()
        for address in PRESET_ADDRESSES:
            m.w32(address, DIRTY)
        m.w32(DIAG_PTR, u32(case["diag"]))
        m.w32(FIT_FLAG, u32(case["flag"]))
        m.w32(HWND_G, u32(case["hwnd"]))
        try:
            m.call(FUNC, case["arg1"], limit=200_000)
        except Fatal:
            return list(self.events)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events)


def fixed_cases():
    return [
        {"arg1": 0x11, "diag": DIRTY, "flag": 1, "hwnd": 0x0001_00CE,         # the plain path: nothing clamps
         "client": (10, 20, 410, 280), "workarea": (0, 0, 1024, 768),
         "window": (5, 7, 435, 327), "margins": (16, 39), "res_size": (400, 260)},
        {"arg1": 0x22, "diag": 0, "flag": 1, "hwnd": 0x0001_00CE,             # a zero gate runs the triad and exits
         "client": (30, 40, 530, 390), "workarea": (0, 0, 800, 600),
         "window": (1, 2, 901, 702), "margins": (0, 0), "res_size": (520, 380)},
        {"arg1": 0x33, "diag": DIRTY, "flag": 5, "hwnd": 0x0001_00CE,         # a flag other than 1: arg1 stored only
         "client": (0, 0, 900, 700), "workarea": (0, 0, 640, 480),
         "window": (0, 0, 900, 700), "margins": (9, 9), "res_size": (1, 2)},
        {"arg1": 0x44, "diag": DIRTY, "flag": 1, "hwnd": 0x0001_00CE,         # oversized client area: untouched
         "client": (-5, -6, 805, 609), "workarea": (0, 0, 1280, 1024),
         "window": (0, 0, 805, 609), "margins": (3, 4), "res_size": (700, 500)},
        {"arg1": 0x55, "diag": DIRTY, "flag": 1, "hwnd": 0x0001_00CE,         # the requested window outgrows the
         "client": (10, 10, 300, 250), "workarea": (100, 100, 340, 360),      # work area on x, so the sum goes
         "window": (100, 100, 340, 360), "margins": (0, 0),                   # negative and clamps to zero; y stays
         "res_size": (500, 400)},                                             # positive at 100 + half the 260-400 gap
        {"arg1": 0x66, "diag": DIRTY, "flag": 1, "hwnd": 0x0001_00CE,         # a second plain path with the work
         "client": (0, 0, 300, 200), "workarea": (40, 30, 900, 700),          # area offset away from the origin
         "window": (0, 0, 300, 200), "margins": (5, 6), "res_size": (290, 190)},
    ]


def random_case(rng):
    return {
        "arg1": rng.randrange(1, 0x10000),
        "diag": rng.choice((0, DIRTY)),
        "flag": rng.choice((0, 1, 2, DIRTY)),
        "hwnd": rng.randrange(1, 0x0002_0000),
        "client": (rng.randint(-20, 40), rng.randint(-20, 40),
                   rng.randint(0, 900), rng.randint(0, 700)),
        "workarea": (rng.randint(-50, 60), rng.randint(-50, 60),
                     rng.randint(200, 1400), rng.randint(200, 1100)),
        "window": (rng.randint(-10, 10), rng.randint(-10, 10),
                   rng.randint(50, 1500), rng.randint(50, 1200)),
        "margins": (rng.choice((0, 4, 16, 39, -7)), rng.choice((0, 4, 16, 39, -7))),
        "res_size": (rng.randint(-100, 900), rng.randint(-100, 800)),
    }


def model(case, mutation=None):
    """The expected hook log and store values for one case."""
    events = []
    stores = dict.fromkeys(PRESET_ADDRESSES, DIRTY)     # untouched globals keep the dirty fill
    stores[DIAG_PTR] = u32(case["diag"])                # the three read-only globals stay as preset...
    stores[FIT_FLAG] = u32(case["flag"])
    stores[HWND_G] = u32(case["hwnd"])
    if not case["diag"]:
        events.append(("assert", 0x232))
        answer = 0x1BADB002 if mutation == "diag_report_args_wrong" else 0xCAFEBABE
        events.append(("report", EMPTY_STRING, answer, 0x232))
        events.append(("fatal", u32(-1)))
        return events, stores

    stores[ARG1_G] = u32(case["arg1"])                  # arg1 lands here on the fitting paths
    runs = (case["flag"] == 1) if mutation != "flag_gate_inverted" else (case["flag"] != 1)
    if not runs:
        return events, stores

    events.append(("get_client_rect", u32(case["hwnd"])))   # before the size gate runs

    client, workarea, margins = case["client"], case["workarea"], case["margins"]
    width = s32(u32(client[2]) - u32(client[0]))
    height = s32(u32(client[3]) - u32(client[1]))
    fits = (width <= 0x320 and height <= 0x258) if mutation != "size_gate_off" else True
    if not fits:
        return events, stores

    events.append(("sys_params", 0x30))
    events.append(("get_window_rect", u32(case["hwnd"])))   # a local rect; the result is unused
    ra, rb = case["res_size"]                               # into a stack rect whose left/top are zero
    events.append(("res_size", u32(case["arg1"])))
    width_after = u32(ra + margins[0])
    height_after = u32(rb + margins[1])
    delta = DIRTY if mutation == "delta_store_omitted" else u32(u32(height_after) - u32(rb))
    stores[RES_HEIGHT_DELTA] = delta
    events.append(("adjust_window_rect", 0xCB_0000))

    w_work = u32(u32(workarea[2]) - u32(workarea[0]))       # the work area's width and height
    h_work = u32(u32(workarea[3]) - u32(workarea[1]))
    x_pre = sar_half_bits(cdq_sub(u32(w_work - width_after))) + u32(workarea[0])
    y_pre = sar_half_bits(cdq_sub(u32(h_work - height_after))) + u32(workarea[1])
    if mutation != "xy_clamp_dropped":                      # the JNS/XOR pairs at 0x4f5cf6 / 0x4f5d07
        x_pre = 0 if s32(x_pre) < 0 else u32(x_pre)
        y_pre = 0 if s32(y_pre) < 0 else u32(y_pre)

    xy = (u32(y_pre), u32(x_pre)) if mutation == "xy_swapped" else (u32(x_pre), u32(y_pre))
    events.append(("set_window_pos", u32(case["hwnd"]), u32(-2), xy[0], xy[1],
                   width_after, height_after, 0x14))

    events.append(("res_size", u32(case["arg1"])))          # the tail: fresh answers, then the saved rect
    stores[RES_GLOBAL_A] = u32(ra)
    stores[RES_GLOBAL_B] = u32(rb)
    events.append(("get_window_rect", u32(case["hwnd"])))
    for offset, value in enumerate(case["window"]):
        stores[WINRECT_GLOBAL + 4 * offset] = u32(value)
    return events, stores


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    m = rig.machine
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = fixed[number] if number < len(fixed) else random_case(rng)
        want_events, want_stores = model(case, mutation)
        events = rig.run_case(case)
        if events != want_events:
            return f"case {number}: calls {events} != expected {want_events}"
        for address in PRESET_ADDRESSES:
            got, want = u32(m.r32(address)), u32(want_stores[address])
            if got != want:
                return f"case {number}: [0x{address:07x}] = {got:#x} != expected {want:#x}"
    return None


MUTATIONS = [
    "diag_report_args_wrong",   # the report's second word is not the check's answer
    "size_gate_off",            # an oversized client area no longer stops the fit
    "flag_gate_inverted",       # the fit-flag equality check flips its meaning
    "xy_swapped",               # SetWindowPos trades x and y
    "delta_store_omitted",      # the expected [0x7c9270] store is dropped
    "xy_clamp_dropped",         # negative positions survive the JNS/XOR clamp
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    total = max(args.count, len(fixed_cases()))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} runs of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
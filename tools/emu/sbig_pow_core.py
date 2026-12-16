# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig power core FUN_00424700 on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_pow_core.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00424700

The core behind the SBig power wrapper FUN_00424f70 (sbig_pow_2), which forwards
(dst, a, b, pool) with the pool starting at dst + 0x14. The core takes four stack
arguments (`RET 0x10`) and works on numbers of 0x14 bytes: their entry count +0,
used count +4, dword buffer +8, grow step +0xc and first digit index +0x10.

This oracle runs the real core with its twelve callees hooked, so what is checked is
the core itself: the two temporaries it takes from the pool top at +0x140 and the
alias tests that replace dst and the second argument by fresh temporaries, the
three reserve blocks and the one inside the loop (the grow step from FUN_004210a0
in the first, the inline power-of-two choice in the others, the size rounded up to
a multiple of the step), the eight bytes copied out of 0x6cff68 and 0x6cff60 into
the buffers, the loop over the second argument's digit span with the multiply, the
two shift helpers and the three adds, then FUN_00423dc0 and the two cleanup copies
that hand a temporary's step and first index back and release the pool. Each case
compares the ordered callee log, the five fields and the buffer bytes of dst, the
two arguments and the sixteen pool slots, the pool top and the value left in EAX.
`--mutation-check` plants defects in the model and requires each to be caught.
Checks game.exe only: d2d has no SRP or Warden big numbers (source-sbig-math.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x424700
NORMALIZE = 0x422140        # ECX number, the return dropped
GROW_STEP = 0x4210A0        # ECX number, wanted: the size to grow to
RESIZE = 0x4216E0           # ECX number, the size
RESERVE = 0x421FE0          # ECX number, 0
FILL = 0x41D300             # pointer, length (RET 8)
MUL = 0x4242C0              # four stack arguments (RET 0x10)
SHR_INTO = 0x422E70         # EAX bits, ESI destination, one stack argument
ADD_INTO = 0x422300         # ESI destination, two stack arguments (RET 8)
SHL = 0x422D00              # EAX bits, one stack argument (RET 4)
DIV = 0x423DC0              # four stack arguments (RET 0x10)
SET_DIGITS = 0x4215C0       # ECX number, used and buffer (RET 8)
TABLE_VALUE = 0x6CFF68      # the eight bytes the base reserve block copies
TABLE_ROUND = 0x6CFF60      # the eight bytes the first temporary's loop copies
COUNT, USED, BUFFER, STEP, FIRST = 0, 4, 8, 0xC, 0x10
SLOT = 0x14                 # one number, and one pool slot
POOL_TOP = 0x140            # the pool top, the +0 field of slot 16
SLOTS = 16                  # the slots below the top, so a top of 12 keeps four
BUZN = 24                   # dwords per buffer
M32 = 0xFFFFFFFF
CALL_LIMIT = 400_000
MUTANT_CASES = 400


def grow_answer(wanted):
    """The size FUN_004210a0 returns: the same function of its argument on both sides."""
    return (((wanted * 0x9E3779B1) ^ 0x5A5A5A5A) & 0xFFFFFFFE) | 1


def round_up(value, step):
    rest = value % step
    return value if rest == 0 else (step - rest + value) & M32


class Num:
    """One number: the five fields the core reads and the buffer bytes."""

    def __init__(self, count, used, step, first, buffer, data):
        self.count = count
        self.used = used
        self.step = step
        self.first = first
        self.buffer = buffer
        self.data = bytearray(data)

    def fields(self):
        return (self.count, self.used, self.step, self.first, bytes(self.data))


def step_choice(num, wanted):
    """The grow step of the three inline blocks: the field, or a power of two of wanted."""
    step = num.step
    if step:
        return step
    if wanted < 0x40:
        step = 1
        while (step << 1) <= wanted:
            step <<= 1
        return step
    num.step = 0x40
    return 0x40


class State:
    """The model's run: the ordered log, EAX, the pool top and the numbers."""

    def __init__(self, cfg, claim):
        self.cfg = cfg
        self.claim = claim
        self.log = []
        self.eax = 0
        self.top = cfg["top"]
        self.table_value = cfg["table_value"]
        self.table_round = cfg["table_round"]
        self.num = {address: Num(*fields) for address, fields in cfg["numbers"].items()}

    def grow(self, address, wanted, inline):
        """One reserve block's grow step, its rounded-up size and the resize."""
        num = self.num[address]
        if num.step == 0:
            if inline:
                step = step_choice(num, wanted)
            elif self.claim == "grow_step_skipped":
                step = 1
            else:
                self.log.append(("grow", address, wanted))
                step = grow_answer(wanted)
        else:
            step = num.step
        size = wanted if self.claim == "resize_size_raw" else round_up(wanted, step)
        self.log.append(("resize", address, size))
        self.eax = 0

    def reserve(self, address, wanted, inline):
        """The block's two tests, then the used count it leaves."""
        num = self.num[address]
        if wanted > num.used and wanted > num.count:
            self.grow(address, wanted, inline)
        num.used = wanted

    def span(self):
        number = self.num[self.cfg["arg1"]]
        return (number.used - number.first) & M32

    def bound(self):
        shift = 4 if self.claim == "loop_bound_shift" else 5
        return (((self.span() << shift) + 0x1F) & M32) >> shift


def model(cfg, claim=None):
    """The core's log, its numbers, the pool top and EAX for one case."""
    claim = claim or ""
    st = State(cfg, claim)
    pool, top = cfg["pool"], st.top
    tmp0 = pool + SLOT * top
    tmp1 = pool + SLOT * (top + 1)
    st.top = top + (3 if claim == "counter_off" else 2)

    dst, span, value = cfg["dst"], cfg["arg1"], cfg["arg2"]
    if dst in (span, value) and claim != "alias_dropped":
        res = pool + SLOT * (top + (3 if claim == "alias_slot_off" else 2))
        st.top = top + 3
    else:
        res = dst
    if span == value and claim != "base_alias_dropped":
        base = pool + SLOT * (st.top & 0xF)
        st.top += 1
    else:
        base = value
    if claim != "normalize_dropped":
        st.log.append(("norm", base))
    st.eax = 0

    num = st.num[base]
    short = ((num.used - num.first) & M32) < (1 if claim == "short_flag_off" else 2)
    st.reserve(base, (num.first + (1 if claim == "reserve_want_off" else 2)) & M32, inline=False)
    if short and claim != "fill_dropped":
        table = st.table_round if claim == "fill_table_swapped" else st.table_value
        for index in range(8):
            st.log.append(("reserve", base, 0))
            num.data[num.first * 4 + index] = table[index]

    st.reserve(tmp0, (st.num[tmp0].first + 2) & M32, inline=False)
    for _ in range(8):
        num = st.num[tmp0]
        first = num.first
        if num.used <= first:
            nxt = (first + 1) & M32
            if nxt > num.count:
                st.grow(tmp0, nxt, inline=True)
            st.log.append(("fill", (num.buffer + num.used * 4) & M32,
                           ((first - num.used) * 4 + 4) & M32))
            num.used = nxt
        at = 0 if claim == "loop_index_dropped" else first * 4
        table = st.table_value if claim == "fill_table_swapped" else st.table_round
        for offset in range(8):
            num.data[at + offset] = table[offset]

    if claim != "normalize_span_dropped":
        st.log.append(("norm", span))
    st.eax = 0
    st.reserve(res, st.num[res].first, inline=True)

    count = 0
    if st.bound() or claim == "loop_entry_dropped":
        while True:
            order = (base, tmp0, base) if claim == "mul_args_swapped" else (base, base, tmp0)
            st.log.append(("mul", order[0], order[1], order[2], pool))
            st.eax = cfg["mul_ret"]
            st.log.append(("shr", tmp1, base, 0x10))
            st.eax = 0
            st.log.append(("add", tmp1, base, base))
            st.eax = 0
            st.reserve(base, (st.num[base].first + (3 if claim == "loop_want_off" else 2)) & M32,
                       inline=True)
            st.log.append(("shl", res, 0x10 if claim == "shl_bits_wrong" else 0x20))
            st.eax = 0
            st.log.append(("add", res, base, res))
            st.eax = 0
            st.log.append(("shr", tmp1, base, 0x20))
            st.eax = 0
            st.log.append(("add", res, tmp1, res))
            st.eax = 0
            count += 1
            if count >= st.bound():
                break

    order = (tmp1, res, span) if claim != "div_args_swapped" else (tmp1, span, res)
    st.log.append(("div", order[0], order[1], order[2], pool))
    st.eax = cfg["div_ret"]
    if value != base and claim != "cleanup_base_dropped":
        st.log.append(("free", value, st.num[base].used, st.num[base].buffer))
        st.eax = cfg["free_ret"]
        if claim != "cleanup_base_fields":
            st.num[value].step = st.num[base].step
            st.num[value].first = st.num[base].first
        st.top -= 1
        st.eax = value
    if dst != res and claim != "cleanup_dst_dropped":
        st.log.append(("free", dst, st.num[res].used, st.num[res].buffer))
        st.eax = st.num[res].step
        if claim != "cleanup_dst_fields":
            st.num[dst].step = st.num[res].step
            st.num[dst].first = st.num[res].first
        st.top -= 1
    st.top -= 1 if claim == "release_off" else 2
    return st


CLAIMS = (
    "counter_off",
    "alias_dropped",
    "alias_slot_off",
    "base_alias_dropped",
    "normalize_dropped",
    "normalize_span_dropped",
    "reserve_want_off",
    "short_flag_off",
    "fill_dropped",
    "fill_table_swapped",
    "loop_index_dropped",
    "loop_bound_shift",
    "loop_entry_dropped",
    "loop_want_off",
    "grow_step_skipped",
    "resize_size_raw",
    "mul_args_swapped",
    "shl_bits_wrong",
    "div_args_swapped",
    "cleanup_base_dropped",
    "cleanup_base_fields",
    "cleanup_dst_dropped",
    "cleanup_dst_fields",
    "release_off",
)


class CaseFailure(Exception):
    """One case disagrees with the model."""


def random_data(rng, words):
    return b"".join(rng.randrange(1, 0x100000000).to_bytes(4, "little") for _ in range(words))


def write_number(machine, address, count, used, buffer, step, first):
    machine.w32(address + COUNT, count)
    machine.w32(address + USED, used)
    machine.w32(address + BUFFER, buffer)
    machine.w32(address + STEP, step)
    machine.w32(address + FIRST, first)


def make_case(machine, rng):
    """One case: the pool, dst, the two arguments and the numbers' fields."""
    cfg = {}
    top = rng.choice((0, 0, 1, 2, 3, 5, 8, 12))
    pool = machine.alloc(POOL_TOP + SLOT)
    machine.w32(pool + POOL_TOP, top)
    numbers = {}
    for index in range(SLOTS):
        first = rng.choice((0, 0, 1, 2, 3))
        used = rng.choice((0, 1, 2, first, first + 1, first + 2))
        count = rng.choice((0, 1, 2, 4, 8, 16, 0x40, 0x41))
        step = rng.choice((0, 0, 4, 8, 0x10, 0x40, 0x41))
        buffer = machine.alloc(BUZN * 4)
        data = random_data(rng, BUZN)
        machine.mu.mem_write(buffer, data)
        write_number(machine, pool + SLOT * index, count, used, buffer, step, first)
        numbers[pool + SLOT * index] = (count, used, step, first, buffer, data)
    for name in ("dst", "arg1", "arg2"):
        number = machine.alloc(SLOT + BUZN * 4)
        first = rng.choice((0, 0, 1, 2, 3))
        count = rng.choice((0, 1, 2, 4, 8, 16, 0x40, 0x41))
        step = rng.choice((0, 0, 4, 8, 0x10, 0x40, 0x41))
        used = first + rng.choice((0, 1, 2, 3)) if name == "arg1" else rng.choice((0, 1, 2, 3, 4))
        data = random_data(rng, BUZN)
        machine.mu.mem_write(number + SLOT, data)
        write_number(machine, number, count, used, number + SLOT, step, first)
        numbers[number] = (count, used, step, first, number + SLOT, data)
        cfg[name] = number
    if rng.random() < 0.3:
        cfg["arg1"] = cfg["dst"] if rng.random() < 0.5 else cfg["arg2"]
        # the loop runs the shared number's digit span, so keep that span small
        count, _used, step, first, buffer, data = numbers[cfg["arg1"]]
        used = first + rng.choice((0, 1, 2, 3))
        write_number(machine, cfg["arg1"], count, used, buffer, step, first)
        numbers[cfg["arg1"]] = (count, used, step, first, buffer, data)
    cfg["pool"] = pool
    cfg["top"] = top
    cfg["numbers"] = numbers
    cfg["table_value"] = machine.read(TABLE_VALUE, 8)
    cfg["table_round"] = machine.read(TABLE_ROUND, 8)
    cfg["mul_ret"] = rng.randint(0, M32)
    cfg["div_ret"] = rng.randint(0, M32)
    cfg["free_ret"] = rng.randint(0, M32)
    return cfg


class Rig:
    """The machine with the core's twelve callees hooked, and the log they leave."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.answers = [0, 0, 0]
        self.machine.hook(NORMALIZE, self.on_norm, 0)
        self.machine.hook(GROW_STEP, self.on_grow, 1)
        self.machine.hook(RESIZE, self.on_resize, 1)
        self.machine.hook(RESERVE, self.on_reserve, 1)
        self.machine.hook(FILL, self.on_fill, 2)
        self.machine.hook(MUL, self.on_mul, 4)
        self.machine.hook(SHR_INTO, self.on_shr, 1)
        self.machine.hook(ADD_INTO, self.on_add, 2)
        self.machine.hook(SHL, self.on_shl, 1)
        self.machine.hook(DIV, self.on_div, 4)
        self.machine.hook(SET_DIGITS, self.on_free, 2)

    def ecx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_ECX)

    def on_norm(self, machine):
        self.log.append(("norm", self.ecx(machine)))
        return 0

    def on_grow(self, machine):
        wanted = machine.arg(0)
        self.log.append(("grow", self.ecx(machine), wanted))
        return grow_answer(wanted)

    def on_resize(self, machine):
        self.log.append(("resize", self.ecx(machine), machine.arg(0)))
        return 0

    def on_reserve(self, machine):
        self.log.append(("reserve", self.ecx(machine), machine.arg(0)))
        return 0

    def on_fill(self, machine):
        self.log.append(("fill", machine.arg(0), machine.arg(1)))
        return 0

    def on_mul(self, machine):
        self.log.append(("mul", machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return self.answers[0]

    def on_shr(self, machine):
        self.log.append(("shr", machine.mu.reg_read(UC_X86_REG_ESI),
                         machine.arg(0), machine.mu.reg_read(UC_X86_REG_EAX)))
        return 0

    def on_add(self, machine):
        self.log.append(("add", machine.arg(0), machine.arg(1),
                         machine.mu.reg_read(UC_X86_REG_ESI)))
        return 0

    def on_shl(self, machine):
        self.log.append(("shl", machine.arg(0), machine.mu.reg_read(UC_X86_REG_EAX)))
        return 0

    def on_div(self, machine):
        self.log.append(("div", machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return self.answers[1]

    def on_free(self, machine):
        self.log.append(("free", self.ecx(machine), machine.arg(0), machine.arg(1)))
        return self.answers[2]


def names_of(cfg):
    """Address to label, so the log and the snapshot name the numbers."""
    out = {cfg["pool"] + SLOT * index: f"pool{index}" for index in range(SLOTS)}
    out[cfg["arg2"]] = "arg2"
    out[cfg["arg1"]] = "arg1"
    out[cfg["dst"]] = "dst"
    return out


def read_number(machine, address):
    buffer = machine.r32(address + BUFFER)
    return (machine.r32(address + COUNT), machine.r32(address + USED),
            machine.r32(address + STEP), machine.r32(address + FIRST),
            bytes(machine.read(buffer, BUZN * 4)))


def rename(log, names):
    return [(tag, *[names.get(value, value) for value in rest]) for tag, *rest in log]


def show(log):
    return " | ".join(" ".join(str(value) for value in entry) for entry in log)


def brief(fields):
    return (f"count={fields[0]} used={fields[1]} step={fields[2]} first={fields[3]} "
            f"data={fields[4][:8].hex()}")


def verify(rig, cfg, stack_top, claim=None):
    """One case: run the core, then compare the log, the numbers, the top and EAX."""
    st = model(cfg, claim)
    names = names_of(cfg)
    rig.log = []
    rig.answers = [cfg["mul_ret"], cfg["div_ret"], cfg["free_ret"]]
    machine = rig.machine
    ret = machine.call(FUNC, cfg["dst"], cfg["arg1"], cfg["arg2"], cfg["pool"], limit=CALL_LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the core did not return within the budget")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != stack_top:
        raise CaseFailure(f"the core left ESP at {esp:08x} (want {stack_top:08x})")
    got_log, want_log = rename(rig.log, names), rename(st.log, names)
    if got_log != want_log:
        raise CaseFailure(f"the callee log differs:\n  got  {show(got_log)}\n  want {show(want_log)}")
    for address in sorted(cfg["numbers"]):
        want = st.num[address].fields()
        got = read_number(machine, address)
        if got != want:
            raise CaseFailure(f"{names[address]} differs:\n  got  {brief(got)}\n  want {brief(want)}")
    top = machine.r32(cfg["pool"] + POOL_TOP)
    if top != st.top & M32:
        raise CaseFailure(f"the pool top is {top} (want {st.top})")
    if ret != st.eax:
        raise CaseFailure(f"EAX is {ret:08x} (want {st.eax:08x})")
    return None


def sweep(rig, seed, count, claim=None):
    stack_top = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(count):
        cfg = make_case(rig.machine, random.Random(seed + number))
        try:
            verify(rig, cfg, stack_top, claim)
        except CaseFailure as error:
            return f"case {number} (seed {seed + number}): {error}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = sweep(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of the SBig power core FUN_{FUNC:08x}")
    if args.mutation_check:
        baseline = sweep(rig, args.seed + 9000, MUTANT_CASES)
        if baseline:
            raise SystemExit(f"FAIL mutation baseline {baseline}")
        for claim in CLAIMS:
            caught = sweep(rig, args.seed + 9000, MUTANT_CASES, claim)
            if not caught:
                raise SystemExit(f"mutant FUN_{FUNC:08x}.{claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005be7b0 of game.exe 1.14d, the pSpell 4 server handler, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python item_stat_state_apply.py --exe /path/to/game.exe
--mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005be7b0

`FUN_005be7b0` (`0x5be7b0..0x5beab1`, `RET 0x14`), read with Ghidra headless
(`Disasm 0x5be7b0 0x5beb00`) and `objdump -d`, 2026-12-13. `XrefsTo 0x5be7b0`
lists no call site; the function is reached through the Misc.txt `pSpell` table
at `0x741790`, where entry 4 holds a null client pointer and this address, and
`FUN_005bf240` calls the entry it picked (`0x5bf305..0x5bf31e`). The table rows
and the three pSpell handlers around it are described in
[combat.md](combat.md) under "Drinking a potion".

The handler takes `ECX` = the item's owner, `EDX` = the unit and five stack
words, of which only the first is read: the item's skill record. It resolves
that record with `FUN_006335f0`, gives up when the record is missing, evaluates
the record's `+0xb0` calc for its duration, then walks the record's three stats
(`+0x9e` words, `+0xa4` calc pointers). A stat whose evaluated value is zero
or less is skipped. A positive value is folded into the state named by the
record's `+0x98` word for `len + left` frames when the record's duration is
positive, the state being made on the spot when the unit does not carry it
yet; with a nonpositive duration the same positive value is written directly
onto the unit's stat list, capped by the row's source stat. Three iterations run
at most, and the answer is 1 when at least one of them wrote something.

The observables of a case: the value in `EAX` when the function returns, the
ordered log of the twenty-two hooked callees with the arguments and the
`ECX`/`EDX` they were called with, the bytes of the six blocks the case builds
after the run, and `EIP == emu.RET_MAGIC` with `ESP` back where `emu.Emu.call`
left it. The data table is a synthetic block: the oracle writes a pointer to it
at `0x744304` and fills `+0xc4` (the state id bound), `+0xbd4` (the stat bound)
and `+0xbcc` (the row array), each row `0x144` bytes with a shift byte at
`+0x18` and a source stat word at `+0x32`. The model reads the same six blocks
through the same addresses, so a mutant that reads the wrong offset or walks the
row array with the wrong stride lands on different bytes.

`--mutation-check` plants one defect at a time in the model: the record lookup
(`null_item_returns_one`, `null_info_index_zero`, `info_index_from_offset8`), the
duration guard (`len_guard_dropped`), the state id guards (`isc_guard_le_to_lt`,
`isc_bound_off_by_one`, `state_null_still_ends`, `left_from_clock`,
`left_sign_flipped`), the walk (`loop_count_two`, `loop_count_four`,
`stat_negative_continues`, `stat_bound_unsigned`, `stat_word_stride`,
`row_stride_wrong`), the value scaling (`double_shift_missing`,
`double_shift_stat`, `shift_dropped`, `shift_mask_off`, `shift_low_nibble`,
`value_zero_applies`), the `hpregen` branch (`flag6_stat_wrong`,
`kind_gate_inverted`, `classic_scale_arg_zero`, `classic_scale_owner_swap`), the
state build (`amount_drops_left`, `amount_drops_clock`, `state_make_flag_three`,
`state_make_party_zero`, `state_make_order`, `state_id_stat_swapped`,
`unit_set_state_off`, `party_gate_inverted`, `party_sync_clock_off`,
`state_type_zero`, `state_notify_skipped`, `state_amount_skipped`), the fold
(`state_stat_get_layer_one`, `total_drops_value`, `total_drops_old`,
`first_gate_inverted`, `span_guard_unsigned`, `span_drops_left`, `idiv_reversed`,
`idiv_unsigned`, `stat_list_set_layer_one`, `applied_flag_not_set`), the direct
write (`clamp_never`, `clamp_sign_flipped`, `unit_stat_set_layer_one`) and the
tail (`post_flag6_gate_dropped`, `post_unit_null_allowed`,
`post_unit_word0_inverted`, `post_bound_off_by_one`, `post_abs_dropped`,
`post_byte_trunc_dropped`, `post_effect_skipped`, `post_set_stat_wrong`,
`post_value_is_cur`, `return_always_one`).

`d2d` has no counterpart of this handler (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

FUNC = 0x5BE7B0
NAME = "item_stat_state_apply"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALL_LIMIT = 200000
MASK = 0xFFFFFFFF

DATA_TABLE = 0x744304              # where the stat and state tables hang off
TBL_ISC_MAX = 0xC4
TBL_STAT_MAX = 0xBD4
TBL_ROWS = 0xBCC
ROW_STRIDE = 0x144
ROW_SHIFT = 0x18
ROW_SRC = 0x32

ITEM_ISC = 0x98                    # the state this item grants
ITEM_STATS = 0x9E                  # three stat ids, words
ITEM_CALCS = 0xA4                  # three calc pointers, dwords
ITEM_LEN = 0xB0                    # the duration calc pointer
OWNER_PARTY = 0x1C                 # the party word handed to the state maker
OWNER_CLOCK = 0xA8                 # the frame counter
INFO_INDEX = 0x4                   # the record index inside the skill record
UNIT_TYPE = 0x0                    # the word FUN_0044be50 reads
STATE_CLASS = 0x56E900             # the state's end routine
MANA_REGEN = 0x1A
HP_REGEN = 0x4A
VITALITY = 0x6
DRAIN_STAT = 0x160

BLOCKS = ("owner", "unit", "info", "item", "table", "rows")
SIZES = {"owner": 0x120, "unit": 0x40, "info": 0x20, "item": 0x100, "table": 0xC00}

# key, game.exe address, stack words the callee pops
CALLEES = (
    ("rec_by_index", 0x6335F0, 1),
    ("calc_eval", 0x627C20, 3),
    ("state_find", 0x6256B0, 2),
    ("state_end", 0x626090, 1),
    ("unit_type", 0x44BE50, 0),
    ("class_of", 0x451F50, 0),
    ("classic_scale", 0x5C6870, 1),
    ("unit_stat_get", 0x625480, 3),
    ("unit_stat_set", 0x6272B0, 4),
    ("state_make", 0x6251F0, 5),
    ("state_set_id", 0x6252D0, 2),
    ("unit_set_state", 0x639DB0, 3),
    ("party_notify", 0x540E60, 2),
    ("party_sync", 0x5417D0, 4),
    ("state_set_type", 0x625CE0, 2),
    ("state_notify", 0x626E10, 3),
    ("state_set_amount", 0x6260B0, 2),
    ("state_stat_get", 0x625D00, 3),
    ("stat_list_set", 0x627150, 4),
    ("life_fraction", 0x5805D0, 0),
    ("effect_alloc", 0x571A10, 0),
    ("stat_set_packed", 0x627260, 4),
)


def wrap32(value):
    return value & MASK


def sext16(value):
    """MOVSX of a word: the low sixteen bits, sign extended."""
    low = value & 0xFFFF
    return low - 0x10000 if low >= 0x8000 else low


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


class CaseFailure(Exception):
    pass


class Mem:
    """The six blocks the case builds, read back exactly as the emulator reads
    them: an address outside the blocks is a divergence, never a default."""

    def __init__(self, ptrs, images):
        self.ptrs = ptrs
        self.images = images

    def loc(self, addr):
        for key in BLOCKS:
            base = self.ptrs[key]
            image = self.images[key]
            if base <= addr < base + len(image):
                return image, addr - base
        raise KeyError(f"address {addr:#x} sits outside the case's blocks")

    def r8(self, addr):
        image, off = self.loc(addr)
        return image[off]

    def r16(self, addr):
        image, off = self.loc(addr)
        return struct.unpack_from("<H", image, off)[0]

    def r32(self, addr):
        image, off = self.loc(addr)
        return struct.unpack_from("<I", image, off)[0]


class Queue:
    """The return values one hooked callee gives, in call order; the last value
    repeats once the list runs out."""

    def __init__(self, values):
        self.values = list(values)
        self.taken = 0

    def next(self):
        if not self.values:
            return 0
        value = self.values[min(self.taken, len(self.values) - 1)]
        self.taken += 1
        return value


def rows_span(spec):
    """How many rows the case needs: the ones it names plus the ones the stats in
    range can reach."""
    top = len(spec["rows"])
    stat_max = signed(spec["stat_max"])
    for stat in spec["stats"]:
        if 0 <= stat < stat_max:
            top = max(top, stat + 1)
    return max(top, 1)


def build_memory(machine, spec):
    """Fill the six blocks, point 0x744304 at the table, and hand back the
    pointers, the images and the sizes read back."""
    sizes = dict(SIZES)
    sizes["rows"] = rows_span(spec) * ROW_STRIDE
    ptrs = {key: machine.alloc(size) for key, size in sizes.items()}
    images = {key: bytearray(size) for key, size in sizes.items()}

    struct.pack_into("<I", images["owner"], OWNER_PARTY, spec["party"] & MASK)
    struct.pack_into("<I", images["owner"], OWNER_CLOCK, spec["clock"] & MASK)
    struct.pack_into("<I", images["unit"], UNIT_TYPE, spec["unit_type"] & MASK)
    struct.pack_into("<I", images["unit"], 0xC, 0x2A)
    if spec["info"]:
        struct.pack_into("<I", images["info"], INFO_INDEX, spec["info_index"] & MASK)
    item = images["item"]
    struct.pack_into("<H", item, ITEM_ISC, spec["isc"] & 0xFFFF)
    for i in range(3):
        struct.pack_into("<H", item, ITEM_STATS + 2 * i, spec["stats"][i] & 0xFFFF)
        struct.pack_into("<I", item, ITEM_CALCS + 4 * i, spec["calcs"][i] & MASK)
    struct.pack_into("<I", item, ITEM_LEN, spec["len_calc"] & MASK)

    rows = images["rows"]
    for i in range(sizes["rows"] // ROW_STRIDE):
        struct.pack_into("<B", rows, i * ROW_STRIDE + ROW_SHIFT, (i * 5 + 3) & 0xFF)
        struct.pack_into("<H", rows, i * ROW_STRIDE + ROW_SRC, i + 1)
    for i, (shift, src) in enumerate(spec["rows"]):
        struct.pack_into("<B", rows, i * ROW_STRIDE + ROW_SHIFT, shift & 0xFF)
        struct.pack_into("<H", rows, i * ROW_STRIDE + ROW_SRC, src & 0xFFFF)

    table = images["table"]
    struct.pack_into("<I", table, TBL_ISC_MAX, spec["isc_max"] & MASK)
    struct.pack_into("<I", table, TBL_STAT_MAX, spec["stat_max"] & MASK)
    struct.pack_into("<I", table, TBL_ROWS, 0 if spec["rows_null"] else ptrs["rows"])
    machine.w32(DATA_TABLE, ptrs["table"])

    for key in BLOCKS:
        machine.mu.mem_write(ptrs[key], bytes(images[key]))
    return ptrs, images, sizes


def snapshot(machine, ptrs, sizes):
    return {key: machine.read(ptrs[key], sizes[key]) for key in BLOCKS}


class Rig:
    """Hooks the twenty-two callees, records what each sees and answers from the
    case's queue. One Rig per Emu, reset per case."""

    def __init__(self, machine):
        self.machine = machine
        self.reset({})
        for key, addr, nstack in CALLEES:
            machine.hook(addr, getattr(self, "h_" + key), nstack)

    def reset(self, rets):
        self.log = []
        self.queue = {key: Queue(rets.get(key, ())) for key, _addr, _n in CALLEES}

    def note(self, key, *args):
        self.log.append((key,) + args)

    def regs(self, machine):
        return (machine.mu.reg_read(UC_X86_REG_ECX), machine.mu.reg_read(UC_X86_REG_EDX))

    # ---- the collaborators
    def h_rec_by_index(self, machine):
        self.note("rec_by_index", machine.arg(0))
        return self.queue["rec_by_index"].next()

    def h_calc_eval(self, machine):
        self.note("calc_eval", machine.arg(0), machine.arg(1), machine.arg(2))
        return self.take("calc_eval")

    def h_state_find(self, machine):
        self.note("state_find", machine.arg(0), machine.arg(1))
        return self.take("state_find")

    def h_state_end(self, machine):
        self.note("state_end", machine.arg(0))
        return self.take("state_end")

    def h_unit_type(self, machine):
        self.note("unit_type", machine.mu.reg_read(UC_X86_REG_ECX))
        return self.take("unit_type")

    def h_class_of(self, machine):
        self.note("class_of", machine.mu.reg_read(UC_X86_REG_ECX))
        return self.take("class_of")

    def h_classic_scale(self, machine):
        ecx, edx = self.regs(machine)
        self.note("classic_scale", ecx, edx, machine.arg(0))
        return self.take("classic_scale")

    def h_unit_stat_get(self, machine):
        self.note("unit_stat_get", machine.arg(0), machine.arg(1), machine.arg(2))
        return self.take("unit_stat_get")

    def h_unit_stat_set(self, machine):
        self.note("unit_stat_set", machine.arg(0), machine.arg(1), machine.arg(2),
                  machine.arg(3))
        return self.take("unit_stat_set")

    def h_state_make(self, machine):
        self.note("state_make", machine.arg(0), machine.arg(1), machine.arg(2),
                  machine.arg(3), machine.arg(4))
        return self.take("state_make")

    def h_state_set_id(self, machine):
        self.note("state_set_id", machine.arg(0), machine.arg(1))
        return self.take("state_set_id")

    def h_unit_set_state(self, machine):
        self.note("unit_set_state", machine.arg(0), machine.arg(1), machine.arg(2))
        return self.take("unit_set_state")

    def h_party_notify(self, machine):
        ecx, edx = self.regs(machine)
        self.note("party_notify", ecx, edx, machine.arg(0), machine.arg(1))
        return self.take("party_notify")

    def h_party_sync(self, machine):
        ecx, edx = self.regs(machine)
        self.note("party_sync", ecx, edx, machine.arg(0), machine.arg(1),
                  machine.arg(2), machine.arg(3))
        return self.take("party_sync")

    def h_state_set_type(self, machine):
        self.note("state_set_type", machine.arg(0), machine.arg(1))
        return self.take("state_set_type")

    def h_state_notify(self, machine):
        self.note("state_notify", machine.arg(0), machine.arg(1), machine.arg(2))
        return self.take("state_notify")

    def h_state_set_amount(self, machine):
        self.note("state_set_amount", machine.arg(0), machine.arg(1))
        return self.take("state_set_amount")

    def h_state_stat_get(self, machine):
        self.note("state_stat_get", machine.arg(0), machine.arg(1), machine.arg(2))
        return self.take("state_stat_get")

    def h_stat_list_set(self, machine):
        self.note("stat_list_set", machine.arg(0), machine.arg(1), machine.arg(2),
                  machine.arg(3))
        return self.take("stat_list_set")

    def h_life_fraction(self, machine):
        self.note("life_fraction", machine.mu.reg_read(UC_X86_REG_ECX))
        return self.take("life_fraction")

    def h_effect_alloc(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        dl = machine.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        self.note("effect_alloc", ecx, dl)
        return self.take("effect_alloc")

    def h_stat_set_packed(self, machine):
        self.note("stat_set_packed", machine.arg(0), machine.arg(1), machine.arg(2),
                  machine.arg(3))
        return self.take("stat_set_packed")

    def take(self, key):
        return self.queue[key].next()


def model(spec, mem, mutation=None):
    """The disassembly of 0x5be7b0..0x5beab1, one branch per listing line."""
    log = []
    queue = {key: Queue(spec["rets"].get(key, ())) for key, _addr, _n in CALLEES}
    ptrs = mem.ptrs

    def note(key, *args):
        log.append((key,) + args)

    owner = ptrs["owner"]
    unit = 0 if spec["null_unit"] else ptrs["unit"]
    info = ptrs["info"] if spec["info"] else 0
    item, table = ptrs["item"], ptrs["table"]
    clock = signed(mem.r32(owner + OWNER_CLOCK))
    party = mem.r32(owner + OWNER_PARTY)
    stat_max = mem.r32(table + TBL_STAT_MAX)
    row_base = mem.r32(table + TBL_ROWS)

    index = mem.r32(info + INFO_INDEX) if spec["info"] else wrap32(-1)
    if mutation == "null_info_index_zero":
        index = 0 if not spec["info"] else index
    elif mutation == "info_index_from_offset8":
        index = mem.r32(info + INFO_INDEX + 4) if spec["info"] else wrap32(-1)
    record = queue["rec_by_index"].next()
    note("rec_by_index", index)
    if record == 0:
        return {"eax": 1 if mutation == "null_item_returns_one" else 0, "log": log}

    length = queue["calc_eval"].next()
    note("calc_eval", unit, info, mem.r32(item + ITEM_LEN))
    isc = sext16(mem.r16(item + ITEM_ISC))
    state, left = 0, 0

    if not (mutation == "len_guard_dropped" or signed(length) <= 0):
        low = signed(isc) < 0 if mutation == "isc_guard_le_to_lt" else isc <= 0
        if low:
            return {"eax": 0, "log": log}
        at_bound = (isc > signed(mem.r32(table + TBL_ISC_MAX))
                    if mutation == "isc_bound_off_by_one"
                    else isc >= signed(mem.r32(table + TBL_ISC_MAX)))
        if at_bound:
            return {"eax": 0, "log": log}
        state = queue["state_find"].next()
        note("state_find", unit, isc)
        if mutation == "state_null_still_ends" or state != 0:
            end = queue["state_end"].next()
            note("state_end", state)
            if mutation == "left_from_clock":
                left = wrap32(-clock)
            elif mutation == "left_sign_flipped":
                left = wrap32(clock - end)
            else:
                left = wrap32(end - clock)

    counter, applied, flag6 = 0, 0, 0
    limit = 2 if mutation == "loop_count_two" else 4 if mutation == "loop_count_four" else 3
    while True:
        word = 4 * counter if mutation == "stat_word_stride" else 2 * counter
        stat = sext16(mem.r16(item + ITEM_STATS + word))
        stop = None                       # None: run, "next": another iteration, "post": leave
        in_range = (0 <= stat < stat_max if mutation == "stat_bound_unsigned"
                    else stat < signed(stat_max))
        if stat < 0:
            stop = "next" if mutation == "stat_negative_continues" else "post"
        elif not in_range:
            stop = "post"
        else:
            stride = 0x140 if mutation == "row_stride_wrong" else ROW_STRIDE
            row = wrap32(stat * stride + row_base)
            if row == 0:
                stop = "next"

        if stop is None:
            value = queue["calc_eval"].next()
            note("calc_eval", unit, info, mem.r32(item + ITEM_CALCS + 4 * counter))
            doubled = stat in (MANA_REGEN, HP_REGEN)
            if mutation == "double_shift_missing":
                doubled = False
            elif mutation == "double_shift_stat":
                doubled = stat == VITALITY
            if doubled:
                value = wrap32(value << 8)
            shift = mem.r8(row + ROW_SHIFT)
            if mutation == "shift_dropped":
                shift = 0
            elif mutation == "shift_low_nibble":
                shift &= 15
            value = wrap32(value << shift) if mutation == "shift_mask_off" \
                else wrap32(value << (shift & 31))

            skip = (signed(value) < 0 if mutation == "value_zero_applies"
                    else signed(value) <= 0)
            if skip:
                stop = "next"
            else:
                if stat == VITALITY or (mutation == "flag6_stat_wrong" and stat == HP_REGEN):
                    flag6 = 1
                if stat == VITALITY or stat == HP_REGEN:
                    kind = queue["unit_type"].next()
                    note("unit_type", unit)
                    if kind == 0 if mutation != "kind_gate_inverted" else kind != 0:
                        scaled = queue["classic_scale"].next()
                        who = unit if mutation == "classic_scale_owner_swap" else owner
                        arg = 0 if mutation == "classic_scale_arg_zero" else value
                        note("classic_scale", who, unit, arg)
                        value = wrap32(scaled)

                if signed(length) > 0:
                    amount = wrap32(clock + left + length)
                    if mutation == "amount_drops_left":
                        amount = wrap32(clock + length)
                    elif mutation == "amount_drops_clock":
                        amount = wrap32(left + length)
                    bail = False
                    if state == 0:
                        klass = queue["class_of"].next()
                        note("class_of", unit)
                        kind = queue["unit_type"].next()
                        note("unit_type", unit)
                        flag = 3 if mutation == "state_make_flag_three" else 2
                        party_arg = 0 if mutation == "state_make_party_zero" else party
                        made = queue["state_make"].next()
                        order = (klass, kind) if mutation == "state_make_order" else (kind, klass)
                        note("state_make", party_arg, flag, amount, order[0], order[1])
                        state = made
                        if state == 0:
                            bail = True
                        else:
                            note("state_set_id", state,
                                 mem.r16(item + ITEM_STATS) if mutation == "state_id_stat_swapped"
                                 else isc)
                            note("unit_set_state", unit, isc,
                                 0 if mutation == "unit_set_state_off" else 1)
                            kind = queue["unit_type"].next()
                            note("unit_type", unit)
                            if (kind != 0) if mutation != "party_gate_inverted" else (kind == 0):
                                note("party_notify", owner, unit, 3, 0)
                                tick = clock if mutation == "party_sync_clock_off" \
                                    else wrap32(clock + 1)
                                note("party_sync", owner, unit, 3, tick, 0, 0)
                            note("state_set_type", state,
                                 0 if mutation == "state_type_zero" else STATE_CLASS)
                            if mutation != "state_notify_skipped":
                                note("state_notify", unit, state, 1)
                    if not bail:
                        if mutation != "state_amount_skipped":
                            note("state_set_amount", state, amount)
                        old = queue["state_stat_get"].next()
                        note("state_stat_get", state, stat,
                             1 if mutation == "state_stat_get_layer_one" else 0)
                        if mutation == "total_drops_value":
                            total = wrap32(old * left + 0)
                        elif mutation == "total_drops_old":
                            total = wrap32(value)
                        else:
                            total = wrap32(old * left + value)
                        first = counter == 0 if mutation != "first_gate_inverted" else counter != 0
                        if first:
                            note("party_sync", owner, unit, 0xC, amount, 0, 0)
                        span = wrap32(left) if mutation == "span_drops_left" \
                            else wrap32(length + left)
                        if span != 0 if mutation == "span_guard_unsigned" else signed(span) > 0:
                            quotient = idiv(span, total) if mutation == "idiv_reversed" \
                                else idiv(total, span)
                            if mutation == "idiv_unsigned":
                                quotient = wrap32((total & MASK) // (span & MASK))
                            note("stat_list_set", state, stat, quotient,
                                 1 if mutation == "stat_list_set_layer_one" else 0)
                        if mutation != "applied_flag_not_set":
                            applied = 1
                else:
                    current = queue["unit_stat_get"].next()
                    note("unit_stat_get", unit, stat, 0)
                    src = mem.r16(row + ROW_SRC)
                    if mutation != "clamp_never" and signed(src) < signed(stat_max):
                        cap = queue["unit_stat_get"].next()
                        note("unit_stat_get", unit, src, 0)
                        over = signed(wrap32(current + value)) < signed(cap) \
                            if mutation == "clamp_sign_flipped" \
                            else signed(wrap32(current + value)) > signed(cap)
                        if over:
                            value = wrap32(cap - current)
                    note("unit_stat_set", unit, stat, value,
                         1 if mutation == "unit_stat_set_layer_one" else 0)
                    applied = 1

        if stop == "post":
            break
        counter += 1
        if counter >= limit:
            break

    if flag6 and mutation != "post_flag6_gate_dropped":
        if mutation == "post_unit_null_allowed" or unit != 0:
            zero = mem.r32(unit + UNIT_TYPE) == 0
            if mutation == "post_unit_word0_inverted":
                zero = not zero
        else:
            zero = False
        if zero:
            held = queue["unit_stat_get"].next()
            note("unit_stat_get", unit, DRAIN_STAT, 0)
            fraction = queue["life_fraction"].next()
            note("life_fraction", unit)
            if mutation == "post_byte_trunc_dropped":
                gap, byte = abs(held - fraction), fraction
            elif mutation == "post_abs_dropped":
                gap, byte = held - fraction, fraction & 0xFF
            else:
                gap, byte = abs((held & 0xFF) - (fraction & 0xFF)), fraction & 0xFF
            if gap >= 4 if mutation == "post_bound_off_by_one" else gap > 4:
                if mutation != "post_effect_skipped":
                    note("effect_alloc", unit, byte)
                note("stat_set_packed", unit,
                     0x161 if mutation == "post_set_stat_wrong" else DRAIN_STAT,
                     held & 0xFF if mutation == "post_value_is_cur" else byte, 0)

    return {"eax": 1 if mutation == "return_always_one" else applied, "log": log}


def idiv(num, den):
    """x86 IDIV: the quotient truncates towards zero and wraps into 32 bits."""
    n, d = signed(num), signed(den)
    quotient = abs(n) // abs(d)
    if (n < 0) != (d < 0):
        quotient = -quotient
    return wrap32(quotient)


def run_case(machine, rig, spec, mutation=None):
    ptrs, images, sizes = build_memory(machine, spec)
    resolved = dict(spec)
    rets = dict(spec["rets"])
    rets["rec_by_index"] = [ptrs["item"] if spec["rec"] else 0]
    resolved["rets"] = rets
    rig.reset(rets)
    mem = Mem(ptrs, images)
    before = snapshot(machine, ptrs, sizes)

    eax = machine.call(FUNC, ptrs["info"] if spec["info"] else 0, 0, 0, 0, 0,
                       ecx=ptrs["owner"],
                       edx=0 if spec["null_unit"] else ptrs["unit"], limit=CALL_LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

    got = {"eax": eax, "log": rig.log, "mem": snapshot(machine, ptrs, sizes)}
    try:
        want = model(resolved, mem, mutation)
    except (AssertionError, ValueError, KeyError, IndexError, ZeroDivisionError) as e:
        raise CaseFailure(f"the model diverged: {e}") from None
    want["mem"] = before
    for key in ("eax", "log", "mem"):
        if got[key] != want[key]:
            raise CaseFailure(f"{key} differs:\n  got  {got[key]!r}\n  want {want[key]!r}")


MUTATIONS = [
    "null_item_returns_one",
    "null_info_index_zero",
    "info_index_from_offset8",
    "len_guard_dropped",
    "isc_guard_le_to_lt",
    "isc_bound_off_by_one",
    "state_null_still_ends",
    "left_from_clock",
    "left_sign_flipped",
    "loop_count_two",
    "loop_count_four",
    "stat_negative_continues",
    "stat_bound_unsigned",
    "stat_word_stride",
    "row_stride_wrong",
    "double_shift_missing",
    "double_shift_stat",
    "shift_dropped",
    "shift_mask_off",
    "shift_low_nibble",
    "value_zero_applies",
    "flag6_stat_wrong",
    "kind_gate_inverted",
    "classic_scale_arg_zero",
    "classic_scale_owner_swap",
    "amount_drops_left",
    "amount_drops_clock",
    "state_make_flag_three",
    "state_make_party_zero",
    "state_make_order",
    "state_id_stat_swapped",
    "unit_set_state_off",
    "party_gate_inverted",
    "party_sync_clock_off",
    "state_type_zero",
    "state_notify_skipped",
    "state_amount_skipped",
    "state_stat_get_layer_one",
    "total_drops_value",
    "total_drops_old",
    "first_gate_inverted",
    "span_guard_unsigned",
    "span_drops_left",
    "idiv_reversed",
    "idiv_unsigned",
    "stat_list_set_layer_one",
    "applied_flag_not_set",
    "clamp_never",
    "clamp_sign_flipped",
    "unit_stat_set_layer_one",
    "post_flag6_gate_dropped",
    "post_unit_null_allowed",
    "post_unit_word0_inverted",
    "post_bound_off_by_one",
    "post_abs_dropped",
    "post_byte_trunc_dropped",
    "post_effect_skipped",
    "post_set_stat_wrong",
    "post_value_is_cur",
    "return_always_one",
]

STATE_A = 0x3000A000               # the state FUN_006256b0 reports already running
STATE_B = 0x3000B000               # the state FUN_006251f0 builds


def case(**over):
    """One case: the item record, the owner, the unit and the callee answers."""
    spec = {"party": 0x3000C000, "clock": 40, "unit_type": 6, "info": True,
            "info_index": 7, "isc": 9, "stats": [4, 5, 6], "calcs": [0x1001, 0x1002, 0x1003],
            "len_calc": 0x1010, "rows": [(0, 1), (0, 1), (0, 1)], "isc_max": 30,
            "stat_max": 0x200, "rows_null": False, "rec": True, "null_unit": False,
            "rets": {"calc_eval": [60, 10, 20, 30], "state_find": [STATE_A],
                     "state_end": [100], "unit_type": [6], "class_of": [3],
                     "classic_scale": [7], "unit_stat_get": [5, 9], "state_make": [STATE_B],
                     "life_fraction": [64]}}
    spec.update(over)
    return spec


def fixed_cases():
    """Cases whose name says what they cover; a mutant has to fall to one of
    these rather than to a random draw."""
    base = case()
    return [
        ("no skill record", case(info=False)),
        ("the record is missing", case(rec=False)),
        ("a null duration", case(rets=dict(base["rets"], calc_eval=[0, 10, 20, 30]))),
        ("a negative duration", case(rets=dict(base["rets"], calc_eval=[-8, 10, 20, 30]))),
        ("the state id is zero", case(isc=0)),
        ("the state id is negative", case(isc=-3)),
        ("the state id sits at the bound", case(isc=30)),
        ("the state id is past the bound", case(isc=31)),
        ("no state is running yet", case(rets=dict(base["rets"], state_find=[0]))),
        ("the state ends before the clock",
         case(rets=dict(base["rets"], state_end=[10], state_stat_get=[5]))),
        ("the span closes on zero", case(clock=100,
                                         rets=dict(base["rets"], state_end=[10]))),
        ("a fourth stat word inside the bound", case(calcs=[4, 0x2002, 0x3003])),
        ("the first stat is negative", case(stats=[-1, 5, 6])),
        ("the second stat is past the bound", case(stats=[4, 0x200, 6])),
        ("the stat bound is negative", case(stat_max=0xFFFFFFFF, stats=[4, 5, 6])),
        ("the rows array is null", case(rows_null=True, stats=[0, 0, 0])),
        ("the row shift scales the value",
         case(rows=[(3, 1), (0, 1), (0, 1)],
              rets=dict(base["rets"], calc_eval=[60, 3, 20, 30]))),
        ("the shift count runs past five bits",
         case(rows=[(35, 1), (0, 1), (0, 1)],
              rets=dict(base["rets"], calc_eval=[60, 3, 20, 30]))),
        ("manarecovery doubles before the shift",
         case(stats=[MANA_REGEN, 5, 6], rows=[(2, 1), (0, 1), (0, 1)])),
        ("hpregen on a non-player is scaled",
         case(stats=[HP_REGEN, 5, 6],
              rets=dict(base["rets"], unit_type=[0, 6, 6]))),
        ("hpregen on a player keeps its value",
         case(stats=[HP_REGEN, 5, 6],
              rets=dict(base["rets"], unit_type=[6, 6, 6]))),
        ("hpregen alone leaves the drain flag clear",
         case(stats=[HP_REGEN, 5, 5], unit_type=0,
              rets=dict(base["rets"], unit_type=[0, 6, 6]))),
        ("vitality sets the drain flag",
         case(stats=[VITALITY, 5, 6], unit_type=0,
              rets=dict(base["rets"], unit_stat_get=[10, 5, 9], life_fraction=[300]))),
        ("a value of zero is skipped",
         case(rets=dict(base["rets"], calc_eval=[60, 0, 20, 30]))),
        ("nothing is applied", case(rets=dict(base["rets"], calc_eval=[60, 0, 0, 0]))),
        ("no state runs, one is built",
         case(rets=dict(base["rets"], state_find=[0], state_make=[STATE_B]))),
        ("the state maker gives up",
         case(rets=dict(base["rets"], state_find=[0], state_make=[0]))),
        ("the direct write clamps to the source stat",
         case(rets=dict(base["rets"], calc_eval=[0, 10, 20, 30], unit_stat_get=[5, 9]))),
        ("the direct write needs no clamp",
         case(rets=dict(base["rets"], calc_eval=[0, 10, 20, 30], unit_stat_get=[5, 900]))),
        ("the source stat is past the bound",
         case(rows=[(0, 0x200), (0, 1), (0, 1)],
              rets=dict(base["rets"], calc_eval=[0, 10, 20, 30], unit_stat_get=[5]))),
        ("a null unit skips the tail",
         case(stats=[VITALITY, 5, 6], null_unit=True,
              rets=dict(base["rets"], life_fraction=[300]))),
        ("the unit already carries the drain stat",
         case(unit_type=1, stats=[VITALITY, 5, 6],
              rets=dict(base["rets"], life_fraction=[300]))),
        ("the drain gap is small",
         case(stats=[VITALITY, 5, 6], unit_type=0,
              rets=dict(base["rets"], unit_stat_get=[58, 5, 9], life_fraction=[60]))),
        ("the drain gap sits at the bound",
         case(stats=[VITALITY, 5, 6], unit_type=0,
              rets=dict(base["rets"], unit_stat_get=[56, 5, 9], life_fraction=[60]))),
        ("the drain gap is wide",
         case(stats=[VITALITY, 5, 6], unit_type=0,
              rets=dict(base["rets"], unit_stat_get=[10, 5, 9], life_fraction=[300]))),
    ]


def random_case(rng):
    null_rows = rng.random() < 0.08
    stats = [0, 0, 0] if null_rows else [
        rng.choice([0, 1, 4, 5, 6, MANA_REGEN, HP_REGEN, 0x1FF, -1, -2,
                    rng.randrange(-4, 9)]) for _ in range(3)]
    rows = [(rng.choice([0, 0, 1, 2, 3, 7, 8, 31, 33, 40]),
             rng.choice([0, 1, 2, 5, 8, rng.randrange(0, 9)])) for _ in range(3)]
    calc = [rng.choice([-64, -1, 0, 1, 2, 5, 17, 255, 256, 1024,
                        rng.randrange(-70, 4000)]) for _ in range(4)]
    return case(info=rng.random() < 0.92, info_index=rng.randrange(0, 40),
                rec=rng.random() < 0.9, isc=rng.randrange(-4, 34), stats=stats,
                clock=rng.randrange(0, 400), party=rng.choice([0, 0x3000C000,
                                                              rng.randrange(0, 1 << 20)]),
                unit_type=rng.choice([0, 1, 6, 7]), rows=rows, rows_null=null_rows,
                isc_max=rng.choice([0, 1, 9, 30, 31]), stat_max=rng.choice([0, 1, 3, 8]),
                null_unit=rng.random() < 0.05,
                rets={"calc_eval": calc, "state_find": [rng.choice([0, STATE_A])],
                      "state_end": [rng.randrange(-200, 600)],
                      "unit_type": [rng.choice([0, 1, 6, 7]) for _ in range(6)],
                      "class_of": [rng.randrange(0, 12)],
                      "classic_scale": [rng.randrange(-50, 5000)],
                      "unit_stat_get": [rng.randrange(-20, 900) for _ in range(8)],
                      "state_make": [rng.choice([0, STATE_B])],
                      "life_fraction": [rng.randrange(0, 512)]})


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    specs = [(label, spec) for label, spec in fixed]
    specs += [(f"random {i}", random_case(rng)) for i in range(max(0, args.count - len(fixed)))]

    failures = 0
    for index, (label, spec) in enumerate(specs):
        try:
            run_case(machine, rig, spec)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} ({label}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (_label, spec) in enumerate(specs):
                try:
                    run_case(machine, rig, spec, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(fixed):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at} ({specs[caught_at][0]})")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()
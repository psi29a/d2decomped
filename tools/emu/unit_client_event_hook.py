# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004ae4f0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_client_event_hook.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004ae4f0

`unit_client_event_hook` (0x4ae4f0..0x4ae62c, fastcall ECX unit plus a
naked EAX event code) dispatches on the event code through two jump tables
(0x4ae62c/0x4ae63c for codes up to 0x158, 0x4ae6f4/0x4ae704 for codes
0x159 and up); codes outside the tables reach a bare RET. The bodies:

    a (0x4ae522, code 0x14b): player = FUN_00463dd0 (client_player);
      player == 0: return; else FUN_00620c10(unit, player) then
      FUN_00465bf0(unit, 0) with EDX = 0.
    b (0x4ae544, codes 0x9d, 0x9e, 0x13f): FUN_00649190(unit, 5) then
      FUN_00648ce0([unit+0x2c], 0).
    c (0x4ae55c, code 0x96): stores the unit at global 0x7c0c5c.
    d (0x4ae567, code 0x158): player = FUN_00463dd0 (no null check); the
      64-bit counter at player+0x20/+0x24 steps: new = low*0x6ac690c5 +
      high, the carry folded into high, written back; dir = the new low
      byte & 0x3f overwrites the low byte of the saved-unit stack slot
      ([ebp-4], the prologue PUSH ECX), and the dword read of that slot
      passes (unit & 0xffffff00) | dir; path = [unit+0x2c];
      FUN_00649030(path, 1), FUN_006488a0(path, slot), FUN_00649030(path, 0).
    e (0x4ae5cd, codes 0x1f1..0x1f4): FUN_004ae400 with ECX = the
      jump-table byte value (1), the unit stays in ESI.
    f (0x4ae5d7, code 0x19d): r1 = FUN_0045ae20(unit, 0, 1);
      r2 = FUN_0045adf0(unit, r1); r3 = FUN_004cdb40(unit, r2, 0x188);
      r3 != 0: FUN_00621ce0(r3, unit).
    g (0x4ae607, code 0x23a): the same chain with tag 0x265, no tail call.

The model dispatches on the table bytes read from the mapped image once at
rig build, so dispatch follows the exe contents. Fixtures per case: a unit
block (+0x2c the path block, +0x28 a decoy word), a player block (+0x20/+0x24
the seed words) and the global at 0x7c0c5c seeded with a decoy. The hooked
callees answer from the case spec (the player query returns the fixture or
0; the chain helpers return r1, r2, r3). The observables are the logged call
list, the global at 0x7c0c5c and the player seed words after the run.

The fixed cases take each body, the null-player variant of a, and five codes
outside the tables. `--mutation-check` plants one defect per run; a mutant
must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AE4F0                  # unit_client_event_hook
JMP1 = 0x4AE62C                  # 4 dwords: c, b, a, ret
BYTE1 = 0x4AE63C                 # 0xb6 bytes, indexed by code - 0x96
JMP2 = 0x4AE6F4                  # 4 dwords: f, e, g, ret
BYTE2 = 0x4AE704                 # 0x9e bytes, indexed by code - 0x19d
GLOBAL = 0x7C0C5C                # [global] takes the unit on code 0x96
GLOBAL_INIT = 0x5A5AF00D         # the decoy seeded at the global per case
PATH_OFF = 0x2C                  # [unit+0x2c] the path block
DECOY_OFF = 0x28                 # [unit+0x28] a decoy word (offset probe)
DECOY = 0x5A5A5A5A
SEED_OFF = 0x20                  # player +0x20/+0x24: the 64-bit counter
MULT = 0x6AC690C5                # the step multiplier
TAG_F = 0x188                    # the tag FUN_004cdb40 gets on code 0x19d
TAG_G = 0x265                    # the tag on code 0x23a
PLAYER_FN = 0x463DD0             # FUN_00463dd0 client_player (names.tsv)
FN_620C10 = 0x620C10
FN_465BF0 = 0x465BF0
FN_649190 = 0x649190
FN_648CE0 = 0x648CE0
FN_649030 = 0x649030
FN_6488A0 = 0x6488A0
FN_4AE400 = 0x4AE400
FN_45AE20 = 0x45AE20
FN_45ADF0 = 0x45ADF0
FN_4CDB40 = 0x4CDB40
FN_621CE0 = 0x621CE0
BODY = {0x4AE522: "a", 0x4AE544: "b", 0x4AE55C: "c", 0x4AE567: "d",
        0x4AE5CD: "e", 0x4AE5D7: "f", 0x4AE607: "g", 0x4AE627: "exit"}
CALL_LIMIT = 200000
MASK32 = 0xFFFFFFFF
MASK64 = (1 << 64) - 1


def u32(v):
    return v & MASK32


def s32(v):
    v &= MASK32
    return v - 0x100000000 if v >= 0x80000000 else v


def model(case, mutation=None):
    """What the function should do, from the case and the table bytes."""
    events = []
    code = case["code"] & MASK32
    sc = s32(code)
    unit = case["unit"]
    body = "exit"
    byte_val = None
    if sc == 0x158 and mutation != "code_158_not_special":
        body = "d"
    elif sc > 0x158:
        idx = code - 0x19E if mutation == "upper_table_base_off" else code - 0x19D
        if 0 <= idx <= 0x9D:
            byte_val = case["byte2"][idx]
            slot = byte_val + 1 if mutation == "upper_jmp_index_shift" else byte_val
            if slot < len(case["jmp2"]):
                body = BODY.get(case["jmp2"][slot], "exit")
    else:
        idx = code - 0x96
        if 0 <= idx <= 0xB5:
            i = idx + 1 if mutation == "table1_index_shift" else idx
            if i < len(case["byte1"]):
                byte_val = case["byte1"][i]
                slot = byte_val + 1 if mutation == "lower_jmp_index_shift" else byte_val
                if slot < len(case["jmp1"]):
                    body = BODY.get(case["jmp1"][slot], "exit")

    if body == "a":
        events.append(("463dd0",))
        player = case["player"]
        if player == 0:
            if mutation == "a_null_check_dropped":
                events.append(("620c10", u32(unit), 0))
                events.append(("465bf0", u32(unit), 0))
        elif mutation == "a_player_arg_swapped":
            events.append(("620c10", u32(player), u32(unit)))
            events.append(("465bf0", u32(unit), 0))
        else:
            events.append(("620c10", u32(unit), u32(player)))
            events.append(("465bf0", u32(unit), 0))
    elif body == "b":
        path = case["decoy"] if mutation == "b_path_offset_wrong" else case["path"]
        flag = 4 if mutation == "b_first_flag_wrong" else 5
        events.append(("649190", u32(unit), flag))
        if mutation != "b_second_call_dropped":
            events.append(("648ce0", u32(path), 0))
    elif body == "d":
        events.append(("463dd0",))
        lo_s = case["seed_low"]
        hi_s = case["seed_high"]
        mult = (MULT + 2) & MASK32 if mutation == "d_lcg_multiplier_wrong" else MULT
        if mutation == "d_step_missing_add_high":
            new = (lo_s * mult) & MASK64
        else:
            new = (lo_s * mult + hi_s) & MASK64
        n_lo, n_hi = new & MASK32, new >> 32
        stored = (n_hi, n_lo) if mutation == "d_store_swapped" else (n_lo, n_hi)
        byte = n_lo & 0xFF if mutation == "d_dir_mask_dropped" else n_lo & 0x3F
        slot = byte if mutation == "d_slot_unit_bytes_dropped" \
            else (u32(unit) & 0xFFFFFF00) | byte
        path = case["path"]
        first = 2 if mutation == "d_set_flag_value" else 1
        if mutation == "d_flag_order_swapped":
            events += [("649030", u32(path), 0), ("6488a0", u32(path), slot),
                       ("649030", u32(path), 1)]
        else:
            events += [("649030", u32(path), first), ("6488a0", u32(path), slot),
                       ("649030", u32(path), 0)]
    elif body == "e":
        events.append(("4ae400",
                       u32(unit) if mutation == "e_arg_is_unit" else byte_val))
    elif body == "f":
        r1, r2, r3 = case["r1"], case["r2"], case["r3"]
        tag = 0x187 if mutation == "f_cdb40_tag_wrong" else TAG_F
        events += [("45ae20", 0, 1), ("45adf0", r1), ("4cdb40", r2, tag)]
        if r3 != 0 or mutation == "f_null_result_ignored":
            events.append(("621ce0", r3, u32(unit)))
    elif body == "g":
        r1, r2, r3 = case["r1"], case["r2"], case["r3"]
        tag = 0x264 if mutation == "g_tag_wrong" else TAG_G
        events += [("45ae20", 0, 1), ("45adf0", r1), ("4cdb40", r2, tag)]
        if r3 != 0 and mutation == "g_tail_added":
            events.append(("621ce0", r3, u32(unit)))

    seeds = (case["seed_low"], case["seed_high"])
    if body == "d":
        seeds = stored
    glob = case["global_init"]
    if body == "c" and mutation != "c_global_target_off":
        glob = u32(unit)
    return {"events": events, "global": glob, "seeds": seeds}


MUTATIONS = ("a_player_arg_swapped", "a_null_check_dropped",
             "b_path_offset_wrong", "b_first_flag_wrong",
             "b_second_call_dropped", "c_global_target_off",
             "d_lcg_multiplier_wrong", "d_step_missing_add_high",
             "d_store_swapped", "d_dir_mask_dropped",
             "d_slot_unit_bytes_dropped", "d_flag_order_swapped",
             "d_set_flag_value", "code_158_not_special",
             "lower_jmp_index_shift", "table1_index_shift",
             "upper_table_base_off", "upper_jmp_index_shift",
             "e_arg_is_unit", "f_cdb40_tag_wrong", "f_null_result_ignored",
             "g_tag_wrong", "g_tail_added")

OBSERVABLES = ("events", "global", "seeds")


class Rig:
    """One emulator; each case seeds the unit, path and player blocks and the
    global at 0x7c0c5c, and hooks the callees so they answer from the case
    spec and log the call. The jump tables are read from the mapped image
    once at build."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        m = self.machine
        self.tables = {
            "jmp1": [m.r32(JMP1 + 4 * i) for i in range(4)],
            "byte1": list(m.read(BYTE1, 0xB8)),
            "jmp2": [m.r32(JMP2 + 4 * i) for i in range(4)],
            "byte2": list(m.read(BYTE2, 0xA0)),
        }
        m.hook(PLAYER_FN, self.on_player, 0)
        m.hook(FN_620C10, self.on_620c10, 2)
        m.hook(FN_465BF0, self.on_465bf0, 0)
        m.hook(FN_649190, self.on_649190, 2)
        m.hook(FN_648CE0, self.on_648ce0, 2)
        m.hook(FN_649030, self.on_649030, 2)
        m.hook(FN_6488A0, self.on_6488a0, 2)
        m.hook(FN_4AE400, self.on_4ae400, 0)
        m.hook(FN_45AE20, self.on_45ae20, 2)
        m.hook(FN_45ADF0, self.on_45adf0, 1)
        m.hook(FN_4CDB40, self.on_4cdb40, 1)
        m.hook(FN_621CE0, self.on_621ce0, 2)

    @staticmethod
    def rcx(e):
        return e.mu.reg_read(UC_X86_REG_ECX)

    @staticmethod
    def rdx(e):
        return e.mu.reg_read(UC_X86_REG_EDX)

    def on_player(self, e):
        self.events.append(("463dd0",))
        return self.answers["player"]

    def on_620c10(self, e):
        self.events.append(("620c10", e.arg(0), e.arg(1)))
        return 0

    def on_465bf0(self, e):
        self.events.append(("465bf0", self.rcx(e), self.rdx(e)))
        return 0

    def on_649190(self, e):
        self.events.append(("649190", e.arg(0), e.arg(1)))
        return 0

    def on_648ce0(self, e):
        self.events.append(("648ce0", e.arg(0), e.arg(1)))
        return 0

    def on_649030(self, e):
        self.events.append(("649030", e.arg(0), e.arg(1)))
        return 0

    def on_6488a0(self, e):
        self.events.append(("6488a0", e.arg(0), e.arg(1)))
        return 0

    def on_4ae400(self, e):
        self.events.append(("4ae400", self.rcx(e)))
        return 0

    def on_45ae20(self, e):
        self.events.append(("45ae20", e.arg(0), e.arg(1)))
        return self.answers["r1"]

    def on_45adf0(self, e):
        self.events.append(("45adf0", e.arg(0)))
        return self.answers["r2"]

    def on_4cdb40(self, e):
        self.events.append(("4cdb40", e.arg(0), self.rdx(e)))
        return self.answers["r3"]

    def on_621ce0(self, e):
        self.events.append(("621ce0", e.arg(0), e.arg(1)))
        return 0

    def setup(self, spec):
        """A spec: the event code, whether the player query answers, the two
        seed words and the three chain answers. The unit, path and player
        blocks are fixtures; the global takes a decoy."""
        m = self.machine
        self.events = []
        unit = m.alloc(0x40)
        path = m.alloc(0x10)
        player = m.alloc(0x40)
        m.w32(unit + DECOY_OFF, DECOY)
        m.w32(unit + PATH_OFF, path)
        m.w32(player + SEED_OFF, spec["seed_low"])
        m.w32(player + SEED_OFF + 4, spec["seed_high"])
        m.w32(GLOBAL, GLOBAL_INIT)
        self.answers = {"player": player if spec["player_on"] else 0,
                        "r1": spec["r1"], "r2": spec["r2"], "r3": spec["r3"]}
        return dict(spec, unit=unit, path=path, player_fixture=player,
                    decoy=DECOY, global_init=GLOBAL_INIT,
                    player=player if spec["player_on"] else 0,
                    **self.tables)

    def run(self, case):
        m = self.machine
        m.call(FUNC, ecx=case["unit"], regs={"eax": case["code"]},
               limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        m = self.machine
        pf = case["player_fixture"]
        return {"events": list(self.events), "global": m.r32(GLOBAL),
                "seeds": (m.r32(pf + SEED_OFF), m.r32(pf + SEED_OFF + 4))}


def case(code=0x14B, player_on=1, seed_low=0x00BEEF03, seed_high=0x00000077,
         r1=0x11110000, r2=0x22220000, r3=0x33330000):
    return {"code": code, "player_on": player_on, "seed_low": seed_low,
            "seed_high": seed_high, "r1": r1, "r2": r2, "r3": r3}


def fixed_cases():
    """Each body once (b via two of its three codes, f with and without the
    tail), the null-player variant of a, and five codes outside the tables."""
    return [
        case(code=0x96),                        # f1 body c: the global store
        case(code=0x9D),                        # f2 body b
        case(code=0x13F),                       # f3 body b via a third code
        case(code=0x14B, player_on=1),          # f4 body a with a player
        case(code=0x14B, player_on=0),          # f5 body a, null player
        case(code=0x158, player_on=1),          # f6 body d: the seed step
        case(code=0x19D, r3=0x44440000),        # f7 body f with the tail
        case(code=0x19D, r3=0),                 # f8 body f, null chain result
        case(code=0x23A, r3=0x55550000),        # f9 body g, no tail call
        case(code=0x1F1),                       # f10 body e
        case(code=0x00),                        # f11 below table 1
        case(code=0x159),                       # f12 the gap before table 2
        case(code=0x23B),                       # f13 past table 2
        case(code=0x97),                        # f14 a table-1 exit byte
        case(code=0xFFFFFFFF),                  # f15 a negative code
    ]


def random_case(rng):
    """The code from the table codes, a random value below 0x300 or a random
    32-bit word; the player answer free except for code 0x158, whose body
    dereferences it; the seeds and the chain answers any value, the chain
    result occasionally null."""
    code = rng.choice([0x96, 0x9D, 0x9E, 0x13F, 0x14B, 0x158, 0x19D,
                       0x1F1, 0x1F2, 0x1F3, 0x1F4, 0x23A,
                       rng.randrange(0, 0x300), rng.getrandbits(32),
                       0x80000000])
    player_on = True if code == 0x158 else rng.randrange(4) != 0
    return case(code=code, player_on=player_on,
                seed_low=rng.getrandbits(32), seed_high=rng.getrandbits(32),
                r1=rng.getrandbits(32), r2=rng.getrandbits(32),
                r3=rng.choice([0, rng.getrandbits(32)]))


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
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} unit_client_event_hook")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
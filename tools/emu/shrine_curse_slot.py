# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_0056e970 FUN_00582800 FUN_005839b0 FUN_00583a40 FUN_00583a70 FUN_00583b30 FUN_00583bf0
"""Verify booster shrines sharing the player's 0x20 curse slot and curse_resistance in game.exe 1.14d.

    uv run python shrine_curse_slot.py [--mutation-check] [--inc]

Boots the real game tables (drlg.boot) and runs game.exe's booster shrine handlers
(0x6e1850 table: FUN_00583b30 for codes 6, 8..11, 13, 15; FUN_005839b0 for 7;
FUN_00583bf0 for 12; FUN_00583a70 for 14) -> FUN_00582800 -> FUN_0056e970 with the real
States.txt curse-bit lookup (FUN_0063a420), real MulDiv (FUN_00483360), and real
Stamina Shrine removal callback (FUN_00583a40).

Proves against game.exe:
  1. Every booster shrine (codes 6..15 -> states 128..137) is a States.txt curse = 1
     state, so FUN_0056e970 checks stat 0x6d (curse_resistance) and uses slot flag 0x20.
  2. curse_resistance >= 100 refuses the shrine state and leaves any existing 0x20 state
     (prior shrine or monster curse) untouched; for Stamina Shrine (code 14), FUN_00583a70
     still refills stamina (stat 0xa) at 0x583ac9 before calling FUN_00582800.
  3. curse_resistance < 100 shortens duration by frames - mul_div(frames, curse_res, 100)
     (negative curse_resistance lengthens it) and evicts any prior 0x20 state.
  4. A booster shrine evicts an active monster curse (e.g. Amplify Damage state 9,
     Decrepify state 60), and a monster curse evicts an active booster shrine; when
     Stamina Shrine (code 14) is evicted, FUN_006277e0 -> FUN_006269f0 invokes its
     registered removal callback FUN_00583a40, which refills stamina to max.

Hooked (inputs / statlist storage / unrelated side effects, not the claim):
  FUN_00554010 (unit's game), FUN_00625480 (stat getter -> curse_resistance for 0x6d),
  FUN_00625db0 (max stamina), FUN_00627260 (set unit stat -> records stamina refill),
  FUN_00583840 (shrine arg scaler, verified separately by objects_mode_calc.py),
  FUN_0056de40 (skill refresh), FUN_0056e900 (generic state clear inside FUN_00583a40),
  and the statlist node model (FUN_006251f0 / 006252d0 / 006252f0 / 00625310 /
  006256b0 / 00625760 / 00625ce0 / 006260d0 / 006260e0 / 006260f0 / 00626100 /
  00626cd0 / 00626e10 / 006270b0 / 00627150 / 006277e0 / 00639db0 / 00639df0 /
  0063a6b0 / 0064c040 / 005417d0).
"""
import argparse
import sys

SHRINE_TABLE = 0x6E1850
PUT_STATE = 0x56E970
STAMINA_REMOVE_CB = 0x583A40
BOOSTER_CODES = tuple(range(6, 16))
CURSE_RES_SWEEP = (-50, 0, 1, 25, 50, 75, 99, 100, 150)
MONSTER_CURSES = (
    (66, 9, 5),    # Amplify Damage -> state 9
    (87, 60, 3),   # Decrepify -> state 60
    (91, 61, 4),   # Lower Resist -> state 61
)
MUTATIONS = (
    "no-shrine-curse-res",
    "gt-100-refuse",
    "no-shrine-evicts-curse",
    "no-curse-evicts-shrine",
    "no-stamina-pre-refill",
    "no-stamina-refill-on-refused",
    "no-stamina-evict-refill",
    "evict-refill-on-refused",
)


def mul_div_model(value, times, over):
    """Signed truncating (value * times) / over matching FUN_00483360."""
    if over == 0:
        return 0
    prod = value * times
    return -(abs(prod) // over) if prod < 0 else prod // over


def model_step(slot, stamina, max_stamina, action, curse_res, frame, mutation=None):
    """Reference model for one shrine boost or monster curse put on a player.

    slot is None or (state, skill, level, end_frame, is_stamina).
    action is ("shrine", code, state, duration) or ("curse", skill, state, level, duration).
    """
    kind = action[0]
    if kind == "shrine":
        _, code, state, duration = action
        eff_res = 0 if mutation == "no-shrine-curse-res" else curse_res
        refused = eff_res > 100 if mutation == "gt-100-refuse" else eff_res >= 100
        if code == 14 and mutation != "no-stamina-pre-refill" and not (refused and mutation == "no-stamina-refill-on-refused"):
            stamina = max_stamina
        if refused:
            if mutation == "evict-refill-on-refused" and slot is not None and slot[4]:
                stamina = max_stamina
            return slot, stamina, False
        frames = duration - (mul_div_model(duration, eff_res, 100) if eff_res != 0 else 0)
        if slot is not None and slot[0] == state and slot[1] == 0 and slot[2] == 0:
            return (state, 0, 0, frame + frames, code == 14), stamina, True
        if slot is not None:
            if slot[1] != 0 and mutation == "no-shrine-evicts-curse":
                return slot, stamina, False
            if slot[4] and mutation != "no-stamina-evict-refill":
                stamina = max_stamina
        return (state, 0, 0, frame + frames, code == 14), stamina, True

    _, skill, state, level, duration = action
    refused = curse_res > 100 if mutation == "gt-100-refuse" else curse_res >= 100
    if refused:
        if mutation == "evict-refill-on-refused" and slot is not None and slot[4]:
            stamina = max_stamina
        return slot, stamina, False
    frames = duration - (mul_div_model(duration, curse_res, 100) if curse_res != 0 else 0)
    if slot is not None and slot[0] == state and slot[1] == skill:
        if level < slot[2]:
            return slot, stamina, False
        if level == slot[2]:
            return (state, skill, level, frame + frames, False), stamina, True
    if slot is not None:
        if slot[1] == 0 and mutation == "no-curse-evicts-shrine":
            return slot, stamina, False
        if slot[4] and mutation != "no-stamina-evict-refill":
            stamina = max_stamina
    return (state, skill, level, frame + frames, False), stamina, True


class Rig:
    """Runs game.exe's booster shrine handlers, FUN_0056e970 and FUN_00583a40 on a player."""

    def __init__(self, e):
        self.e = e
        self.frame = 0
        self.curse_res = 0
        self.stamina = 0
        self.max_stamina = 25600
        self.nodes = []
        self.info = {}
        self.pending_callbacks = []

        self.game = e.alloc(0x200)
        self.player = e.alloc(0x200)
        self.obj = e.alloc(0x200)
        self.caster = e.alloc(0x200)
        self.ctx = e.alloc(0x40)
        self.shrine_row = e.alloc(0x40)
        self.request = e.alloc(0x40)

        e.w32(self.player, 0)  # unit type 0 = player
        e.w32(self.obj, 2)     # unit type 2 = object
        e.w32(self.caster, 1)  # unit type 1 = monster
        e.w32(self.ctx, self.game)
        e.w32(self.ctx + 4, self.obj)
        e.w32(self.ctx + 8, self.player)

        hooks = (
            (0x554010, lambda _e: self.game, 0),
            (0x625480, self.get_stat, 3),
            (0x625DB0, lambda _e: self.max_stamina, 1),
            (0x627260, self.set_unit_stat, 4),
            (0x583840, lambda _e: 100, 1),
            (0x56DE40, lambda _e: 0, 0),
            (0x56E900, lambda _e: 0, 1),
            (0x639DF0, self.has_state, 2),
            (0x639DB0, lambda _e: 0, 3),
            (0x63A6B0, lambda _e: 0, 1),
            (0x625760, self.find_flag, 2),
            (0x6256B0, self.find_state, 2),
            (0x6251F0, self.new_node, 5),
            (0x6252D0, self.setter("state"), 2),
            (0x6260D0, self.setter("skill"), 2),
            (0x6260F0, self.setter("level"), 2),
            (0x625CE0, self.setter("callback"), 2),
            (0x626E10, self.attach, 3),
            (0x625310, self.setter("end"), 2),
            (0x6252F0, self.getter("state"), 1),
            (0x6260E0, self.getter("skill"), 1),
            (0x626100, self.getter("level"), 1),
            (0x6277E0, self.remove, 2),
            (0x626CD0, lambda _e: 0, 1),
            (0x64C040, lambda _e: 0, 1),
            (0x5417D0, lambda _e: 0, 4),
            (0x6270B0, lambda _e: 0, 4),
            (0x627150, lambda _e: 0, 4),
        )
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def get_stat(self, e):
        stat = e.arg(1)
        if stat == 0x6D:
            return self.curse_res & 0xFFFFFFFF
        return 0

    def set_unit_stat(self, e):
        if e.arg(1) == 0xA:
            self.stamina = e.arg(2)
        return 0

    def new_node(self, e):
        node = e.alloc(0x40)
        self.info[node] = {
            "state": 0,
            "skill": 0,
            "level": 0,
            "end": e.arg(2),
            "flags": e.arg(1),
            "callback": 0,
        }
        return node

    def attach(self, e):
        self.nodes.append(e.arg(1))
        return 0

    def remove(self, e):
        node = e.arg(1)
        if node in self.nodes:
            self.nodes.remove(node)
            cb = self.info[node]["callback"]
            if cb:
                self.pending_callbacks.append((cb, self.player, self.info[node]["state"], node))
        return 0

    def find_flag(self, e):
        return next((n for n in self.nodes if self.info[n]["flags"] & e.arg(1)), 0)

    def find_state(self, e):
        return next((n for n in self.nodes if self.info[n]["state"] == e.arg(1)), 0)

    def has_state(self, e):
        return int(any(self.info[n]["state"] == e.arg(1) for n in self.nodes))

    def setter(self, key):
        def put(e):
            self.info[e.arg(0)][key] = e.arg(1)
            return 0
        return put

    def getter(self, key):
        return lambda e: self.info[e.arg(0)][key] & 0xFFFFFFFF

    def reset(self):
        self.nodes, self.info, self.pending_callbacks = [], {}, []

    def drain_callbacks(self):
        """Run any removal callback registered on an evicted node (FUN_006269f0 0x626be7)."""
        while self.pending_callbacks:
            cb, unit, state, node = self.pending_callbacks.pop(0)
            if cb == STAMINA_REMOVE_CB:
                self.e.call(cb, node, ecx=unit, edx=state)

    def slot(self):
        cur = [n for n in self.nodes if self.info[n]["flags"] & 0x20]
        assert len(cur) <= 1, f"more than one 0x20 curse node: {cur}"
        if not cur:
            return None
        info = self.info[cur[0]]
        return (info["state"], info["skill"], info["level"], info["end"], info["callback"] == STAMINA_REMOVE_CB)

    def apply_shrine(self, code, duration, curse_res, frame):
        e = self.e
        self.frame = frame
        self.curse_res = curse_res
        e.w32(self.game + 0xA8, frame)
        fn = e.r32(SHRINE_TABLE + code * 12)
        state = e.r32(SHRINE_TABLE + code * 12 + 8)
        e.mu.mem_write(self.shrine_row, b"\0" * 0x40)
        e.mu.mem_write(self.shrine_row, bytes([code]))
        e.w32(self.shrine_row + 4, 100)
        e.w32(self.shrine_row + 8, 200)
        e.w32(self.shrine_row + 0xC, duration)
        e.call(fn, ecx=self.ctx, edx=self.shrine_row)
        self.drain_callbacks()
        return state, self.slot(), self.stamina

    def apply_curse(self, skill, state, level, duration, curse_res, frame):
        e = self.e
        self.frame = frame
        self.curse_res = curse_res
        e.w32(self.game + 0xA8, frame)
        r = self.request
        e.mu.mem_write(r, b"\0" * 0x40)
        e.w32(r, self.caster)
        e.w32(r + 4, self.player)
        e.w32(r + 8, skill)
        e.w32(r + 0xC, level)
        e.w32(r + 0x10, duration)
        e.w32(r + 0x14, 0xFFFFFFFF)
        e.w32(r + 0x1C, state)
        e.call(PUT_STATE, ecx=r)
        self.drain_callbacks()
        return self.slot(), self.stamina


def run_suite(rig, mutation=None):
    checked = 0
    frame = 100

    # 1. All booster shrines (codes 6..15) across curse_resistance values from an empty slot.
    for code in BOOSTER_CODES:
        duration = 2400 if code == 12 else 3600
        for curse_res in CURSE_RES_SWEEP:
            rig.reset()
            rig.stamina = 1234
            state, got_slot, got_stam = rig.apply_shrine(code, duration, curse_res, frame)
            want_slot, want_stam, _ = model_step(
                None, 1234, rig.max_stamina, ("shrine", code, state, duration), curse_res, frame, mutation
            )
            if (got_slot, got_stam) != (want_slot, want_stam):
                raise AssertionError(
                    f"shrine code={code} res={curse_res}: got {(got_slot, got_stam)} != want {(want_slot, want_stam)}"
                )
            checked += 1
            frame += 10

    # 2. Monster curse active -> booster shrine (with curse_res < 100 evicts curse; >= 100 keeps curse).
    for skill, cstate, level in MONSTER_CURSES:
        for code in (6, 7, 12, 14):
            for curse_res in (0, 50, 99, 100, 125):
                rig.reset()
                rig.stamina = 500
                cur_slot, cur_stam = rig.apply_curse(skill, cstate, level, 500, 0, frame)
                want_slot, want_stam, _ = model_step(
                    None, 500, rig.max_stamina, ("curse", skill, cstate, level, 500), 0, frame, mutation
                )
                assert (cur_slot, cur_stam) == (want_slot, want_stam)
                frame += 10
                state, got_slot, got_stam = rig.apply_shrine(code, 3600, curse_res, frame)
                want_slot, want_stam, _ = model_step(
                    want_slot, want_stam, rig.max_stamina, ("shrine", code, state, 3600), curse_res, frame, mutation
                )
                if (got_slot, got_stam) != (want_slot, want_stam):
                    raise AssertionError(
                        f"curse({skill})->shrine({code}) res={curse_res}: "
                        f"got {(got_slot, got_stam)} != want {(want_slot, want_stam)}"
                    )
                checked += 1
                frame += 10

    # 3. Booster shrine active (including Stamina Shrine 14) -> monster curse.
    for code in (6, 7, 12, 14):
        for skill, cstate, level in MONSTER_CURSES:
            for curse_res in (0, 50, 99, 100, 125):
                rig.reset()
                rig.stamina = 777
                state, cur_slot, cur_stam = rig.apply_shrine(code, 3600, 0, frame)
                want_slot, want_stam, _ = model_step(
                    None, 777, rig.max_stamina, ("shrine", code, state, 3600), 0, frame, mutation
                )
                assert (cur_slot, cur_stam) == (want_slot, want_stam)
                # Drain stamina after activating shrine to observe FUN_00583a40 refill on eviction.
                rig.stamina = 300
                want_stam = 300
                frame += 10
                got_slot, got_stam = rig.apply_curse(skill, cstate, level, 500, curse_res, frame)
                want_slot, want_stam, _ = model_step(
                    want_slot, want_stam, rig.max_stamina, ("curse", skill, cstate, level, 500), curse_res, frame, mutation
                )
                if (got_slot, got_stam) != (want_slot, want_stam):
                    raise AssertionError(
                        f"shrine({code})->curse({skill}) res={curse_res}: "
                        f"got {(got_slot, got_stam)} != want {(want_slot, want_stam)}"
                    )
                checked += 1
                frame += 10

    # 4. Stamina Shrine active -> another booster shrine with curse_res >= 100 (must NOT run FUN_00583a40).
    for other_code in (6, 7, 8, 12):
        for curse_res in (0, 50, 100):
            rig.reset()
            rig.stamina = 100
            state14, cur_slot, cur_stam = rig.apply_shrine(14, 3600, 0, frame)
            want_slot, want_stam, _ = model_step(
                None, 100, rig.max_stamina, ("shrine", 14, state14, 3600), 0, frame, mutation
            )
            assert (cur_slot, cur_stam) == (want_slot, want_stam)
            rig.stamina = 200
            want_stam = 200
            frame += 10
            state_other, got_slot, got_stam = rig.apply_shrine(other_code, 3600, curse_res, frame)
            want_slot, want_stam, _ = model_step(
                want_slot, want_stam, rig.max_stamina, ("shrine", other_code, state_other, 3600), curse_res, frame, mutation
            )
            if (got_slot, got_stam) != (want_slot, want_stam):
                raise AssertionError(
                    f"stamina->shrine({other_code}) res={curse_res}: "
                    f"got {(got_slot, got_stam)} != want {(want_slot, want_stam)}"
                )
            checked += 1
            frame += 10

    return checked


def emit_inc(rig):
    """Emit C++ initializer rows from stock game.exe for tests/shrine_curse_slot_cases.inc."""
    print(
        "// Stock game.exe 1.14d, FUN_00583b30 / FUN_005839b0 / FUN_00583a70 / FUN_00583bf0"
        " -> FUN_00582800 -> FUN_0056e970 / FUN_00583a40; generated by tools/emu/shrine_curse_slot.py --inc."
    )
    print(
        "// { start_kind (0=none 1=shrine 2=curse), start_id, action_kind (1=shrine 2=curse),"
        " action_id, duration, curse_res, want_kind, want_id, want_frames, want_refilled }"
    )
    state_to_code = {rig.e.r32(SHRINE_TABLE + code * 12 + 8): code for code in BOOSTER_CODES}
    amp_skill, amp_state, amp_level = MONSTER_CURSES[0]

    def run_case(start_kind, start_id, action_kind, action_id, duration, curse_res):
        rig.reset()
        rig.stamina = 0
        if start_kind == 1:
            start_dur = 2400 if start_id == 12 else 3600
            rig.apply_shrine(start_id, start_dur, 0, 100)
        elif start_kind == 2:
            rig.apply_curse(amp_skill, amp_state, amp_level, 500, 0, 100)
        rig.stamina = 0
        if action_kind == 1:
            _, slot, stam = rig.apply_shrine(action_id, duration, curse_res, 110)
        else:
            slot, stam = rig.apply_curse(amp_skill, amp_state, amp_level, duration, curse_res, 110)
        if slot is None:
            want_kind, want_id, want_frames = 0, 0, 0
        elif slot[1] == 0:
            want_kind, want_id, want_frames = 1, state_to_code[slot[0]], slot[3] - 110
        else:
            want_kind, want_id, want_frames = 2, slot[1], slot[3] - 110
        refilled = int(stam == rig.max_stamina)
        print(
            f"    {{ {start_kind}, {start_id}, {action_kind}, {action_id}, {duration},"
            f" {curse_res}, {want_kind}, {want_id}, {want_frames}, {refilled} }},"
        )

    for code in BOOSTER_CODES:
        duration = 2400 if code == 12 else 3600
        for curse_res in CURSE_RES_SWEEP:
            run_case(0, 0, 1, code, duration, curse_res)

    for code in (6, 7, 12, 14):
        duration = 2400 if code == 12 else 3600
        for curse_res in (0, 50, 99, 100, 125):
            run_case(2, amp_skill, 1, code, duration, curse_res)

    for code in (6, 7, 12, 14):
        for curse_res in (0, 50, 99, 100, 125):
            run_case(1, code, 2, amp_skill, 500, curse_res)

    for other_code in (6, 7, 8, 12):
        duration = 2400 if other_code == 12 else 3600
        for curse_res in (0, 50, 100):
            run_case(1, 14, 1, other_code, duration, curse_res)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mutation-check", action="store_true", help="verify every deliberate model mutation fails")
    parser.add_argument("--inc", action="store_true", help="emit C++ oracle table for tests/shrine_curse_slot_cases.inc")
    args = parser.parse_args()

    import drlg
    rig = Rig(drlg.boot())
    if args.inc:
        emit_inc(rig)
        return 0
    checked = run_suite(rig)
    print(f"ok: {checked} shrine/curse 0x20 slot cases match game.exe")

    if args.mutation_check:
        for name in MUTATIONS:
            try:
                run_suite(rig, mutation=name)
            except AssertionError as exc:
                print(f"caught mutation {name}: {exc}")
            else:
                print(f"FAIL: mutation {name} was not caught", file=sys.stderr)
                return 1
        print(f"ok: {len(MUTATIONS)}/{len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())

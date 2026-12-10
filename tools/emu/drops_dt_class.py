# SPDX-License-Identifier: GPL-3.0-or-later
"""DT's start class dispatch against game.exe 1.14d (docs/research/re/drops.md,
"Past the ring and drop-count housekeeping...").

    .venv/bin/python drops_dt_class.py [--exe /path/to/Game.exe]

Native game.exe functions run for real:
- FUN_005a6df0: the ordinary branch (every gated BaseId but 0xd4 and 0x1b9)
  — the room walk, its four gates (type, corpse mode, distance, line of
  sight) and the damage-record fields are all real code.
- FUN_005a6eb0: the siege-beast branch (BaseId 0x1b9) — the resolved
  unit's class bound check, its position read, and the free-spot /
  alignment gates are all real code.
- FUN_005a6ff0 (DT's start itself, already verified/ported in ai.cpp): run
  for the dispatch-only cases, to confirm it reaches FUN_005a6eb0 for
  BaseId 0x1b9 and FUN_005a6df0 for every other gated BaseId but 0xd4
  (0xd4's own inline branch isn't exercised here).

Hooked (named leaves, logged where the claim cares what ran and with what
arguments):
- FUN_005a6df0: FUN_00620bb0 (room, one stack arg, ret 4),
  FUN_006416d0 (distance), FUN_00622b50 (line of sight), FUN_00625480
  (stat), FUN_00639df0 (state), FUN_0057c1e0 / FUN_0057c6c0 / FUN_0057cee0
  (the damage pipeline, the terminal leaves whose call means "hit")
- FUN_005a6eb0: FUN_00552fd0 (unit resolve), FUN_00620510, FUN_00620bb0,
  FUN_0064e7b0 (free spot), FUN_006259b0 (alignment), FUN_005dead0 (the
  mode request, the terminal leaf whose arguments are checked),
  FUN_00540e60 (success), FUN_0057ccb0 (the kill-again fallback)
- The dispatch-only cases additionally hook FUN_00553570, FUN_005a6520,
  FUN_005a6830, FUN_00547e50, FUN_0061afa0 (DT's start's own
  housekeeping, unrelated to this claim) and FUN_005a6eb0 / FUN_005a6df0
  themselves (to see which one DT's start calls).

No d2d counterpart (Act 5 siege content and the ordinary hit are both
unported), so this checks the reading against game.exe only.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUN_DF0, FUN_EB0, FUN_FF0 = 0x5A6DF0, 0x5A6EB0, 0x5A6FF0
MONSTATS_STRIDE, MONSTATS_COUNT = 0x1A8, 0x400
BASE_ID_SIEGE_BEAST = 0x1B9
MODE_CORPSE = 0x11
HIT_LEAVES = ("c1e0", "c6c0", "cee0")


class Harness:
    """One game.exe process; its MonStats array and hooks are shared across cases."""

    def __init__(self, exe=None):
        e = self.e = emu.Emu(exe)
        self.game = e.alloc(0x100)             # the "wrapper"/game pointer (EBX / ECX)
        self.tables = e.alloc(0xB00)
        self.monstats = e.alloc(MONSTATS_STRIDE * MONSTATS_COUNT)
        e.w32(0x744304, self.tables)
        e.w32(self.tables + 0xA78, self.monstats)
        e.w32(self.tables + 0xA80, MONSTATS_COUNT)
        self.log = []
        self.room = e.alloc(0x100)
        self._install_hooks()

    def monstats_row(self, cls):
        return self.monstats + cls * MONSTATS_STRIDE

    def make_unit(self, utype=1, cls=0, mode=0, path=0):
        e = self.e
        u = e.alloc(0x100)
        e.w32(u, utype)
        e.w32(u + 4, cls)
        e.w32(u + 0x10, mode)
        e.w32(u + 0x2C, path)
        return u

    def make_path(self, x, y):
        e = self.e
        p = e.alloc(0x40)
        e.w32(p + 0xC, x)
        e.w32(p + 0x10, y)
        return p

    # ---- hooks shared by both functions and the dispatch cases ----------
    def _install_hooks(self):
        e, log = self.e, self.log

        def ecx():
            return e.mu.reg_read(emu.UC_X86_REG_ECX)

        def edx():
            return e.mu.reg_read(emu.UC_X86_REG_EDX)

        # FUN_00620bb0(unit): one stack arg, ret 4 (drops.md "passes it as
        # the stack argument", "FUN_00620bb0's ret 4").
        e.hook(0x620BB0, lambda h: self.room, 1)
        e.hook(0x6416D0, lambda h: log.append(("dist", h.arg(0), h.arg(1))) or self.dist, 2)
        e.hook(0x622B50, lambda h: log.append(("los", h.arg(0), h.arg(1), h.arg(2))) or self.blocked, 3)
        e.hook(0x625480, lambda h: log.append(("stat", h.arg(0), h.arg(1), h.arg(2))) or self.life, 3)
        e.hook(0x639DF0, lambda h: log.append(("state", h.arg(0), h.arg(1))) or self.has_state, 2)
        e.hook(0x57C1E0, lambda h: log.append(("c1e0", ecx(), edx(), h.arg(0))) or 0, 2)
        e.hook(0x57C6C0, lambda h: log.append(("c6c0", ecx(), edx(), h.arg(0), h.arg(1))) or 0, 3)
        e.hook(0x57CEE0, lambda h: log.append(("cee0", ecx(), edx(), h.arg(0))) or 0, 2)

        e.hook(0x552FD0, lambda h: log.append(("resolve", ecx(), edx())) or self.resolved, 0)
        e.hook(0x620510, lambda h: log.append(("size", ecx(), edx(), h.arg(0), h.arg(1), h.arg(2))) or 5, 4)
        e.hook(0x64E7B0, lambda h: log.append(("spot", h.arg(0), h.arg(1), h.arg(2))) or self.spot_found, 3)
        e.hook(0x6259B0, lambda h: log.append(("align", h.arg(0))) or self.align, 1)
        e.hook(0x5DEAD0, lambda h: log.append(
            ("dead0", ecx(), edx(), h.arg(0), h.arg(1), h.arg(2), h.arg(3), h.arg(4))) or self.mode_req, 5)
        e.hook(0x540E60, lambda h: log.append(("event", h.arg(0), h.arg(1))) or 0, 2)
        e.hook(0x57CCB0, lambda h: log.append(("kill_again", ecx(), edx(), h.arg(0), h.arg(1))) or 0, 2)

        # DT's start's own housekeeping, not this claim.
        for addr, nstack in ((0x553570, 1), (0x5A6520, 1), (0x5A6830, 1), (0x547E50, 0), (0x61AFA0, 1)):
            e.hook(addr, lambda h: 0, nstack)

    def run_df0(self, *, candidate_mode=0, dist=0, blocked=0, life=256, has_state=0):
        e = self.e
        self.log.clear()
        self.dist, self.blocked, self.life, self.has_state = dist, blocked, life, has_state
        dying = self.make_unit(utype=1)
        candidate = self.make_unit(utype=0, mode=candidate_mode)
        e.w32(self.room + 0x74, candidate)
        e.w32(candidate + 0xE8, 0)
        e.call(FUN_DF0, regs={"ebx": self.game, "edi": dying}, limit=200000)
        return self.log

    def run_eb0(self, *, resolved_class=7, sk1mode=9, skill1=200, align=0, spot_found=1,
                mode_req=1, resolved=None):
        e = self.e
        self.log.clear()
        self.align, self.spot_found, self.mode_req = align, spot_found, mode_req
        path = self.make_path(12, 34)
        self.resolved = resolved if resolved is not None else self.make_unit(utype=2, cls=resolved_class, path=path)
        row = self.monstats_row(resolved_class)
        e.mu.mem_write(row + 0x180, bytes([sk1mode]))
        e.mu.mem_write(row + 0x170, skill1.to_bytes(2, "little", signed=True))
        dying = self.make_unit(utype=1)
        e.call(FUN_EB0, self.game, dying, limit=200000)
        return self.log

    def run_dispatch(self, base_id, dying_class=50):
        """dying_class locates the dying unit's MonStats row; base_id is that row's
        own +2 field (signed short) — DT's start dispatches on the row's BaseId, not
        on the dying unit's class index itself."""
        e = self.e
        self.log.clear()
        self.dist = self.blocked = self.has_state = self.life = self.align = 0
        self.spot_found = self.mode_req = 1
        self.resolved = 0
        wrapper = e.alloc(0x40)
        dying = self.make_unit(utype=1, cls=dying_class)
        e.w32(wrapper + 4, dying)
        row = self.monstats_row(dying_class)
        e.mu.mem_write(row + 0xE, bytes([0x10]))         # the +0xe gate, 0x6ce278's bit
        e.mu.mem_write(row + 2, base_id.to_bytes(2, "little", signed=True))
        e.hook(FUN_EB0, lambda h: self.log.append("eb0") or 1, 0)
        e.hook(FUN_DF0, lambda h: self.log.append("df0") or 1, 0)
        e.call(FUN_FF0, ecx=self.game, edx=wrapper, limit=200000)
        return self.log


def check_df0(exe):
    """FUN_005a6df0's four gates and the damage pipeline it feeds when they pass."""
    h = Harness(exe)

    log = h.run_df0(candidate_mode=0, dist=2, blocked=0)
    if [e[0] for e in log if e[0] in HIT_LEAVES] != list(HIT_LEAVES):
        raise AssertionError(f"near, clear, alive: expected a hit through all three leaves, got {log}")

    log = h.run_df0(candidate_mode=0, dist=3, blocked=0)
    if any(e[0] in HIT_LEAVES for e in log):
        raise AssertionError(f"distance 3 (beyond 2) must not hit: {log}")

    log = h.run_df0(candidate_mode=0, dist=2, blocked=1)
    if any(e[0] in HIT_LEAVES for e in log):
        raise AssertionError(f"a blocked line of sight must not hit: {log}")

    log = h.run_df0(candidate_mode=MODE_CORPSE, dist=2, blocked=0)
    if any(e[0] in HIT_LEAVES for e in log):
        raise AssertionError(f"a corpse (mode 0x11) must not hit: {log}")

    log = h.run_df0(candidate_mode=0, dist=2, blocked=0, has_state=1)
    stat_calls = [e for e in log if e[0] == "stat"]
    if len(stat_calls) != 1 or stat_calls[0][2:] != (6, 0):
        raise AssertionError(f"the hit's stat read must ask for stat 6: {log}")
    return 5


def check_eb0_siege_beast(exe):
    """FUN_005a6eb0's free-spot/alignment gates and the mode request they feed."""
    h = Harness(exe)

    log = h.run_eb0(resolved_class=7, sk1mode=14, skill1=164, align=0, spot_found=1, mode_req=1)
    dead0 = [e for e in log if e[0] == "dead0"]
    if len(dead0) != 1 or dead0[0][1] != h.game or dead0[0][3:5] != (14, 164):
        raise AssertionError(f"aligned, spot found: expected one FUN_005dead0 call with the "
                              f"resolved unit's Sk1mode/Skill1, got {log}")
    if not any(e[0] == "event" for e in log):
        raise AssertionError(f"a successful mode request must clear AI event 2: {log}")
    if any(e[0] == "kill_again" for e in log):
        raise AssertionError(f"a successful mode request must not fall back to the kill handler: {log}")

    log = h.run_eb0(align=1, spot_found=1, mode_req=1)
    if any(e[0] == "dead0" for e in log) or not any(e[0] == "kill_again" for e in log):
        raise AssertionError(f"a changed alignment must skip the mode request and fall back: {log}")

    log = h.run_eb0(align=0, spot_found=0, mode_req=1)
    if any(e[0] == "dead0" for e in log) or not any(e[0] == "kill_again" for e in log):
        raise AssertionError(f"no free spot must skip the mode request and fall back: {log}")

    log = h.run_eb0(resolved=0)
    if any(e[0] in ("dead0", "kill_again") for e in log):
        raise AssertionError(f"no resolved unit must do nothing: {log}")

    log = h.run_eb0(align=0, spot_found=1, mode_req=0)
    if not any(e[0] == "kill_again" for e in log):
        raise AssertionError(f"a refused mode request must fall back to the kill handler: {log}")
    return 5


def check_dispatch(exe):
    """DT's start calls FUN_005a6eb0 for BaseId 0x1b9, FUN_005a6df0 for every
    other gated BaseId tried here (0xd4's own inline branch isn't tested)."""
    h = Harness(exe)
    for base_id, want in ((BASE_ID_SIEGE_BEAST, "eb0"), (5, "df0"), (0x19A, "df0")):
        log = h.run_dispatch(base_id)
        if log != [want]:
            raise AssertionError(f"BaseId 0x{base_id:x}: expected [{want!r}], got {log}")
    return 3


def run(exe):
    return check_df0(exe) + check_eb0_siege_beast(exe) + check_dispatch(exe)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path(os.environ.get("D2_MPQ_DIR", ".")) / "bin" / "Game.exe")
    args = parser.parse_args()
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires the repo's reference game.exe 1.14d")
    print(f"ok: {run(str(args.exe))} DT's-start class-dispatch cases "
          f"(FUN_005a6ff0, FUN_005a6eb0, FUN_005a6df0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

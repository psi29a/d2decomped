#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Weather cycle, wind, drops, splashes, bubbles, RGB and trig against game.exe 1.14d.

    uv run python weather_cycle.py --exe /path/to/Game.exe --mutation-check
    uv run python weather_cycle.py --exe /path/to/Game.exe gen 3000 1 > /tmp/weather.txt
    uv run python weather_cycle.py --exe /path/to/Game.exe game /tmp/weather.txt | tr -d '\\r' > /tmp/weather_game.txt
    uv run python weather_cycle.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/weather_cycle_cases.inc

Run unhooked (with the CRT heap initialised for the real D2Pool allocator,
no MPQ files required): fog_cos (0x0040b330), fog_sin (0x0040b350), rand_range
(0x00472280), pools (0x00472320), full (0x00472400), lightning_disable
(0x00472590), winds (0x00472610), decide (0x004726f0), join (0x00472890),
reassign (0x00472c20), set_off (0x00472c50), rain_splash_tick (0x00472c80),
mud_bubble_tick (0x00472d10), splash_spawn (0x00472da0), bubble_spawn
(0x00472ec0), rain_rgb_sw (0x00472fb0), drop (0x00473090),
fall (0x004732c0), spawn_and_wind (0x004737b0), enter (0x00473d00),
cycle (0x00473e50), tick (0x00473f50), plus the pool routines
0x006bca10, 0x006bcac0, 0x006bcb40, 0x006bccc0, 0x006bccd0.
"""
# gaps-runs: 0x40b330 0x40b350 0x472280 0x472320 0x472400 0x472590 0x472610
# gaps-runs: 0x4726f0 0x472890 0x472c20 0x472c50 0x472c80 0x472d10 0x472da0
# gaps-runs: 0x472ec0 0x472fb0 0x473090 0x4732c0 0x4737b0 0x473d00 0x473e50
# gaps-runs: 0x473f50 0x6bca10 0x6bcac0 0x6bcb40 0x6bccc0 0x6bccd0
import random
import struct
import sys

import emu

POOL_DROPS = 0x7A8A04
POOL_SPLASHES = 0x7A89FC
POOL_BUBBLES = 0x7A8A00
G_TARGET = 0x7A89C0
G_DENSITY = 0x7A89E0
G_VOLUME = 0x7A89A0
G_WIND = 0x7A89C4
G_WIND_TO = 0x7A89F8
G_WIND_LEFT = 0x7A89E4
G_WIND_LOW = 0x7A89D8
G_WIND_SPAN = 0x7A8998
G_SNOW = 0x7A8A14
G_BIG = 0x7A8A18
G_HELD = 0x7A8A1C
G_SWAY = 0x7A8A34
G_STATE = 0x7A8A24
G_LENGTH = 0x7A8A38
G_LEFT = 0x7A8A3C
G_CLOCK = 0x7A8A0C
G_LIGHTNING = 0x7A8A08
G_FLASH = 0x7A89E8
G_SECOND = 0x7A896C
G_HEARD = 0x712B4C
G_STRIKE_LEFT = 0x7A8968
G_BASE = 0x7A8970
G_SPREAD = 0x7A8958
G_INIT = 0x7A8A30
G_PREV_RAIN = 0x7A8A44
G_PREV_MUD = 0x7A8A40
G_SCREEN_W = 0x71146C
G_SCREEN_H = 0x711470
G_SHIFT_X = 0x7A0678
G_SHIFT_Y = 0x7A067C
G_DUNGEON = 0x7A0634
G_SPLASH_FRAMES = 0x7A89C8
G_BUBBLE_FRAMES = 0x7A892C
G_SNOW_PAL = 0x7A898C
G_RAIN_DAY = 0x7A8980
G_RAIN_DUSK = 0x7A894C
G_RAIN_NIGHT = 0x7A89A4
G_FREEZE = 0x7A8A20

LEVELS = (1, 2, 40, 75, 103, 109, 110, 111, 112, 113, 117, 120, 121, 122)

MUTANTS = {
    "cos offset +128": (0x40B336, b"\x05\x80\x00\x00\x00", b"\x05\x81\x00\x00\x00"),
    "sin mask 0x1ff": (0x40B356, b"\x25\xff\x01\x00\x00", b"\x25\xff\x00\x00\x00"),
    "full 109 wind_low": (0x472432, b"\xb8\x2a\x00\x00\x00", b"\xb8\x2b\x00\x00\x00"),
    "full 117 wind_low": (0x472472, b"\xc7\x05\xd8\x89\x7a\x00\xaa\x00\x00\x00", b"\xc7\x05\xd8\x89\x7a\x00\xab\x00\x00\x00"),
    "full 120 density 256": (0x4724C4, b"\xb8\x00\x01\x00\x00", b"\xb8\xff\x00\x00\x00"),
    "winds base 0x7d": (0x47264D, b"\x83\xc0\x7d", b"\x83\xc0\x7e"),
    "winds angle base 0x5c": (0x4726AD, b"\x83\xc1\x5c", b"\x83\xc1\x5d"),
    "decide act 4": (0x472723, b"\x3c\x04", b"\x3c\x03"),
    "decide bar 25": (0x4727B3, b"\xbf\x19\x00\x00\x00", b"\xbf\x1a\x00\x00\x00"),
    "join base 0xfa": (0x4728BD, b"\xbb\xfa\x00\x00\x00", b"\xbb\xfb\x00\x00\x00"),
    "join act2 triple": (0x4728ED, b"\x3c\x02", b"\x3c\x01"),
    "join act4 triple": (0x472904, b"\x3c\x04", b"\x3c\x03"),
    "set_off flash 1": (0x472C59, b"\xb8\x01\x00\x00\x00", b"\xb8\x02\x00\x00\x00"),
    "rgb dusk base 45": (0x472980, b"\xb8\x2d\x00\x00\x00", b"\xb8\x2e\x00\x00\x00"),
    "rgb snow base 120": (0x4729C9, b"\x80\xc2\x78", b"\x80\xc2\x79"),
    "flake night shift 2": (0x473050, b"\xc1\xf8\x02", b"\xc1\xf8\x01"),
    "drop bottom span -0x57": (0x4730E6, b"\x83\xc1\xa9", b"\x83\xc1\xa8"),
    "drop snow speed base 8": (0x47318E, b"\xba\x08\x00\x00\x00", b"\xba\x09\x00\x00\x00"),
    "drop rain len base 4": (0x473283, b"\xb9\x04\x00\x00\x00", b"\xb9\x05\x00\x00\x00"),
    "drop rain speed base 15": (0x473292, b"\xba\x0f\x00\x00\x00", b"\xba\x10\x00\x00\x00"),
    "splash wait reset 2": (0x472CD5, b"\xc7\x46\x14\x02\x00\x00\x00", b"\xc7\x46\x14\x03\x00\x00\x00"),
    "bubble wait reset 2": (0x472D65, b"\xc7\x46\x14\x02\x00\x00\x00", b"\xc7\x46\x14\x03\x00\x00\x00"),
    "enter rising base 0x20": (0x473D80, b"\xba\x20\x00\x00\x00", b"\xba\x21\x00\x00\x00"),
    "cycle state wrap 4": (0x473EBE, b"\x83\xfe\x04", b"\x83\xfe\x03"),
    "reassign clears bubbles": (0x472C2E, b"\x8b\x0d\x00\x8a\x7a\x00", b"\x8b\x0d\x04\x8a\x7a\x00"),
    "tick fall empty gate": (0x474041, b"\x74\x09", b"\x90\x90"),
    "spawn wind step 2": (0x4737F7, b"\x83\xc0\x02", b"\x83\xc0\x03"),
    "spawn wind snow base 0xfa": (0x473869, b"\x81\xc1\xfa\x00\x00\x00", b"\x81\xc1\xfb\x00\x00\x00"),
}


def s32(v):
    """Interpret unsigned 32-bit value as signed int32."""
    return v - 0x100000000 if v & 0x80000000 else v


def u32(v):
    """Wrap integer to unsigned 32-bit."""
    return v & 0xFFFFFFFF


def gen(count, seed):
    """Generate weather cases across all sub-operations."""
    rng = random.Random(seed)
    kinds = ("trig", "rgb", "join", "decide", "reassign", "set_off", "enter", "full", "drop", "splash", "tick")
    for idx in range(count):
        if idx == 0:
            yield "decide 0 0 0 0 2 110 4 0 3 666"
            continue
        if idx == 1:
            yield "decide 1 0 0 0 2 110 4 0 103 666"
            continue
        if idx == 2:
            yield "tick 500 120 4 0 0 800 600 0 0 12345 666"
            continue
        if idx == 3:
            yield "tick 500 1 0 0 0 800 600 0 0 12345 666"
            continue
        if idx < 18:
            kind = kinds[idx % len(kinds)]
        else:
            kind = rng.choice(kinds)
        sl = rng.randrange(1, 1 << 31)
        sh = rng.choice((666, rng.randrange(1, 1 << 16)))
        level = rng.choice(LEVELS)
        act = 4 if level >= 109 else 0 if level < 40 else 1 if level < 75 else 2 if level < 103 else 3
        if kind == "trig":
            angle = rng.randint(-600, 1200)
            yield f"trig {angle}"
        elif kind == "rgb":
            day_kind = rng.randrange(4)
            size = rng.randrange(8)
            yield f"rgb {day_kind} {size}"
        elif kind == "join":
            yield f"join {sl} {sh} {level} {act}"
        elif kind == "decide":
            is_snow = rng.randrange(2)
            big = rng.randrange(2)
            held = rng.randrange(2)
            ltng = rng.randrange(2)
            drops = rng.randrange(4)
            forced = rng.randrange(2)
            yield f"decide {is_snow} {big} {held} {ltng} {drops} {level} {act} {forced} {sl} {sh}"
        elif kind == "reassign":
            is_snow = rng.randrange(2)
            drops = rng.randrange(4)
            splashes = rng.randrange(4)
            bubbles = rng.randrange(4)
            yield f"reassign {is_snow} {drops} {splashes} {bubbles} {level} {act} {sl} {sh}"
        elif kind == "set_off":
            yield f"set_off {rng.randrange(2)} {rng.randrange(3)} {rng.randrange(2)} {rng.randrange(2)}"
        elif kind == "enter":
            held = rng.randrange(2)
            init_state = rng.randrange(4)
            init_density = rng.choice((0, 40, 120))
            init_target = rng.choice((32, 100, 200))
            ltng = rng.randrange(2)
            is_snow = rng.randrange(2)
            next_state = rng.randrange(4)
            yield f"enter {held} {init_state} {init_density} {init_target} {ltng} {is_snow} {next_state} {level} {act} {sl} {sh}"
        elif kind == "full":
            is_snow = rng.randrange(2)
            init_target = rng.choice((32, 80, 180))
            ltng = rng.randrange(2)
            yield f"full {is_snow} {init_target} {ltng} {level} {sl} {sh}"
        elif kind == "drop":
            is_snow = rng.randrange(2)
            big = rng.randrange(2)
            width = rng.choice((640, 800, 1024))
            height = rng.choice((480, 600, 768))
            day_type = rng.randrange(4)
            yield f"drop {is_snow} {big} {width} {height} {day_type} {sl} {sh}"
        elif kind == "splash":
            is_bubble = rng.randrange(2)
            sx = rng.randint(-10, 10)
            sy = rng.randint(-10, 10)
            steps = rng.randrange(1, 18)
            yield f"splash {is_bubble} {sx} {sy} {steps} {sl} {sh}"
        else:
            n_ticks = rng.choice((1, 2, 5, 12, 30, 80, 160))
            mud = rng.randrange(2)
            day_type = rng.randrange(4)
            width = rng.choice((640, 800))
            height = rng.choice((480, 600))
            sx = rng.randint(-12, 12)
            sy = rng.randint(-12, 12)
            yield f"tick {n_ticks} {level} {act} {mud} {day_type} {width} {height} {sx} {sy} {sl} {sh}"


class Harness:
    """Emulator harness running stock game.exe weather routines unhooked."""

    def __init__(self, exe=None, mutant=None):
        """Initialise CRT heap, real weather D2Pools, and non-weather engine hooks."""
        e = self.e = emu.Emu(exe=exe)
        if mutant:
            addr, old, new = mutant
            if e.read(addr, len(old)) != old:
                raise SystemExit(f"{addr:#x}: not the bytes expected")
            e.mu.mem_write(addr, new)
            e.mu.ctl_remove_cache(addr, addr + len(new))

        # Initialise only the CRT heap (no MPQs needed) and create the three real weather pools.
        e.hook(0x681B00, lambda em: (em.w32(em.arg(0), 2), 0)[1], 0)
        e.hook(0x681BAF, lambda em: (em.w32(em.arg(0), 6), 0)[1], 0)
        e.call(0x68C7D1, 1)
        e.call(0x472320)

        self.player = e.alloc(0x100)
        self.room = e.alloc(0x80)
        self.level_id = 1
        self.act_id = 0
        self.mud = 0
        self.day_type = 0
        self.clock = 0
        self.palette_calls = []
        self.out_alpha = e.alloc(4)
        self.out_col = e.alloc(4)
        self.out_f32 = e.alloc(4)
        self.rng_buf = e.alloc(8)
        self.dummy_cel = e.alloc(16)
        e.w32(self.dummy_cel, 6)
        # x86 trampoline: call [eax]; fstp dword ptr [out_f32]; ret (reads x87 ST0 as exact float32 bits).
        self.f32_stub = e.alloc(32)
        e.mu.mem_write(
            self.f32_stub,
            b"\xff\x74\x24\x04\xff\xd0\xd9\x1d" + struct.pack("<I", self.out_f32) + b"\xc3",
        )

        e.w32(G_DUNGEON, 0x1000)
        e.mu.mem_write(G_SPLASH_FRAMES, struct.pack("<4I", 1, 1, 6, 6))
        e.mu.mem_write(G_BUBBLE_FRAMES, struct.pack("<4I", 1, 1, 8, 1))
        e.w32(G_FREEZE, 0)

        e.hook(0x463DD0, lambda _em: self.player, 0)
        e.hook(0x463DE0, lambda _em: self.player, 0)
        e.hook(0x4646A0, lambda _em: self.room, 0)
        e.hook(0x620BB0, lambda _em: self.room, 1)
        e.hook(0x61A1B0, lambda _em: self.level_id, 1)
        e.hook(0x6427F0, lambda _em: self.act_id, 1)
        e.hook(0x61DBA0, lambda _em: 1, 1)       # level has rain
        e.hook(0x61DC20, lambda _em: self.mud, 1)
        e.hook(0x61C100, lambda _em: self.day_type, 2)
        e.hook(0x4F5140, lambda _em: 1, 0)       # software mode (for 0x472fb0 flake_tone)
        e.hook(0x4F51D0, lambda _em: 0, 0)       # screen scroll enabled
        e.hook(0x44DB00, lambda _em: self.clock, 0)

        # Palette/sprite sinks called only by join (0x472890).
        def pal_hook(em):
            self.palette_calls.append((em.arg(0) & 0xFF, em.arg(1) & 0xFF, em.arg(2) & 0xFF))
            return 0

        e.hook(0x4FB180, pal_hook, 3)
        e.hook(0x478950, lambda _em: self.dummy_cel, 1)
        e.hook(0x6019F0, lambda _em: 6, 1)
        sprintf_slot = e.alloc(8)
        e.w32(0x6CC468, sprintf_slot)
        e.hook(sprintf_slot, lambda _em: 0, 0)

    def reset_weather(self):
        """Clear pools and weather globals to a clean baseline."""
        e = self.e
        for pool in (POOL_DROPS, POOL_SPLASHES, POOL_BUBBLES):
            e.call(0x6BCAC0, ecx=e.r32(pool))
        for addr in (
            G_TARGET, G_DENSITY, G_VOLUME, G_SNOW, G_BIG, G_HELD, G_SWAY,
            G_STATE, G_LEFT, G_CLOCK, G_LIGHTNING, G_FLASH, G_SECOND, G_HEARD,
            G_PREV_RAIN, G_PREV_MUD, G_FREEZE,
        ):
            e.w32(addr, 0)
        e.w32(G_INIT, 1)
        e.w32(G_LENGTH, 1)
        e.w32(G_WIND, 0x7F)
        e.w32(G_WIND_TO, 0x7F)
        e.w32(G_WIND_LEFT, 0x138)
        e.w32(G_STRIKE_LEFT, 0x4E2)
        e.w32(G_WIND_LOW, 0x2A)
        e.w32(G_WIND_SPAN, 0xAA)
        e.mu.mem_write(G_BASE, struct.pack("<4I", 7500, 250, 3000, 125))
        e.mu.mem_write(G_SPREAD, struct.pack("<4I", 7500, 250, 3000, 50))
        e.mu.mem_write(G_SPLASH_FRAMES, struct.pack("<4I", 1, 1, 6, 6))
        e.mu.mem_write(G_BUBBLE_FRAMES, struct.pack("<4I", 1, 1, 8, 1))
        e.w32(G_SHIFT_X, 0)
        e.w32(G_SHIFT_Y, 0)
        e.w32(G_SCREEN_W, 800)
        e.w32(G_SCREEN_H, 600)
        self.clock = 0
        self.palette_calls.clear()

    def set_seed(self, sl, sh):
        """Write player seed via the named unit view."""
        u = self.e.view("unit", self.player)
        u.seed_low = u32(sl)
        u.seed_high = u32(sh)

    def get_seed(self):
        """Read player seed via the named unit view."""
        u = self.e.view("unit", self.player)
        return u.seed_low, u.seed_high

    def pool_count(self, pool_ptr_addr):
        """Read active item count from a D2Pool pointer global."""
        return self.e.r32(self.e.r32(pool_ptr_addr) + 0x114)

    def alloc_dummy_entries(self, pool_ptr_addr, count):
        """Allocate `count` slots in a real D2Pool for clear-on-change checks."""
        for _ in range(count):
            self.e.call(0x6BCB40, ecx=self.e.r32(pool_ptr_addr))

    def run(self, case):
        """Run one weather case line and return game.exe's output string."""
        e = self.e
        parts = case.split()
        kind = parts[0]
        vals = list(map(int, parts[1:]))
        self.reset_weather()

        if kind == "trig":
            angle = vals[0]
            e.call(self.f32_stub, angle, regs={"eax": 0x40B350}, require_return=True)
            sin_bits = e.r32(self.out_f32)
            e.call(self.f32_stub, angle, regs={"eax": 0x40B330}, require_return=True)
            cos_bits = e.r32(self.out_f32)
            return f"{sin_bits} {cos_bits}"

        if kind == "rgb":
            day_kind, size = vals
            self.level_id = 1
            self.act_id = 0
            e.call(0x472890, ecx=1, require_return=True)
            # First 5*12 calls: day, dusk, night, snow, sw_snow per tone 0..11.
            day_rgbs = [self.palette_calls[5 * t + 0] for t in range(12)]
            dusk_rgbs = [self.palette_calls[5 * t + 1] for t in range(12)]
            night_rgbs = [self.palette_calls[5 * t + 2] for t in range(12)]
            snow_rgbs = [self.palette_calls[5 * t + 3] for t in range(12)]
            e.mu.mem_write(G_SNOW_PAL, bytes(range(12)))
            self.day_type = day_kind
            e.w32(self.out_col, 0)
            e.call(0x472FB0, self.out_col, regs={"eax": self.out_alpha, "edi": size}, require_return=True)
            tone = e.read(self.out_col, 1)[0]
            # Pick RGB sample for requested day_kind (0 day, 1/3 dusk, 2 night) at clamped tone.
            palette = day_rgbs if day_kind == 0 else night_rgbs if day_kind == 2 else dusk_rgbs
            rr, rg, rb = palette[tone]
            sr, sg, sb = snow_rgbs[tone]
            return f"{tone} {rr} {rg} {rb} {sr} {sg} {sb}"

        if kind == "join":
            sl, sh, level, act = vals
            self.level_id = level
            self.act_id = act
            self.set_seed(sl, sh)
            e.call(0x472890, ecx=level, require_return=True)
            full_base = e.r32(G_BASE + 8)
            rsl, rsh = self.get_seed()
            return " ".join(map(str, (
                full_base, e.r32(G_SNOW), e.r32(G_BIG), e.r32(G_HELD),
                e.r32(G_STATE), e.r32(G_DENSITY), e.r32(G_TARGET),
                e.r32(G_WIND), e.r32(G_WIND_TO), e.r32(G_WIND_LEFT),
                e.r32(G_STRIKE_LEFT), e.r32(G_WIND_LOW), e.r32(G_WIND_SPAN),
                rsl, rsh,
            )))

        if kind == "decide":
            is_snow, big, held, ltng, drops, level, act, forced, sl, sh = vals
            e.w32(G_SNOW, is_snow)
            e.w32(G_BIG, big)
            e.w32(G_HELD, held)
            e.w32(G_LIGHTNING, ltng)
            self.alloc_dummy_entries(POOL_DROPS, drops)
            self.level_id = level
            self.act_id = act
            self.set_seed(sl, sh)
            e.call(0x4726F0, forced, require_return=True)
            rsl, rsh = self.get_seed()
            return " ".join(map(str, (
                e.r32(G_SNOW), e.r32(G_BIG), e.r32(G_HELD), e.r32(G_STATE),
                e.r32(G_DENSITY), e.r32(G_TARGET), e.r32(G_WIND), e.r32(G_WIND_TO),
                e.r32(G_WIND_LEFT), e.r32(G_STRIKE_LEFT), e.r32(G_WIND_LOW),
                e.r32(G_WIND_SPAN), e.r32(G_LIGHTNING), self.pool_count(POOL_DROPS),
                rsl, rsh,
            )))

        if kind == "reassign":
            is_snow, drops, splashes, bubbles, level, act, sl, sh = vals
            e.w32(G_SNOW, is_snow)
            self.alloc_dummy_entries(POOL_DROPS, drops)
            self.alloc_dummy_entries(POOL_SPLASHES, splashes)
            self.alloc_dummy_entries(POOL_BUBBLES, bubbles)
            self.level_id = level
            self.act_id = act
            self.set_seed(sl, sh)
            e.call(0x472C20, ecx=level, require_return=True)
            rsl, rsh = self.get_seed()
            return " ".join(map(str, (
                e.r32(G_SNOW), e.r32(G_BIG), e.r32(G_HELD), e.r32(G_STATE),
                e.r32(G_DENSITY), e.r32(G_TARGET), e.r32(G_WIND), e.r32(G_WIND_TO),
                self.pool_count(POOL_DROPS), self.pool_count(POOL_SPLASHES),
                self.pool_count(POOL_BUBBLES), rsl, rsh,
            )))

        if kind == "set_off":
            ltng, flash, second, heard = vals
            e.w32(G_LIGHTNING, ltng)
            e.w32(G_FLASH, flash)
            e.w32(G_SECOND, second)
            e.w32(G_HEARD, heard)
            e.call(0x472C50, ecx=0, require_return=True)
            return " ".join(map(str, (
                e.r32(G_LIGHTNING), e.r32(G_FLASH), e.r32(G_SECOND), e.r32(G_HEARD),
            )))

        if kind == "enter":
            held, init_state, init_density, init_target, ltng, is_snow, next_state, level, act, sl, sh = vals
            e.w32(G_HELD, held)
            e.w32(G_STATE, init_state)
            e.w32(G_DENSITY, init_density)
            e.w32(G_TARGET, init_target)
            e.w32(G_LIGHTNING, ltng)
            e.w32(G_SNOW, is_snow)
            self.level_id = level
            self.act_id = act
            self.set_seed(sl, sh)
            e.call(0x473D00, ecx=next_state, require_return=True)
            rsl, rsh = self.get_seed()
            return " ".join(map(str, (
                e.r32(G_STATE), e.r32(G_DENSITY), e.r32(G_TARGET), e.r32(G_SNOW),
                e.r32(G_HELD), e.r32(G_WIND), e.r32(G_WIND_TO), e.r32(G_WIND_LOW),
                e.r32(G_WIND_SPAN), e.r32(G_LIGHTNING), rsl, rsh,
            )))

        if kind == "full":
            is_snow, init_target, ltng, level, sl, sh = vals
            e.w32(G_SNOW, is_snow)
            e.w32(G_TARGET, init_target)
            e.w32(G_LIGHTNING, ltng)
            self.level_id = level
            self.set_seed(sl, sh)
            e.call(0x472400, require_return=True)
            rsl, rsh = self.get_seed()
            return " ".join(map(str, (
                e.r32(G_DENSITY), e.r32(G_TARGET), e.r32(G_WIND), e.r32(G_WIND_TO),
                e.r32(G_WIND_LOW), e.r32(G_WIND_SPAN), e.r32(G_LIGHTNING), rsl, rsh,
            )))

        if kind == "drop":
            is_snow, big, width, height, day_type, sl, sh = vals
            e.w32(G_SNOW, is_snow)
            e.w32(G_BIG, big)
            e.w32(G_SCREEN_W, width)
            e.w32(G_SCREEN_H, height)
            self.day_type = day_type
            e.mu.mem_write(G_RAIN_DAY, bytes(range(12)))
            e.mu.mem_write(G_RAIN_DUSK, bytes(range(12)))
            e.mu.mem_write(G_RAIN_NIGHT, bytes(range(12)))
            e.mu.mem_write(G_SNOW_PAL, bytes(range(12)))
            e.w32(self.rng_buf, u32(sl))
            e.w32(self.rng_buf + 4, u32(sh))
            e.call(0x473090, regs={"eax": self.rng_buf}, require_return=True)
            pool = e.r32(POOL_DROPS)
            entry = e.r32(pool + 0x11C)
            rsl, rsh = e.r32(self.rng_buf), e.r32(self.rng_buf + 4)
            return " ".join(map(str, (
                s32(e.r32(entry + 0x04)), s32(e.r32(entry + 0x08)), s32(e.r32(entry + 0x0C)),
                s32(e.r32(entry + 0x10)), s32(e.r32(entry + 0x14)), s32(e.r32(entry + 0x18)),
                s32(e.r32(entry + 0x20)), e.read(entry + 0x24, 1)[0], rsl, rsh,
            )))

        if kind == "splash":
            is_bubble, sx, sy, steps, sl, sh = vals
            self.set_seed(sl, sh)
            e.w32(G_SHIFT_X, u32(sx))
            e.w32(G_SHIFT_Y, u32(sy))
            chance = e.call(0x472280, 1000, ecx=self.player + 0x20, edx=0, require_return=True)  # &unit.seed_low
            spawn_fn = 0x472EC0 if is_bubble else 0x472DA0
            tick_fn = 0x472D10 if is_bubble else 0x472C80
            pool_addr = POOL_BUBBLES if is_bubble else POOL_SPLASHES
            if (not is_bubble) or chance < 100:
                e.call(spawn_fn, ecx=100, edx=200, require_return=True)
            for _ in range(steps):
                e.call(tick_fn, require_return=True)
            count = self.pool_count(pool_addr)
            rsl, rsh = self.get_seed()
            if count == 0:
                return f"0 0 0 0 0 0 {rsl} {rsh}"
            entry = e.r32(e.r32(pool_addr) + 0x11C)
            return " ".join(map(str, (
                count, s32(e.r32(entry + 0x04)), s32(e.r32(entry + 0x08)),
                s32(e.r32(entry + 0x0C)), s32(e.r32(entry + 0x10)),
                s32(e.r32(entry + 0x14)), rsl, rsh,
            )))

        if kind == "tick":
            n_ticks, level, act, mud, day_type, width, height, sx, sy, sl, sh = vals
            self.level_id = level
            self.act_id = act
            self.mud = mud
            self.day_type = day_type
            e.w32(G_SCREEN_W, width)
            e.w32(G_SCREEN_H, height)
            e.w32(G_SHIFT_X, u32(sx))
            e.w32(G_SHIFT_Y, u32(sy))
            self.set_seed(sl, sh)
            e.call(0x472890, ecx=level, require_return=True)
            for _ in range(n_ticks):
                self.clock += 1
                e.call(0x473F50, require_return=True)
            rsl, rsh = self.get_seed()
            return " ".join(map(str, (
                e.r32(G_STATE), e.r32(G_LEFT), e.r32(G_LENGTH), e.r32(G_TARGET),
                e.r32(G_DENSITY), e.r32(G_VOLUME), e.r32(G_WIND), e.r32(G_WIND_TO),
                e.r32(G_WIND_LEFT), e.r32(G_STRIKE_LEFT), e.r32(G_FLASH), e.r32(G_SWAY),
                self.pool_count(POOL_DROPS), self.pool_count(POOL_SPLASHES),
                self.pool_count(POOL_BUBBLES), rsl, rsh,
            )))

        raise ValueError(f"unknown weather case kind: {kind}")


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    harness = Harness(exe, mutant)
    for case in cases:
        yield harness.run(case)


def main():
    """CLI: --mutation-check | gen N SEED | game CASES | inc N SEED, with --exe GAME."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        if at + 1 >= len(args):
            raise SystemExit("weather_cycle.py: --exe requires a path")
        exe = args[at + 1]
        del args[at : at + 2]
    if args == ["--mutation-check"]:
        cases = list(gen(2000, 5))
        base = list(answers(cases, exe))
        print(f"ok: {len(cases)} cases, {len(set(base))} different answers")
        for what, mutant in MUTANTS.items():
            wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base, strict=True))
            if not wrong:
                raise SystemExit(f"weather_cycle.py: mutant '{what}' was not caught")
            print(f"caught: {what}: {wrong} cases")
    elif len(args) == 3 and args[0] == "gen":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("weather_cycle.py: gen count must be positive")
        print("\n".join(gen(count, int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.strip() for line in file if line.strip()], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("weather_cycle.py: inc count must be positive")
        cases = list(gen(count, int(args[2])))
        rows = list(zip(cases, answers(cases, exe), strict=True))
        print(f"// tools/emu/weather_cycle.py inc {args[1]} {args[2]}: a case line, then game.exe's answer.")
        for case, answer in rows:
            print(f'    {{ "{case}", "{answer}" }},')
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

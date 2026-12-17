# FUN_005095d0 — `glide_tex_filter_state`

The texture-filter setter of glCore.cpp. video-drivers.md:341 describes the family
("four setters keep the last state and skip the call when it hasn't changed"); the
row at :343 names this one: filter state `DAT_0087efe0`, where 1 is
`grTexFilterMode(0, 0, 0)`, 2 is `(0, 1, 1)` and the same runs for TMU 1 when the
card has two or more. XrefsTo on 2026-12-17 lists nine callers in the glCore draw
band: FUN_0050a9a0, FUN_0050acc0 (glide_unit_cel_draw, at 0x50afa9),
FUN_0050b690, FUN_0050bc90, FUN_0050cd40, FUN_0050d410, FUN_0050d4c0,
FUN_0050d6a0 (glide_floor_tile, at 0x50d6f6) and FUN_0050e370.

    ECX           the new filter state; plain RET, no stack word
    DAT_0087efe0  the cached state; DAT_0087efb4 the TMU count from grGet(0x13)
    [0x87eafc]    the grTexFilterMode pointer (video-drivers.md:305), three words

The function loads the cached state, saves the caller's ESI and moves ECX into it.
An unset word (0) runs whatever the state is; a word equal to the new state skips
to the epilogue with nothing stored; otherwise state 1 issues `(0, 0, 0)` and
state 2 `(arg − 2, 1, 1)` — the pushed register is the state minus two, zero on
this path — each followed by the same call for TMU 1, `(1, 0, 0)` or `(1, 1, 1)`,
when `DAT_0087efb4` reads above 1 (signed). Any other state only stores. Both
exits pop ESI; the store sits after the calls on both real-state paths. The final
EAX is the cached word on the skip, the last grTexFilterMode answer on a call path
(nothing reloads it) and `arg − 2` on the store-only paths, where the compare chain
left that in EAX.

## The oracle

`tools/emu/glide_tex_filter_state.py` gives `[0x87eafc]` a fake Glide slot — the
pattern tools/emu/glide_unit_cel_draw.py uses for its pointers — scripts the state
word, the TMU count (including a negative value) and two distinct answers per
case, then calls with ECX the new state. The hook logs each call's three words and
answers them in order; the model computes the log, EAX (the last answer a call path
uses), the state word left behind, the TMU word untouched, ESI as sent and the ESP
after the plain `RET`. Six fixed cases cover the unchanged skip, both real states
with two or three TMUs, a single-TMU card, an unknown state stored over a set one
and the unset word with state zero; random padding brings the total to 60. Six
planted defects — the unchanged check lost, a zero state treated as unchanged, the
second call unconditional, the store dropped on store-only paths, state 2's first
word taken as arg − 1 and EAX answering the first call instead of the last — each
diverge on a fixed case; caught at the default count and at `--count 1`. No
counterpart in d2d: glCore's Glide layer is not ported.

# The screen-height getter less 0x31, `FUN_00454970`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x454970 0x454980` and `XrefsTo 0x454970` on 2026-12-22. The
oracle is `tools/emu/screen_height_minus_49.py`, a `_leaf_rig` run over the
nine code bytes with one seeded input word:

```sh
cd tools/emu && .venv/bin/python screen_height_minus_49.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00454970` | `screen_height_minus_49` | Nine bytes: reads the dword at 0x711470 (the screen height H) into EAX, subtracts 0x31 and returns; then a `cc` padding byte | no dedicated counterpart: the port subtracts inline (`kScreenHeight - 0x31`, apps/d2d/session/view.cpp:753) |

## The nine bytes

```
MOV EAX,[0x00711470]           ; a1 70 14 71 00
ADD EAX,-0x31                  ; 83 c0 cf
RET                            ; c3
```

then `cc`. No register but EAX is written and no stack word is read: the whole
function is the screen height less 0x31. The two data words beside each other
are the resolution pair the docs name — automap.md:74-75 sets a view box from
"`{W, H}`: `0x71146c`, `0x711470`", and cursor-units.md calls DAT_00711470 "the
screen height" (its :85 uses `H = DAT_00711470 − 0x30`). The H − 0x31 bound is
the message box's: chat-commands.md:61 describes a click lower than
`0x711470 - 0x31` (signed) as the one that shuts the box.

## Caller

XrefsTo on 2026-12-22 lists a single call site: `d2d_click_skill_send`
(`FUN_00461700`, per its names.tsv row) at `0x46170b`. There it compares the
answer against the value `FUN_00468740` returned into EDI (`CMP EDI,EAX` /
`JG 0x46178b`) before a skill click on a unit proceeds, so the bound gates how
low on screen a click may sit and still reach the skill path.

## The oracle

The `_leaf_rig` run seeds the one input word at 0x711470 and expects the model's
answer, `(H - 0x31)` modulo 2^32, with EAX as the only changed register, no
stores and a plain `RET`. The fixed edges put H at 0, 1, the unsigned max, the
sign edge and small values, so a stuck-zero result, an off-by-one constant or a
borrow lost across the subtraction differ. Both required mutations ('flip
result bit', 'wrong stack cleanup') are caught at the default count and at
`--count 1` (2026-12-22).
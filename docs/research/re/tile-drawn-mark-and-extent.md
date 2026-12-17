# The drawn mark and extent widening: FUN_004dde80

`FUN_004dde80` (name `tile_drawn_mark_and_extent`) is thiscall with three
stack words and `ret 0xc`. ECX is the floor pass's struct — the 0x7c8a28
record lighting.md "The bytes nothing reads" describes — then a tile record
and two coordinates. The entry ORs 0x20000 into the tile's flags word at
+0x14, the "drawn on screen" bit automap.md documents, and then — only when
the struct's word at +0x28 is nonzero — widens two signed min/max pairs with
the two coordinates. It writes nothing else.

## Disassembly (0x4dde80..0x4ddeba, measured 2026-12-17)

```asm
004dde80  PUSH EBP
004dde81  MOV EBP,ESP
004dde83  MOV EAX,dword ptr [EBP + 0x8]   ; the tile record
004dde86  OR dword ptr [EAX + 0x14],0x20000
004dde8d  CMP dword ptr [ECX + 0x28],0x0  ; the struct's gate
004dde91  JZ 0x004ddeb9
004dde93  MOV EAX,dword ptr [EBP + 0xc]   ; coordinate 1
004dde96  CMP EAX,dword ptr [ECX + 0x2c]
004dde99  JGE 0x004dde9e
004dde9b  MOV dword ptr [ECX + 0x2c],EAX  ; widen the min
004dde9e  CMP EAX,dword ptr [ECX + 0x30]
004ddea1  JLE 0x004ddea6
004ddea3  MOV dword ptr [ECX + 0x30],EAX  ; widen the max
004ddea6  MOV EAX,dword ptr [EBP + 0x10]  ; coordinate 2
004ddea9  CMP EAX,dword ptr [ECX + 0x34]
004ddeac  JGE 0x004ddeb1
004ddeae  MOV dword ptr [ECX + 0x34],EAX
004ddeb1  CMP EAX,dword ptr [ECX + 0x38]
004ddeb4  JLE 0x004ddeb9
004ddeb6  MOV dword ptr [ECX + 0x38],EAX
004ddeb9  POP EBP
004ddeba  RET 0xc
```

The comparisons are signed (`JGE`/`JLE`): each coordinate pulls its pair's
min down or its max up when it lies outside, and leaves both words alone
when inside or at an end.

## The struct: gate and initial extents

The floor pass entry `FUN_004de730` initializes the struct (disasm
0x4de730..0x4de920, measured 2026-12-17): `+0x30` and `+0x38` to 0x80000000
and `+0x2c` and `+0x34` to 0x7fffffff — min first, max second, at the
identity values for a widening range. The gate at `+0x28` becomes 1 only
when `FUN_004646a0()` is nonzero, the level's Levels.txt byte +9 is nonzero,
`FUN_0045ae90()` returns 0 (no side panel) and the layout word read by
`FUN_004f5160()` is 2; the first three terms are the check
`level_row_byte_arg_layout_test` covers, and the panel term is extra
(line 0x4de797). Any other combination stores 0.

## Caller

One call site (XrefsTo, measured 2026-12-17): `FUN_004de410` at 0x4de61f —
the floor-tile draw of the automap chain `FUN_004de730 -> FUN_004de410 ->
FUN_004dde80` (automap.md "Flag 0x20000 is 'drawn on screen'"). The caller
keeps the struct in its own ECX (ESI across the body) and passes its stack
args 1, 5 and 6; the entry tests the same tile's flags for the hidden bits
0x408 at 0x4de41f and skips the draw when set. The two coordinates also go
to `FUN_004ddef0` (`light_table_8x8`) and `FUN_004de190`
(`vertex_grid_project`) in that caller, so they are the tile's draw-space
coordinates.

## Oracle

`tools/emu/tile_drawn_mark_and_extent.py` allocates a tile record and a
struct in scratch memory per run, presets the flags word with bits besides
0x20000, sets the gate and the four extent words, and calls the entry with
the tile and the coordinates. Each case compares the five words the entry may
write plus the gate against the model — signed min/max widening — plus the
kept EBX/ESI/EDI sentinels, EIP and the stack pointer: the `ret 0xc` pops
the three words, leaving ESP at the stack top. The fixed cases are a
widening case (gate on, both coordinates outside their pairs), a gate-off
case with the same coordinates, an ends case (coordinates at the pair ends:
no word moves) and an already-drawn tile with tight pairs. The mutation
check plants seven model faults (`drawn_mark_missing`, `drawn_bit_wrong`,
`drawn_clobbers`, `gate_ignored`, `gate_inverted`, `pair_a_min_max_swapped`,
`pair_b_missing`); each is caught at the default count and at `--count 1`.
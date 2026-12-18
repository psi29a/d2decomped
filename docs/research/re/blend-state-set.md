# SOURCE: blend state set — game.exe 1.14d

Row `006b1f40` (212 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): module and file columns
blank in the table, twelve callers, no callee rows. The cites are the
`smack_floor_tile` row at names.tsv:3823 (the blend helper "FUN_006b1f40
(1 with alpha 0xff else 4)" among the three state helpers), the draw-mode
mapper row at video-drivers.md:529 ("Draw mode ESI to blend (`FUN_006b1f40`,
ECX; jump table `0x6b66e4`) and an alpha byte: the same mapping as
`FUN_0050abf0`, with mode 6 alpha 0xff"), the floor-tile vtable row at
video-drivers.md:572 and the oracle-side notes at tools/emu/smack_floor_tile.py:19.
The oracle is `tools/emu/blend_state_set.py`; the queue item that brought it
here is BK745. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b1f40 0x6b2014 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b1f40` | `blend_state_set` | 212 bytes, plain `RET`, ECX the kind: the cache at `DAT_00970e58` nonzero and equal to the kind is a no-op; kinds 1 to 4 run three calls through the device `[0x970e78]`'s vtable slot +0x58 — (obj, 0x1b, a), (obj, 0x13, b), (obj, 0x14, c) with (a, b, c) = (0, 2, 1), (1, 2, 2), (1, 1, 3) and (1, 5, 6) — and the other kinds run no calls; then the kind is stored at `DAT_00970e58`. `XrefsTo 0x6b1f40` on 2026-12-18 lists eighteen call sites in twelve functions. `tools/emu/blend_state_set.py` runs it | not compared |

The **d2d** column is as in [game-frontier.md](game-frontier.md). `d2d`
drives its video through SDL, so there is nothing to diff (video-drivers.md).
The name follows the sibling `filter_state_set` (`FUN_006b2030`, cache
`0x970e5c`, names.tsv).

## `FUN_006b1f40` (`blend_state_set`)

212 bytes, `0x6b1f40..0x6b2013`, head bytes `a1 58 0e 97 00 85 c0 56 8b f1
74 08 3b f0 0f 84 be 00 00 00 8d 46 ff 83 f8 03 0f 87 ac 00 00 00` (read
from the PE image at the file offset of `0x6b1f40`, 2026-12-18), and the
jump table right after the `RET` at `0x6b2014`: `67 1f 6b 00 8d 1f 6b 00 b3
1f 6b 00 d9 1f 6b 00` — the entries `0x6b1f67`, `0x6b1f8d`, `0x6b1fb3` and
`0x6b1fd9`:

```
006b1f40  MOV EAX,[0x970e58]              ; the blend cache
006b1f45  TEST EAX,EAX
006b1f47  PUSH ESI
006b1f48  MOV ESI,ECX                     ; the kind
006b1f4a  JZ 0x6b1f54                     ; a 0 cache: run on after saving ESI
006b1f4c  CMP ESI,EAX / JZ 0x6b2012       ; the cache holds the kind: the no-op
006b1f54  LEA EAX,[ESI-1] / CMP EAX,3
006b1f5a  JA 0x6b200c                     ; kinds outside 1..4: only the store
006b1f60  JMP dword ptr [EAX*4 + 0x6b2014]
```

Each table entry loads the device `[0x970e78]`, takes its vtable at `[obj]`
and the slot at `[vtable+0x58]`, pushes the object, the function id and the
value (the slot callee pops the three words) and calls:

| kind | first call | second call | tail call (shared at `0x6b1ffd`) |
|---|---|---|---|
| 1 | (obj, 0x1b, 0) | (obj, 0x13, 2) | (obj, 0x14, 1) |
| 2 | (obj, 0x1b, 1) | (obj, 0x13, 2) | (obj, 0x14, 2) |
| 3 | (obj, 0x1b, 1) | (obj, 0x13, 1) | (obj, 0x14, 3) |
| 4 | (obj, 0x1b, 1) | (obj, 0x13, 5) | (obj, 0x14, 6) |

Then `0x6b200c` stores the kind at `DAT_00970e58` on each path that ran on,
`POP ESI` and `RET` (`0x6b2012..0x6b2013`). EAX at the `RET`: the cache word
on the no-op, `kind - 1` on the store-only path, and whatever the last device
call leaves on the run path. The cache test mirrors the sibling
`filter_state_set`: "a kind equal to a non-zero cache is a no-op"
(names.tsv, the `FUN_006b2030` row).

## Callers

`XrefsTo 0x6b1f40` on 2026-12-18 lists eighteen call sites in twelve
functions (no names.tsv rows for these beyond `smack_floor_tile`):
`FUN_006b6680` at 0x6b6698, 0x6b66a6, 0x6b66b4 and 0x6b66c2 — the draw-mode
mapper whose mode-to-blend mapping video-drivers.md:529 ties to
`FUN_0050abf0` ("the same mapping as `FUN_0050abf0`, with mode 6 alpha
0xff"); `FUN_006b7000` at 0x6b7050 and 0x6b7060; `FUN_006b7090` at
0x6b70a2; `FUN_006b7630` at 0x6b766a; `FUN_006b77b0` at 0x6b787a;
`FUN_006b7980` at 0x6b7a4a; `FUN_006b7b30` at 0x6b7ba3 and 0x6b7baf;
`FUN_006b86f0` at 0x6b8726 and 0x6b8736; `FUN_006b8df0` at 0x6b8e1a;
`FUN_006b8e90` at 0x6b8eb4; `smack_floor_tile` (`FUN_006b9170`) at
0x6b91a0, passing 1 with alpha 0xff else 4 (names.tsv:3823); and
`FUN_006b9c40` at 0x6b9c69.

## Reproducing

```
cd tools/emu && .venv/bin/python blend_state_set.py --exe /path/to/game.exe --mutation-check
```

40 cases and 21 planted defects, 12 of the cases fixed: kinds 1 to 4 from an
empty cache, the no-op with the cache holding kind 1 and with it holding
kind 4, a miss over a foreign cache value, kind 0 from an empty cache, kind 5
over caches of 2 and 0, the wild pair kind `0xffffffff` over cache
`0xffffffff`, and kind 2 over a cache of 7. The oracle plants the device
object, its vtable with the +0x58 slot hooked as a recorder, the blend cache
and the colour-state cache word beside it, and claims the ordered device call
log (object, id and value per call), the two cache words after the call and
the EAX the no-op and the store-only paths leave.
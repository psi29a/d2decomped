# The panel tab refresh re-syncs the tab selection `FUN_00488f10`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x488f10..0x489051`, 2026-12-18.

```text
00488f10  PUSH EBP / MOV EBP,ESP / PUSH ECX          ; ECX is padding: the slot is reused below
00488f14  MOV EAX,[0x007bcbf0]                       ; the panel-mode global
00488f19..00488f2b  gate: body for mode 1,2,3,4; JNZ 0x48904e for any other
00488f31  CALL FUN_00463dd0 / MOV EAX,[EAX+0x60] / PUSH EAX / CALL FUN_0063c1e0
00488f3f  TEST EAX,EAX / JNZ 0x48904e                ; a cursor item ends the run
00488f47  CALL FUN_00468830                          ; the cursor-state getter (DAT_007a6af0)
00488f4c..00488f59  gate: body for state 7,1,4; JNZ 0x48904e for any other
00488f63..00488f75  DAT_007bc9e4, DAT_007bc9f8, DAT_007bca0c, DAT_007bca20 = 0
00488f7b  MOV [0x007bcbf0],0x1                       ; the mode resets to 1
00488f85..00488f95  CALL FUN_00463dd0 / [+0x60] / CALL FUN_0063c1e0 / MOV ECX,EAX
                    CALL FUN_00468070                ; re-set the client's cursor item
00488f9a  MOV EAX,[0x007bcc40]                       ; the last-used tab index
00488f9f..00488fa9  signed gate: skip when idx < 0 or idx >= [0x00722160]
00488fab..00488fb2  ESI = idx * 20; CMP word ptr [ESI+0x7bc9e8],0x276f; JZ skip
00488fbd  MOV EAX,[0x007bcc44] / CALL FUN_00488e10   ; tabs_select_by_id
00488fc7..00488fda  EAX = [ESI+0x7bc9ea], ECX = [ESI+0x7bc9f0], EDX = 0,
                    [0x007bcbf0] = EAX, CALL FUN_00468040
00488fdf  LEA ECX,[EBP-0x4] / CALL FUN_004b3230      ; the store-open test; zero -> epilogue
00488feb..00488ff3  ECX = [EBP-0x4], EDX = 1 / CALL FUN_00463990; 0 -> epilogue
00488fff..0048900b  CALL FUN_00468730 (x into EDI), CALL FUN_00468740 (y into EAX)
0048900b..00489029  the grid rectangle 0x7bcb5c..0x7bcb68; a miss goes to 0x48904b
0048902b..00489040  ECX = byte [0x007bcc04], EDX = [ESI+0x60], push page/y/x/0/EDX/ESI,
                    EAX = 0x7bcb58, CALL FUN_00487000
00489045  MOV [0x00721e38],0x0                       ; the hover flag clears
0048904e..00489051  MOV ESP,EBP / POP EBP / RET
```

Takes no arguments: the ECX pushed at entry is padding, and its frame slot `[EBP-4]` is reused as the
store test's output slot, so the entry value goes unread. The RET is plain and the gate exits reach it
through `MOV ESP,EBP` without touching saved registers, while the hover-tail exits pop the EDI, ESI and
EBX the body pushed. EAX at return is the last callee's answer along the path taken, except that a
zero panel mode exits through the early gate before any callee, leaving EAX = the mode (0). The tab-index gate
compares signed (`JL`/`JGE`), and the rectangle holds on both bounds (`jl`/`jg`), so a point on any of
the four edges is in.

```sh
cd tools/emu
.venv/bin/python panel_tab_refresh.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00488f10` | `panel_tab_refresh` | No arguments (the entry ECX is push padding; plain RET via `MOV ESP,EBP`). The body runs only when `DAT_007bcbf0` is 1..4, the cursor is empty (`FUN_0063c1e0` on the client player's inventory at `[+0x60]` returns 0) and the cursor state from `FUN_00468830` (`DAT_007a6af0`) is 1, 4 or 7. It zeroes the four tab-selection dwords `DAT_007bc9e4`, `DAT_007bc9f8`, `DAT_007bca0c`, `DAT_007bca20`, sets the mode to 1, re-reads the cursor item and re-sets it through `FUN_00468070`; then, for the signed tab index `DAT_007bcc40` below `DAT_00722160`, when the 20-byte record's glyph word is not 0x276f it calls `tabs_select_by_id(DAT_007bcc44)`, loads the mode and the publish value from the record's +0x0a and +0x10 dwords, stores the mode into `DAT_007bcbf0` and publishes through `FUN_00468040` with EDX 0. The hover tail needs a nonzero `FUN_004b3230` (the record it writes to the frame slot goes to `client_unit_find(id, 1)`), a cursor inside the grid rectangle `0x7bcb5c..0x7bcb68`, then calls `FUN_00487000` with the layout at `0x7bcb58` and the six stack words, and clears `DAT_00721e38`. Callers `npc_menu_state3`, `FUN_004b2940`, `FUN_004b53f0` (measured 2026-12-18) | no counterpart found in the tree (measured 2026-12-18) |

## What belongs to it

The four dwords the body zeroes are the +0x04 slots of the first four records of the store-panel table
whose layout store-tab-buy-set.md documents (base `DAT_0x7bc9e0`, stride 20), and they are the same four
dwords `tabs_select_by_id` (`FUN_00488e10`) recomputes as "whether the word 0xa bytes after it equals the
selected id" (frontier-ring.md). The refresh zeroes them and lets `tabs_select_by_id` rewrite them for the
selected id. The record's glyph word at +0x08, state dword at +0x0a and last dword at +0x10 are the fields
store-tab-buy-set.md and store-tab-sell-set.md write for the buy (0xd07) and sell (0xd08) tabs; the word
0x276f this function skips ties, in store.md, to the repair tab's button string.

`inv_mode_normal` (`FUN_00487be0`) shares the middle body: the four tab slots cleared, mode 1, then
`FUN_0063c1e0` (the cursor item) and `FUN_00468070` (names.tsv). The mode gate {1,2,3,4} sits in the same
switch family as `panel_mode_state_reset` `FUN_00488910`'s (1,2,3,4,9) and `panel_cell_unit_pick`
`FUN_004889d0`'s (0..4), which panel-mode-state-reset.md and panel-cell-unit-pick.md describe.

`FUN_00468040` is `publish_mode_seven_eight`: EDX nonzero publishes mode 8, zero publishes 7 (names.tsv).
char-panel.md counts the call at 0x488fda among the two sites that clear EDX first, so this path publishes
mode 7 into `DAT_007a6af0`, the global `FUN_00468830` returns and belt-box-click-handled.md documents as
`mov eax,[ds:0x7a6af0]; ret`.

The index this function reads is written by `inv_tab_last_used` (`FUN_00487cc0`): `DAT_007bcc40` becomes
the last tab of `DAT_00722160` whose slot is set (names.tsv). The three callers: `npc_menu_state3`
(`FUN_004b2900`) runs it right after `inv_tab_last_used` (frontier-ring.md); `FUN_004b2940` is the function
`npc_item_watch_a` tail-calls (frontier-ring.md); `FUN_004b53f0` is a store answer handler that also calls
`inv_tab_last_used` (store.md, unnamed-frontier.md). Both `FUN_004b2900` and `FUN_004b2940` are checked by
`tools/emu/npc_menu_state3.py --mutation-check` (5 cases, 7 target mutations).

The cursor coordinates come from `FUN_00468730` and `FUN_00468740`, one instruction each, returning
`DAT_0x7a6ab0` and `DAT_0x7a6aac` (cursor-in-offset-rect.md). The page byte `DAT_007bcc04`, the grid
rectangle `0x7bcb5c..0x7bcb68` and the layout at `0x7bcb58` are the same set panel-cell-unit-pick.md hands
to `FUN_00487000`, the item-under-cursor routine d2common-items.md documents with the stack list unit,
inventory, cursor item, mouse x, y, page. `DAT_00721e38` is the white-name hover flag item-names.md clears
on the same hit path, and `FUN_004b3230` is the store-open test store.md documents.

## Oracle

`tools/emu/panel_tab_refresh.py` hooks the eleven callees — `FUN_00463dd0`, `FUN_0063c1e0`,
`FUN_00468830`, `FUN_00468070`, `FUN_00488e10`, `FUN_00468040`, `FUN_004b3230`, `FUN_00463990`,
`FUN_00468730`, `FUN_00468740`, `FUN_00487000` — recording the arguments each receives. The hand-item
callee answers two scripted values by call count, since the body calls it twice; the store predicate gets
the frame slot's address in ECX, recorded as a delta against EBP (-4), and writes the scripted record id
back to it; the unit find gets that id and type 1; the item-under-cursor call gets the layout delta against
`0x7bcb58`, the unit delta against the rig's block, and the six stack dwords. The observables are the
ordered trace, the panel-mode global, the hover flag, the seeded 0x74-byte tab-table region around
`0x7bc9d4`, EAX and ESP.

The tab region is seeded with a sentinel fill and five 20-byte records whose glyph word, mode value and
publish value come from the case, with the grid rectangle set to 500..600 by 700..800 and the page byte at
`0x7bcc04` scripted. Eighteen fixed cases cover the mode gate (0, 5, and the in-range 1 and 4), the
cursor-item gate, the state gate (2, 1 and 7), the tab index at and below the limit and negative, the
glyph skip at 0x276f, the store test closed, a missing unit, the rectangle one below its lower x, its two
corners and one above its upper y, the page byte, and a mode-2 variant that also exercises the tab block.

Twenty-two mutants are planted — the mode gate widened and dropping mode 4, the hand-item call ignored, the
state gate widened and dropping 7, the mode not reset to 1, the tab dwords left alone, the tab-limit gate
dropped, the glyph word ignored, the `tabs_select_by_id` argument zeroed, the publish EDX not zeroed, the
reset-cursor-item call dropped and its ECX zeroed, the store test dropped, the unit-find type two, the
rectangle's lower x and upper y made exclusive, the page byte zeroed, the hover flag left alone, the cursor
argument passed nonzero, the layout EAX wrong and the epilogue off by four. Each is caught at `--count 1`
as well as on the default run.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00486b30`, `FUN_00486b80`, `FUN_004888c0` | which page modes let an item be clicked: 1..4, 0xb, 0xc, 0xe, 0xf, 0x13; nothing in hand | its store keeps its toggled button (Store::mode) until it is pressed again, through a deal; the stash and trade pages are plain flags |
| `FUN_00489da0`, `FUN_00489e00`, `FUN_00489ee0`, `FUN_00489f50`, `FUN_004b8940`, `FUN_004b91f0` | the page's mode set or cleared as it opens and shuts, the inventory with it; the stash's object id kept | its store keeps its toggled button (Store::mode) until it is pressed again, through a deal; the stash and trade pages are plain flags |

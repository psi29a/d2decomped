# FUN_0048b680 — `hire_click_gate`

A record handler reached from a table: TODO.md counts 0 call sites for the entry, and
`grep -c "call.*0x48b680"` over an `objdump -d` dump of game.exe 1.14d (SHA-256
`631066c1…`, one pass, 2026-12-10) is zero too. One stack argument, `ret 0x4`.

## The disassembly (0x48b680..0x48b7ae)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x48b686..0x48b694 | `CALL d2d_client_player`, then fastcall `FUN_00478f20(player, 7)` | the hireling lookup of ui-hireables-frontier.md: walks the list at DAT_007bb5bc for type 7 with a zero `+0x20`; `-1` means none |
| 0x48b69e..0x48b6ad | `MOV EDX,2`, `LEA ECX,[EDX+0x22]`, `CALL FUN_00455f20` | with no hireling the record is left untouched and `FUN_00455f20(0x24, 2, 0)` runs instead — menu.md groups UI id 0x24 with the hire screen |
| 0x48b6ba..0x48b6c1 | `CALL d2d_client_unit_find(id, 1)`, `JZ` back to the same arm | a lookup result without a unit takes the hire-screen arm too |
| 0x48b6c7 | `MOV DWORD[record+0x18],0` | once a unit exists the handled word is cleared first, so a later miss leaves it 0 rather than untouched |
| 0x48b6ce..0x48b70e | DAT_0071146c halved (cdq/sub/sar), DAT_00711470−0x31, four compares against the cursor via `FUN_00468730`/`FUN_00468740` | region one is x in [0, w>>1] and y in [0, h−0x31], signed; a miss exits with no notify — the same window half_screen_click_handled tests |
| 0x48b714..0x48b75f | box bounds from DAT_007a2858 (+0x110..+0x130) and DAT_007a285c+h−0x5f..h−0x3f, both ends inclusive | store.md reads DAT_007a2858 as 80 and DAT_007a285c as −60 at 800×600; the same pair feeds in_rect_pair_7a2858 (00489430) |
| 0x48b761..0x48b786 | DAT_007bcea0 = 1, sound start `FUN_004b9a00(ECX=4, EDX=0, three zero words)`, then record `+0x18`=1, `+0x1c`=0, `FUN_00420290` | the box hit plays sound id 4 — note ECX = EAX+3 with EAX the one stored into DAT_7bcea0 |
| 0x48b794..0x48b7a3 | `+0x18`=1, `+0x1c`=0, `FUN_00420290`, no sound | a box miss inside region one still marks the record handled; only the hit plays and sets DAT_007bcea0 |

DAT_007bcea0 has no reading in the docs yet: it is written here on the box hit alone, and the
sound's id derives from the constant stored into it.

## The oracle

`tools/emu/hire_click_gate.py --exe game.exe [--mutation-check]`. Five case shapes cycle over the
five arms: no hireling; hireling without a unit; one broken test in region one (each of the four);
a box miss parked off-screen so region one passes; and a box hit with the cursor on one of the
four box edges. The hireling lookup and the unit find are hooked (the second walks the client's
unit table) and record their arguments; `FUN_00455f20`, the sound start and `FUN_00420290` are
hooked with a one-line log each. d2d_client_player and the two cursor getters run live off
DAT_007a6ab0/007a6aac, so each case also proves the player pointer reaches the lookup in ECX.

Mutants claimed: a first-region miss that marks the record handled (the box-miss arm's body), a
notify dropped on the box miss, a box hit without its sound, and DAT_007bcea0 left at its
sentinel. Each is caught at `--count 1` as well as on the default run.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0048b680` | `hire_click_gate` | One stack argument (ret 0x4), a record. Hireling type 7 (`FUN_00478f20`) or its unit missing runs `FUN_00455f20(0x24, 2, 0)` and leaves the record alone; with both present it clears `+0x18`, tests the cursor against x≤w>>1, y≤h−0x31 (miss: nothing more), then an inclusive box at DAT_007a2858+0x110..+0x130 × DAT_007a285c+h−0x5f..h−0x3f: miss marks handled, hit also sets DAT_007bcea0=1 and starts sound 4 (`FUN_004b9a00(4, 0)`). 0 direct call sites (objdump grep, 2026-12-10) | no counterpart found in the tree |
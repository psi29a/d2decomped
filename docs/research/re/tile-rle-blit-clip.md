# FUN_004f7ea0 — `tile_rle_blit_clip`

The clipped twin of `tile_rle_light_blit` (`FUN_004f71a0`, rle-light-blit.md): the same RLE
control stream, laid straight into the frame buffer instead of through the light ramp and the
palette. lighting.md:349 puts it on the wall-block path ("level 31 unlit, `FUN_004f7ea0`"), and
`XrefsTo 0x4f7ea0` on 2026-12-18 lists two call sites, `004f8147` and `004f829c`, both in
`FUN_004f8120` (the wall block), plus one data reference `0072da64 -> 004f7ea0 [DATA]`, the
callback word lighting.md:343 bases at `0x72da60`.

## Shape

Read from `0x4f7ea0..0x4f8044`, 420 bytes, 2026-12-18.

```text
stdcall, ret 0x4 — ECX the control stream, EDX col, [ebp+0x8] row
004f7ea9  row < [0x7d232c] -> return row                       ; the four gate compares
004f7ebb  row >= [0x7c978c] -> return row
004f7ecd  col < [0x7c9794] -> return row
004f7ed9  col >= [0x7d2324] -> return row
004f7ee0  ESI = [0x7d5448]; zero -> PUSH 0x2f4 / CALL FUN_00408090
                                                PUSH EAX / PUSH DAT_006cc837 / CALL FUN_00408a60
                                                PUSH -1 / CALL FUN_00681e09
004f7f09  dest = [0x7d5448] + [0x7c9828 + row*4] + col         ; ESI = cursor = dest
004f7f14  0 <= row < [0x7c9790] and [0x7d2328] <= col < [0x7c9784] -> the plain arm
                                                else -> the clipped arm at 0x4f7f8a
```

`FUN_00408090` answers the address of its own caller, so the fatal arm reports `0x4f7ef4` while
the pushed line number `0x2f4` stays unread. The gate returns carry `row` in EAX; both arms end
with EAX = 0 when they run to their counter, and the clipped arm's row-index stop carries the
run's first byte.

## The pair grammar

Each iteration reads two bytes from the stream and drops the cursor on:

- **zero pair** (both bytes zero) — one row ends: the destination advances by the stride global
  `[0x7d544c]` and the cursor snaps to it, so a run's progress does not carry across rows. The
  plain arm's counter counts down from 32 and the clipped arm's counts up to 32, so 32 zero
  pairs end either arm.
- **run** — the cursor moves by the first byte, then `n` bytes go out from the stream right after
  the pair, and cursor and stream advance by `n`. A run leaves the plain arm's counter alone;
  only zero pairs move it.

The plain arm hands each run to the memmove at `0x6829c0` whole. That callee is a real memmove
(dest in EDI, src in ESI, count in ECX, and the overlap test at `0x6829d4` switches to a backwards
walk when the destination sits inside the source), so the oracle lets it run instead of modelling
it.

## The clipped arm's window

The clipped arm keeps a row index beside the destination, starting at `row` and stepping with
each zero pair. On a run it first compares that index with `[0x7c97a0]` and returns the run's
first byte when the index has reached it. Rows below `[0x7d2334]` skip the copy and only move the
cursor. Otherwise the run is clipped against the two edges, on the column the run reaches — the
cursor less its row origin, plus `col`:

```text
column = (cursor - row_origin) + col
start  = max(0, [0x7ca318] - column)          ; NEG / ADD, then SETLE / SUB / AND
keep   = min(max(0, [0x7d233c] - column), n)  ; the same clamp, then CMP / JL
if keep - start > 0: memmove(row_origin + (cursor - row_origin) + start,
                             stream_after_pair + start, keep - start)
```

which is the visible window `[0x7ca318, 0x7d233c)` on that column: bytes left of the lower edge
are dropped from the front and bytes past the upper edge from the back, and the destination moves
with them.

The row offset comes from the table `view_step_fill` (`FUN_004f7e70`) fills: it walks dwords from
`0x7c97a8` up to `0x7ca318` writing `-32p, -31p, ...` with `p = [0x7d544c]`, so the dword this
function reads at `0x7c9828 + row*4` — 32 dwords in — is `row * p`, the row's own offset in the
frame.

## The globals

`view_box_set` (`FUN_004f7da0`, unnamed-frontier.md:216) writes the twelve globals this function reads
from its x, y and the mode-2 half-shifted x it keeps in ESI. The rig installs them at x = 0x60,
y = 0x80, ESI = 0x18.

| address | what holds it | this function reads it as |
| --- | --- | --- |
| `0x7c9784` | `x - 0x20` | the plain arm's column ceiling |
| `0x7c978c` | `y - 0x2f` | the entry gate's row ceiling |
| `0x7c9790` | `y - 0x4f` | the plain arm's row ceiling |
| `0x7c9794` | `ESI - 0x20` | the entry gate's column floor |
| `0x7c97a0` | `y - 0x2f` | the clipped arm's row-index stop |
| `0x7c9828` | the row offset table, `view_step_fill` | `[table + row*4]`, the destination's row offset |
| `0x7ca318` | `ESI` | the clip's lower edge |
| `0x7ca31c` | `0` | the plain arm's row floor |
| `0x7d2324` | `x` | the entry gate's column ceiling |
| `0x7d2328` | `ESI` | the plain arm's column floor |
| `0x7d232c` | `-0x20` | the entry gate's row floor |
| `0x7d2334` | `0` | the rows below which the clipped arm draws nothing |
| `0x7d233c` | `x` | the clip's upper edge |
| `0x7d5448` | the frame buffer base, set by the tile blit | the destination base, fatal when zero |
| `0x7d544c` | the frame row stride, `p` below | the step a zero pair adds |

## The caller

`FUN_004f8120` reaches this function from its two flat-light branches. At `0x4f8147` the light
byte at `[ebp+0xc]` masked with `0xf8` equals `0xf8`; at `0x4f829c` the light word's high byte
equals `0x1f`. Both push `[ebp+0x8]` as the row and pass the saved stream and column through ECX
and EDX, which is the split lighting.md:347 describes for the wall block. The same routine picks
`FUN_004f71a0` or `FUN_004f7850` for the lit case at `0x4f8258` and `0x4f8276`.

## The oracle

`tools/emu/tile_rle_blit_clip.py` runs FUN_004f7ea0 against game.exe 1.14d with a frame block,
the row offset table (row * 64 over the indices the cases use), the stride, the twelve view
globals and a control stream built from deterministic payload formulas shared by rig and model.
The observables are the frame bytes, EAX, ESP and the fatal marker; the memmove runs for real and
`FUN_00408090` is left running so the fatal arm's reported address is the one the disassembly
predicts. 25 fixed cases carry both arms, the four gate edges, the row floor and ceiling, the
clip on each side, the row-index stop, the rows that draw nothing, the fatal arm and the pairs a
zero pair could be mistaken for; the 34 mutants each fire on a fixed case, so `--count 1` carries
the whole mutation set. Trace date: 2026-12-18. Green at the default count and at `--count 1`;
seed 7 at 400 cases passes too.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_004f8de0` | the software blitters clip box, row offsets and frame pointer globals | clips each tile to its own framebuffer once (apps/d2d/render/tile_blit.cpp blit_tile_pixels) |

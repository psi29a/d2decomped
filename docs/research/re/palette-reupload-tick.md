# The palette re-upload tick — FUN_004fb0d0

`game.exe` 1.14d, 96 bytes at `0x4fb0d0`, plain `RET`. Oracle:
`tools/emu/palette_reupload_tick.py`. `loading-screen.md:123` calls this the palette
re-upload timer that `FUN_004fb130` (`palette_fade_start`) arms; the upload is
`FUN_004f63d0` (`renderer_set_palette`, names.tsv), through renderer slot `+0x70`.

## Reading

Four globals drive the body: `0x72de50` the request, `0x841b68` the active flag,
`0x841b6c` the last tick and `0x7d5638` the remaining count. The tick comes from the
GetTickCount import the body loads out of `0x6cc260`.

- `0x72de50` clear — return at once, with no side effect.
- `0x841b68` clear — clear `0x72de50`, upload, return. The request is spent without
  a timing test.
- Otherwise read the tick: `now - 0x841b6c` of 2000 ms or less returns at once,
  leaving that difference in EAX and the globals untouched.
- Past 2000 ms, a second read stamps `0x841b6c`, the count drops by one and is
  stored back, and the upload runs with the pushed word `0x81e668`. When the
  decremented count is not above zero — signed — the active flag and the request are
  cleared as well; while the count lasts, both flags stay set for the next frame.

EAX on the way out is the upload's answer on the paths that upload, the elapsed
difference on the too-soon path, and whatever came in on the two early returns. ESI
and EBP are kept.

## What the oracle checks

Each case writes the four globals, swaps the GetTickCount slot's handler for a
scripted sequence and hooks the upload as a recorder, then calls the real body with
ESI and EBP preloaded. The case compares the four globals afterwards, the uploaded
slot words, EAX, ESP (entry + 4), the return into the magic address and the two
registers.

Fixed cases cover a clear request, a request with the active flag clear, the 2000 ms
edge and one past it, counts of 5, 2, 1 and 0, a negative count, a wrapping tick and
a case where the two tick reads differ. The `--mutation-check` run (`tools/emu/palette_reupload_tick.py --mutation-check`, 2026-12-15)
prints one `caught` line per planted defect — the request test dropped, either flag not
cleared, the active test inverted, the timing threshold off by one, the stamp not stored or
taken from the first read, the count not decremented, incremented or written at another word,
the active flag cleared on each path or only once the count runs out, the upload dropped or
given another word, and the too-soon path answering 0.

| address | name | notes |
| --- | --- | --- |
| `004fb0d0` | `palette_reupload_tick` | re-uploads the palette once 2001 ms have passed while the count lasts, then clears both flags |

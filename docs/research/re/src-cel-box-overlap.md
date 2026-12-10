# SOURCE: a cel's box against the draw buffer — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly. The helper below reads a cel's four header fields with the
getters [cels.md](cels.md) lists — `0x6018c0` the width at `+0x04`, `0x6018f0`
the height at `+0x08`, `0x601920` offset_x at `+0x0c` and `0x601950` offset_y at
`+0x10`; none of the four has a names.tsv row, so they are cited by address — and
compares the box those fields give against `DAT_007c9138` and `DAT_007c913c`, the
draw buffer's width and height (gdi-driver.md:155, automap.md:84). `XrefsTo
0x511e10` (2026-12-08) lists no reference, and `build/gaps/functions.tsv` on
2026-12-08 counts 0 callers and 4 callees; its neighbour below it in the image is
`FUN_00511df0` and above it `FUN_00511e80`, both `untouched` on that date.
Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00511e10` | `cel_box_screen_overlap` | Three stack words — an `x`, a `y` and a flag — and `EDI` a cel (`RET 0xc`, so the arguments are cleaned by the function); the frame is `PUSH EBP` / `MOV EBP,ESP` with `PUSH EBX`, `PUSH ESI` and `PUSH EDI`. `EBX` takes the width from `0x6018c0` and `ESI` the height from `0x6018f0`; when the third argument is non-zero the first argument loses the height (`SUB dword ptr [ebp + 0x8],ESI` writes that back over the argument word), `EBX` gains the height and `ESI` is halved as a signed word (`SAR ESI,0x1`). Then `ECX = [ebp + 0x8] +` the offset_x of `0x601920` is compared with `DAT_007c9138` (`CMP` / `JGE`), `EBX + ECX` with 0 (`ADD EBX,ECX` / `JS`), `ECX = [ebp + 0xc] +` the offset_y of `0x601950` with 0 (`JS`) and `ECX - ESI` with `DAT_007c913c` (`CMP` / `JGE`): a test that fails jumps to `MOV EAX,1` at 0x511e69 and the one that clears the four returns 0 from `XOR EAX,EAX` at 0x511e61. `left` and `left + width` are the two ends of the column span and `top` and `top - height` the two ends of the row span, so the answer is 0 when the span meets the buffer and 1 when it does not; `left + width` is the same word with or without the flag (the height leaves the x and comes back in the width) while `left` and `top - height` move with it. The `PUSH EDI` before a getter call is that call's one stack word and the getter pops it with its `RET 0x4`, so the slot at `[ebp - 0xc]` carries the first call's argument and the `PUSH EDI` at 0x511e1b, 0x511e32 and 0x511e49 put the same word back for the calls after it; `EDI` has no `POP` in the epilogue, and the offset_y getter only runs when the two x tests pass, so a case sees two, three or four calls. `EAX` is that 0 or 1, `EBX`, `ESI` and `EBP` come back from the three `POP`s, `EDI` and `EDX` are untouched, `ECX` holds the word the last test compared and `RET 0xc` leaves the entry ESP + 0x10. Run: `cd tools/emu && .venv/bin/python cel_box_screen_overlap.py --exe /path/to/game.exe --mutation-check` | not compared |
| `FUN_006c8310` | `cel_box_screen_overlap_2` | The same 99 bytes as `FUN_00511e10` above: comparing the two `DumpBytes` runs on 2026-12-10 the only differing bytes are the three displacement bytes of each of the four getter calls (at 0x6c8316, 0x6c831e, 0x6c8333 and 0x6c834a), and both bodies resolve those calls to `0x6018c0`, `0x6018f0`, `0x601920` and `0x601950`. The frame, the flag's arm, the four tests against `DAT_007c9138` / `DAT_007c913c` and the two `RET 0xc` exits are byte for byte the same, so the reading above carries over. `XrefsTo 0x6c8310` on 2026-12-10 lists no reference. `tools/emu/cel_box_screen_overlap_2.py` re-runs the same model against this copy. | not compared |

## Re-check it

```sh
<<<<<<< HEAD
cd tools/emu
.venv/bin/python cel_box_screen_overlap.py --exe /path/to/game.exe --count 300
.venv/bin/python cel_box_screen_overlap.py --exe /path/to/game.exe --count 1 --mutation-check
=======
cd tools/emu && .venv/bin/python cel_box_screen_overlap.py --exe /path/to/game.exe --count 300
cd tools/emu && .venv/bin/python cel_box_screen_overlap.py --exe /path/to/game.exe --count 1 --mutation-check
cd tools/emu && .venv/bin/python cel_box_screen_overlap_2.py --exe /path/to/game.exe --count 300
cd tools/emu && .venv/bin/python cel_box_screen_overlap_2.py --exe /path/to/game.exe --count 1 --mutation-check
>>>>>>> 785eb65a7 (src: FUN_006c8310 the cel box overlap test, second copy in the image)
```

The oracle hooks the four getters with the one word their `RET 0x4` leaves and
each answers the word its case carries, so the four answers differ and the model
has to give back the right one; the hooks read the return address and the
argument word from the emulated stack. The observables are the call events in
order, `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the `RET 0xc`
leaves, `EIP == emu.RET_MAGIC`, the 0x30 bytes of frame from the entry ESP -
0x20 (the saved registers, the saved `EBP`, the return word, the argument slot
the `PUSH EDI` leaves, the return site the last `CALL` wrote and the three
arguments, the first of them as the flag's arm wrote it back), a 0x20-byte band
under that frame, the 0x20 bytes of the two buffer words from 0x7c9130, and two
blocks nothing writes. `--count 1` runs the fixed cases alone — each bound on
both sides of its test, inclusive, the flag with the height at 0, 1, a positive
word, `0x80000000` and `0xffffffff` — and `--mutation-check` prints one `caught`
line per planted defect, the list being in the module docstring.

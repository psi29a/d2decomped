# SOURCE: the line pixels of the draw buffer — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly. The helper below walks from one point to another and
stores one byte per pixel in the draw buffer: the buffer itself at
`DAT_007c9154`, its stride `DAT_007c9138` and its height `DAT_007c913c`, the
three words [video-drivers.md](video-drivers.md) and
[gdi-driver.md](gdi-driver.md) work with (`gdi_clear_buffer` clears
`DAT_007c9154` over that stride and `gdi_video_blit_rows` maps rows into it,
names.tsv). Its callers are the renderer's rectangle outline slots `+0xa8` and
`+0xac` of video-drivers.md, thunked by `renderer_rect_outline` and
`renderer_rect_outline_alt`: `XrefsTo 0x512a50` (2026-12-08) puts the calls at
0x512ca3, 0x512caf, 0x512cbb, 0x512cc7 in `FUN_00512c20` and at 0x512d53,
0x512d5f, 0x512d6b, 0x512d77 in `FUN_00512ce0`, each chain walking the sides of
one rectangle in turn, and neither of those two has a names.tsv row.
`build/gaps/functions.tsv` on 2026-12-08 gives size 460, 2 callers and 0
callees. Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as
in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00512a50` | `buffer_line_walk` | `ECX` the address of the pair the walk goes to (`[ecx]` the x, `[ecx + 4]` the y), `EDX` the address of the pair it starts from and one stack word at `[ebp + 0x8]` whose low byte is the pixel (`MOV AL,byte ptr [ebp + 0x8]` at 0x512b60, `MOV DL,byte ptr [ebp + 0x8]` at 0x512c02): the argument is on the stack, cleaned by the callee (`ret 0x4`). The frame is `PUSH EBP` / `MOV EBP,ESP` / `SUB ESP,0x18` with `PUSH EDI` at 0x512a5b and, on the path that walks, `PUSH EBX` and `PUSH ESI` at 0x512a74; the epilogue is `POP ESI` / `POP EBX` / `POP EDI` / `MOV ESP,EBP` / `POP EBP` / `RET 0x4`, so the entry ESP + 8 is what the call leaves. `dx = [ecx] - [edx]` and `dy = [ecx + 4] - [edx + 4]` (`SUB EAX,EDI` 0x512a61, `SUB ECX,EDX` 0x512a63): when the two are 0 the `JZ` at 0x512a6e reaches `POP EDI` and the epilogue with `EAX` = 0, so no pixel is stored and `EBX` and `ESI` keep the words the call brought in, no push having run on that path. Otherwise `d2 = dx * dx + dy * dy` as the words `IMUL EDX,ECX` (0x512a7a), `IMUL ESI,EAX` (0x512a7d) and `ADD EDX,ESI` (0x512a80) leave, and the step count is the smallest `n >= 1` with `n * n >= d2` read as signed words (`ADD ESI,1` / `IMUL EBX,ESI` / `CMP EBX,EDX` / `JL`, the loop at 0x512a90), stored at `[ebp - 0x18]`. A `d2` that is not positive skips that loop (`JLE` 0x512a89), so the count stays 0 and the `IDIV ESI` at 0x512aa3 takes the #DE — the one path that does not return. Then `step_x = (dx << 16) / n` and `step_y = (dy << 16) / n` as signed divisions (`SHL EAX,0x10` / `CDQ` / `IDIV ESI` at 0x512a9f and 0x512ab3), the quotient truncated toward zero, at `[ebp - 0x10]` and `[ebp - 0x14]`, and the walk stands on the pair `EDX` pointed at: `[ebp - 0x4]` the column, `[ebp - 0x8]` the row, `[ebp - 0xc]` the counter at 0, `EDI` taking `DAT_007c9138`. `EBX` and `ECX` carry the two 16.16 accumulators: each adds its step (`ADD EBX,[ebp - 0x10]` 0x512ae7, `ADD ECX,[ebp - 0x14]` 0x512b16) and then, when the accumulator holds `0x10000` or more or `-0x10000` or less (`CMP,0x10000` / `JGE`, `CMP,0xffff0000` / `JG`), gives the whole pixels off it — the count is `(acc + (acc < 0 ? 0xffff : 0)) >> 16` read as a signed word (`MOV EAX,acc` / `CDQ` / `AND EDX,0xffff` / `ADD EAX,EDX` / `SAR EAX,0x10`), the accumulator loses `count << 16` (`IMUL EAX,EAX,-0x10000` / `ADD EBX,EAX`) and the pixel field gains it (`ADD dword ptr [ebp - 0x4],EAX`, `ADD dword ptr [ebp - 0x8],EAX`). The first loop (0x512ad0) tests the pixel the walk stands on: `0 <= row < DAT_007c913c` (`TEST EAX,EAX` / `JL`, `CMP EAX,[0x7c913c]` / `JGE`) and `0 <= column < DAT_007c9138` (`CMP dword ptr [ebp - 0x4],0x0` / `JL`, `CMP dword ptr [ebp - 0x4],EDI` / `JL 0x512b57`). Inside, the address is `DAT_007c9154 + width * row + column` (`IMUL EDI,EAX` 0x512b57, `ADD EDI,dword ptr [0x007c9154]` 0x512b5a, `ADD EDI,dword ptr [ebp - 0x4]` 0x512b63) and the byte of `[ebp + 0x8]` goes there (`MOV byte ptr [EDI],AL` 0x512b66); that address stays in `EDI` for the body, the counter `[ebp - 0xc]` gains 1 and the loop ends at the step count (`CMP EAX,ESI` / `JGE` 0x512c16). Outside, only the two accumulators take their step and the counter runs on (`ADD dword ptr [ebp - 0xc],0x1`, `JMP 0x512ad0`). The body at 0x512b80, which runs once a pixel was written, steps both accumulators the same way, carries `EDI` along with them (`ADD EDI,EAX` 0x512ba4 for the column, `IMUL ESI,EAX` 0x512be3 and `ADD EDI,ESI` 0x512bec for the row), gives up when the column is below 0 or at `DAT_007c9138` (`CMP` / `JL` 0x512bae, `MOV ESI,[0x7c9138]` / `CMP` / `JGE` 0x512bbd) or when the row is below 0 or at `DAT_007c913c` (`TEST EAX,EAX` / `JL` 0x512bf5, `CMP EAX,[0x7c913c]` / `JGE` 0x512bfd), and otherwise stores `DL` at `[EDI]` (`MOV byte ptr [EDI],DL` 0x512c0b) until the counter reaches `[ebp - 0x18]` (`CMP EAX,[ebp - 0x18]` / `JL` 0x512b80). `EAX` at the epilogue is the row the walk stood on (`MOV EAX,[ebp - 0x8]`) or the counter on the paths that end there, and the three `POP`s bring `ESI`, `EBX`, `EDI` and `EBP` back. The code puts no bound of its own on the two globals: a pixel is stored whenever the tests above let it through, so the address `DAT_007c9154 + width * row + column` can leave the buffer. Run: `cd tools/emu && .venv/bin/python buffer_line_walk.py --exe /path/to/game.exe --mutation-check` | not compared |

## Re-check it

```sh
cd tools/emu && .venv/bin/python buffer_line_walk.py --exe /path/to/game.exe --count 300
cd tools/emu && .venv/bin/python buffer_line_walk.py --exe /path/to/game.exe --count 1 --mutation-check
```

The oracle runs game.exe's own code with the two point pairs in a block it
plants, the three globals at `0x7c9130` and a `0x400`-byte draw buffer, and the
model comes from the disassembly above. The observables of one case: whether the
run stopped at the `IDIV` (the fault site, the half-written frame, the
registers the `SHL` and the `CDQ` of 0x512a9f..0x512aa2 left and the ESP the
three pushes leave), the pixels in the order the code writes them (the two plot
sites, each with its address and its byte), the `0x34` bytes of frame from the
entry ESP - 0x28 (the three saved registers, the six locals, the saved `EBP`,
the return word and the argument), the draw buffer, the point block, the `0x30`
bytes of the three globals, a band under the frame, a band above it and a heap
block, then `EAX`, `ECX`, `EDX`, `EBX`, `ESI`, `EDI`, `EBP`, the ESP the
`RET 0x4` leaves and `EIP == emu.RET_MAGIC`. `--count 1` runs the fixed cases
alone — each test on both sides of its bound, inclusive, the two deltas at 0,
the walk that stays outside it, the body that leaves it on each of the
four sides, a width and a height of 0, a colour word whose high byte differs
and the two deltas whose squares wrap — and `--mutation-check` prints one
`caught` line per planted defect, the list being in the module docstring.
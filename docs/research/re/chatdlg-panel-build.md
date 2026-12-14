# Chat panel build `FUN_0043ddd0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x43ddd0..0x43e123` with Ghidra headless (`Disasm`) and `objdump -d`,
2026-12-13. `XrefsTo 0x43ddd0` found one call site, `0x441c89` inside `FUN_00441b70`.

```sh
cd tools/emu
.venv/bin/python chatdlg_panel_build.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043ddd0` | `chatdlg_panel_build` | no argument and a plain `RET`: clears the seventeen control slots `DAT_0077b058`..`DAT_0077b098`, resolves eleven descriptors with `FUN_004f93c0`, disables the second tab button, then writes four lines into the chat box `DAT_0077bc40` and labels the input box `DAT_0077bd98`. The text of the first line is built from the frontend record `DAT_0077bbd8`. XrefsTo: 1 site (measured 2026-12-13) | no counterpart found in the tree |

## The caller

`FUN_00441b70` opens the chat dialog and picks one of two builds on the record byte at
`+0x361`. A zero byte takes the branch at `0x441c89` and calls this function; a nonzero
byte runs its own loop instead, resolving descriptors from `0x70ce50` up to but not
including `0x70d180` into `DAT_0077b058` upwards and resolving `0x70d2a0` into
`DAT_0077bd98` (`0x441c52..0x441c85`). The two arms cover the same control set with
different descriptor ranges, so this function is the plain variant. Either arm then
falls into `0x441c95`, which resolves `0x70d240` into `DAT_0077bd8c`.

## The descriptors

The eleven `FUN_004f93c0` calls are cdecl with one pushed descriptor address each; the
kind word is the first word of each `0x30`-byte record and the kinds are the ones
[char-create-table.md](char-create-table.md) lists for the record processor.

| Descriptor | Kind | Stored at | Role |
|---|---|---|---|
| `0x70cf70` | 6 | `DAT_0077b070` | tab button, first of the five |
| `0x70cfa0` | 6 | `DAT_0077b074` | tab button, the one disabled below |
| `0x70cfd0` | 6 | `DAT_0077b078` | tab button |
| `0x70d000` | 6 | `DAT_0077b07c` | tab button |
| `0x70d030` | 6 | `DAT_0077b080` | tab button |
| `0x70d120` | 2 | `DAT_0077b094` | sprite |
| `0x70d150` | 9 | `DAT_0077b098` | marker |
| `0x70d180` | 6 | `DAT_0077b050` | button, loop iteration 0 |
| `0x70d1b0` | 6 | `DAT_0077b054` | button, loop iteration 1 |
| `0x70d1e0` | 4 | `DAT_0077bc40` | the chat box hitbox |
| `0x70d2a0` | 4 | `DAT_0077bd98` | the input box hitbox |

The five tab buttons land in `DAT_0077b070`..`DAT_0077b080`, a range
[chatdlg.md](chatdlg.md) already associates with the tab row. The loop at
`0x43deb5..0x43dec9` walks `ESI` from `0x77b050` while it reads `<= 0x77b054`, so it
runs twice with a descriptor stride of `0x30` and a slot stride of 4. Those two slots
plus `DAT_0077bc40` are the three that `control_slots_release` (`FUN_0043e130`) hands
to `FUN_004f95c0`.

The clear at `0x43dde5..0x43de35` writes 0 to seventeen dwords from `DAT_0077b058` to
`DAT_0077b098`, a range that overlaps the five tab buttons and both slot stores below
it. Right after the resolves, `FUN_004f96f0` takes `DAT_0077b074` in ECX and 0 in EDX
(`0x43de99..0x43dea6`), the disable form of the enable/disable pair.

## The frame

The prologue is `PUSH EBP; MOV EBP,ESP; SUB ESP,0x208` and it pushes EBX, ESI and EDI.
EBX is zeroed once and serves as the constant 0 for each comparison and each pushed
argument. Four buffers sit in the frame:

| Slot | Name | Size | Role |
|---|---|---|---|
| EBP-0x208 | BUF1 | 0xc8 bytes | the message units of the indexed message, written by `FUN_0043dd00` |
| EBP-0x140 | BUF3 | 0xc8 bytes | the wide line the chat box receives |
| EBP-0x78 | BUF2 | 0x64 bytes | the narrow name, then the narrow number |
| EBP-0x14 | NUM | 0x12 bytes | nine wide units holding the formatted count |

BUF1 and BUF3 are each cleared with `STOSD.REP` over 0x32 dwords and BUF2 gets a single
zero byte at its first position.

## The name

The record fields this function reads are the channel name at `+0xbd`, an index byte at
`+0x1ee`, a flags word at `+0x1ef`, a count byte at `+0x3c1` and a shots byte at
`+0x3cb`.

`FUN_005068a0` takes four arguments pushed in this order (`RET 0x10`: the callee
removes the four stack words):
the `+0x1ee` byte, `(flags >> 8) & 0x1f`, `flags & 4` and `flags & 0x20`. A nonzero
answer is copied into BUF2 by the scan-then-copy block at `0x43df20..0x43df49`; a null
answer skips that copy and leaves BUF2 at its zero byte. The block at
`0x43df4b..0x43df87` appends the NUL-terminated narrow name at `record + 0xbd` the same
way, so BUF2 holds the pick text followed by the channel name.

`FUN_004fcff0` then takes the box `DAT_0077bc40` in ECX, BUF2 in EDX and one stack
argument, `(shots >> 2) & 1` (`0x43df89..0x43dfa0`, `RET 4`). That call widens BUF2
inside the control and shows it.

## The line

`FUN_0043dd00` (`indexed_message_copy`) runs with the `+0x1ee` byte in EAX and BUF1 in
ESI (`0x43dfa5..0x43dfb8`), which resolves a message id and copies it wide into BUF1.

The count comes next. `value` reads `+0x3c1` and a zero reads as 1 (`0x43dff9..0x43e006`),
then `sprintf` at `0x6823fd` writes `" %d "` — the format string sits at `0x6d4e24` —
into BUF2 with cdecl cleanup (`ADD ESP,0xc` at `0x43e01a`). `FUN_00526f20` widens that
text into the nine-unit NUM buffer (its zero-extended bytes), taking the source up to
its NUL or to nine units and placing a 0 either way.

BUF3 is then assembled by three calls: `wide_copy` (`FUN_005267e0`) puts the string id
`0xfd9` in it, `wide_concat` (`FUN_00526700`) appends NUM, and a second
`wide_concat` appends BUF1. The order matters: the title comes first, then the count,
then the message. `FUN_004fc9b0` (`RET 0xc`) takes the box in ECX, BUF3 in EDX and three
zero arguments, which adds the line.

Three further lines follow the same shape, each resolved through `FUN_00524a30` with the
string id in ECX and added with three zero stack arguments:

| String id | Text |
|---|---|
| `0x2b74` | the status line |
| ladder pick | see below |
| `0x2b73` | the input box label, added to `DAT_0077bd98` |

The ladder pick divides `(flags >> 8) & 0x1f` by `(flags & 0x20) | 0x80) >> 5` with
`CDQ` and `IDIV`, so the divisor is 4 when the `0x20` bit is clear and 5 when it is set.
A chain of `SUB`/`JZ` at `0x43e0b5..0x43e0d8` maps the quotient 0, 1, 2 and 3-or-more to
the string ids `0x2b75`, `0x1424`, `0x1423` and `0x1422`.

The last block resolves `0x70d2a0` into `DAT_0077bd98` and stores the answer before the
null test, so the slot reads 0 on the null path. A null answer skips the label; a
nonzero one adds the string `0x2b73` to that box with the stack arguments 3, 0 and 0 —
the only line of the four whose first stack argument is nonzero.

## The oracle

`tools/emu/chatdlg_panel_build.py` runs game.exe against a Python transcription of the
function and compares the resolve order, the enable call, the pick arguments, the narrow
text, the resolved string ids, the message index, the formatted value, the four added
lines with their stack arguments, and the globals `DAT_0077b050`..`DAT_0077b098`,
`DAT_0077bc40` and `DAT_0077bd98`. The collaborators that need the real UI are hooked:
the record processor hands out handles from a list the case supplies, the enable and add
line calls record their arguments, the string getter returns a text derived from the id
it was given, `indexed_message_copy` writes a text derived from its index, `sprintf`
applies the format string the exe holds, and `FUN_004fcff0` records the narrow text.
Eighteen fixed cases cover the bare record, a channel name, the four ladder quotients
with the divisor both ways, a null pick, a null input box, both null together, a zero
count byte, a long name, and the flag bits at the edges of their masks; the random cases
draw a name of up to twenty printable characters plus the index, flags, count and shots
bytes. Thirty-five mutants — the clear, the slot loop, the disable, the descriptor
order, the pick arguments and its null, both string copies, the narrow bit, the message
index, the format, the narrow count, the concat order, the four lines and the ladder
mapping — are caught at the default count and at `--count 1`.
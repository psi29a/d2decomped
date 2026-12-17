# FUN_004456d0 — `create_game_activate`

One stack argument, `RET 4`, EAX 0 or 1. XrefsTo on `0x4456d0` on 2026-12-14 returns
no caller, and a scan of the image for the bytes `d0 56 44 00` finds the pointer only
in six control templates: the field `+0x24` of the five edit-box templates `0x70dbd0`,
`0x70dc00`, `0x70dc30`, `0x70dc60`, `0x70dc90` (hits `0x70dbf4`, `0x70dc24`,
`0x70dc54`, `0x70dc84`, `0x70dcb4`), and the field `+0x20` of the create-button
template `0x70dcc0` (hit `0x70dce0`); no `E8` call targets it. The dump of
`0x70dbd0..0x70dd20` in records of 0x30 on 2026-12-14 shows the six hits and no
template at `0x70dcbc`. game-calls.tsv
lists no caller and 21 callees. chatdlg.md:285 and chatdlg.md:332 already cite it as
the create queue's other door. This is the reading of the whole handler: the CREATE
button of the create-game panel asks it, it reads the five boxes, then either writes
the three values back to the registry or sends the request through the Battle.net
interface, and both then wait.

## The panel

`FUN_00445ff0` (chatdlg.md) builds the panel and keeps the difficulty byte in
`DAT_00798cd0`. The templates below are read straight out of the image with
`DumpBytes 0x70dbd0 0x70dd20 0x30`; the fields are given by their offset.

| Control | Global | Template | Measured fields |
|---|---|---|---|
| create button | `DAT_00798c28` | `0x70dcc0` | `+0` type 6, `+4` size 0x252, `+8` 0x1b1, `+0xc` 0xac, `+0x10` 0x20, `+0x14` 0xd, `+0x18` 0x141e, `+0x1c` `0x77bc5c`, `+0x20` `0x4456d0` |
| name box | `DAT_00798c2c` | `0x70dbd0` | `+0` type 1, `+4` size 0x1b0, `+8` 0xa2, `+0xc` 0x9e, `+0x10` 0x14, `+0x24` `0x4456d0`, `+0x28` `0x70cd84` |
| second box | `DAT_00798c30` | `0x70dc00` | as the name box with `+8` 0xd9 and `+0x2c` 1 |
| third box | `DAT_00798c34` | `0x70dc30` | as the name box with `+8` 0x10c and `+0xc` 0x14d |
| max-players box | `DAT_00798c38` | `0x70dc60` | type 1, `+4` size 0x291, `+8` 0x134, `+0xc` 0x1b, `+0x24` `0x4456d0`, `+0x28` `0x70cd84` |
| level-difference box | `DAT_00798c3c` | `0x70dc90` | as the max-players box with `+8` 0x156 |
| level-difference button | `DAT_00798c40` | `0x70dcf0` | `+0` type 6, `+4` size 0x1af, `+8` 0x155, `+0xc` 0xf, `+0x10` 0x10, `+0x1c` `0x77bc60`, `+0x20` `0x445550` |

## The disassembly (0x4456d0..0x445a6f)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x4456d0..0x4456eb | `PUSH EBP` / `MOV EBP,ESP` / `MOV ECX,[0x00798c28]` / `SUB ESP,0x358` / `CALL FUN_004f9710` / `TEST EAX,EAX` / `JNZ` / `MOV ESP,EBP` / `POP EBP` / `RET 0x4` | the frame is 0x358 bytes with one stack argument; the create button asked with `FUN_004f9710` and a zero answer leaves at once, with EAX 0 |
| 0x4456ee..0x445702 | `MOV ECX,[0x00798c2c]` / `PUSH ESI` / `CALL FUN_004fdd90` / `MOV ESI,EAX` / `TEST ESI,ESI` / `JZ 0x00445a65` | `editbox_text` on the name box; no text jumps to the tail's `MOV EAX,0x1` at `0x445a65` |
| 0x445704..0x445732 | `PUSH 0xff` / `MOV EDX,ESI` / `LEA ECX,[EBP+-0x158]` / `CALL FUN_00526f70` / the byte scan / `CMP EAX,0x1` / `JC 0x00445830` | the text is narrowed into the 0xff buffer at `[EBP-0x158]` (at most 0xfe bytes), the scan counts it and an empty one goes to `XOR EAX,EAX` at `0x445830` |
| 0x445734..0x445757 | `MOV ECX,[0x00798c30]` / `PUSH EBX` / `PUSH EDI` / `CALL FUN_004fdd90` / `MOV EDI,EAX` / `MOV ECX,[0x00798c34]` / `CALL FUN_004fdd90` / `MOV EBX,EAX` / `CALL FUN_00449b30` / `JZ 0x004457c2` | the second box (EDI) and the third (EBX) are read, then the connection check `FUN_00449b30`; a zero answer skips the two reads below |
| 0x445759..0x4457c2 | `MOV ECX,[0x00798c38]` / `CALL FUN_004fdd90` / `MOV [EBP+-0x8],EAX` / `MOV byte ptr [EBP+-0x14],0x1` / `CALL FUN_00500960` / `MOV ECX,[0x00798c3c]` / `CALL FUN_004fdd90` / `PUSH 0x3` / `CALL FUN_00526f70` / `CALL FUN_00681ebb` / `MOV byte ptr [EBP+-0x13],AL` / `MOV byte ptr [EBP+-0x13],0xff` / `MOV EDX,[EBP+-0x8]` / `CALL FUN_00681ebb` / `MOV byte ptr [EBP+-0x12],AL` | the max-players text goes to `[EBP-0x8]`, the level-difference button is asked with `FUN_00500960`, and its box is narrowed to 3 bytes and parsed with `_atol` only when the button is ticked (0xff otherwise). The max-players text takes the same 3-byte route. Nothing reads `[EBP-0x13]`, `[EBP-0x12]` or `[EBP-0x14]` again in this function |
| 0x4457c4..0x445815 | `PUSH 0x10` / `MOV EDX,ESI` / `LEA ECX,[EBP+-0x58]` / `CALL FUN_00526f70` / `PUSH 0x20` / `MOV EDX,EBX` / `LEA ECX,[EBP+-0x38]` / `CALL FUN_00526f70` / `LEA EDX,[EBP+-0x58]` / `XOR ESI,ESI` / `CALL FUN_00411320` / `LEA EAX,[EBP+-0x48]` / `CALL FUN_00411320` / `MOV ECX,[EBP+-0x18]` / `MOV EDX,[0x00798cd0]` / `SHL EDX,0xc` / `AND ECX,0xffff8fff` / `OR ECX,EDX` / `MOV [EBP+-0x18],ECX` | the name goes into the 0x10 buffer at `[EBP-0x58]`, the second box into `[EBP-0x48]` and the third into the 0x20 buffer at `[EBP-0x38]`. `FUN_00411320` capitalises the first two in place (the CRT fold at `0x685385` lifts a letter after a space, `0x68523e` lowers the rest). `[EBP-0x18]` is cleared, masked with 0xffff8fff and given `DAT_00798cd0 << 12`; nothing reads it again |
| 0x445818..0x445836 | `LEA EDX,[EAX+0x1]` / the byte scan / `CMP EAX,0x1` / `JNC 0x00445839` / `XOR EAX,EAX` / `POP ESI` / `MOV ESP,EBP` / `POP EBP` / `RET 0x4` | the same scan over the 0x10 name buffer; empty goes to `XOR EAX,EAX` and returns 0 |
| 0x445839..0x445846 | `CALL FUN_00449b30` / `TEST EAX,EAX` / `JNZ 0x0044594e` | the connection check a second time: nonzero takes the settings path at `0x44594e`, zero falls through to the request path |
| 0x445846..0x4458a3 | `MOV EDX,[0x0077bbd8]` / `MOVZX EAX,word ptr [EDX+0x1ef]` / `AND ECX,0x4` / `AND EAX,0x20` / `OR dword ptr [EDX+0x209],0x800` / `OR dword ptr [EDX+0x209],0x100000` / `NEG ECX` / `SBB CL,CL` / `AND ECX,0x3` / `ADD CL,[0x00798cd0]` / `ADD CL,0x31` / `MOV byte ptr [EBP+-0x358],CL` / `PUSH 0x7fffffff` / `LEA EAX,[EBP+-0x38]` / `PUSH EAX` / `LEA ECX,[EBP+-0x357]` / `PUSH ECX` / `CALL FUN_004135d0` | the frontend record `DAT_0077bbd8`: its `+0x1ef` bit 2 raises bit 0x800 of `+0x209` and bit 5 raises bit 0x100000. One byte is built as `0x31 + DAT_00798cd0`, plus 3 when bit 2 is set (`NEG`/`SBB` turn the 4 into 3), stored at `[EBP-0x358]`, and the 0x20 description buffer is copied after it through `FUN_004135d0` (dst, src, 0x7fffffff) |
| 0x4458a8..0x4458f1 | `MOV AL,[EDX+0x210]` / `CMP AL,0x1` / `MOV ECX,0x1` / `CMP AL,0x2` / `OR ECX,0x2` / `OR ECX,0x4` / `OR ECX,0x8` / `MOV EAX,[0x0077b09c]` / `MOV EAX,[EAX+0x34]` / `PUSH ECX` / `LEA EDX,[EBP+-0x48]` / `LEA ECX,[EBP+-0x58]` / `CALL EAX` | the flags byte: the record's `+0x210` when it is 1 or 2, plus bit 4 for `+0x1ef` bit 2 and bit 8 for `+0x1ef` bit 5. The Battle.net interface at `DAT_0077b09c` takes the request through its slot `+0x34` with the name buffer in ECX, the second box in EDX and the two stack words (the description, the flags); the callee pops them |
| 0x4458f3..0x445929 | `MOV ECX,0x147b` / `CALL FUN_00524a30` / `XOR EDX,EDX` / `CALL FUN_004401c0` / `PUSH 0x443840` / `CALL FUN_004fa590` / `CALL FUN_0043ea20` / `MOV EDX,[0x0077b09c]` / `MOV EAX,[EDX+0x8c]` / `LEA ECX,[EBP+-0x8]` / `CALL EAX` / `CMP dword ptr [EBP+-0x8],ESI` / `JNZ 0x004459e3` | a box of the string 0x147b with no callback, the loop step `FUN_00443840` (the STARTADVEX3 reply) stored with `FUN_004fa590`, the control stack freed with `FUN_0043ea20`, then the interface's slot `+0x8c` asked with the out slot `[EBP-0x8]`. ESI is 0 here, so a zero answer continues to the tail |
| 0x44592f..0x44594b | `MOV ECX,0x1412` / `CALL FUN_00524a30` / `XOR EDX,EDX` / `CALL FUN_004401c0` / `MOV EAX,0x1` / `POP ESI` / `MOV ESP,EBP` / `POP EBP` / `RET 0x4` | a box of the string 0x1412 with no callback and EAX 1: the panel stays up |
| 0x44594e..0x445994 | `MOV ECX,[0x00798c38]` / `CALL FUN_004fdd90` / `PUSH 0x5` / `CALL FUN_005263e0` / `CALL FUN_00681ebb` / four `PUSH` / `CALL FUN_004150e0` / `MOV EDX,[0x00798cd0]` / `PUSH EDX` / three `PUSH` / `CALL FUN_004150e0` | the settings path: the max-players box is read again, narrowed to 5 bytes through `FUN_005263e0` and parsed into `Diablo II\MAX_PLAYER` (`0x6d57c0`), then `Diablo II\DIFF_LEVEL` (`0x6d57dc`) takes `DAT_00798cd0`. `FUN_004150e0` takes (section, key, 0, value) and pops 0x10 |
| 0x445999..0x4459de | `MOV ECX,[0x00798c40]` / `CALL FUN_00500960` / `JNZ` / `PUSH 0x29a` / `MOV ECX,[0x00798c3c]` / `CALL FUN_004fdd90` / `PUSH 0x5` / `CALL FUN_005263e0` / `CALL FUN_00681ebb` / five `PUSH` / `CALL FUN_004150e0` | the button asked again: unticked writes 666 (`0x29a`) into `Diablo II\LVL_REST` (`0x6d57cc`), ticked writes the level-difference box narrowed the same way |
| 0x4459e3..0x4459f2 | `CALL FUN_0040df60` / `MOV EDX,EAX` / `LEA ECX,[EBP+-0x58]` / `CALL FUN_0043fe40` / `CALL FUN_00449b30` / `MOV ECX,0x147b` | both paths meet: the module path is fetched and stored over the name buffer with `FUN_0043fe40`, then the connection check runs a third time |
| 0x445a00..0x445a1c | `CALL FUN_00524a30` / `XOR EDX,EDX` / `CALL FUN_004401c0` / `CALL FUN_00443220` / `MOV EAX,0x1` / the epilogue | the check zero: a box of the string 0x147b with no callback, the panel closed with `FUN_00443220` and EAX 1 |
| 0x445a1f..0x445a6e | `MOV dword ptr [0x00798cc4],ESI` / `CALL FUN_00524a30` / `MOV EDX,0x443870` / `CALL FUN_004401c0` / `PUSH 0x443880` / `CALL FUN_004fa590` / `CALL FUN_0043ea20` / `CMP dword ptr [0x00798cc4],ESI` / `JZ` / `CALL FUN_0043f850` / `CALL FUN_00443220` / `CALL FUN_00449e40` / `JZ` / `CALL FUN_004453b0` / `MOV EAX,0x1` / the epilogue | the check nonzero: `DAT_00798cc4` cleared, a box of the string 0x147b with the callback `0x443870`, the loop step `0x443880` stored, the control stack freed, `FUN_0043f850` when `DAT_00798cc4` came back set, the panel closed, and `FUN_004453b0` (the create queue, chatdlg.md:280) when `FUN_00449e40` says a queue is up. EAX 1 |

Nine hundred and twenty-nine bytes, one stack word. `[EBP-0x158]` holds the 0xff copy of
the name used for the first length test, `[EBP-0x58]` the 0x10 name buffer (later the
path), `[EBP-0x48]` the 0x10 second box, `[EBP-0x38]` the 0x20 third box, `[EBP-0x8]`
the max-players text and then the reply's out slot, `[EBP-0x10]` the 3-byte scratch of
the two dead parses, `[EBP-0x18]` the dead masked dword, `[EBP-0x12]`/`[EBP-0x13]`/
`[EBP-0x14]` the dead bytes and `[EBP-0x358]` the request's leading byte. ESI carries the
name text pointer and, after `0x4457e9`, zero.

```sh
cd tools/emu
.venv/bin/python create_game_activate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004456d0` | `create_game_activate` | One stack argument, `RET 4`, EAX 0 or 1. The create button `DAT_00798c28` is asked with `FUN_004f9710` and a disabled button returns 0; the name box `DAT_00798c2c` with `editbox_text`, no text returns 1, and an empty narrowed copy returns 0. The second and third boxes are read, then `FUN_00449b30`; connected, the max-players box, the level-difference button `DAT_00798c40` and (ticked) its box `DAT_00798c3c` are read into three bytes nothing reads again. The name and the second box are narrowed to 0x10 bytes and capitalised by `FUN_00411320`, the third to 0x20, and an empty name buffer returns 0. `FUN_00449b30` runs again: connected, the three values go back to the registry (`Diablo II\MAX_PLAYER`, `DIFF_LEVEL` with `DAT_00798cd0`, `LVL_REST` with the box or 666); disconnected, the frontend record `DAT_0077bbd8` raises bits 0x800 and 0x100000 of `+0x209` from its `+0x1ef` word, a description is built from `0x31 + DAT_00798cd0` (plus 3 for hardcore) followed by the third box, and the interface slot `+0x34` takes (name, second box, description, flags built from `+0x210` and the same two bits). Then a 0x147b box, the loop step `FUN_00443840` and the interface slot `+0x8c`; a zero reply leaves a 0x1412 box and returns 1. The tail takes the module path over the name buffer, asks `FUN_00449b30` a third time and either clears `DAT_00798cc4`, shows the 0x147b box with the callback `0x443870`, stores the loop step `0x443880`, cancels through `FUN_0043f850` when `DAT_00798cc4` is set and shows the create queue `FUN_004453b0` when `FUN_00449e40` says one is up, or shows the 0x147b box with no callback. Both close the panel with `FUN_00443220` and return 1. No caller: the five edit-box templates carry the pointer at `+0x24` and the create-button template at `+0x20`. No counterpart found in the tree |
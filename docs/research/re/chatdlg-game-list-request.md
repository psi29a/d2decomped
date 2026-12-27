# Asking for the game list again (FUN_00445020) — game.exe 1.14d

A row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00445020`, 126 bytes, cited to SRC/? and one ported
caller. chatdlg.md "The game list" describes it; this page carries the measured
body and its oracle. The name `game_list_request_again` is added here at
names.tsv:501 between `FUN_004437e0` and `FUN_004456d0`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00445020` | `game_list_request_again` | No argument, plain `RET`. Sets the screen state at `DAT_0077bbe4` to 3 and the count at `DAT_00798ccc` to 0, then either sends MCP 0x05 with a filter block or calls `FUN_00444e70`, by the record's byte `+0x35e`. Verified by `tools/emu/chatdlg_game_list_request.py --mutation-check` | not ported |

## The body

Measured with `Disasm.java 00445020..004450a0` on game.exe 1.14d, 2026-12-22.

| Range | Instructions | Meaning |
|---|---|---|
| `0x00445020..0x0044503d` | `ECX = [0x77bbd8]`; `SUB ESP,0x18`; `[0x77bbe4] = 3`; `[0x798ccc] = EAX` (zeroed) | the record both tests read, a 0x18-byte block for later, and both globals set whichever way it goes |
| `0x0044503d..0x00445044` | `CMP byte ptr [ECX+0x35e],2` / `JNZ 0x445095` | the record's mode byte chooses the two paths |
| `0x00445046..0x00445068` | six dwords of zero; `TEST byte ptr [ECX+0x1ef],4`, then `[EBP-4]` OR'd with 0x800 | the filter block, its last dword carrying a hardcore character (record bit 2) |
| `0x00445068..0x00445080` | `MOV DX,[0x70cd60]`; `ADD DX,1` with `JZ` back into the loop; `[0x70cd60] = DX`; `LEA ECX,[EBP-0x18]` | the next request id in a word register, one added while the result is zero, so 0xffff asks under 1 and 0 under 1 too; only DX moves, EDX's high half stays |
| `0x00445080..0x00445094` | `CALL FUN_0044a590`; `[0x77bbdc] = AX` (the word at `[0x70cd60]`); `RET` | MCP 0x05 takes the filter in ECX and the id in EDX, and the kept word leaves the word beside it alone; EAX keeps whatever that call answered above its low half |
| `0x00445095..0x0044509d` | `CALL FUN_00444e70`; `RET` | the other path, no words behind it, and its answer returns |

ECX ends holding the filter block on one path and the record on the other; EDX
the id with its own high half. Nothing reads either answer inside this function.

## The caller

`XrefsTo 0x445020` gives one site: `FUN_00441500` at `0x004418c4`, the chat
loop's refresh (chatdlg.md "The game list", which records the panel builder's
second call at `0x445fc5`).

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_game_list_request.py --exe /path/to/game.exe --mutation-check
```

The oracle plants the record and its two bytes, both id globals, the state and
the count, and a residue pattern over the stack block so an unwritten dword shows;
it hooks both callees and reads the filter as it stands at the call. The fixed
cases cover MCP without the hardcore word, MCP with it, the list path, an id
that wraps past 0xffff, an id of zero and a record bit beside the hardcore one.
The observables are that one call with its five recorded fields, the four globals
afterwards (the kept one read as a dword) and the eight registers. Trace
2026-12-22.
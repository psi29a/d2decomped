# FUN_0041e250 — `storm_sector_inflate`

The SCOMP.CPP compressed-sector unpacker core, reached from the dispatch table at
`0x6cfee0` through the forwarder `0041e340 storm_unpack_forward` (storm-file.md).
It is the mirror of the zlib compressor core `FUN_0041e100`: same stack-pool pattern,
same version string, same in/out size word answered through ESI. 230 bytes, `RET 8`,
popping the two words the forwarder pushes (the original thiscall register and a1).
Its five internal calls are the alloca probe `0x6831b0`, the zlib trio `inflateInit_` /
`inflate` / `inflateEnd` (zlib.md) and the cookie check `0x681a48`. XrefsTo measured
2026-12-19 gives one in-image caller, `FUN_0041e340` at 0x41e34e.

## The disassembly (0x41e250..0x41e335)

With `S = EBP - 0xB7E0`, the bottom of the stack pool the function allocas.

| Address | Instruction | Role |
|---------|-------------|------|
| 0x41e250..0x41e258 | `PUSH EBP` / `MOV EBP,ESP` / `MOV EAX,0xb7e0` / `CALL FUN_006831b0` | the prologue plus a 0xb7e0-byte allocation through the MSVC alloca probe: it page-touches down and comes back with ESP at S, the return address copied below it |
| 0x41e25d..0x41e264 | `MOV EAX,[0x749de0]` / `XOR EAX,EBP` / `MOV [EBP-4],EAX` | the security cookie: the global at 0x749de0 xored with the frame |
| 0x41e267..0x41e287 | `MOV EAX,[EBP+8]` / `MOV EDX,[ESI]` / `[S]=ECX` / `MOV ECX,[EBP+0xc]` / `[S+0xc]=EAX` / `LEA EAX,[EBP-0xb79c]` / `[S+4]=ECX` / `[S+0x10]=EDX` | the input side of the z_stream: next_in = ECX, next_out = a0 (`[EBP+8]`), avail_in = a1 (`[EBP+0xc]`), and the available output read once from `*ESI`. EAX becomes S+0x44, the first pool byte past the record |
| 0x41e28d..0x41e2c8 | `MOV ECX,EAX` / `LEA EDX,[EBP-0xb7a8]` / `[S+0x40]=ECX` / `[S+0x28]=EDX` / `PUSH 0x38` / `MOV EDX,0x6cff00` / `LEA ECX,[S]` / `[S+0x38]=EAX` / `[S+0x3c]=0xb798` / `[S+0x20]=0x41e080` / `[S+0x24]=0x41e0d0` | the pool record at S+0x38 = {next, size, base} = {S+0x44, 0xb798, S+0x44}, the opaque slot points there, and the stream stores the pool's zalloc/zfree (`FUN_0041e080`/`0x41e0d0`, storm-file.md) |
| 0x41e2d2..0x41e2d9 | `CALL FUN_00429a10` / `TEST EAX,EAX` / `JNZ 0x41e326` | `inflateInit_(&stream, "1.1.3", 0x38)` — it pops its own word (`RET 4`); a nonzero answer jumps to the cookie tail and returns at once |
| 0x41e2db..0x41e2ea | `PUSH EDI` / `LEA EDX,[EAX+0x4]` / `LEA ECX,[S]` / `CALL FUN_00429bb0` / `MOV EDI,EAX` | EDI saved aside, and with the init's zero EAX the flush becomes 4 (`Z_FINISH`): one inflate call over the stream in S |
| 0x41e2ec..0x41e2f5 | `CMP EDI,1` / `LEA ECX,[S]` / `JZ 0x41e318` | the branch on Z_STREAM_END |
| 0x41e2f7..0x41e305 | `CALL FUN_0042b170` / `TEST EDI,EDI` / `MOV EAX,-5` / `JZ 0x41e325` / `MOV EAX,EDI` | the non-end path: `inflateEnd` runs first; Z_OK answers -5 (`Z_BUF_ERROR`), any other result passes through raw |
| 0x41e307..0x41e315 | `POP EDI` / cookie tail / `RET 0x8` | the saved EDI comes back, `[EBP-4] ^ EBP` is checked against 0x749de0 and ESP resets to the frame |
| 0x41e318..0x41e320 | `MOV EAX,[S+0x14]` / `MOV [ESI],EAX` / `CALL FUN_0042b170` | the end path: total_out (the stream word at S+0x14) is written back through `*ESI`, then `inflateEnd` — whose result stays in EAX and becomes the return |
| 0x41e325..0x41e335 | `POP EDI` / cookie tail / `MOV ESP,EBP` / `POP EBP` / `RET 0x8` | the two paths share this tail; the two stack words the forwarder pushed are popped by `RET 8` |

The version string at 0x6cff00 reads `1.1.3`; zlib 1.2.8 accepts it since it
compares only the first character (storm-file.md). The cookie check at 0x681a48 is a
compare against the global that leaves EAX and the flags alone on the pass path, so
the value returned on the end path is `inflateEnd`'s answer.

```sh
cd tools/emu
.venv/bin/python storm_sector_inflate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041e250` | `storm_sector_inflate` | (ECX = compressed sector, ESI = pointer to an in/out size word, stack a0 output buffer, a1 input size; `ret 8`): builds the z_stream above on an alloca'd 0xb7e0-byte pool with the pool's zalloc/zfree and a {next, size, base} record of 0xb798 bytes, runs `inflateInit_`, one `inflate` at Z_FINISH; end writes total_out through *ESI and returns `inflateEnd`'s result, Z_OK answers -5, other results pass through raw after `inflateEnd`, an init failure returns at once. Only caller `FUN_0041e340` | no counterpart |

## What the oracle covers

The oracle runs the real function with the three zlib calls replaced by scripted
stubs — `inflateInit_` takes nstack 1 because it does `RET 4`, the other two are
register calls — while the alloca probe and the cookie check run stock. Each case has
its own absolute address block inside the mapped heap, and the whole stream is planted
with a filler word first, so each field the prologue writes is checked against an
absolute prediction (S is `BASE - 0xB7F0` for the harness's call convention). The
events pin the init's version pointer and 0x38 word, the inflate flush argument and
the value seen in total_out when `inflateEnd` is called; on an end result the stub
writes a payload to next_out so the write-back of *ESI is observable. Seven fixed
shapes cover a stream end, an end with a negative `inflateEnd` result, Z_OK, a raw
data error, an init failure, a null output buffer on an end and a zero capacity with
a zero input size; 10 planted model defects are each caught by the run above.

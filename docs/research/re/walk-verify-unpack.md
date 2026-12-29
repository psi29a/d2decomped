# The walk-verify unpacker `FUN_0045DBE0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x45dbe0..0x45dc4b` (108 bytes) with the Ghidra `Disasm`
script, 2026-12-22.  The persistent oracle is
`tools/emu/walk_verify_unpack.py`:

```sh
cd tools/emu && .venv/bin/python walk_verify_unpack.py --exe /path/to/game.exe --mutation-check
```

`FUN_0045DBE0` is the bitstream unpacker of the S->C 0x96 walk-verify packet.
EAX carries the source bytes and ESI the destination; the function takes no
stack word and ends in a plain `RET`.  net-packets.md:46 lists it third among
"A pre-pass unpacks 0x18, 0x95, 0x96 (`FUN_0045d900`, `FUN_0045da90`,
`FUN_0045dbe0`)" in the client's dispatcher, and net-packets.md:411 documents
the same field list on the server side.  It is the sibling of
`life_mana_position_unpack` (`FUN_0045D900`, life-mana-position-unpack.md),
which reads a longer packet with the same reader.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045DBE0` | `walk_verify_unpack` | EAX the source bytes, ESI the destination, no stack word, plain `RET`.  `bitreader_init` (`FUN_00410E40`) over nine source bytes, then six reads through the `bits_read` thunk `FUN_00411020`: 8 id at `+0`, 15 stamina at `+1`, 16 x at `+3`, 16 y at `+5`, 8 dx at `+7` and 8 dy at `+8`, the words little-endian.  The six widths total 71 bits, one short of the reader's nine-byte width, so the past-the-end clamp has no work to do on a well-formed packet.  XrefsTo: 2 (2026-12-22) | the server builder only, `walk_verify` in `components/net/d2gs/scmd.cpp`; no counterpart of this unpacker |

## The disassembly

```text
0045dbe0  PUSH EBP
0045dbe1  MOV EBP,ESP
0045dbe3  SUB ESP,0x14                   ; 20 bytes of BitReader state
0045dbe6  PUSH 0x9                       ; nine source bytes
0045dbe8  PUSH EAX                       ; the source
0045dbe9  LEA ECX,[EBP - 0x14]
0045dbec  PUSH ECX
0045dbed  CALL 0x00410e40                ; bitreader_init(state, source, 9)
0045dbf2  PUSH 0x8
0045dbf4  LEA EDX,[EBP - 0x14]
0045dbf7  PUSH EDX
0045dbf8  CALL 0x00411020                ; bits_read(state, 8)
0045dbfd  MOV byte ptr [ESI],AL          ; the id at +0
0045dbff  PUSH 0xf
0045dc01  LEA EAX,[EBP - 0x14]
0045dc04  PUSH EAX
0045dc05  CALL 0x00411020                ; bits_read(state, 15)
0045dc0a  PUSH 0x10
0045dc0c  LEA ECX,[EBP - 0x14]
0045dc0f  PUSH ECX
0045dc10  MOV word ptr [ESI + 0x1],AX    ; stamina at +1
0045dc14  CALL 0x00411020                ; bits_read(state, 16)
0045dc19  PUSH 0x10
0045dc1b  LEA EDX,[EBP - 0x14]
0045dc1e  PUSH EDX
0045dc1f  MOV word ptr [ESI + 0x3],AX    ; x at +3
0045dc23  CALL 0x00411020                ; bits_read(state, 16)
0045dc28  MOV word ptr [ESI + 0x5],AX    ; y at +5
0045dc2c  PUSH 0x8
0045dc2e  LEA EAX,[EBP - 0x14]
0045dc31  PUSH EAX
0045dc32  CALL 0x00411020                ; bits_read(state, 8)
0045dc37  PUSH 0x8
0045dc39  LEA ECX,[EBP - 0x14]
0045dc3c  PUSH ECX
0045dc3d  MOV byte ptr [ESI + 0x7],AL    ; dx at +7
0045dc40  CALL 0x00411020                ; bits_read(state, 8)
0045dc45  MOV byte ptr [ESI + 0x8],AL    ; dy at +8
0045dc48  MOV ESP,EBP
0045dc4a  POP EBP
0045dc4b  RET
```

Each group pushes the width and the state address for the next read before
storing the previous call's result, which is why the stores appear between the
call setups.  The layout matches net-packets.md:411 ("0x96 walk verify | 9 |
`FUN_0053c3f0` | 8 id, 15 stamina, 16 x, 16 y, 8 dx, 8 dy") and
s2c_names.hpp:48 names the id "walk verify".

## The reader

`FUN_00411020` is `PUSH EBP` / `MOV EBP,ESP` / `POP EBP` / `JMP 0x410f60`, the
`bits_read` thunk bit-buffer.md describes.  Those three instructions write
neither ECX nor EDX: on every case here (six reads, 71 bits) it is the reader
body that leaves 7 in both — the offset the 71-bit stream ends at and the bits
taken in its last step — an observed reader result, not a guarantee for every
packet.  EAX holds the last field, here the dy byte.

The six widths total 71 bits against a reader initialised over nine bytes (72),
so a well-formed packet leaves the past-the-end clamp with nothing to floor and
one bit of the nine unused.  The unpacker always declares nine source bytes and
takes no physical source length, so a shorter allocation does not activate the
clamp.

## The callers

`XrefsTo 0x45dbe0` on 2026-12-22 lists two call sites.  `FUN_0045DC50` at
`0x45dc5c` is the 0x96 handler net-packets.md:973 describes: it unpacks with
this function, then acts on the client's player through `FUN_00463DE0` (nothing
when there is none), sets stat 10 to the stamina shifted left by 8 and calls
`FUN_004804E0` with the position and the two corrections.  `FUN_0045F7B0` at
`0x45f8c4` is the client dispatcher `net_drain` reaches (names.tsv 0044c6e0),
which runs this unpacker as a pre-pass for id 0x96 before the table handler.

## The oracle

`tools/emu/walk_verify_unpack.py` writes a nine-byte source into a fixed heap
block with a poison tail, poisons the destination block, calls `FUN_0045DBE0`
with EAX and ESI set, and compares the whole of both regions, seven registers,
ESP and `EIP == emu.RET_MAGIC`.  The model replays bit-buffer.md's reader and
applies the store map above, deriving its expectation from the source bytes
alone.

The fixed cases cover a zeroed source, a source of 0xff bytes, six distinct field
values, each field at its own maximum, each field at one and a nine-byte source
of eight zero bytes then 0xFF.  Random cases re-roll whole-byte sources,
edge-heavy draws and packed random fields.  `--mutation-check` plants eleven
defects one at a time: a swapped x/y or dx/dy pair, the stamina moved to `+2`,
big-endian words, a destination shifted by one, the id read at 16 bits, the
stamina read at 14 bits, x read at 15, the last field dropped, a fresh reader
per field and a reader initialised over eight bytes.
# Packet 0x95's unpacker (FUN_0045da90) — game.exe 1.14d

A row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045da90`, 138 bytes, cited to GAME/SCmd.cpp and one
ported caller. net-packets.md:46 already lists it among the three pre-pass
unpackers of the client's dispatcher and net-packets.md:410 gives packet 0x95's
field list; this page carries the measured body and its oracle, and adds the name
`pkt_0x95_life_mana_position_unpack` at names.tsv between `FUN_0045d900` and
`FUN_0045dec0`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045da90` | `pkt_0x95_life_mana_position_unpack` | EAX the packet's first bytes, ESI a destination. Inits a BitReader over 13 source bytes and reads 8 id, 15 life, 15 mana, 15 stamina, 16 x, 16 y, 8 dx, 8 dy through `FUN_00411020`, storing each raw at its offset. Verified by `tools/emu/pkt_0x95_life_mana_position_unpack.py --mutation-check` | not ported |

## The body

Measured with `Disasm.java 0045da90..0045db19` on game.exe 1.14d, 2026-12-22; the
field list is net-packets.md:410's row for 0x95 and its reader is bit-buffer.md's.

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045da90..0x0045daa2` | `PUSH EBP`; `SUB ESP,0x14`; `PUSH 0xd`, `PUSH EAX`, `[EBP-0x14]` twice, `CALL FUN_00410e40` | a frame with one BitReader state in it, initialised over the source for thirteen bytes: 104 bits against the 101 these eight reads take, which is why the past-the-end path stays out of it |
| `0x0045daa2..0x0045daad` | `PUSH 0x8`, `[EBP-0x14]`, `CALL FUN_00411020`; `MOV byte ptr [ESI],AL` | the id: eight bits stored as the destination's first byte |
| `0x0045daaf..0x0045dadc` | three groups of `PUSH 0xf` reads, storing `[ESI+1]`, `[ESI+3]`, `[ESI+5]` as words | life, mana and stamina, fifteen bits each as little-endian words. Each group's pushes go out before the store that follows them: they spare EAX for the field being stored, so the word still holds that call's answer |
| `0x0045dae7..0x0045daf1` | two `PUSH 0x10` reads, `[ESI+7]` then `[ESI+9]` | x and y, sixteen bits each as words |
| `0x0045daf6..0x0045db13` | two `PUSH 0x8` reads, `[ESI+0xb]` then `[ESI+0xc]` | the two signed correction bytes, and with them thirteen bytes of destination |
| `0x0045db16..0x0045db19` | `MOV ESP,EBP`; `POP EBP`; `RET` | a bare `RET`; EAX keeps the last field's value |

The packet table backs this up: rows of twelve bytes indexed by id at `0x7114d0`,
and `DumpBytes.java 00711bcc` reads handler `0x45db20` with size 13 for id 0x95 —
the row `LAB_0045f823` builds with `LEA EAX,[ESI+ESI*2]` then `LEA EAX,[EAX*4 + 0x7114d0]`.

## The callers

`XrefsTo 0x45da90` gives two sites. The dispatcher `FUN_0045f7b0` runs it as a
pre-pass at `0x45f8b8`, taking the source from EDI and leaving the destination in
its own stack buffer at `[EBP-0x2c]`, then jumps to the shared tail (net-packets.md
"Dispatch"). The other is the id's table handler `FUN_0045db20` at `0x45db2c`, which
unpacks into its own frame and reads those words back.

## Verification

```sh
cd tools/emu
.venv/bin/python pkt_0x95_life_mana_position_unpack.py --exe /path/to/game.exe --mutation-check
```

The oracle writes a source region and a poisoned destination, runs the real function
and compares both regions whole, with EAX's last field and the stack pointer a bare
`RET` puts back. Four fixed cases cover a source of zeroes, one of ones, eight
packed distinct values and one carrying the largest value each width allows; twelve
bends move one
decision each. Trace 2026-12-22.
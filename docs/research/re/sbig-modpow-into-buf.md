# Parse, modular power and export through two SBig handles `FUN_004260a0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x4260a0..0x42615b` with `objdump -d`, 2026-12-09. `XrefsTo 0x4260a0` found
three call sites in two unnamed functions (two in FUN_0041d590 at `0x41d619` and `0x41d657`,
one in FUN_0041d6d0 at `0x41d76b`; measured 2026-12-09) — the same two functions that call
`sbig_pair_ctor` (`FUN_0041d4d0`) and `sbig_pair_dtor` (`FUN_0041d530`). The name below is the
one the tracing agent chose; the four cores it wires are cited by address, as in
[source-frontier.md](source-frontier.md) and [source-sbig-api.md](source-sbig-api.md).

```sh
cd tools/emu
.venv/bin/python sbig_modpow_into_buf.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004260a0` | `sbig_modpow_into_buf` | thiscall over a two-dword context in `ECX` (`ret 8`, stack arguments buffer, capacity): allocates one SBig handle and parses the buffer into it, allocates a second, computes `FUN_00425330(out = h2, base = h1, exponent = *(this + 4), modulus = *this)`, exports h2 back into the same buffer storing the written count in the capacity slot, zero-fills the unused tail when that count is below the capacity (unsigned), then frees h2 before h1. XrefsTo: 3 sites in FUN_0041d590 / FUN_0041d6d0 (measured 2026-12-09) | no counterpart found in the tree |

## The disassembly

```text
004260a0 PUSH EBP                    ; frame + MSVC exception-frame prologue (handler 0x6c9ff0)
004260a1 MOV EBP,ESP
004260bf LEA EAX,[EBP-0xc]           ; SEH list head; [EBP-0xc]/[EBP-0x10]/[EBP-0x14] are locals
004260c8 MOV EDI,ECX                 ; keep the context pointer (modulus at +0, exponent at +4)
004260ca LEA EAX,[EBP-0x14]          ; h1 output slot
004260ce CALL 0x423950               ; SBigNew(&h1): writes the fresh object into [EBP-0x14]
004260d3 MOV ESI,[EBP+0xc]           ; capacity (stack arg 2)
004260d6 MOV EBX,[EBP+0x8]           ; buffer (stack arg 1)
004260dc PUSH ESI / PUSH EBX         ; count, buffer pushed for the callee cleanup order
004260df MOV DWORD [EBP-4],0         ; frame local init, nothing reads it afterwards
004260e6 CALL 0x423850               ; SBigFromBinary(h1, buffer, capacity) — parses the input bytes
004260eb LEA EDX,[EBP-0x10]          ; h2 output slot
004260ef CALL 0x423950               ; SBigNew(&h2), after the parse
004260f4 MOV EAX,[EDI]               ; modulus  = *this
004260f6 MOV ECX,[EDI+4]             ; exponent = *(this + 4)
004260fc PUSH EAX                    ; pushed first, so it lands last in the callee frame
004260fd MOV EAX,[EBP-0x10]          ; h2
00426100 PUSH ECX / 00426101 PUSH EDX (h1) / 00426102 PUSH EAX (h2)
00426107 CALL 0x425330               ; modpow(out = h2, base = h1, exp = *(this+4), mod = *this), ret 0x10
0042610c MOV EDX,[EBP-0x10]          ; h2 as the export source
00426112 PUSH ECX (lea [EBP+0xc])    ; the capacity slot itself receives the written count
00426113 PUSH ESI / 00426114 PUSH EBX / 00426115 PUSH EDX
00426116 CALL 0x423b30               ; SBigToBinaryBuffer(h2, buffer, capacity, &capacity), ret 0x10
0042611b MOV EAX,[EBP+0xc]           ; the count stored by the callee, not EAX
0042611e CMP EAX,ESI / 00426120 JAE  ; unsigned: skip the tail fill when the count reached capacity
00426122 SUB ESI,EAX                 ; capacity - written
00426125 ADD EAX,EBX                 ; buffer + written
00426128 CALL 0x41d300               ; zero-fill (buffer + written, remaining), ret 8
0042612d MOV EAX,[EBP-0x10]          ; h2 first ...
00426135 CALL 0x424e40               ; sbig_delete(h2)
0042613a MOV ECX,[EBP-0x14]          ; ... then h1 (reverse of the allocation order)
00426145 CALL 0x424e40               ; sbig_delete(h1)
0042615b RET 8                       ; callee cleanup; trailing EAX is incidental
```

## What it does

One pass over a caller-owned buffer that plays two roles: its bytes are the little-endian input
of `FUN_00423850`, and later its destination for the export of the powered result. Two handles
are allocated from the SBig pool through `FUN_00423950`; the first holds the parsed input, the
second the modular power produced by `FUN_00425330`. The exponent and modulus come from the
context in `ECX`, at `+4` and `+0` respectively — the call site pushes `*this` first, so it is
the last parameter, which matches the `(output, base, exponent, modulus)` order already recorded
for `FUN_00425330` in [source-module.md](source-module.md).

The export contract is read from a stack slot rather than from `EAX`: `[EBP+0xc]`, the incoming
capacity argument, is handed to the callee as the count destination and compared with the
capacity afterwards. That comparison is unsigned (`JAE`), so a stored count equal to or above
the capacity skips the tail fill; anything smaller sends `FUN_0041d300` over the unused tail at
`buffer + written`. The two frees then run in reverse allocation order, h2 before h1, exactly as
`sbig_pair_dtor` does with its slot pair.

The three writes to `[EBP-4]` between the calls belong to the MSVC exception-frame bookkeeping
(the frame is registered at `0x6c9ff0` and unregistered on the way out) with no observable
effect, and the value left in `EAX` at the return comes from the last `sbig_delete`. This
function is the same four-core shape documented for the Warden signature check in
[bnclient.md](bnclient.md), but generic: it takes the exponent and modulus from its context
instead of pulling constants out of the data section, so nothing about RSA or a fixed 0x100-byte
signature is implied.

## Oracle

`tools/emu/sbig_modpow_into_buf.py` hooks the four cores plus `sbig_delete` and the tail fill
with stand-ins that record their arguments and mimic the side effects the caller relies on, so
the checks pin the wiring: call order, handle identities resolved through the slots the two
`SBigNew` calls filled, the buffer passed to both the parse and the export, the exponent and
modulus slots, the unsigned tail-fill decision driven by the count the stand-in stores back, and
the free order. Observables per case are that normalized trace, the watched buffer image
(including a guard on each side), `EAX`, and restored `EBX`/`ESI`/`EDI`.

Six planted model bugs are checked — swapped exponent and modulus slots, deletion in allocation
order, a signed tail-fill comparison, a missing tail fill, the parse moved before the second
allocation, and passing the modulus where the exponent belongs. Fixed cases cover capacity 0,
the exact block size and `0xFFFFFFFF` against every written value, plus each of the nine
alignments across the watched region; random cases draw capacities and written counts from the
same extremes. The command above must print `ok:` for the fixed set followed by one `caught`
line per mutant; a `-count 1` run keeps every fixed case and still catches all six.

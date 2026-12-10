# SOURCE: the countdown's unit id — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range and `DumpBytes` for its instruction bytes. The
word they write is `0x7129d4`, the unit id the client countdown draws around:
`countdown_draw` (`FUN_0046c060`, [unnamed-frontier.md](unnamed-frontier.md))
loads it into `ECX` with `EDX` 1 for `client_unit_find` (`0x463990`, names.tsv),
which matches units on the `id` at `+0xc` (structs.tsv), and `FUN_0046bf90` sets
it to `0xffffffff` along with the rest of the client state. `XrefsTo 0x7129d4`
on 2026-12-08 lists those three functions and no other. The **d2d** column is as
in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0046bc70` | `countdown_unit_id_set` | `ECX` a unit pointer, nothing else passed in: no stack word and a plain `RET`, so the frame is the return word alone. `TEST ECX,ECX` / `JNZ 0x46bc7d` picks the arm; on the null arm `OR EAX,0xffffffff` leaves `EAX` at `0xffffffff` whatever it held, and on the other arm `MOV EAX,[ECX + 0xc]` takes the dword at `+0xc` of the pointer, the unit `id`. Both arms store that dword at `0x7129d4` and it comes back in `EAX`. No read of the unit past `+0xc`, no clamp, no callee, and the unit block is only read. `XrefsTo 0x46bc70` on 2026-12-08 lists one reference, `0x4ad38c`, an unconditional call in no function. | not compared |

## `FUN_0046bc70` (`countdown_unit_id_set`)

22 bytes, `85c9750983c8ffa3d4297100c38b410ca3d4297100c3` (`DumpBytes 0x46bc70
0x46bc86 0x16`):

```
0046bc70  TEST ECX,ECX                  ; 85 c9
0046bc72  JNZ 0x0046bc7d                ; 75 09
0046bc74  OR EAX,0xffffffff             ; 83 c8 ff
0046bc77  MOV [0x007129d4],EAX          ; a3 d4 29 71 00
0046bc7c  RET                           ; c3
0046bc7d  MOV EAX,dword ptr [ECX + 0xc] ; 8b 41 0c
0046bc80  MOV [0x007129d4],EAX          ; a3 d4 29 71 00
0046bc85  RET                           ; c3
```

The pointer is tested as a pointer: a null `ECX` stores `0xffffffff` without
reading it, and the incoming `EAX` plays no part on that arm because the `OR`
with `-1` covers it. `ECX` is read by the test and by the `MOV` and not written;
the other registers keep the values they went in with, and the plain `RET` is
over the return word alone, so `ESP` comes back 4 bytes above the entry `ESP`.

The call site `0x4ad38c` sits in a run of stubs of the shape
`CMP dword ptr [ECX + 0x10],0` / `JNZ 0x4ad425` / `CALL <helper>` / `RET 0x4`,
whose neighbours call the 0x46bxxx helpers of
[src-missile-at-unit.md](src-missile-at-unit.md) (`0x4ad356` → `FUN_0046ba90`,
`0x4ad368` → `FUN_0046bb90`, `0x4ad37a` → `FUN_0046b9a0`); the stub itself
passes the pointer in `ECX` and pops its own word.

The oracle is `tools/emu/countdown_unit_id_set.py`; it runs game.exe's own code
and hooks nothing, the function calling no other game.exe function:

```
cd tools/emu
.venv/bin/python countdown_unit_id_set.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python countdown_unit_id_set.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

It checks the executable hash, requires `EIP` at the return sentinel and the
`ESP` the `RET` leaves, and compares the stored word with the model of the
disassembly. Watched memory is the 0x40 bytes below the entry `ESP` and the 0x40
bytes at and above it (the return word), the 0x40 bytes at `0x7129b4` around
`0x7129d4` — so a store one word to either side, or no store, shows — two 0x40
-byte unit blocks planted with their own `+0xc` word and read back, a heap buffer
nothing may touch, the seven registers, `EIP` and `ESP`. The fixed cases put
`ECX` at 0 with the incoming `EAX` on 0, 1 and `0x5a5a5a5a`, and pass the two
blocks whose `+0xc` words are 0, 1, `0x12345678`, `0x5a5a5a5a`, `0x7fffffff`
and `0x80000000`, alternating the block so the read is the pointer's; the
pointer cases carry an incoming `EAX` of 0, 1, `0x12345678`, `0x7fffffff`,
`0x80000000` and `0xffffffff`; the random cases draw the pointer from the
two blocks or the null pointer, the id from that domain or anywhere in the dword
range. `--mutation-check` prints one `caught` line per defect it plants in the
model — the null arm's word (`null_arm_is_incoming_eax`, `null_arm_is_zero`,
`null_arm_is_one`), the pointer arm's (`unit_arm_is_minus_one`,
`unit_arm_is_pointer`, `unit_arm_or_incoming_eax`, `unit_id_at_plus_8`,
`unit_id_is_zero`), the store (`store_dropped`, `store_at_minus_4`,
`store_at_plus_4`, `unit_id_cleared`), the registers (`eax_is_incoming`,
`ecx_is_zero`, `ebx_is_zero`, `edx_is_zero`, `esi_not_kept`, `edi_not_kept`,
`ebp_not_kept`) and the stack (`stack_below_written`, `stack_above_written`,
`heap_written`, `esp_off_by_four`); the run names the count.
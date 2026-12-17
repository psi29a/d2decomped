# SOURCE: SRP client start — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-17
(`python3 tools/gaps.py`): srp-sha.md "The client" cites it — "`FUN_005286d0`
(record, user, password): both copied in, 32 random bytes of a, A = g^a mod N.
Called at `0x521ff6` (0x53 logon) and `0x5222ba`." — but it had no oracle of
its own. It is the client-side start of the SRP exchange srp-sha.md describes
(the salt/verifier creator `FUN_00528660` and the answer check `FUN_00528890`
sit beside it); the queue item that brought it here is BK725. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp \
        -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5286d0 0x528756 /tmp/d.txt

The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005286d0` | `srp_client_start` | ECX the SRP context — both callers load `MOV ECX,0x88273c` — and three stack words (record, user, password), `ret 0xc`. Copies the user into the record's `+0` and the password into `+0x20` with `FUN_004135d0` (size `0x7fffffff`, so no cap), takes 32 pool bytes of a into `+0x40` (`FUN_00527e70`), imports a (`FUN_0052a270`), makes an empty number (`FUN_0052a240`, ECX 0), powers it into g^a mod N (`FUN_0052a590`; g and N are the `+4`/`+8` words of the structure the context's first word points at), deletes a (`FUN_0052a600`), exports the result 32 bytes into `+0x60` (`FUN_0052a2a0`) and deletes that too. The answer is what the second delete returned. Run: `cd tools/emu && .venv/bin/python srp_client_start.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_005286d0` (`0x5286d0..0x528755`, 134 bytes, read 2026-12-17 with
`Disasm`) is

    005286d0  PUSH EBP
    005286d1  MOV EBP,ESP
    005286d3  MOV EAX,dword ptr [EBP + 0xc]  ; the user, a stack word
    005286d6  PUSH EBX
    005286d7  PUSH ESI
    005286d8  MOV ESI,dword ptr [EBP + 0x8]  ; the record
    005286db  PUSH EDI
    005286dc  PUSH 0x7fffffff                ; the copy size
    005286e1  PUSH EAX                       ; the user
    005286e2  PUSH ESI                       ; the record + 0
    005286e3  MOV EBX,ECX                    ; ECX, the SRP context, kept in EBX
    005286e5  CALL 0x004135d0                ; copy(record + 0, user, 0x7fffffff)
    005286ea  MOV ECX,dword ptr [EBP + 0x10] ; the password
    005286ed  PUSH 0x7fffffff
    005286f2  PUSH ECX
    005286f3  LEA EDX,[ESI + 0x20]           ; the record + 0x20
    005286f6  PUSH EDX
    005286f7  CALL 0x004135d0                ; copy(record + 0x20, password, 0x7fffffff)
    005286fc  PUSH 0x20
    005286fe  LEA EDI,[ESI + 0x40]           ; the record + 0x40, the a slot
    00528701  PUSH EDI
    00528702  MOV ECX,EBX                    ; the pool state (the context word)
    00528704  CALL 0x00527e70                ; 32 random bytes of a
    00528709  MOV EDX,0x20
    0052870e  MOV ECX,EDI
    00528710  CALL 0x0052a270                ; a number from the 32 bytes
    00528715  XOR ECX,ECX
    00528717  MOV dword ptr [EBP + 0xc],EAX  ; a, the imported number
    0052871a  CALL 0x0052a240                ; a new number set to 0
    0052871f  MOV EDI,EAX                    ; the result number
    00528721  MOV EAX,dword ptr [EBX]        ; the context's first word
    00528723  MOV ECX,dword ptr [EAX + 0x8]  ; N
    00528726  MOV EBX,dword ptr [EBP + 0xc]  ; a
    00528729  MOV EDX,dword ptr [EAX + 0x4]  ; g
    0052872c  PUSH ECX
    0052872d  PUSH EBX
    0052872e  MOV ECX,EDI
    00528730  CALL 0x0052a590                ; result = g^a mod N
    00528735  MOV ECX,EBX
    00528737  CALL 0x0052a600                ; delete a
    0052873c  PUSH 0x20
    0052873e  LEA EDX,[ESI + 0x60]           ; the record + 0x60, the A slot
    00528741  MOV ECX,EDI
    00528743  CALL 0x0052a2a0                ; export the result, 32 bytes
    00528748  MOV ECX,EDI
    0052874a  CALL 0x0052a600                ; delete the result
    0052874f  POP EDI
    00528750  POP ESI
    00528751  POP EBX
    00528752  POP EBP
    00528753  RET 0xc

The helpers are the ones srp-sha.md "The SBig wrappers" and "The random pool"
describe: `FUN_0052a240`/`FUN_0052a270` make numbers (from a dword, from n
little-endian bytes), `FUN_0052a590` (out, base, exp, m) is the power,
`FUN_0052a2a0` exports at most n bytes and zero-fills the rest, `FUN_0052a600`
is `sbig_delete` (names.tsv row `00424e40` names the Storm-level twin), and
`FUN_00527e70` takes n bytes from the pool state in ECX. The context is the
`0x88273c` word srp-sha.md "The context" covers: its first word points at
{set, g, N}, so `+4` is g and `+8` is N and the power computes A = g^a mod N.
`FUN_004135d0` is the bounded string copy (dst, src, size): `min(strlen,
size - 1)` bytes then a NUL; at size `0x7fffffff` it does not cut, so a long
user or password overflows the record's `0x20`-byte slots into the fields
behind — the callers hand it `0x100` buffers, and the bnet oracle's cases with
names past the cut keep that shape.

XrefsTo (`0x5286d0`, 2026-12-17) gives two call sites, both unconditional:
`FUN_005221f0` (`bnet_logon_srp_send`, names.tsv) at `0x5222ba`, pushing the
record `0x882680`, the uppercased user buffer and the record-password buffer
with `MOV ECX,0x88273c` — srp-sha.md "The logon step" follows the A at
`0x8826e0` (record `+ 0x60`) into the id `0x55` send — and `FUN_00521f60` at
`0x521ff6`, the 0x53 logon srp-sha.md names, with the same record, the same
context word and two uppercased stack buffers.

## Verification

`tools/emu/srp_client_start.py` runs the real bytes under Unicorn with the
seven callees hooked as recorders: the SBig wrappers allocate through Storm
memory (source-sbig-api.md) and the pool needs `FUN_00527dd0` to seed it, so
the hooks answer with fake handles and case-controlled bytes while the model
computes A = g^a mod N in Python. The copy rule is checked against game.exe's
own `FUN_004135d0` before the hook goes in (`self_check`, the same sizes
`tools/emu/bnet_logon_srp_send.py` verifies). Each case checks the ordered
events with the values the model computes, the `0x200`-byte record span against
the writes applied in event order (a long user or password overwrites the a
and A slots before the pool and the export write over them), EAX (the second
delete's answer), ECX and EDX (the last values the body set), EBX/ESI/EDI/EBP
(restored to 0), ESP (the `ret 0xc` balance) and EIP == RET_MAGIC. Fixed cases
cover a plain account, an empty user, an empty password, both empty, a user and
a password past the `0x20` credential slots, a user overlapping the a slot, high bytes,
a of zero, g of 1, N of 1 (A exports as zeros), a of 0xff bytes, matching texts
and a of 2; random cases add other lengths, pool bytes and context numbers.
Run `cd tools/emu && .venv/bin/python srp_client_start.py --exe /path/to/game.exe --mutation-check` (2026-12-17): twenty-five planted bugs are checked — `user_copy_dropped`, `pass_copy_dropped`,
`copy_size_wrong`, `copy_dst_swapped`, `copy_truncated`, `rng_dropped`,
`rng_n_wrong`, `rng_out_wrong`, `import_n_wrong`, `import_big_endian`,
`new_dropped`, `new_u_wrong`, `powmod_dropped`, `powmod_base_wrong`,
`powmod_math_wrong`, `free_a_dropped`, `free_b_dropped`, `free_order_swapped`,
`export_dropped`, `export_out_wrong`, `export_n_wrong`, `export_endian_wrong`,
`ret_word_wrong`, `eax_wrong` and `esi_not_restored`.

    cd tools/emu
    .venv/bin/python srp_client_start.py --exe /path/to/game.exe --mutation-check

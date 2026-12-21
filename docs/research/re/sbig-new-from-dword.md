# sbig_new_from_dword: the SRP "new number set to a dword" wrapper

The tracing agent chose the name below; the callees were already named
(`sbig_new`, `sbig_from_unsigned` in names.tsv). The oracle:

```sh
cd tools/emu && .venv/bin/python sbig_new_from_dword.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052a240` | `sbig_new_from_dword` | Fastcall, ECX the dword value u. Saves u in ESI (the incoming ECX is also pushed once and dropped), takes the address of a stack local holding an output handle, calls `sbig_new` (`FUN_00423950`) with that address as its single stack argument, then calls `sbig_from_unsigned` (`FUN_004238b0`, RET 8) with the written handle pushed first and the saved u pushed second, and returns the handle in EAX. Plain RET: each callee cleans its own arguments. srp-sha.md "The SBig wrappers" already describes it as "u): a new number set to u" | no counterpart found in the tree (the SRP big numbers are game-side only) |

## Callers

XrefsTo measured 2026-12-21 found ten sites, each inside the SRP client code
around srp-client-start.md: `FUN_005280c0` (three), `FUN_005281d0` (two),
`FUN_00528660`, `FUN_005286d0`, `FUN_00528760`, `FUN_005289f0` and
`FUN_00528ac0` (one each). The documented uses build small constants such as
the exponent 0 for the g^a mod N power (`srp_client_start`).

## Notes

- The wrapper ignores both callees' return values: EAX comes from the local
  `sbig_new` filled in, so a failed construction (the constructor writing a
  null handle) would pass 0 as the destination of the set call. The oracle
  scripts that null-handle case.
- `sbig_new` is reached with the address of the caller's own stack frame slot,
  not a heap pointer; the oracle asserts the recorded argument stays on the
  emulated stack.

## The disassembly

The body spans `0x52a240`..`0x52a261` (33 octets per functions.tsv): prologue
with the two saves at 0x52a243..0x52a244, the local's address and the
`sbig_new` call at 0x52a245..0x52a24b, the reload of the handle and the
`sbig_from_unsigned` call at 0x52a250..0x52a255, and the return through EAX at
0x52a25a..0x52a261. Re-check: disassemble `0x52a240`..`0x52a262`.

## The oracle

`tools/emu/sbig_new_from_dword.py` hooks both callees with scripted per-case
results (the handle `sbig_new` writes, and a distinct return value for each
callee) and checks the wrapper wiring: the call order, `sbig_new`'s single
argument being the caller's stack slot, `sbig_from_unsigned` receiving exactly
that handle and u in that order, and EAX being the handle rather than either
callee's answer. Five fixed cases (u = 0, 1, 0xffffffff, 0x80000000,
0x7ffffff9; the first also forces a null handle) plus random ones.
`--mutation-check` plants seven model defects and requires each to be caught:
`swap_args`, `u_zero`, `dst_is_out_ptr`, `ret_fromu_ret`, `ret_new_ret`,
`ret_input_u`, `no_fromu`.
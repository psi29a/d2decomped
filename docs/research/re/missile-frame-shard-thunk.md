# FUN_005ae8a0 — `missile_frame_shard_thunk`

A thunk with no direct caller; its only xref is a data reference at 0x73c788. It takes ECX
and EDX only (EDX the holder) and its answer comes from the tail step, not from any
computation of its own.

## The disassembly (0x5ae8a0..0x5ae93f)

| Address  | Instruction                                        | Role                                          |
|----------|----------------------------------------------------|-----------------------------------------------|
| 0x5ae8a3 | `mov ebx,ecx; mov esi,edx; test; jz`               | saves unit/holder, null holder bails           |
| 0x5ae8ab | `[esi+4]` handle through the control block         | inlined lookup (0x744304, base +0xb64, lim +0xb6c) |
| 0x5ae8b8 | `cmp word ptr [18], -1`                            | flag word at absolute 0x18: negative → `mov eax,2; ret` with no calls |
| 0x5ae8c1 | `call FUN_0064a210` (holder)                       | v = shard answer for the holder's srvdofunc    |
| 0x5ae8c9 | row `[+0x40]`, `max(·,1)` divisor                  | d; q = truncated v/d                           |
| 0x5ae8e1 | t = max(q,2); w = `[+0x38]` + t                    | two of the spawn values                        |
| 0x5ae8f0 | u = max(`[+0x3c]` − q, 3) → EAX                     | third spawn value, passed as a register input  |
| 0x5ae901 | sign-extended word at `[+0x18]`                    | v2                                             |
| 0x5ae90e | `push` unit, w, v2, 5; `call FUN_005a9820`         | shard spawner of missiles srvdofunc 10          |
| 0x5ae924 | pops, EDX ← holder, ECX ← unit, `jmp FUN_005ae1f0` | tail into the srvdofunc 1 frame step            |

So the function prepares four values for FUN_005a9820 — (unit, w, v2, 5) on the stack
with u in EAX and the holder still in ESI — then hands control to FUN_005ae1f0 with
(EDX holder, ECX unit). The flag word at absolute address 0x18 is a low-address global
the sibling thunk at 0x5ae940 shares; -1 answers 2, and the game keeps holders valid on
this path.

## The oracle

`tools/emu/missile_frame_shard_thunk.py` installs a synthetic control block (limit 8),
maps page zero to seed the flag word with -1, hooks FUN_0064a210, FUN_005a9820 and the
tail target FUN_005ae1f0 with synthetic answers, and checks each call tuple plus the
returned dword against a model of the formulas above. Mutants `null_holder_proceeds`,
`t_min_three`, `u_default_one`, `v2_zero_extend`, `tail_registers_swapped`,
`w_adds_q_directly`, `u_no_subtraction` and `divisor_raw` are each caught at the default
count and at `--count 1`. The divisor clamp is a floor at 1, so a zero or negative
+0x40 still divides by 1; q itself comes from signed truncated division.
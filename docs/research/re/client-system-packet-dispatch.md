# FUN_0045c850 — `client_system_packet_dispatch`

The client-side dispatch of system packets: ECX carries a packet buffer, EDX its
length, and the first byte picks one of six outcomes through a jump table at
0x45c894. net-join.md owns the protocol vocabulary for this entry — "Other
system packets (S->C, client FUN_0045c850)" lists AF as connect accepted setting
DAT_007a0618 to 1 and B0 as refused or leave done clearing it, documents the B3
save-chunk reassembly into DAT_007a5224 (case 0xb3 → FUN_0045c620) and the B4
`[B4, u32 reason]` shape whose reasons 1..0x1a each reach FUN_0044e380 — and
net-join.md:763 records that the client connect loop (FUN_0044bad0) pops system
packets through this entry. unnamed-frontier.md:65 already described the gate
and the 0xaf..0xb4 range from its caller's side when it traced
`net_watchdog_check`. `XrefsTo 0x45c850` on 2026-12-19 lists three call sites:
one in FUN_0044bad0 (0x44bb4e), one in net_watchdog_check at 0x44bd5a and one
in the d2d-side drain of FUN_0044c6e0 at 0x44c70c, whose code this page read on
the same day: `CALL 0x52a8b0` reads a packet into a 0x200 stack buffer and the
answer becomes EDX, with −1 as the no-packet value the gate below tests. The
two helpers the table reaches are outside this item's scope by design — B3's
reassembler is documented in net-join.md and B4's tail carries no RET of its own
(it chains into FUN_0044e380) — so both run as hooks here.

## The disassembly (0x45c850..0x45c8d9, table included)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x45c850..0x45c855 | `CMP EDX,-0x1`; `MOV EAX,ECX`; `JZ 0x45c876` | the gate: a length of −1 — the callers' no-packet answer — jumps to the shared bare return; EAX already holds the incoming buffer pointer |
| 0x45c857..0x45c863 | `MOVZX ECX,byte ptr [EAX]`; `LEA EDX,[ECX + 0xffffff51]`; `CMP EDX,0x5`/`JA 0x45c876` | the range check on the first byte: EDX becomes byte − 0xaf and anything above 5 also lands on the shared return; ECX now holds the byte itself and EDX keeps its wrapped value whatever the outcome |
| 0x45c865..0x45c869 | `JMP dword ptr [EDX*0x4 + 0x45c894]` | the table dispatch with EAX = buffer, ECX = first byte and EDX = index; pefile on 2026-12-19 read the six dwords: store-1 block, store-0 block, the shared RET twice, the B3 wrapper and the B4 tail jump |
| 0x45c86c..0x45c881 | `[0x7a0618]←1` falling into `RET`; `[0x7a0618]←0`/`RET` | AF sets the connect flag and B0 clears it; each ends at its own return, with EAX still the buffer pointer |
| 0x45c882..0x45c88b | `PUSH ESI`; `MOV ESI,EAX`; `CALL 0x45c620`; `POP ESI`; `RET` | the B3 case: the reassembler receives the buffer in ESI (plain RET measured, so its answer survives) and whatever it leaves in EAX becomes this function's answer |
| 0x45c88c | `JMP 0x45c6d0` | the B4 tail jump: 0x45c6d0 reads a u32 at `[EAX+1]`, tests it against 0x19 and chains through its own table into FUN_0044e380 — read on 2026-12-19, it carries no RET of its own, so the chain returns straight to this function's caller |

Three facts pin the model. First, both no-op paths converge on the shared bare
RET at 0x45c876 placed after AF's store: a length of −1 and any first byte
outside 0xaf..0xb4 leave DAT_007a0618 untouched, while EAX ends at the incoming
buffer pointer because the entry's `MOV EAX,ECX` ran before the gate — a model
that stores on the no-op paths, gates on another length or loses that copy fails
the flag and register probes at once. Second, `MOVZX` destroys ECX with the first
byte before the comparison and `LEA` leaves the wrapped index in EDX: refused
bytes still end with ECX = the byte and EDX = its wrapped value (0xb5 leaves 6,
0x00 leaves 0xffffff51), which is what separates a refusal from the gate in the
log. Third, the B3 and B4 answers ride on their callees — the reassembler's
answer comes back through `POP ESI`/`RET`, and the B4 chain returns to this
function's caller with whatever EAX it left — so the hooks at 0x45c620 and
0x45c6d0 answer with scripted values and final EAX becomes a deterministic
probe on both cases, while ESI survives B3 through the push/pop pair on each
path.

## The oracle

`tools/emu/client_system_packet_dispatch.py` replays the entry under Unicorn
with the two table targets hooked — the reassembler logging the buffer it
received in ESI and answering a scripted value, the reason dispatch reading the
u32 at buffer+1, logging it and answering another scripted value — and seeding
DAT_007a0618 per case with its neighbour word probed beside it. The buffer is
planted from the case's packet over a constant fill pattern.

Twelve fixed cases cover the gate (length −1), both flag stores including a
clear-on-clear, the two shared-return bytes seeded from 1, the B3 and B4 cases
with their scripted answers and a reason word whose +2 neighbour differs, a byte
below the range with its wrapped index, the byte just above it, a length of zero
still dispatching and a length of −2 passing through; random draws extend to the
default count of 60. Each case compares the call log (the SAVE_CHUNK or REASON
entry with its argument), the two flag-word probes, the six incoming-or-defined
registers (EAX the answer, ECX the first byte on each non-gated path, EDX the
index or wrapped value) and final ESP against BASE. Twelve planted model defects
are each caught by that run at the default count and at `--count 1` (2026-12-19):
the gate moved to length zero or dropped, the entry's pointer copy dropped, the
dispatch reading one byte over, the flag stores swapped or skipped, the store
landing four bytes low, the shared return clearing the flag, and both callee
answers replaced by zero with ESI left clobbered on B3.

## The disconnect handler (`FUN_0044e380`, 125 bytes)

`FUN_0044e380` (`ECX` reason, `RET 0`) is the disconnect routine that B4's
reason table chains into:

- Early-returns with all state untouched if `tick_window_check`
  (`FUN_0044e040(ECX=0x7a0684)`) returns non-zero, or if `DAT_007a0604 != 0`
  or `DAT_007a062c != 0`.
- Stores `reason` into `DAT_007a05d4`, replacing it with `9` when signed
  `reason >= 0x1d` (`CMP ESI, 0x1d; JL` at `0x44e3a1..0x44e3aa`, so negative
  values pass unchanged).
- Calls `FUN_00456300(ECX=1, EDX=0)`, restarts the tick window at
  `DAT_007a0684 = GetTickCount()` / `DAT_007a0688 = 0x9c4` (2500 ms), sets
  `DAT_007a0620 = 1`, clears `DAT_007a061c = 0` and `DAT_007a0618 = 0`, and
  tail-jumps to `FUN_0044b880(ECX=0)`.

Verified by `cd tools/emu && uv run python client_disconnect.py --exe <game.exe> --mutation-check`
(8 cases covering all three guards and reason boundaries `0`, `0x1c`, `0x1d`,
`100`, and `-1`, catching all 8 bytecode mutations).
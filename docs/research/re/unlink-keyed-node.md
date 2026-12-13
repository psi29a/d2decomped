# FUN_00507900 — `unlink_keyed_node`

A keyed-list removal with zero recorded callers (XrefsTo for the entry came back empty,
measured 2026-12-10). It takes ECX a record R whose first dword must be 0xc — anything
else goes down the log-and-exit path and cases keep it at 0xc — and EDX a NUL-terminated
key K. The record's +0x40 dword heads a chain of pool nodes; each node stores its key
bytes from +0 and links to the next node through the +0x34 dword.

## The disassembly (0x507900..0x5079b8)

| Address  | Instruction                                 | Role                                          |
|----------|---------------------------------------------|-----------------------------------------------|
| 0x507904 | `MOV [EBP-4],EDX`                           | the key lands in the frame's second slot       |
| 0x507909 | `CMP dword ptr [EDX],0xc` / `JZ`            | record marker check; off it is log-and-exit    |
| 0x50792d | `MOV ECX,[EDX+0x40]`                        | the chain head                                |
| 0x507945 | `MOV BL,[EAX]` / `CMP BL,[ESI]`             | one byte of the unrolled two-at-a-time strcmp  |
| 0x507961 | `XOR EAX,EAX`                               | both bytes hit their NUL at once — string match |
| 0x507965 | `SBB EAX,EAX; SBB EAX,-0x1`                 | a mismatch sets eax to 1 and the walk continues to the next node |
| 0x507970 | `MOV ECX,[ECX+0x34]`                        | advance along the chain on a miss              |
| 0x507980 | match: `CMP [EDX+0x44],ECX` / `JNZ`         | clear R+0x44 when it points at the found node  |
| 0x50798c | `TEST EDI,EDI`                              | no predecessor means re-head the list          |
| 0x5079a2 | `MOV EDX,0x6dd070; CALL FUN_0040b3c0`       | free the node: size 0xa7, pool id 0x6dd070     |

Two behaviors worth pinning down. A byte mismatch leaves the search running: the SBB
pair leaves eax=1 so `TEST EAX; JZ` falls through to advancing along +0x34, and the walk
stops only at the chain end or on a match — which the unrolled loop reaches just when
both keys hit their NUL in step. And the miss exit at 0x507977 zeroes eax after the pops,
so the return dword is exactly the hit flag: one when found, zero when the chain ran out.

## The oracle

`tools/emu/unlink_keyed_node.py` runs the real code with a single hook on FUN_0040b3c0
— the pool free wrapper tools/emu/automap_tree.py and bnnews_cache.py hook at two dwords
of cleanup — recording the freed node plus its size argument and pool id. Each case builds
a chain of keyed nodes, writes the key into a fresh buffer and checks the returned dword
against the hit decided from memory beforehand, the splice slot (the head re-head when the
removed node was first, otherwise the predecessor's link), the +0x44 sentinel slot and the
recorded free tuple. Cases cover empty keys, empty chains, matches at head, tail and middle,
a non-matching key that shares prefixes and the +0x44 slot pointing either way. Mutants
`no_sentinel_clear`, `head_splice_dropped`, `free_skipped` and `hit_returns_zero` plant a
missed sentinel clear, an un-reheaded head, a missing free call and an inverted return;
each is caught at the default count and at `--count 1`.

The node layout stays descriptive: keys sit at +0 because that is where the walk starts
reading them, and +0x34 is the link because that is where the advance reads it back.
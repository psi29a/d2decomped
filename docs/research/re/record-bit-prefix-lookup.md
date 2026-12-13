# FUN_0041ebc0 — `record_bit_prefix_lookup`

A prefix lookup inside an object-local table, in the shape of a Storm bit reader.
Thiscall with ECX = the object and one stack word (RET 4) pointing at the
accumulator `{cursor @+0, word @+4, count @+8}` in the layout FUN_0041d880 uses for
its bit stream: `cursor` reads at that point of the buffer, `word` holds bits and
`count` how many are live. It is called from one place, FUN_0041f740, which pushes
the accumulator pointer, sets ECX = its own first parameter and compares the answer
against 0x101 at 0x41f7a8; neither the caller nor this function has a d2d counterpart
yet, so the reading below stays mechanical.

## The disassembly (0x41ebc6..0x41ed26)

| Address    | Instruction                                | Role                                              |
|------------|--------------------------------------------|---------------------------------------------------|
| 0x41ebce   | `CMP` count against 7, `JA` past the gate  | a short word is topped up, a long one is left be  |
| 0x41ebd9…  | u16 at `[cursor]`, `SHL ESI,CL`, `OR`, +2  | word gets value << count; cursor += 2; count+=16  |

The table probe runs from the top of the function: keyval = word & 0x7f, the slot
address is obj + (keyval*3 + 0xD1D)*4, which lands in the 128-entry table at
obj+0x3474 with stride 12 and entries `{key @+0, depth @+4, node @+8}`. A hit needs
`entry[+0] == obj[+4]`.

| Address    | Instruction                                | Role                                              |
|------------|--------------------------------------------|---------------------------------------------------|
| 0x41ec19   | `CMP` entry depth against 7, `JBE`         | a shallow hit answers right away                  |
| 0x41ec21…  | `SHR EDX,7`, count -= 7                    | a deep hit skips 7 bits and walks from entry node |
| 0x41ec30…  | `SHR EDX,CL`, count -= depth               | word >>= depth, count -= depth                     |
| 0x41ec39   | `[entry+8]` into EAX, `RET 4`              | the hit's payload returns                         |
| 0x41ec44   | p = obj[+0x3060]; v = *( *p + 4 )          | the miss head                                     |
| 0x41ec53…  | `SETLE DL / SUB 1 / AND EDX,ECX`           | node = (v signed-positive) ? v & ~1 : 0           |

The walk loop at 0x41ec62 consumes one bit per round: the low bit of word is tested
before the shift, count drops by 1 and word >>= 1 go into the accumulator; when
count hits 0 the refill reads a u32 at cursor, advances it by 4 and sets count =
0x20. Each round first hops `node = [node+0x14]` (the head is pre-offset), takes
`[node+4]` on a 1 bit, increments depth, remembers the node once depth reaches 7 and
keeps going while `[node+0x14] != 0`. A node value of 0 walks the zero page at
address 0, which stays readable, so that clamp path runs instead of faulting.

| Address    | Instruction                                | Role                                              |
|------------|--------------------------------------------|---------------------------------------------------|
| 0x41eca3   | hit flag against 0                         | a probe hit returns `[node+8]` with no writes     |
| 0x41ecac   | `CMP` depth against 7, `JBE`               | a shallow miss fills the table                    |
| 0x41ecb1…  | three stores into [probe]                  | a deep miss records {obj[+4], depth, slot}        |
| 0x41ecd6…  | `SHR` by (32-depth)&31 then keyval         | fill mask: the high depth bits of keyval          |
| 0x41ece7…  | slot addr obj+0x347C + mask*12             | first fill slot                                   |
| 0x41ed06…  | stores at -8/-4/0                         | writes {obj[+4], depth, [node+8]}                 |
| 0x41ed14…  | mask += 1<<depth while u32(mask) <= 0x7f   | next slots are stride (1<<depth)*12 away          |

Both the fill loop and the deep-miss record end at `EAX = [node+8]` before `RET 4`.

## The oracle

`tools/emu/record_bit_prefix_lookup.py` builds one case per random draw: an object
whose +0x3474 table carries a mix of matching keys, depths and payloads, a
topologically ordered arena of records (+4 child, +8 payload, +0x14 next), the block
behind obj+0x3060 and a patterned bit stream; it then runs the function on game.exe
and on the model and compares the object region, the arena, the accumulator, the
stream and the return value. The mutants `phaseA_off`, `topup_adds_32`,
`early_hit_lt`, `no_slot_store`, `fill_skip`, `probe_base_3470`, `miss_no_clamp` and
`refill_u32_16` are each caught at the default count and at `--count 1`: for case 0
only, a shape per mutant drives the accumulator into that mutant's branch (a hit with
depth 7 or below, a long spine walk with a mid-walk refill, a shallow or deep miss),
while the remaining 249 at the default count stay random.
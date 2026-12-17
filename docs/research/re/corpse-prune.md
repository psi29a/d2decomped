# FUN_0057f690 — `player_corpses_prune`

The corpse prune that sits under the death path (player-frontier.md "Too many
corpses"). EAX is the player unit, one stack word w1 = `[ebp+8]` is the game
pointer and `RET 4` pops w1 alone. XrefsTo on 2026-12-17 lists one caller, the
wrapper FUN_0057f700 at 0x57f71c (unconditional), which prunes and then reads
the count through inv_corpse_count before comparing against 15. The names.tsv
rows carry the callees: inv_corpse_remove FUN_0063d4e0 (its removers list this
function too) and inv_corpse_node_id FUN_0063d630; the two other readers, the
list head at 0x63d570 and the node's next link at 0x63d610, are one-instruction
accessors of inventory +0x34 and node +0xc. The unit lookup FUN_00552f60 takes
(the game) in ECX, type 0 in EDX and the id on the stack (collision.md).

## The disassembly (0x57f690..0x57f700)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x57f693  | `PUSH ECX; PUSH EBX`                 | the saved slots both tails pop back (see below)         |
| 0x57f695  | `MOV EBX,[EAX+0x60]`                 | the player's corpse inventory; `[EBX]` carries the magic 0x1020304 and +0x34 the list head (inventory.md:78) |
| 0x57f69a  | `JNZ`                                | a null inventory returns 0 having touched nothing else — path A |
| 0x57f6a5  | `PUSH ESI; PUSH EBX; CALL 0x63d570`  | the caller's ESI is saved, the inventory goes to the head reader (its `RET 4` takes that slot) and `[EBP-4]` starts the kept counter at 0 |
| 0x57f6b7  | `JZ 0x57f6f5`                        | no head — a bad magic or an empty list: straight to the tail with EAX = 0; this skips the `PUSH EDI` at 0x57f6b9 |
| 0x57f6c0  | loop over the nodes, node in ESI     | next = `[node+0xc]`, id = `[node+4]`, both read for real; ECX = w1, EDX = 0, `PUSH id`, FUN_00552f60(id) |
| 0x57f6dd  | `JNZ`                                | found: the counter at `[EBP-4]` goes up by 1            |
| 0x57f6df  | missed                               | `PUSH 1; PUSH id; PUSH EBX; CALL 0x63d4e0` — inv_corpse_remove(inv, id, 1), its `RET 0xc` takes the three words |
| 0x57f6f2  | `JNZ`                                | node = next, while non-zero                             |
| 0x57f6fd  | tail                                 | EAX = the counter; `POP ESI; POP EBX` restore the saved slots; ECX ends as w1 once any iteration ran (the loop reloads it before each find) |

The prologue pushes the caller's ECX and EBX, path B adds the caller's ESI on
top of them and its inventory slot goes back through the head reader's `RET 4`,
so both tails pop exactly the saved slots: ESI and EBX return as sent on each
path, and the counter word is abandoned below them.

## The oracle

`tools/emu/corpse_prune.py` plants the player, the game pointer, an inventory
with its magic and a chain of corpse nodes with real memory; the three list
readers run for real. Two callees are hooked: FUN_00552f60 answers planted unit
pointers per node id and inv_corpse_remove is logged side-effect free. Six fixed
cases cover the null inventory, the empty list, a bad-magic inventory with a
node planted behind it, a three-node chain none missed, a four-node chain missing
its second and fourth nodes and a two-node chain missing both; random padding
brings the total to 60. The comparison is the ordered log (find's ECX/EDX
arguments included), EAX, ESP after `RET 4`, the final registers on each path
and six planted defects — a node kept though missed, a remove logged with flag
0, a remove logged with its neighbour's id, the first node dropped from the
prediction, ECX expected as the last find answer instead of w1 and a bad-magic
inventory predicted to walk its planted node — each diverges on a fixed case;
caught at the default count and at `--count 1`. No counterpart in d2d: the
corpse prune is not ported.
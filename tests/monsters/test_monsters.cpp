// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Monster spawning and stats over hand-made tables: the region takes
// every listed type once, rooms fill by density, Fallen come as a leader
// with a party, nothing lands on a blocked subtile or by the entrance.
// The AIs are in test_monster_ai and test_monster_thinks.
#include <missiles.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <rules.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::rules;

// Missile flights game.exe flew (tools/emu/missiles.py --dump: a Blood
// Moor game, FUN_0059fa30 then srvdofunc 1 a frame at a time), each to its
// range or the foe it struck, against rules::MissileFlight: the frame it
// ended, how, where, and an FNV-1a of every frame's 16.16 position.
static void missile_flights() {
    struct Case { int from_x, from_y, to_x, to_y, vel, vel_lev, max_vel, accel, level, range, activate, bolt, foe_x, foe_y, foe_size, frames, struck;
                  std::uint32_t end_x, end_y, hash; int missile_size = 1; };
    static constexpr Case kCases[] = {
    { 4921, 4749, 4918, 4748, 8, 0, 8, 0, 4, 40, 0, -1, 4921, 4747, 2, 40, 0, 0x132b4300u, 0x1288ca60u, 0x6b670dc1u },   // shafire1 lvl 4
    { 4650, 4684, 4648, 4681, 24, 0, 24, 0, 29, 40, 0, -1, 4647, 4681, 2, 3, 1, 0x1228a37eu, 0x1249af70u, 0x82eceda0u },   // spike5 lvl 29
    { 4932, 4584, 4935, 4579, 12, 0, 12, 0, 2, 77, 0, 2, 4935, 4584, 2, 77, 0, 0x13528000u, 0x11ce8000u, 0x9f6a00d7u },   // chargedbolt lvl 2
    { 4710, 4660, 4705, 4651, 24, 0, 24, 0, 31, 40, 0, -1, 0, 0, 0, 40, 0, 0x1250c7b0u, 0x120d1790u, 0xae0a0f58u },   // spike5 lvl 31
    { 4912, 4662, 4905, 4670, 24, 1, 56, -1, 17, 40, 0, -1, 4908, 4665, 2, 40, 0, 0x131072b4u, 0x125b2d7cu, 0x365c26b8u },   // random lvl 17
    { 5005, 4739, 5008, 4736, 20, 0, 20, 0, 20, 50, 0, -1, 0, 0, 0, 50, 0, 0x13aea460u, 0x12625ba0u, 0x6d57586cu },   // firebolt lvl 20
    { 4942, 4557, 4949, 4555, 24, 0, 24, 0, 20, 40, 0, -1, 4949, 4555, 2, 6, 1, 0x1354fe30u, 0x11cba8c4u, 0x7b68752bu },   // arrow lvl 20
    { 5000, 4662, 4993, 4669, 12, 0, 12, 0, 18, 50, 0, -1, 4994, 4666, 2, 50, 0, 0x13749d60u, 0x124a62a0u, 0x604653fcu },   // icebolt lvl 18
    { 4738, 4729, 4740, 4730, 20, 0, 20, 0, 2, 50, 0, -1, 4737, 4730, 2, 50, 0, 0x12ac7d06u, 0x128e5408u, 0xbf4734a3u },   // andypoisonbolt lvl 2
    { 4995, 4737, 4993, 4737, 8, 0, 8, 0, 31, 40, 0, -1, 4993, 4738, 2, 5, 1, 0x1381a000u, 0x12818000u, 0xc6db7fdfu },   // shafire1 lvl 31
    { 4918, 4727, 4917, 4734, 24, 0, 24, 0, 9, 40, 0, -1, 0, 0, 0, 40, 0, 0x133031a0u, 0x12a40cb0u, 0x3bbd5c24u },   // arrow lvl 9
    { 4607, 4734, 4611, 4728, 10, 8, 10, 0, 9, 40, 0, -1, 4608, 4731, 2, 3, 1, 0x1200f93au, 0x127c458eu, 0x69e2ddbfu },   // spike1 lvl 9
    { 4700, 4726, 4701, 4727, 10, 10, 28, 0, 2, 40, 0, -1, 4702, 4727, 2, 2, 1, 0x125d4ba0u, 0x12774ba0u, 0x0c4b47e9u },   // random lvl 2
    { 4694, 4765, 4683, 4746, 12, 0, 12, 0, 24, 50, 0, -1, 4687, 4750, 3, 28, 1, 0x124ea6e4u, 0x128fd87cu, 0xd36e354fu },   // icebolt lvl 24
    { 4683, 4683, 4684, 4684, 12, 0, 12, 0, 27, 77, 0, 3, 4682, 4685, 2, 4, 1, 0x124b8000u, 0x124d3000u, 0xd4efaa33u },   // chargedbolt lvl 27
    { 4994, 4574, 4991, 4575, 10, 8, 10, 0, 21, 40, 0, -1, 0, 0, 0, 40, 0, 0x134b53a0u, 0x11f0bfb8u, 0x90f60bd2u },   // spike1 lvl 21
    { 4747, 4563, 4750, 4561, 20, 0, 20, 0, 1, 50, 0, -1, 4749, 4563, 2, 2, 1, 0x128d1050u, 0x11d27746u, 0x3e89ec31u },   // andypoisonbolt lvl 1
    { 4979, 4631, 4976, 4634, 20, 0, 20, 0, 11, 50, 0, -1, 4977, 4633, 2, 3, 1, 0x137182f0u, 0x12197d10u, 0xd13fc487u },   // firebolt lvl 11
    // missiles.py 3000 20261206 --act1 --dump: Act 1's shooters.
    { 4655, 4681, 4656, 4682, 14, 0, 14, 0, 20, 30, 0, -1, 0, 0, 0, 30, 0, 0x123d6b70u, 0x12576b70u, 0x958d009du },   // vampirefireball lvl 20
    { 4693, 4693, 4680, 4671, 16, 0, 16, 0, 5, 40, 0, -1, 0, 0, 0, 40, 0, 0x12464040u, 0x123bacc0u, 0x4c1afc03u },   // cr_arrow2 lvl 5
    { 4679, 4701, 4679, 4699, 24, 0, 24, 0, 8, 40, 0, -1, 4680, 4703, 3, 40, 0, 0x12478000u, 0x12308000u, 0x9ef523e9u },   // skbowarrow1 lvl 8
    { 4687, 4563, 4688, 4564, 26, 8, 1, 173, 14, 40, 0, -1, 0, 0, 0, 40, 0, 0x125664c0u, 0x11da64c0u, 0x0ce6c9d5u },   // random lvl 14
    { 4675, 4674, 4679, 4666, 24, 0, 24, 0, 22, 40, 0, -1, 0, 0, 0, 40, 0, 0x12577ec0u, 0x121a30f0u, 0xe7a418d1u },   // skbowarrow2 lvl 22
    { 4877, 4729, 4880, 4739, 14, 0, 14, 0, 4, 40, 0, -1, 4877, 4731, 2, 1, 1, 0x130db027u, 0x127a20f2u, 0x22b0b53cu },   // skmage4 lvl 4
    { 4808, 4610, 4817, 4592, 8, 0, 8, 0, 11, 40, 0, -1, 0, 0, 0, 40, 0, 0x12cf2a40u, 0x11f51050u, 0x5848027eu },   // shafire1 lvl 11
    { 4646, 4597, 4647, 4598, 9, 0, 9, 0, 32, 40, 0, -1, 4644, 4595, 2, 40, 0, 0x12326e60u, 0x12016e60u, 0xf3a0d114u },   // skmage1 lvl 32
    { 4940, 4622, 4950, 4630, 20, 4, 20, 0, 8, 40, 0, -1, 4945, 4628, 2, 40, 0, 0x136fb610u, 0x122a8110u, 0x3eedcd18u },   // spike4 lvl 8
    { 4766, 4563, 4749, 4581, 10, 8, 10, 0, 18, 40, 0, -1, 0, 0, 0, 40, 0, 0x127a9c80u, 0x11f9cc60u, 0x4b797a9au },   // spike1 lvl 18
    { 4916, 4653, 4918, 4656, 10, 0, 10, 0, 36, 40, 0, -1, 0, 0, 0, 40, 0, 0x133ed730u, 0x123d2320u, 0x82fe64bbu },   // bighead4 lvl 36
    { 4684, 4611, 4680, 4614, 12, 0, 12, 0, 21, 40, 0, -1, 0, 0, 0, 40, 0, 0x123a7ce8u, 0x1210f988u, 0x10fe0165u },   // shafire3 lvl 21
    { 4605, 4645, 4606, 4646, 14, 0, 14, 0, 39, 40, 0, -1, 0, 0, 0, 40, 0, 0x12100f40u, 0x12380f40u, 0x4d1b0770u },   // skmage3 lvl 39
    { 4626, 4696, 4625, 4705, 20, 0, 20, 0, 34, 40, 0, -1, 4623, 4699, 2, 40, 0, 0x120e6600u, 0x127dc568u, 0xd2c61c0au },   // cr_arrow4 lvl 34
    { 4678, 4708, 4707, 4718, 14, 0, 14, 0, 18, 40, 0, -1, 0, 0, 0, 40, 0, 0x125f5be8u, 0x126cea10u, 0xf8e75481u },   // cr_arrow1 lvl 18
    { 4954, 4681, 4957, 4680, 20, 0, 20, 0, 35, 40, 0, -1, 4956, 4679, 2, 2, 1, 0x135c47a0u, 0x1248e94cu, 0x680c6632u },   // cr_arrow4 lvl 35
    { 4606, 4607, 4577, 4591, 18, 0, 18, 0, 39, 40, 0, -1, 4603, 4604, 2, 4, 1, 0x11fb8b5cu, 0x11fddef8u, 0x98d24e83u },   // cr_arrow3 lvl 39
    { 5038, 4770, 5038, 4767, 8, 0, 8, 0, 12, 40, 0, -1, 5040, 4769, 2, 40, 0, 0x13ae8000u, 0x12938000u, 0xa39e45deu },   // bighead1 lvl 12
    { 4654, 4772, 4664, 4768, 24, 0, 24, 0, 2, 40, 0, -1, 4653, 4769, 2, 40, 0, 0x12585e70u, 0x12940540u, 0x5241a77eu },   // skbowarrow3 lvl 2
    { 4717, 4665, 4708, 4673, 18, 0, 18, 0, 5, 40, 0, -1, 4707, 4670, 2, 40, 0, 0x12543000u, 0x124fd238u, 0xb6d4f986u },   // cr_arrow3 lvl 5
    { 4616, 4711, 4616, 4715, 10, 0, 10, 0, 5, 40, 0, -1, 4615, 4716, 2, 10, 1, 0x12088000u, 0x126c3000u, 0xb3bc3e5au },   // bighead4 lvl 5
    { 4915, 4619, 4906, 4618, 12, 0, 12, 0, 26, 40, 0, -1, 0, 0, 0, 40, 0, 0x131d2328u, 0x12090a00u, 0xde067515u },   // skmage2 lvl 26
    { 4950, 4649, 4969, 4665, 8, 0, 8, 0, 24, 40, 0, -1, 4960, 4657, 2, 32, 1, 0x135fb600u, 0x12313000u, 0xe1b4389eu },   // shafire1 lvl 24
    { 4745, 4752, 4742, 4753, 14, 0, 14, 0, 25, 30, 0, -1, 4742, 4754, 2, 5, 1, 0x128662a8u, 0x129187bbu, 0x2ca5dc0fu },   // vampirefireball lvl 25
    { 4641, 4595, 4643, 4592, 8, 0, 8, 0, 19, 40, 0, -1, 4644, 4592, 2, 8, 1, 0x12232790u, 0x11f0ff80u, 0xa4708490u },   // bighead1 lvl 19
    { 4606, 4687, 4605, 4713, 12, 0, 12, 0, 9, 40, 0, -1, 4605, 4690, 2, 5, 1, 0x11fe6980u, 0x12524f79u, 0x5865b49fu },   // skmage2 lvl 9
    { 5007, 4730, 5007, 4729, 12, 0, 12, 0, 17, 40, 0, -1, 5007, 4727, 2, 3, 1, 0x138f8000u, 0x1278d000u, 0x34907809u },   // shafire3 lvl 17
    { 4622, 4592, 4604, 4606, 14, 0, 14, 0, 26, 40, 0, -1, 0, 0, 0, 40, 0, 0x11f9b918u, 0x120088d8u, 0xd0259455u },   // skmage4 lvl 26
    { 5030, 4738, 5050, 4764, 24, 0, 24, 0, 37, 40, 0, -1, 5038, 4749, 2, 11, 1, 0x13ae02c4u, 0x128c558au, 0x2daf208bu },   // skbowarrow1 lvl 37
    { 4656, 4634, 4629, 4645, 20, 4, 20, 0, 22, 40, 0, -1, 4640, 4642, 3, 13, 1, 0x121ef97au, 0x122189abu, 0x10bbe95du },   // spike4 lvl 22
    { 4938, 4553, 4948, 4559, 10, 8, 10, 0, 12, 40, 0, -1, 4943, 4555, 2, 4, 1, 0x134e09f4u, 0x11cb9e2cu, 0x4436706du },   // spike1 lvl 12
    { 4890, 4563, 4888, 4560, 2, 5, 56, -12, 16, 40, 0, -1, 4888, 4561, 2, 4, 1, 0x13194254u, 0x11d19fa0u, 0xeae0e98au },   // random lvl 16
    { 4873, 4721, 4855, 4715, 14, 0, 14, 0, 7, 40, 0, -1, 4863, 4717, 2, 16, 1, 0x12ff8880u, 0x126e3410u, 0x4f2c5ff9u },   // cr_arrow1 lvl 7
    { 4695, 4689, 4680, 4701, 24, 0, 24, 0, 37, 40, 0, -1, 4683, 4697, 2, 12, 1, 0x124cefc8u, 0x1259e6b8u, 0x5043a204u },   // skbowarrow2 lvl 37
    { 4717, 4713, 4718, 4714, 9, 0, 9, 0, 29, 40, 0, -1, 4719, 4715, 2, 6, 1, 0x126f4a28u, 0x126b4a28u, 0x4cc6ccedu },   // skmage1 lvl 29
    { 5029, 4608, 5019, 4578, 14, 0, 14, 0, 22, 40, 0, -1, 5029, 4606, 2, 1, 1, 0x13a54b41u, 0x11ffe088u, 0x59112f29u },   // skmage3 lvl 22
    { 4650, 4726, 4658, 4727, 16, 0, 16, 0, 36, 40, 0, -1, 4657, 4726, 2, 9, 1, 0x123133c4u, 0x12774a80u, 0xe0e17726u },   // cr_arrow2 lvl 36
    { 5049, 4637, 5040, 4665, 24, 0, 24, 0, 18, 40, 0, -1, 5046, 4645, 2, 7, 1, 0x13b7229cu, 0x1225027cu, 0x8328be96u },   // skbowarrow3 lvl 18
    // missiles.py 3000 20261206 --act3 --dump: Act 3's (Size 2's last field: their footprint on a foe).
    { 4655, 4681, 4656, 4682, 20, 0, 20, 0, 20, 90, 0, -1, 0, 0, 0, 90, 0, 0x126b27e0u, 0x128527e0u, 0xd633b0b5u },   // blowgun lvl 20
    { 4693, 4693, 4695, 4692, 5, 0, 5, 0, 11, 24, 0, -1, 0, 0, 0, 24, 0, 0x125a89d0u, 0x12530028u, 0x0bcf0a0eu, 2 },   // mummyex lvl 11
    { 4920, 4750, 4921, 4749, 5, 0, 5, 0, 15, 24, 0, -1, 0, 0, 0, 24, 0, 0x133c7a20u, 0x128a85e0u, 0xeaac9ebdu, 2 },   // mummy1 lvl 15
    { 4927, 4643, 4900, 4671, 39, 10, 9, -10, 10, 40, 0, -1, 0, 0, 0, 40, 0, 0x132ad9dcu, 0x1238fe44u, 0x277afeabu },   // random lvl 10
    { 4669, 4624, 4666, 4609, 12, 0, 12, 0, 28, 30, 0, -1, 0, 0, 0, 30, 0, 0x123a3dbeu, 0x11fff244u, 0x4f09c884u },   // frogpois lvl 28
    { 4805, 4764, 4782, 4752, 6, 0, 6, 0, 5, 50, 0, -1, 4803, 4764, 2, 3, 1, 0x12c4c05du, 0x129c1c70u, 0xe20be1f0u },   // trap cursed skull right lvl 5
    { 5009, 4638, 5024, 4662, 32, 0, 32, 0, 38, 40, 0, -1, 5019, 4654, 3, 11, 1, 0x139a3698u, 0x122c82b0u, 0xc27f37acu, 2 },   // willowisplightningbolt lvl 38
    { 4766, 4563, 4749, 4581, 5, 0, 5, 0, 18, 24, 0, -1, 0, 0, 0, 24, 0, 0x129aa7a0u, 0x11d79a78u, 0x0548f2a4u, 2 },   // mummy4 lvl 18
    { 4684, 4611, 4680, 4614, 9, 0, 9, 0, 21, 50, 0, -1, 0, 0, 0, 50, 0, 0x123b9cf4u, 0x121021cau, 0x18cad366u },   // trap spike left lvl 21
    { 4605, 4645, 4606, 4646, 6, 0, 6, 0, 39, 50, 0, -1, 0, 0, 0, 50, 0, 0x12077150u, 0x122f7150u, 0x097b1b25u },   // trap poison ball left lvl 39
    { 4626, 4696, 4625, 4705, 9, 0, 9, 0, 34, 50, 0, -1, 4623, 4699, 2, 50, 0, 0x12103160u, 0x126d76feu, 0x429bd5f8u },   // trap spike right lvl 34
    { 5016, 4677, 5017, 4678, 5, 0, 5, 0, 1, 24, 0, -1, 5018, 4677, 2, 4, 1, 0x139929b0u, 0x124629b0u, 0x31402d43u, 2 },   // mummy4 lvl 1
    { 4920, 4633, 4921, 4629, 32, 0, 32, 0, 31, 40, 0, -1, 4921, 4632, 3, 1, 1, 0x1338db08u, 0x12180af8u, 0xa95b651du, 2 },   // willowisplightningbolt2 lvl 31
    { 4691, 4700, 4686, 4692, 32, 0, 32, 0, 25, 40, 0, -1, 0, 0, 0, 40, 0, 0x1233d0c0u, 0x12298d80u, 0x293006d4u, 2 },   // willowisplightningbolt lvl 25
    { 4678, 4708, 4707, 4718, 12, 0, 12, 0, 18, 40, 0, -1, 0, 0, 0, 40, 0, 0x125bced8u, 0x126bb668u, 0x69a3c4d7u },   // tentaclegoo lvl 18
    { 4916, 4578, 4915, 4575, 20, 0, 20, 0, 3, 15, 0, -1, 0, 0, 0, 15, 0, 0x133015bau, 0x11d526d0u, 0x98363760u },   // highpriestlightning lvl 3
    { 4654, 4772, 4664, 4768, 15, 0, 15, 0, 2, 40, 0, -1, 4653, 4769, 2, 40, 0, 0x1248aae8u, 0x129a3348u, 0xa6411e63u },   // frogfire lvl 2
    { 4764, 4766, 4760, 4763, 6, 0, 6, 0, 36, 50, 0, -1, 4760, 4764, 2, 12, 1, 0x1299cc50u, 0x129c7a8cu, 0x755c7a0au },   // trap poison ball left lvl 36
    { 4812, 4746, 4826, 4766, 5, 0, 5, 0, 29, 24, 0, -1, 4813, 4745, 2, 4, 1, 0x12cd08a4u, 0x128b4538u, 0x47d324b7u, 2 },   // mummy1 lvl 29
    { 4981, 4591, 4984, 4589, 5, 0, 5, 0, 35, 24, 0, -1, 4983, 4590, 2, 3, 1, 0x1376161eu, 0x11ef1cb8u, 0xb6a662efu, 2 },   // mummyex lvl 35
    { 4613, 4622, 4609, 4629, 6, 0, 6, 0, 31, 50, 0, -1, 4615, 4622, 2, 50, 0, 0x11fe909cu, 0x121abb72u, 0xf4ddcc8au },   // trap cursed skull right lvl 31
    { 4684, 4551, 4689, 4561, 33, 7, 24, -124, 3, 40, 0, -1, 4690, 4560, 2, 7, 1, 0x12516a5cu, 0x11d168c4u, 0xed2aa969u },   // random lvl 3
    { 5030, 4738, 5050, 4764, 20, 0, 20, 0, 37, 90, 0, -1, 5038, 4749, 2, 14, 1, 0x13ae774cu, 0x128cee1eu, 0x2b87667eu },   // blowgun lvl 37
    { 4669, 4566, 4670, 4567, 32, 0, 32, 0, 19, 40, 0, -1, 0, 0, 0, 40, 0, 0x1267ec00u, 0x1200ec00u, 0x2cd5b2f4u, 2 },   // willowisplightningbolt2 lvl 19
    { 4634, 4634, 4626, 4631, 15, 0, 15, 0, 4, 40, 0, -1, 4626, 4632, 2, 10, 1, 0x1213e808u, 0x12180f82u, 0xe0fb7c79u },   // frogfire lvl 4
    { 4654, 4643, 4650, 4652, 12, 0, 12, 0, 15, 30, 0, -1, 4651, 4649, 2, 11, 1, 0x122c0124u, 0x12292909u, 0x36297ef0u },   // frogpois lvl 15
    { 4698, 4762, 4706, 4763, 12, 0, 12, 0, 5, 40, 0, -1, 4703, 4763, 2, 8, 1, 0x125ef7d8u, 0x129b0700u, 0xd7c81390u },   // tentaclegoo lvl 5
    { 4726, 4653, 4724, 4650, 9, 0, 9, 0, 8, 50, 0, -1, 4724, 4652, 2, 3, 1, 0x1275cd4du, 0x122c71cau, 0xa04dffc7u },   // trap spike left lvl 8
    { 5029, 4608, 5029, 4598, 20, 0, 20, 0, 25, 15, 0, -1, 5030, 4607, 2, 1, 1, 0x13a58000u, 0x11ff9000u, 0xb33e3669u },   // highpriestlightning lvl 25
    { 5015, 4698, 5016, 4698, 9, 0, 9, 0, 25, 50, 0, -1, 5018, 4697, 3, 4, 1, 0x13993000u, 0x125a8000u, 0x2c36fadfu },   // trap spike right lvl 25
    };
    for (const auto& test_case : kCases) {
        auto flight = MissileFlight::launch(test_case.from_x, test_case.from_y, test_case.to_x, test_case.to_y,
                                            missile_velocity(test_case.vel, test_case.vel_lev, test_case.level), test_case.max_vel << 8, test_case.accel);
        const bool at_itself = test_case.to_x == test_case.from_x && test_case.to_y == test_case.from_y;
        const int to_x = test_case.to_x + (at_itself ? 1 : 0), to_y = test_case.to_y + (at_itself ? 1 : 0);
        if (test_case.bolt >= 0) flight.points = wiggle_points(test_case.from_x, test_case.from_y, to_x, to_y, test_case.range, Rng{ std::uint32_t(to_x + test_case.bolt) });
        std::uint32_t hash = 0x811C9DC5u;
        int frames = 0, struck = 0;
        for (int left = test_case.range;;) {
            const bool flying = flight.step([](int, int) { return false; });
            ++frames;
            for (const std::uint32_t value : { flight.x, flight.y })
                for (int shift = 0; shift < 32; shift += 8) hash = (hash ^ ((value >> shift) & 0xffu)) * 0x01000193u;
            if (!flying || --left < 1) break;
            if (left > test_case.range - test_case.activate || test_case.foe_size == 0) continue;
            if (std::ranges::any_of(flight.crossed, [&](const auto& spot) { return missile_touches(spot.first, spot.second, test_case.foe_x, test_case.foe_y, test_case.foe_size, test_case.missile_size); })) {
                struck = 1;
                break;
            }
        }
        if (frames != test_case.frames || struck != test_case.struck || flight.x != test_case.end_x || flight.y != test_case.end_y || hash != test_case.hash) {
            std::printf("missile %d,%d -> %d,%d: %d frames struck %d at %#x,%#x hash %#x, game.exe %d %d %#x,%#x %#x\n", test_case.from_x, test_case.from_y,
                        test_case.to_x, test_case.to_y, frames, struck, flight.x, flight.y, hash, test_case.frames, test_case.struck, test_case.end_x, test_case.end_y, test_case.hash);
            std::abort();
        }
    }
    // FUN_00641cb0's shapes by missile size / unit size: the farthest offset
    // each strikes, and the nearest it misses. A blank Size strikes none.
    assert(missile_touches(0, 0, 0, 0, 1, 1) && !missile_touches(1, 0, 0, 0, 1, 1));
    assert(missile_touches(1, 0, 0, 0, 1, 2) && !missile_touches(1, 1, 0, 0, 2, 1));
    assert(missile_touches(1, 1, 0, 0, 3, 1) && missile_touches(1, 1, 0, 0, 1, 3) && !missile_touches(2, 0, 0, 0, 1, 3));
    assert(missile_touches(2, 0, 0, 0, 2, 2) && missile_touches(1, 1, 0, 0, 2, 2) && !missile_touches(2, 1, 0, 0, 2, 2));
    assert(missile_touches(2, 1, 0, 0, 3, 2) && missile_touches(1, 2, 0, 0, 2, 3) && !missile_touches(2, 2, 0, 0, 3, 2));
    assert(missile_touches(2, 2, 0, 0, 3, 3) && !missile_touches(3, 0, 0, 0, 3, 3) && !missile_touches(0, 0, 0, 0, 1, 0));
    // FUN_0064d9b0's wall test by missile Size: 1 the subtile, 2 the plus (missiles.py --act3: mummy1..4, the wisps' bolts), 3 the 3x3.
    assert(missile_wall_cells(1).size() == 1 && missile_wall_cells(0).size() == 1 && missile_wall_cells(2).size() == 5 && missile_wall_cells(3).size() == 9);
    assert(std::ranges::contains(missile_wall_cells(2), std::pair{ 0, -1 }) && !std::ranges::contains(missile_wall_cells(2), std::pair{ 1, 1 }));
    // A wall: the step that reaches it ends the flight at the centre of the
    // last free point (FUN_00650150), not of the step's end.
    auto flight = MissileFlight::launch(100, 100, 120, 100, missile_velocity(24, 0, 1), 24 << 8, 0);
    assert(flight.velocity == 4608 && flight.aim_x == 4096 && flight.aim_y == 0);
    int frames = 1;
    while (flight.step([](int x, int) { return x >= 104; })) ++frames;
    assert(frames == 4 && flight.x == (103u << 16) + 0x8000 && flight.y == (100u << 16) + 0x8000);
    // FUN_0064fb90 (a missile's path, flag 0x40000): a step's end off its rooms isn't taken, nor the last free
    // point a wall stops it on; it stops where it was (two subtiles a frame from 100.5).
    auto unplaced = MissileFlight::launch(100, 100, 120, 100, 8192, 8192, 0);
    assert(!unplaced.step([](int, int) { return false; }, [](int x, int) { return x < 102; }) && unplaced.x == (100u << 16) + 0x8000);
    for (const bool placed : { true, false }) {
        auto walled = MissileFlight::launch(100, 100, 120, 100, 8192, 8192, 0);
        const auto wall = [](int x, int) { return x >= 104; };
        const auto rooms = [placed](int x, int) { return placed || x != 103; };
        assert(walled.step(wall, rooms) && walled.x == (102u << 16) + 0x8000);
        assert(!walled.step(wall, rooms) && walled.x == ((placed ? 103u : 102u) << 16) + 0x8000);
    }
    // FUN_0064ceb0's split: four rooms round (10, 10); the top-left's near list lacks the bottom-right, yet its
    // right neighbour's has it, so the 3x3 at (10, 10) is in its rooms (a test per cell from A would read 0x27).
    {
        using Rect = std::array<int, 4>;
        static constexpr Rect kTopLeft{ 0, 0, 10, 10 }, kTopRight{ 10, 0, 10, 10 }, kBottomLeft{ 0, 10, 10, 10 }, kBottomRight{ 10, 10, 10, 10 };
        const auto around = [](const Rect& room) -> std::vector<Rect> {
            if (room == kTopLeft) return { kTopRight, kBottomLeft };
            if (room == kTopRight) return { kTopLeft, kBottomRight };
            if (room == kBottomLeft) return { kTopLeft, kBottomRight };
            return { kTopRight, kBottomLeft };
        };
        const auto inside = [](const Rect& rect, int x, int y) { return x >= rect[0] && y >= rect[1] && x < rect[0] + rect[2] && y < rect[1] + rect[3]; };
        const auto holding = [&](const Rect& room, int x, int y) -> std::optional<Rect> {
            if (inside(room, x, y)) return room;
            for (const auto& rect : around(room))
                if (inside(rect, x, y)) return rect;
            return std::nullopt;
        };
        assert(!missile_rect_off(kTopLeft, 9, 9, 11, 11, holding));
        assert(!holding(kTopLeft, 10, 10));                                        // the cell itself, from A: off
        assert(missile_rect_off(kTopRight, 18, 8, 20, 10, holding));                // its right column in no room
        assert(missile_rect_off(kTopLeft, -1, 4, 1, 6, holding));                   // its top-left in no room
    }
    assert(missile_velocity(10, 8, 4) == (14 << 8) * 75 / 100 && missile_range(40, 5, 3) == 55);
}

// Diablo's target score against game.exe's own (FUN_005e8530, tools/emu/diablo_score.py).
void diablo_scores() {
    static constexpr std::string_view kCases[] = {
#include "diablo_score_cases.inc"
    };
    for (const auto line : kCases) {
        std::istringstream fields{ std::string(line) };
        d2d::rules::DiabloPick pick;
        int damage = 0, state = 0, life = 0, reach = 0, line_clear = 0, bonus = 0, want = 0;
        fields >> pick.damage_resist >> pick.magic_resist >> pick.fire_resist >> pick.light_resist >> pick.cold_resist >> damage
               >> pick.left_skill >> pick.left_level >> pick.left_rank >> pick.right_skill >> pick.right_level >> pick.right_rank
               >> state >> life >> reach >> line_clear >> bonus >> want;
        pick.max_damage = damage; pick.state_b = state != 0;
        assert(d2d::rules::diablo_score(pick, life, reach != 0, line_clear != 0, bonus != 0) == want);
    }
    // Baal's own copy of the score (FUN_005fbb00) counts cold resist
    // whether or not the target is in reach, unlike Diablo's FUN_005e8530:
    // traced against stock 1.14d, tools/emu/ai_baal_score_probe.py.
    {
        d2d::rules::DiabloPick pick;
        for (const auto& [cold, want] : { std::pair{0, 17}, std::pair{330, 18}, std::pair{660, 19} }) {
            pick.cold_resist = cold;
            assert(d2d::rules::diablo_score(pick, 100, false, true, false, false) == want);
        }
    }
}

// The max damage a swing leaves for Diablo's score (FUN_005a4f50): that mode's, plus its elements.
void swing_max_damages() {
    d2d::rules::MonStats stats;
    stats.a1_max = 10; stats.a2_max = 20; stats.s1_max = 30;
    stats.elements[0] = { 0, 50, 1, 7, 0, "A1" };     // fire on A1
    stats.elements[1] = { 3, 100, 2, 64, 25, "A2" };  // poison on A2: x 10 >> 8
    assert(d2d::rules::swing_max_damage(stats, "") == 0);
    assert(d2d::rules::swing_max_damage(stats, "A1") == 17);
    assert(d2d::rules::swing_max_damage(stats, "A2") == 20 + 64 * 10 / 256);
    assert(d2d::rules::swing_max_damage(stats, "S1") == 30);
    assert(d2d::rules::swing_max_damage(stats, "S2") == 10);
}

// MonProp slots (FUN_00573cb0's end): in order, a chance slot stepping the
// unit seed first, the item property path's min..max draw on it too.
static void monster_prop_rolls() {
    Tables tables;
    tables.properties["thorns"] = { { .func = 1, .stat = 78 } };
    tables.properties["swing2"] = { { .func = 1, .stat = 93 } };
    MonType quill;
    quill.props[2] = { { "thorns", "", 30, 40, 0 }, { "swing2", "", 20, 20, 50 } };
    for (std::uint32_t start = 1; start < 40; ++start) {
        Rng seed(start), expect(start);
        const auto props = monster_props(tables, quill, 2, seed);
        const int thorns = expect.range(30, 40);
        const bool swings = int(expect.next() % 100) < 50;
        assert(props.thorns == thorns && props.ias == (swings ? 20 : 0) && seed.low == expect.low);
    }
    Rng seed(5);
    assert(monster_props(tables, quill, 0, seed).thorns == 0 && seed.low == 5);   // none in normal
}

int main() try {
    missile_flights();
    monster_prop_rolls();
    diablo_scores();
    swing_max_damages();
    Monsters monsters;
    MonType zombie;
    zombie.id = "zombie1"; zombie.spawnable = true; zombie.base = 5;
    zombie.min_grp = 1; zombie.max_grp = 2; zombie.rarity = 2; zombie.level = { 1, 36, 67 };
    zombie.diff[0] = { .min_hp = 101, .max_hp = 181, .armor_class = 84, .exp = 111, .a1_min = 51, .a1_max = 151, .a1_th = 101 };
    MonType fallen;
    fallen.id = "fallen1"; fallen.spawnable = true; fallen.base = 19;
    fallen.min_grp = 2; fallen.max_grp = 3; fallen.party_min = 2; fallen.party_max = 3; fallen.rarity = 2;
    fallen.minion = { 1, -1 };
    MonType off;
    off.id = "off"; off.rarity = 5;                               // not isSpawn: never in a region
    monsters.types = { std::move(zombie), std::move(fallen), std::move(off) };
    for (std::size_t i = 0; i < monsters.types.size(); ++i) monsters.by_id[monsters.types[i].id] = int(i);
    monsters.lvl.resize(2);
    monsters.lvl[1] = { .armor_class = { 6, 0, 0 }, .to_hit = { 8, 0, 0 }, .hit_points = { 7, 0, 0 }, .damage = { 2, 0, 0 }, .experience = { 30, 0, 0 } };

    // Region: all three listed, the disabled one dropped.
    LevelMon level_mon{ .density = { 10000, 0, 0 }, .num_mon = 3, .mon = { 0, 1, 2 } };
    Rng rng{ 42 };
    const auto reg = monster_region(monsters, level_mon, 0, rng);
    assert(reg.types.size() == 2 && reg.total == 4);

    // Room population: objgroups.cpp's port, proven by tools/emu/sweep.sh monsters ($DIFFICULTY 0..2).

    // Stats: zombie level 1 in normal = 7 HP x 101..181 %.
    Rng stats_rng{ 3 };
    for (int i = 0; i < 50; ++i) {
        const auto stats = monster_stats(monsters, 0, 0, stats_rng);
        assert(stats.level == 1 && stats.hit_points >= 7 && stats.hit_points <= 12);
        assert(stats.armor_class == 5 && stats.to_hit == 8 && stats.a1_min == 1 && stats.a1_max == 3 && stats.exp == 33);
    }
    // A noRatio row (FUN_006538a0, flag +0xc & 4) takes its MonStats values
    // as written: life 101..181, defense 84, experience 111, damage 51..151.
    {
        auto raw = monsters;
        raw.types[0].no_ratio = true;
        Rng raw_rng{ 3 };
        const auto stats = monster_stats(raw, 0, 0, raw_rng);
        assert(stats.hit_points >= 101 && stats.hit_points <= 181 && stats.armor_class == 84 && stats.exp == 111);
        assert(stats.to_hit == 101 && stats.a1_min == 51 && stats.a1_max == 151);
    }
    // Three players: experience + 100 % (player_exp_pct); not for a row with
    // an Align (MonStats +0x4c, FUN_00573930: a hireling, a town guard).
    {
        auto aligned = monsters;
        Rng party_rng{ 3 };
        assert(monster_stats(aligned, 0, 0, party_rng, 0, 3).exp == 66);
        aligned.types[0].align = 1;
        assert(monster_stats(aligned, 0, 0, party_rng, 0, 3).exp == 33);
    }
    // A boss's leveladd (FUN_005a0e40) raises the level after FUN_00573cb0
    // read life, defence and experience at the MonStats level; to-hit and
    // damage follow the raised level (FUN_005a4f50).
    {
        auto raised = std::move(monsters);
        raised.lvl.resize(5);
        raised.lvl[4] = { .armor_class = { 60, 0, 0 }, .to_hit = { 80, 0, 0 }, .hit_points = { 70, 0, 0 }, .damage = { 20, 0, 0 }, .experience = { 300, 0, 0 } };
        Rng boss_rng{ 3 };
        const auto stats = monster_stats(raised, 0, 0, boss_rng, 3);
        assert(stats.level == 4 && stats.hit_points >= 7 && stats.hit_points <= 12 && stats.armor_class == 5 && stats.exp == 33);
        assert(stats.to_hit == 80 && stats.a1_max > 3);
    }
    // The level a monster starts at (FUN_00573cb0 0x573e15..0x573e70): its
    // MonStats Level by difficulty; in Nightmare and Hell the area's MonLvl2Ex /
    // MonLvl3Ex instead, unless the row is noRatio (flag 4) or boss (flag 0x40).
    // Life, defence and experience are read at that level, to-hit and damage at
    // it plus the mods' leveladd. Plain, champion, unique, superunique and minion,
    // all three difficulties, from the rows below (no names).
    {
        Monsters area_test;
        area_test.lvl.resize(101);
        for (int level = 1; level <= 100; ++level) {
            const int row = level * 10;
            area_test.lvl[std::size_t(level)] = { .armor_class = { row, row, row }, .to_hit = { row + 1, row + 1, row + 1 }, .hit_points = { row + 2, row + 2, row + 2 },
                                                  .damage = { row + 3, row + 3, row + 3 }, .experience = { row + 4, row + 4, row + 4 } };
        }
        MonType plain, no_ratio, boss;
        plain.level = { 2, 30, 60 };
        no_ratio.level = { 3, 31, 61 }; no_ratio.no_ratio = true;
        boss.level = { 4, 32, 62 }; boss.boss_column = true;
        for (auto* type : { &plain, &no_ratio, &boss })
            for (auto& per_difficulty : type->diff) per_difficulty = { .min_hp = 100, .max_hp = 100, .armor_class = 100, .exp = 100, .a1_min = 100, .a1_max = 100, .a1_th = 100 };
        area_test.types = { plain, no_ratio, boss };
        const std::array<int, 3> area = { 5, 40, 70 };                    // MonLvl1Ex .. MonLvl3Ex of the area
        // The level of each row by difficulty with the area known: the area's
        // on Nightmare and Hell for the plain row, its own for the other two; and
        // the MonStats level whatever the area when it isn't known (-1).
        const int want_level[3][3] = { { 2, 40, 70 }, { 3, 31, 61 }, { 4, 32, 62 } };
        const int own_level[3][3] = { { 2, 30, 60 }, { 3, 31, 61 }, { 4, 32, 62 } };
        // leveladd: unique / superunique +3, champion +2 (-1 more on a unique champion), minion +3.
        UMods umods;
        umods.constants = { 20, 100, 75, 50, 200, 150, 100, 300, 200, 100, 75, 100, 50, 100, 75, 150, 0, 33, 33, 0, 50, 50, 33, 33, 33,
                 50, 50, 50, 66, 66, 66, 100, 100, 100 };
        const int adds[] = { 0, boss_stats(umods, plain, Boss::champion, { 16 }, 1).level_add, boss_stats(umods, plain, Boss::unique, {}, 1).level_add,
                             boss_stats(umods, plain, Boss::superunique, {}, 1).level_add, boss_stats(umods, plain, Boss::minion, {}, 1).level_add };
        assert(adds[0] == 0 && adds[1] == 2 && adds[2] == 3 && adds[3] == 3 && adds[4] == 3);
        for (int row = 0; row < 3; ++row)
            for (int difficulty = 0; difficulty < 3; ++difficulty)
                for (const int add : adds) {
                    Rng at_area{ 9 }, at_own{ 9 };
                    const auto got = monster_stats(area_test, row, difficulty, at_area, add, 1, area[std::size_t(difficulty)]);
                    const int base = want_level[row][difficulty], raised = base + add;
                    // life, defence and experience at the starting level; to-hit and damage at the raised one
                    assert(got.level == raised);
                    if (row == 1) {                                  // noRatio: the MonStats values as written, whatever the level
                        assert(got.hit_points == 100 && got.armor_class == 100 && got.exp == 100 && got.to_hit == 100 && got.a1_min == 100);
                    } else {
                        assert(got.hit_points == base * 10 + 2 && got.armor_class == base * 10 && got.exp == base * 10 + 4);
                        assert(got.to_hit == raised * 10 + 1 && got.a1_min == raised * 10 + 3);
                    }
                    // an unknown area changes nothing: the MonStats level, as before the rule
                    const auto own = monster_stats(area_test, row, difficulty, at_own, add);
                    const int own_base = own_level[row][difficulty];
                    assert(own.level == own_base + add && own.hit_points == (row == 1 ? 100 : own_base * 10 + 2) && own.exp == (row == 1 ? 100 : own_base * 10 + 4));
                    // Normal never reads the area
                    if (difficulty == 0) assert(got.level == own.level && got.hit_points == own.hit_points);
                }
        area_test.types[1].diff[1].min_hp = area_test.types[1].diff[1].max_hp = 0;
        Rng zero_life{ 9 };
        assert(monster_stats(area_test, 1, 1, zero_life, 2).hit_points == 0);
        assert(start_level(plain, 1, 40) == 40 && start_level(plain, 2, 70) == 70 && start_level(plain, 0, 5) == 2 && start_level(plain, 1, -1) == 30);
        assert(start_level(no_ratio, 2, 70) == 61 && start_level(boss, 1, 40) == 32);
    }
    // Champions and uniques (uniques.hpp) on a small MonUMod: champion
    // chance 20; hell uniques take 3 mods, never twice; the stat rules.
    {
        UMods umods;
        umods.constants = { 20, 100, 75, 50, 200, 150, 100, 300, 200, 100, 75, 100, 50, 100, 75, 150, 0, 33, 33, 0, 50, 50, 33, 33, 33,
                 50, 50, 50, 66, 66, 66, 100, 100, 100 };
        for (int id : { 5, 6, 8, 9, 17, 18, 27, 28 }) umods.rows.push_back({ id, true, false, 0, "", "", {}, { 6, 6, 6 } });
        umods.rows.push_back({ 16, true, true, 0, "", "", { 1, 1, 1 }, {} });
        MonType type;
        type.velocity = 6;
        type.diff[2].res = { 0, 0, 0, 0, 0, 0 };
        int champions = 0;
        for (std::uint32_t seed = 1; seed <= 1000; ++seed) {
            Rng boss_rng{ seed };
            const auto boss = roll_boss(umods, type, 2, true, boss_rng);
            if (boss.kind == Boss::champion) { ++champions; assert(boss.mods == std::vector<int>{ 16 }); continue; }
            assert(boss.mods.size() == 3 && boss.mods[0] != boss.mods[1] && boss.mods[1] != boss.mods[2] && boss.mods[0] != boss.mods[2]);
        }
        assert(champions > 140 && champions < 260);                     // ~20 %
        const auto unique_stats = boss_stats(umods, type, Boss::unique, { 9, 28 }, 2);   // hell: fire enchanted, stone skin
        assert(unique_stats.level_add == 3 && unique_stats.exp_mult == 5 && unique_stats.hp_pct == 100 && unique_stats.elem_pct[0] && unique_stats.elem_pct[0]->first == 66);
        assert(unique_stats.res_add[2] == 75 && unique_stats.res_add[0] == 50 && unique_stats.double_defense);
        const auto champion_stats = boss_stats(umods, type, Boss::champion, { 16 }, 1);
        assert(champion_stats.level_add == 2 && champion_stats.exp_mult == 3 && champion_stats.hp_pct == 150 && champion_stats.dmg_pct == 75 && champion_stats.tohit_pct == 56 && champion_stats.velocity_pct == 20);   // nightmare keeps 75 % (kBossBonus)
        const auto minion_stats = boss_stats(umods, type, Boss::minion, {}, 0);     // a unique's minion: leveladd and its minion life row
        assert(minion_stats.level_add == 3 && minion_stats.exp_mult == 5 && minion_stats.hp_pct == 100);
        const auto fast_stats = boss_stats(umods, type, Boss::unique, { 6 }, 0);       // fast: 2048 / 6 - 128 -> 100 max
        assert(fast_stats.velocity_pct == 100);
        // The champion kinds (FUN_005a1080 .. FUN_005a1280), nightmare.
        const auto ghostly = boss_stats(umods, type, Boss::champion, { 36 }, 1);
        assert(ghostly.velocity_pct == 0 && ghostly.phys_resist == 80 && ghostly.elem_pct[2] && ghostly.elem_len == 150 && ghostly.level_add == 2);
        const auto fanatic = boss_stats(umods, type, Boss::champion, { 37 }, 1);
        assert(fanatic.velocity_pct == 100 && fanatic.defense_pct == -70);
        assert(boss_stats(umods, type, Boss::champion, { 38 }, 1).life_after_pct == 100);
        const auto berserk = boss_stats(umods, type, Boss::champion, { 39 }, 1);
        assert(berserk.life_after_pct == -75 && berserk.level_add == 3 && berserk.exp_mult == 5 && berserk.velocity_pct == 0
               && berserk.dmg_pct == 225 && berserk.tohit_pct == 225 && berserk.hp_pct == 150);
        auto wisp = std::move(type);
        wisp.base = 0x76;                                                           // willowisp1's family: half the damage part
        const auto wisp_berserk = boss_stats(umods, wisp, Boss::champion, { 39 }, 1);
        assert(wisp_berserk.dmg_pct == 112 && wisp_berserk.tohit_pct == 225);
        const auto wisp_champion = boss_stats(umods, wisp, Boss::champion, { 16 }, 1);
        assert(wisp_champion.dmg_pct == 37 && wisp_champion.tohit_pct == 56);
        const auto wisp_strong = boss_stats(umods, wisp, Boss::unique, { 5 }, 1);
        assert(wisp_strong.dmg_pct == 56 && wisp_strong.tohit_pct == 75);
        // A champion's name word (FUN_004ac870): its champion mod's; the
        // fixed rndname alone falls through to the table's last.
        assert(champion_word({ 16 }) == 0xc94 && champion_word({ 36 }) == 0x2b4c && champion_word({ 39 }) == 0x2b4f);
        assert(champion_word({ 16, 5 }) == 0xc94 && champion_word({}) == 0x2b4f);
        // Fire Enchanted's death blast (FUN_005a2620): max life x CE % (35 in
        // nightmare), less a third; rolled from 60 % up.
        assert((fire_blast(2037, 1) == std::pair{ 285, 475 }) && (fire_blast(100, 0) == std::pair{ 22, 38 }) && fire_blast(800, 2).second == 20);
        // Aura Enchanted: one of the six below level 20 at mlvl / 5..8;
        // superunique 37 Fanaticism.
        for (int seed = 0; seed < 200; ++seed) {
            const auto aura = boss_aura(18, seed, -1);
            assert(aura.skill != 118 && aura.level >= 2 && aura.level <= 3);
        }
        assert(boss_aura(40, 5, 37).skill == 122 && boss_aura(40, 5, 37).level == 5);
        // The name over the life bar (FUN_00454ad0): uniques gold, champions
        // blue, Duriel gold whatever he is; Andariel white.
        assert(bar_name_colour(Boss::superunique, "corruptrogue3") == kNameGold && bar_name_colour(Boss::champion, "zombie1") == kNameBlue);
        assert(bar_life_share(50, 100) == 64 && bar_life_share(0, 100) == 2 && bar_life_share(200, 100) == 0x80 && bar_life_share(5, 0) == 0x80);   // FUN_004525f0
        assert(bar_name_colour(Boss::none, "duriel") == kNameGold && bar_name_colour(Boss::none, "andariel") == kNameWhite && bar_name_colour(Boss::minion, "fallen1") == kNameWhite);
        // Act bosses (FUN_005b1cf0, by BaseId): Andariel mod 22, Blood Raven
        // 12, 22 and half freeze, the Smith 22, all flag 8 (gold, as a unique);
        // a plain monster isn't; the ubers have their own (0x2c3, 0x2c0).
        const auto andariel = act_boss(0x9c, 0x9c), blood_raven = act_boss(0x10b, 0x10b);
        assert(andariel && andariel->mods == std::vector<int>{ 22 } && !andariel->half_freeze);
        assert(blood_raven && (blood_raven->mods == std::vector<int>{ 12, 22 }) && blood_raven->half_freeze);
        assert(act_boss(0x192, 0x192) && act_boss(0x192, 0x192)->mods == std::vector<int>{ 22 });
        assert(act_boss(0x11c, 0x11c) && (act_boss(0x11c, 0x11c)->mods == std::vector<int>{ 23, 22 }));   // the Maggot Queen: poison hit
        assert(act_boss(0x2c3, 0x9c) && (act_boss(0x2c3, 0x9c)->mods == std::vector<int>{ 23, 6, 29 }));   // uber Andariel (FUN_005b1cf0)
        assert(act_boss(0xf2, 0xf2) && act_boss(0x2c0, 0xf2) && (act_boss(0x2c0, 0xf2)->mods == std::vector<int>{ 22, 30, 17, 8, 6 }) && !act_boss(0xd3, 0xd3));   // Mephisto, uber; Duriel none
        assert(!act_boss(5, 5) && bar_name_colour(Boss::unique, "andariel") == kNameGold);
        // A monster's sound set (FUN_004ca410): the Countess's own; a boss
        // or minion zombie's UMonSound; a plain one's MonSound.
        MonType zombie_sounds;
        zombie_sounds.sound = "zombie"; zombie_sounds.usound = "zombieunique";
        assert(boss_sound(zombie_sounds, Boss::superunique, "countess") == "countess" && boss_sound(zombie_sounds, Boss::superunique, "") == "zombieunique");
        assert(boss_sound(zombie_sounds, Boss::minion, "") == "zombieunique" && boss_sound(zombie_sounds, Boss::none, "") == "zombie");
    }
    // A monster's look (FUN_005739d0, checked against game.exe on 2000
    // unit seeds): rand(sets) on its unit seed; without sets, a roll per
    // layer with a choice, a one-choice layer included.
    {
        const std::vector<Components> sets = { Components{ 1 }, Components{ 2 }, Components{ 3 } };
        for (std::uint32_t seed = 1; seed < 50; ++seed) {
            Rng unit_seed{ seed }, expect{ seed };
            assert(monster_look(&sets, {}, unit_seed)[0] == sets[std::size_t(expect(3))][0]);
        }
        Components choices{};
        choices[0] = 1; choices[2] = 3;
        Rng unit_seed{ 7 }, expect{ 7 };
        const auto look = monster_look(nullptr, choices, unit_seed);
        (void)expect(1);
        assert(look[0] == 0 && look[1] == 0 && look[2] == expect(3) && unit_seed.low == expect.low);
    }
    // Random object groups (FUN_00552610): 8 unconditional room-seed steps,
    // plus one more per slot whose roll <= ObjPrb picks an entry; the
    // entry is picked by cumulative weight on the second roll.
    {
        std::vector<ObjGroup> groups(6);
        groups[5] = { .id = { 100, 200, 0, 0, 0, 0, 0, 0 }, .density = { 30, 30 }, .weight = { 40, 60 } };   // 40 % id 100, 60 % id 200
        LevelMon slotted;
        slotted.obj_group = { 5, 0, 5, 0, 0, 0, 0, 0 };   // slots 0 and 2 rolled with a group
        slotted.obj_prob  = { 100, 0, 100, 0, 0, 0, 0, 0 };  // always fire
        Rng room_seed{ 7 }, mirror{ 7 };
        const auto picks = place_object_groups(slotted, groups, room_seed);
        // 8 outer + 2 inner (slots 0 and 2 both fired) = 10 steps.
        for (int step = 0; step < 10; ++step) (void)mirror.next();
        assert(room_seed.low == mirror.low);
        assert(picks.size() == 2);
        for (const auto& pick : picks) {
            assert((pick.object_id == 100 || pick.object_id == 200) && pick.density == 30);
        }
        // ObjPrb 0 fires nothing: 8 steps only, no picks.
        LevelMon empty_level;                    // all zeros
        Rng seed2{ 11 }, mirror2{ 11 };
        const auto no_picks = place_object_groups(empty_level, groups, seed2);
        for (int step = 0; step < 8; ++step) (void)mirror2.next();
        assert(seed2.low == mirror2.low);
        assert(no_picks.empty());
        // Throttle: past 75 % of the level's rooms, every roll's forced
        // to 100 (a guaranteed miss for any ObjPrb < 100); seed still
        // steps once per slot.
        LevelMon rarer = std::move(slotted);
        rarer.obj_prob = { 99, 0, 99, 0, 0, 0, 0, 0 };
        Rng throttled_seed{ 7 }, throttled_mirror{ 7 };
        const auto throttled_picks = place_object_groups(rarer, groups, throttled_seed, 25, 30);
        for (int step = 0; step < 8; ++step) (void)throttled_mirror.next();
        assert(throttled_seed.low == throttled_mirror.low);
        assert(throttled_picks.empty());
    }
    std::puts("ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monsters: %s\n", error.what());
    return 1;
}

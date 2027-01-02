// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/sign.hpp"


#include <algorithm>
#include <cmath>
#include <cstddef>
#include <vector>

namespace d2d::client::touch {
namespace {

using Outline = std::vector<SignPoint>;

Outline oval(float centre_x, float centre_y, float wide, float high) {
    constexpr int kSides = 24;
    Outline out;
    for (int side = 0; side < kSides; ++side) {
        const float turn = float(side) * 6.2831853f / float(kSides);
        out.push_back({ centre_x + std::cos(turn) * wide, centre_y + std::sin(turn) * high });
    }
    return out;
}
Outline circle(float centre_x, float centre_y, float radius) { return oval(centre_x, centre_y, radius, radius); }

Outline block(float left, float top, float right, float bottom) { return { { left, top }, { right, top }, { right, bottom }, { left, bottom } }; }

/** Head and shoulders with the arms apart from the body, `size` 1 for one that fills the sign. */
void person(SignShape& shape, float centre_x, float top, float size) {
    const auto point_at = [&](float x, float y) { return SignPoint{ centre_x + x * size, top + y * size }; };
    shape.outlines.push_back(circle(centre_x, top + .12f * size, .11f * size));
    shape.outlines.push_back({ point_at(-.10f, .25f), point_at(.10f, .25f), point_at(.17f, .27f), point_at(.215f, .32f), point_at(.23f, .40f), point_at(.23f, .66f), point_at(-.23f, .66f), point_at(-.23f, .40f), point_at(-.215f, .32f), point_at(-.17f, .27f) });
    for (const float arm : { -.145f, .145f }) shape.outlines.push_back({ point_at(arm - .012f, .42f), point_at(arm + .012f, .42f), point_at(arm + .012f, .66f), point_at(arm - .012f, .66f) });
}

SignPoint around(float radius, float degrees) { return { .5f + std::cos(degrees * .017453293f) * radius, .5f + std::sin(degrees * .017453293f) * radius }; }

void ring(SignShape& shape, float radius, float wide) {
    for (int part = 0; part < 30; ++part) shape.strokes.push_back({ around(radius, float(part) * 12.f), around(radius, float(part + 1) * 12.f), wide });
}

bool in_front(const SignShape& shape, float x, float y) {
    for (const auto& stroke : shape.strokes) {
        const float across = stroke.to.x - stroke.from.x, down = stroke.to.y - stroke.from.y;
        const float share = std::clamp(((x - stroke.from.x) * across + (y - stroke.from.y) * down) / std::max(across * across + down * down, .0001f), 0.f, 1.f);
        if (std::hypot(x - stroke.from.x - across * share, y - stroke.from.y - down * share) <= stroke.wide * .5f) return true;
    }
    bool inside = false;
    for (const auto& outline : shape.outlines)
        for (std::size_t at = 0; at < outline.size(); ++at) {
            const auto& one = outline[at];
            const auto& next = outline[(at + 1) % outline.size()];
            if ((one.y > y) != (next.y > y) && x < one.x + (next.x - one.x) * (y - one.y) / (next.y - one.y)) inside = !inside;
        }
    return inside;
}

}  // namespace

SignShape sign_shape(Sign sign) {
    SignShape shape;
    switch (sign) {
        case Sign::Speech: shape.outlines = { { { .25f, .28f }, { .75f, .28f }, { .80f, .33f }, { .80f, .57f }, { .75f, .62f }, { .47f, .62f }, { .33f, .76f }, { .35f, .62f }, { .25f, .62f }, { .20f, .57f }, { .20f, .33f } } }; break;
        case Sign::Tag: shape.outlines = { { { .19f, .34f }, { .64f, .34f }, { .82f, .50f }, { .64f, .66f }, { .19f, .66f } }, circle(.68f, .50f, .045f), block(.27f, .42f, .56f, .47f), block(.27f, .53f, .50f, .58f) }; break;
        case Sign::Party: {                                  // three in a row, the nearest whole
            person(shape, .315f, .345f, .60f);
            SignShape second, third;
            person(second, .50f, .25f, .60f);
            person(third, .67f, .17f, .60f);
            second.behind = { third };
            shape.behind = { second };
            break;
        }
        case Sign::Mercenary: {                              // a sash, and a sword over the shoulder
            person(shape, .45f, .17f, .94f);
            shape.outlines.push_back({ { .30f, .43f }, { .335f, .40f }, { .615f, .70f }, { .58f, .735f } });
            SignShape sword;
            sword.outlines = { { { .82f, .165f }, { .815f, .225f }, { .68f, .39f }, { .635f, .345f }, { .78f, .18f } } };
            sword.strokes = { { { .61f, .30f }, { .73f, .42f }, .035f }, { { .65f, .375f }, { .57f, .455f }, .04f } };
            shape.behind = { sword };
            break;
        }
        case Sign::Layout:
            shape.outlines = { { { .50f, .17f }, { .61f, .30f }, { .54f, .30f }, { .54f, .46f }, { .70f, .46f }, { .70f, .39f }, { .83f, .50f }, { .70f, .61f }, { .70f, .54f }, { .54f, .54f }, { .54f, .70f }, { .61f, .70f },
                        { .50f, .83f }, { .39f, .70f }, { .46f, .70f }, { .46f, .54f }, { .30f, .54f }, { .30f, .61f }, { .17f, .50f }, { .30f, .39f }, { .30f, .46f }, { .46f, .46f }, { .46f, .30f }, { .39f, .30f } } };
            break;
        case Sign::Help:
            shape.outlines = { { { .33f, .37f }, { .36f, .26f }, { .45f, .20f }, { .56f, .20f }, { .65f, .27f }, { .67f, .38f }, { .62f, .47f }, { .55f, .53f }, { .55f, .62f }, { .45f, .62f }, { .45f, .49f },
                        { .53f, .42f }, { .57f, .36f }, { .54f, .30f }, { .47f, .30f }, { .43f, .37f } }, circle(.50f, .73f, .06f) };
            break;
        case Sign::Exit:
            shape.outlines = { { { .22f, .22f }, { .54f, .22f }, { .54f, .30f }, { .31f, .30f }, { .31f, .70f }, { .54f, .70f }, { .54f, .78f }, { .22f, .78f } },
                      { { .40f, .46f }, { .62f, .46f }, { .62f, .36f }, { .80f, .50f }, { .62f, .64f }, { .62f, .54f }, { .40f, .54f } } };
            break;
        case Sign::Chest:                                    // the lid, and the box with its lock
            shape.outlines = { { { .20f, .47f }, { .20f, .40f }, { .25f, .32f }, { .33f, .27f }, { .67f, .27f }, { .75f, .32f }, { .80f, .40f }, { .80f, .47f } },
                      { { .20f, .50f }, { .43f, .50f }, { .43f, .60f }, { .57f, .60f }, { .57f, .50f }, { .80f, .50f }, { .80f, .73f }, { .20f, .73f } }, block(.46f, .50f, .54f, .57f) };
            break;
        case Sign::Door:                                     // four panes under an arch, and a knob
            shape.outlines = { { { .30f, .80f }, { .30f, .36f }, { .34f, .26f }, { .41f, .20f }, { .50f, .18f }, { .59f, .20f }, { .66f, .26f }, { .70f, .36f }, { .70f, .80f } },
                      block(.475f, .24f, .505f, .80f), block(.34f, .39f, .475f, .42f), block(.505f, .39f, .66f, .42f), block(.34f, .64f, .475f, .67f), block(.505f, .64f, .66f, .67f), circle(.61f, .54f, .03f) };
            break;
        case Sign::Shrine:                                   // a flame over an altar
            shape.outlines = { { { .50f, .16f }, { .56f, .27f }, { .61f, .35f }, { .59f, .44f }, { .50f, .49f }, { .41f, .44f }, { .39f, .35f }, { .45f, .28f } }, block(.27f, .53f, .73f, .60f),
                      { { .38f, .60f }, { .62f, .60f }, { .59f, .71f }, { .41f, .71f } }, block(.29f, .71f, .71f, .79f) };
            break;
        case Sign::Waypoint:                                 // the eye of the game's own, its pupil a flame
            shape.outlines = { oval(.50f, .55f, .335f, .235f), oval(.50f, .55f, .225f, .15f) };
            shape.outlines.push_back({ { .50f, .355f }, { .565f, .46f }, { .555f, .58f }, { .50f, .68f }, { .445f, .58f }, { .435f, .46f } });
            shape.strokes = { { { .50f, .23f }, { .50f, .40f }, .04f } };
            break;
        case Sign::Potion:                                   // a stoppered flask, half full
            shape.outlines = { block(.44f, .16f, .56f, .22f), { { .43f, .25f }, { .57f, .25f }, { .57f, .42f }, { .68f, .52f }, { .72f, .64f }, { .67f, .76f }, { .58f, .82f }, { .42f, .82f }, { .33f, .76f }, { .28f, .64f }, { .32f, .52f }, { .43f, .42f } },
                      { { .48f, .30f }, { .52f, .30f }, { .52f, .45f }, { .62f, .54f }, { .38f, .54f }, { .48f, .45f } } };
            break;
        case Sign::Coins: {                                  // a pile, and a lower one before it
            const auto pile = [](float x, float top, int coins) {
                SignShape whole;
                for (int coin = coins - 1; coin >= 0; --coin) {
                    SignShape one;
                    one.outlines = { oval(x, top + .095f * float(coin), .19f, .078f) };
                    if (coin == 0) one.outlines.push_back(oval(x, top, .115f, .034f));
                    if (coin < coins - 1) one.behind = { whole };
                    whole = one;
                }
                return whole;
            };
            shape = pile(.645f, .57f, 2);
            shape.behind.front().behind = { pile(.35f, .37f, 4) };
            break;
        }
        case Sign::Sword:                                    // point up, over the shoulder
            shape.outlines = { { { .78f, .20f }, { .765f, .31f }, { .435f, .64f }, { .36f, .565f }, { .69f, .235f } }, circle(.235f, .765f, .045f) };
            shape.strokes = { { { .30f, .53f }, { .47f, .70f }, .06f }, { { .38f, .62f }, { .25f, .75f }, .055f } };
            break;
        case Sign::Skills:                                   // the tree: squares and what leads to what
            shape.strokes = { { { .27f, .24f }, { .73f, .24f }, .035f }, { { .27f, .24f }, { .27f, .72f }, .035f }, { { .73f, .24f }, { .73f, .62f }, .035f }, { { .73f, .62f }, { .56f, .62f }, .035f } };
            shape.outlines = { block(.41f, .16f, .59f, .33f), block(.18f, .41f, .36f, .57f), block(.64f, .41f, .82f, .57f), block(.18f, .65f, .36f, .81f), block(.47f, .65f, .65f, .81f) };
            break;
        case Sign::Person: person(shape, .50f, .16f, 1.f); break;
        case Sign::Options:                                  // the game's own star in a ring
            ring(shape, .33f, .045f);
            for (int point = 0; point < 5; ++point) shape.strokes.push_back({ around(.32f, -90.f + 72.f * float(point)), around(.32f, 54.f + 72.f * float(point)), .038f });
            break;
        case Sign::Map:                                      // a compass
            ring(shape, .24f, .05f);
            shape.outlines = { { { .77f, .16f }, { .585f, .585f }, { .23f, .84f }, { .415f, .415f } }, circle(.50f, .50f, .045f) };
            break;
        case Sign::Quest: {                                  // a star, its four long points up, down and to the sides
            Outline star;
            for (int point = 0; point < 16; ++point) star.push_back(around(point % 4 == 0 ? .36f : point % 2 == 0 ? .165f : .10f, 22.5f * float(point)));
            shape.outlines = { star };
            break;
        }
        case Sign::None:
            ring(shape, .26f, .07f);
            shape.strokes.push_back({ around(.24f, 135.f), around(.24f, -45.f), .07f });
            break;
        case Sign::Back: shape.outlines = { { { .20f, .50f }, { .46f, .25f }, { .46f, .40f }, { .80f, .40f }, { .80f, .60f }, { .46f, .60f }, { .46f, .75f } } }; break;
        case Sign::Swap:                                     // one way over the other
            shape.outlines = { { { .17f, .38f }, { .35f, .21f }, { .35f, .315f }, { .82f, .315f }, { .82f, .445f }, { .35f, .445f }, { .35f, .55f } },
                      { { .83f, .62f }, { .65f, .79f }, { .65f, .685f }, { .18f, .685f }, { .18f, .555f }, { .65f, .555f }, { .65f, .45f } } };
            break;
        case Sign::Add: shape.strokes = { { { .50f, .22f }, { .50f, .78f }, .17f }, { { .22f, .50f }, { .78f, .50f }, .17f } }; break;
        case Sign::Count: break;
    }
    return shape;
}

bool in_sign(const SignShape& shape, float x, float y) {
    if (in_front(shape, x, y)) return true;
    constexpr float kGap = .028f;
    if (shape.behind.empty() || in_front(shape, x + kGap, y) || in_front(shape, x - kGap, y) || in_front(shape, x, y + kGap) || in_front(shape, x, y - kGap)) return false;
    return std::ranges::any_of(shape.behind, [&](const SignShape& one) { return in_sign(one, x, y); });
}

}  // namespace d2d::client::touch

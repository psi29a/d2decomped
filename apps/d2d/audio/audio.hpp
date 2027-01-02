// SPDX-License-Identifier: GPL-3.0-or-later
// Sound output (OpenAL): voice, music, ambience and UI channels.
#pragma once

#include "audio/sound_cache.hpp"
#include "audio/sound_reads.hpp"
#include "common.hpp"
#include "load_ahead.hpp"
#include "platform.hpp"

#include <data_folder.hpp>
#include <install.hpp>
#include <log.hpp>
#include <mpq.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <sound_mix.hpp>
#include <sound_start.hpp>

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <filesystem>
#include <future>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace d2d::client {

// Sound output: OpenAL (openal-soft, as ../thirdeye), one source + buffer
// per channel: the NPC voice, the level's song, its ambience and UI
// clicks. Sounds.txt `Loop` entries play with AL_LOOPING. WAVs are decoded
// with SDL (PCM/ADPCM) to 8/16-bit PCM. Files: music (`Music Vol` 1)
// under data\global\music, the rest under data\global\sfx, speech under
// data\local\sfx. Headless runs use openal-soft's null backend.
// Changing songs cross-fades like game.exe: the old one fades out over its
// Sounds.txt Fade Out, the new one in over its Fade In (FUN_004b9ef0 /
// FUN_004ba020 ramp the volume linearly), in sound ticks — 25 a second.
// A level song picks up where it left off, at its next Block cue point
// (FUN_004dcaa0, below).
// The ambience cross-fades at dusk and dawn over 250 sound ticks
// (FUN_004e42e0: FUN_004b9ef0(0, 0xfa)), and switches at once otherwise.
// With 3D Sound on (sound_mixer 1) a row that isn't Stereo plays as a 3D slot at its
// place round the listener (apply_mix; sound.md "3D sound").
//
// A song's resume point from its position (FUN_004dcaa0).
// 0x4e4100, 0x4e4120: a time this many sound ticks on or back.
[[nodiscard]] constexpr int next_block(const std::array<int, 3>& blocks, int pos) {
    if (pos >= 0 && pos < blocks[0]) return blocks[0];
    if (pos >= blocks[0] && pos < blocks[1]) return blocks[1];
    if (pos >= blocks[1] && pos < blocks[2]) return blocks[2];
    return 0;
}
static_assert(next_block({ 100, 200, -1 }, 50) == 100 && next_block({ 100, 200, -1 }, 150) == 200
              && next_block({ 100, 200, -1 }, 250) == 0 && next_block({ -1, -1, -1 }, 10) == 0);

// A sound not placed in the world (UI, voice, ambience, music) through
// FUN_004dfc20's chain on its 0..255 volume, each a whole percent with the
// product truncated: Music Vol rows x music / 100 (FUN_00514cf0 at 0x4dfc84), x master / 100
// (0x4dfca1), then the menu and Solo ducks (0x4dfcb2 / 0x4dfd0b).
[[nodiscard]] constexpr int unplaced_volume(int volume, bool music_row, int music_percent, int master_percent, int row,
                                            bool solo_row, int menu_percent, int solo_percent) {
    if (music_row) volume = volume * music_percent / 100;
    return d2d::rules::ducked_volume(d2d::rules::master_scaled(volume, master_percent), row, solo_row, menu_percent, solo_percent);
}
static_assert(unplaced_volume(255, false, 50, 100, 0x100, false, 50, 70) == 88               // 255 -> 127 -> 88 (sound.md)
              && unplaced_volume(255, true, 50, 100, 0x1240, false, 50, 100) == 127         // a song: music, then menu-exempt
              && unplaced_volume(200, false, 50, 75, 0x100, true, 100, 70) == 150);         // a Solo row isn't ducked by Solo

struct Audio {
    struct Decoded { ALenum format = 0; ALsizei freq = 0; std::vector<Uint8> pcm; };
    // A sound copied into OpenAL, on any thread: a song's copy takes a frame's time.
    class Loaded {
    public:
        explicit Loaded(const Decoded& decoded) {
            alGenBuffers(1, &name_);
            alBufferData(name_, decoded.format, decoded.pcm.data(), ALsizei(decoded.pcm.size()), decoded.freq);
        }
        Loaded(Loaded&& other) noexcept : name_(other.release()) {}
        Loaded& operator=(Loaded&& other) noexcept { std::swap(name_, other.name_); return *this; }
        Loaded(const Loaded&) = delete;
        Loaded& operator=(const Loaded&) = delete;
        ~Loaded() { if (name_) alDeleteBuffers(1, &name_); }
        // Asked of the buffer: alGetError would mix in what the other threads do.
        [[nodiscard]] bool filled() const {
            ALint bytes = 0;
            if (name_) alGetBufferi(name_, AL_SIZE, &bytes);
            return bytes > 0;
        }
        [[nodiscard]] ALuint release() noexcept { return std::exchange(name_, 0); }
    private:
        ALuint name_ = 0;
    };
    struct Channel {
        ALuint src = 0, buf = 0;
        ALuint right_src = 0, right_buf = 0;     // a split world sound: src the left speaker, this the right
        int sound = 0;                           // Sounds.txt index, 0 = silent, -1 = a fixed file
        int owner = 0;                           // a missile's sound id (Cues::Cue::owner): stops with it
        float gain = 1.f, fade_from = 0.f, fade_to = 0.f;
        std::uint64_t fade_t0 = 0, fade_t1 = 0;  // SDL ms; t1 = 0: not fading
        // A world sound (play_world): where it is (cells), its Sounds.txt
        // Volume and Falloff, and Tracking: its mix redone every frame.
        bool placed = false, tracking = false;
        float x = 0.f, y = 0.f;
        int volume = 255, falloff = 0;
        float screen_x = 0.f, screen_y2 = 0.f;   // a placed one from the listener at its last mix, client pixels (rules::screen_offset)
        // How it started (rules/sound_start.hpp): its group's first row, the
        // unit it plays on, the sound tick it started, Solo.
        int group_base = 0;
        std::uint64_t unit = 0;
        std::vector<std::uint64_t> merged;       // units a Compound merge added (rules::SoundInstance::merged)
        std::int64_t start_tick = 0;
        bool released = false;                   // fading out after a release (FUN_004ba760's +0x3d): no Compound merges into it
        bool solo = false;
        bool stereo = false;                     // its row's Stereo: a stereo slot (kind 1), not a 3D one
    };
    static constexpr std::uint64_t kTickMs = 40;   // a sound tick (FUN_00482c20, 25 Hz)
    bool ok = false;
    // Each sound asked for on a unit (unit key, Sounds.txt row), audible or not, as game.exe calls
    // FUN_004a0200 after FUN_004b9a00 whatever it played: the session takes them each frame (subtitles).
    std::vector<std::pair<std::uint64_t, int>> heard;
    static constexpr std::size_t kHeardMost = 256;   // kept while nothing takes them (a menu)
    ALCdevice* dev = nullptr;
    ALCcontext* ctx = nullptr;
    Channel voice, music, ambience, ui_sounds, rain, quake_loop;
    int quake_level = 0;
    std::array<Channel, 32> sfx;                 // world sounds: a free one, else the oldest reused
    std::size_t sfx_next = 0;
    Channel music_old;                           // the previous song, fading out under `music`
    Channel ambience_old;                        // the day's (night's) ambience, fading out under `ambience`
    std::uint64_t music_fade_in_ms = 0;          // for the song being decoded
    d2d::mpq::Stack music_mpqs;                  // music archives aren't part of GameData::mpqs
    std::filesystem::path music_mpqs_dir;
    std::unordered_set<int> unplayable;          // Sounds.txt rows that didn't read or decode: logged once, not tried again
    int voice_sound() const { return voice.sound; }
    // The game menu's sliders, 0..100 ("Master Volume" 0x8817b0, "Music
    // Volume" 0x8817b4): 0x4dfc84 scales a sound's volume by music / 100
    // if it's a Music Vol one, then everything by master / 100: each sound's
    // own gain, not the listener's, so a cinematic's (vsrc) isn't scaled, as
    // game.exe's Bink isn't (sound.md "The master volume reaches nothing else").
    int master_volume = 100, music_volume = 50;
    // The sound mixer ("Sound Mixer" 0x8817ac: 0 2D, 1 3D, 2 3D with EAX; FUN_00514b60) and the
    // Positional Bias (0x8817b8, 0..100, 50), the game menu's 3D Sound and 3D Bias rows. d2d's
    // OpenAL is the 3D provider; it has no EAX, so mixer 2 is never taken (FUN_004e0000(2) refuses).
    int sound_mixer = 0, positional_bias = 50;
    [[nodiscard]] bool three_d() const { return sound_mixer == 1 || sound_mixer == 2; }   // FUN_004df980
    // A slot's 0..255 volume under the bias (rules::bias_scaled), with a 3D mixer on.
    [[nodiscard]] int biased(int volume, bool stereo_row) const { return three_d() ? d2d::rules::bias_scaled(volume, positional_bias, !stereo_row) : volume; }
    // A channel's gain is its 0..255 volume / 255, fades included; a game
    // sound goes through unplaced_volume's integer chain.
    [[nodiscard]] float out_gain(const Channel& channel, float gain) const {
        const bool music_row = &channel == &music || &channel == &music_old;
        // played by path, no Sounds.txt row (the frontend's music, button.wav): not a game sound, never ducked
        if (channel.sound <= 0) return (music_row ? gain * float(music_volume) / 100.f : gain) * float(master_volume) / 100.f;
        const int volume = int(std::lround(std::clamp(gain, 0.f, 1.f) * 255.f));
        return float(biased(unplaced_volume(volume, music_row, music_volume, master_volume, channel.sound, channel.solo, menu_percent, solo_percent), channel.stereo)) / 255.f;
    }
    // The ducks (FUN_004ba020, 0x4dfcb2 / 0x4dfd0b): under a Solo row the
    // rest at down to 70%, under the paused game menu all but the cursor,
    // ambience and music rows down to 0, stepped each sound tick: under the
    // pause one each frame (rules::sound_ticks_due): game.exe's paused loop
    // spins at the machine's speed, so its fade is quicker (deviations.md
    // approximation 20).
    int solo_percent = 100, menu_percent = 100;
    bool menu_paused = false;                    // a local game paused under the game menu (ClientSession)
    std::int64_t sound_tick = 0;                 // DAT_007bc9bc: +1 each 40 ms
    std::uint64_t tick_mark_ms = 0;
    // A placed sound takes them in its integer volume (apply_mix,
    // rules::ducked_mix), one not placed in out_gain (unplaced_volume).
    void apply_volume() {
        if (ok) regain();
    }
    // A new mixer: FUN_004e0000 frees the sample slots and makes them again of its kind (FUN_004dfaa0),
    // so the world sounds playing stop; the next ones start in the new kind (a 3D slot, or split 2D).
    void slots_again() {
        for (auto& channel : sfx) stop(channel);
        regain();
    }
    // Every playing sound's gain again, under the sliders and ducks as they are now.
    void regain() {
        for (auto& channel : sfx) {
            if (!channel.src) continue;
            if (channel.placed) (void)apply_mix(channel, channel.screen_x, channel.screen_y2);
            else set_gain(channel, channel.gain);
        }
        for (auto* channel : { &voice, &ui_sounds, &ambience, &ambience_old, &rain, &quake_loop, &music, &music_old }) set_gain(*channel, channel->gain);
    }
    // Songs are ~20 MB WAVs (240 ms to read): decoded on a worker with its
    // own MPQ handles (StormLib handles aren't shared across threads).
    std::future<std::optional<Loaded>> music_job;
    // Replaced jobs still running: an async future's destructor waits for
    // its task, so they're let finish here instead of on the frame.
    std::vector<std::future<std::optional<Loaded>>> music_dropped;
    int music_job_sound = 0;
    float music_job_gain = 1.f;
    bool music_job_stereo = false;               // the song's row's Stereo, given to `music` once it lands
    std::unordered_map<std::string, std::vector<std::byte>> file_cache;
    SoundCache<Decoded> recent_sounds{ 24u << 20 };
    std::unique_ptr<LoadAhead<Decoded>> sounds_ahead;
    bool sounds_ahead_failed = false;

    void init() {
        dev = alcOpenDevice(nullptr);
        if (dev) ctx = alcCreateContext(dev, nullptr);
        ok = ctx && alcMakeContextCurrent(ctx);
        d2d::log::info("Initializing Sound:");
        if (!ok) { d2d::log::warn("  no OpenAL device — running silent"); return; }
        d2d::log::info("  Device: {}", alcGetString(dev, ALC_DEVICE_SPECIFIER));
        d2d::log::info("  OpenAL {} ({}, {})", alGetString(AL_VERSION), alGetString(AL_RENDERER), alGetString(AL_VENDOR));
        direct_channels = alIsExtensionPresent("AL_SOFT_direct_channels") == AL_TRUE;
    }
    ~Audio() {
        video_stop();
        for (auto* channel : { &voice, &music, &music_old, &ambience, &ambience_old, &ui_sounds, &rain, &quake_loop }) stop(*channel);
        for (auto& channel : sfx) stop(channel);
        music_dropped.clear();                   // each waits for its task, and frees its buffer while there's a context
        music_job = {};
        alcMakeContextCurrent(nullptr);
        if (ctx) alcDestroyContext(ctx);
        if (dev) alcCloseDevice(dev);
    }
    static std::optional<Decoded> decode(std::span<const std::byte> wav) {
        SDL_AudioSpec spec{};
        Uint8* buf = nullptr;
        Uint32 len = 0;
        if (!SDL_LoadWAV_IO(SDL_IOFromConstMem(wav.data(), wav.size()), true, &spec, &buf, &len)) return std::nullopt;
        Decoded decoded;
        decoded.freq = spec.freq;
        if (spec.format == SDL_AUDIO_U8 || spec.format == SDL_AUDIO_S16LE) {
            decoded.pcm.assign(buf, buf + len);
        } else {                                 // anything else -> S16
            SDL_AudioSpec target_spec{ SDL_AUDIO_S16LE, spec.channels, spec.freq };
            Uint8* out = nullptr;
            int out_len = 0;
            if (!SDL_ConvertAudioSamples(&spec, buf, int(len), &target_spec, &out, &out_len)) { SDL_free(buf); return std::nullopt; }
            decoded.pcm.assign(out, out + out_len);
            SDL_free(out);
            spec.format = SDL_AUDIO_S16LE;
        }
        SDL_free(buf);
        const bool eight = spec.format == SDL_AUDIO_U8;
        if (spec.channels == 1) decoded.format = eight ? AL_FORMAT_MONO8 : AL_FORMAT_MONO16;
        else if (spec.channels == 2) decoded.format = eight ? AL_FORMAT_STEREO8 : AL_FORMAT_STEREO16;
        else return std::nullopt;
        return decoded;
    }
    void stop(Channel& channel) {
        if (channel.src) { alSourceStop(channel.src); alDeleteSources(1, &channel.src); }
        if (channel.buf) alDeleteBuffers(1, &channel.buf);
        if (channel.right_src) { alSourceStop(channel.right_src); alDeleteSources(1, &channel.right_src); }
        if (channel.right_buf) alDeleteBuffers(1, &channel.right_buf);
        channel = {};
    }
    void stop_voice() { stop(voice); }
    [[nodiscard]] bool owner_playing(int owner) const {
        return std::ranges::any_of(sfx, [&](const Channel& channel) {
            ALint state = AL_STOPPED;
            if (channel.owner == owner && channel.src) alGetSourcei(channel.src, AL_SOURCE_STATE, &state);
            return state == AL_PLAYING || state == AL_PAUSED;
        });
    }
    // The sounds of missiles and objects no longer in `live` (their sound ids) stop.
    template <class Live> void stop_owners(Live&& live) {
        for (auto& channel : sfx) if (channel.owner && !live(channel.owner)) stop(channel);
    }
    bool start(Channel& channel, const Decoded& decoded, float gain, bool loop, int index) {
        if (ok) return start(channel, Loaded(decoded), gain, loop, index);
        stop(channel);
        return false;
    }
    bool start(Channel& channel, Loaded&& loaded, float gain, bool loop, int index) {
        stop(channel);
        if (!loaded.filled()) return false;
        channel.buf = loaded.release();
        alGenSources(1, &channel.src);
        alSourcei(channel.src, AL_BUFFER, ALint(channel.buf));
        alSourcef(channel.src, AL_GAIN, out_gain(channel, gain));
        channel.gain = gain;
        channel.fade_t1 = 0;
        alSourcei(channel.src, AL_LOOPING, loop ? AL_TRUE : AL_FALSE);
        alSourcei(channel.src, AL_SOURCE_RELATIVE, AL_TRUE);
        alSourcePlay(channel.src);
        if (alGetError() != AL_NO_ERROR) { stop(channel); return false; }
        channel.sound = index;
        return true;
    }
    bool start(Channel& channel, std::span<const std::byte> wav, float gain, bool loop, int index) {
        const auto decoded = decode(wav);
        if (!decoded) {
            d2d::log::warn("sound {}: {}", index, SDL_GetError());
            if (index > 0) unplayable.insert(index);
            return false;
        }
        return start(channel, *decoded, gain, loop, index);
    }
    // A sound not placed in the world (the UI's, the level's ambient events)
    // at `gain`, a random one of its group, `pan` -1 (left) .. 1 (right).
    // World sounds go through play_world.
    void play_sfx(const GameData& game_data, int index, float gain, int variant, float pan = 0.f, int owner = 0, std::uint64_t unit = 0) {
        if (index <= 0 || std::size_t(index) >= game_data.sounds.size()) return;
        if (unit && heard.size() < kHeardMost) heard.emplace_back(unit, index);
        if (!ok || gain <= 0.01f) return;
        if (!may_start(game_data, index, unit, false)) return;
        const int group = game_data.sounds[std::size_t(index)].group;
        auto& channel = free_channel();
        play(channel, game_data, group > 1 ? index + variant % group : index);
        channel.owner = owner;
        started(channel, game_data, index, unit);
        if (channel.src) set_gain(channel, channel.gain * gain);
        if (channel.src && pan != 0.f) alSource3f(channel.src, AL_POSITION, pan, 0.f, -std::sqrt(std::max(0.f, 1.f - pan * pan)));
    }
    // A world sound `x`, `y` cells away from the listener at `listener_x`,
    // `listener_y`: game.exe's distance volume and pan (rules/sound_mix.hpp);
    // not started past its Falloff's far range.
    void play_world(const GameData& game_data, int index, int variant, float x, float y, float listener_x, float listener_y, int owner = 0,
                    std::uint64_t unit = 0) {
        const auto* snd = variant_row(game_data, index, variant);
        if (!snd) return;
        if (unit && heard.size() < kHeardMost) heard.emplace_back(unit, index);
        const auto [screen_x, screen_y2] = d2d::rules::screen_offset(x - listener_x, y - listener_y);
        const auto mix = d2d::rules::sound_mix_pixels(std::clamp(snd->volume, 0, 255), snd->falloff, screen_x, screen_y2);
        if (!ok || !mix.audible || mix.volume <= 0 || !may_start(game_data, index, unit, true)) return;
        if (Channel* channel = play_mixed(game_data, *snd, int(snd - game_data.sounds.data()), screen_x, screen_y2)) {
            started(*channel, game_data, index, unit);
            channel->owner = owner;
            channel->tracking = snd->tracking;
            channel->x = x;
            channel->y = y;
        }
    }
    // One placed by client pixels from the listener instead (dx, and 2 dy as
    // FUN_004b97d0 doubles it), kept there: the level's ambient events.
    void play_placed(const GameData& game_data, int index, int variant, float screen_x, float screen_y2) {
        const auto* snd = variant_row(game_data, index, variant);
        if (!snd) return;
        if (!may_start(game_data, index, 0, true)) return;
        if (Channel* channel = play_mixed(game_data, *snd, int(snd - game_data.sounds.data()), screen_x, screen_y2))
            started(*channel, game_data, index, 0);
    }
    // A free world channel, else the oldest reused.
    Channel& free_channel() {
        const auto done = [](const Channel& channel) {
            ALint state = AL_STOPPED;
            if (channel.src) alGetSourcei(channel.src, AL_SOURCE_STATE, &state);
            return state != AL_PLAYING && state != AL_PAUSED;
        };
        const auto found = std::ranges::find_if(sfx, done);
        return found != sfx.end() ? *found : sfx[sfx_next++ % sfx.size()];
    }
    // Whether `index` starts against the world sounds playing (rules/sound_start.hpp):
    // Compound merges it into one of its group (nothing new starts; the new
    // unit joins that one's list, FUN_004b9760), Defer / Stop Inst and a unit's
    // speech drop it or stop the one it clashes with. game.exe checks Compound
    // at the play and the rest at the start; a cue plays when due, so both here.
    bool may_start(const GameData& game_data, int index, std::uint64_t unit, bool positioned) {
        const auto& snd = game_data.sounds[std::size_t(index)];
        std::vector<d2d::rules::SoundInstance> playing;
        std::vector<Channel*> on_channel;          // playing[k]'s channel
        for (auto& channel : sfx) {
            if (!channel.src || channel.sound <= 0) continue;
            ALint state = AL_STOPPED;
            alGetSourcei(channel.src, AL_SOURCE_STATE, &state);
            if (state != AL_PLAYING && state != AL_PAUSED) continue;
            playing.push_back({ channel.sound, channel.group_base, channel.unit, channel.start_tick, channel.released, channel.merged });
            on_channel.push_back(&channel);
        }
        const d2d::rules::SoundRule rule{ index, snd.group_base, snd.compound, snd.defer, snd.stop_inst };
        if (const auto into = d2d::rules::compound_into(playing, rule, sound_tick)) {
            if (unit != 0 && !playing[*into].plays_on(unit)) on_channel[*into]->merged.push_back(unit);
            return false;
        }
        const auto clash = d2d::rules::start_clash(playing, rule, unit, positioned);
        if (clash.other && clash.stop_other) stop(*on_channel[*clash.other]);
        return clash.play;
    }
    // One of `unit`'s speech lines playing (FUN_004b9700 on it: rules::speech_row).
    bool speaking(std::uint64_t unit) {
        return unit != 0 && std::ranges::any_of(sfx, [&](const Channel& channel) {
            if (!channel.src || (channel.unit != unit && !std::ranges::contains(channel.merged, unit)) || !d2d::rules::speech_row(channel.sound)) return false;
            ALint state = AL_STOPPED;
            alGetSourcei(channel.src, AL_SOURCE_STATE, &state);
            return state == AL_PLAYING || state == AL_PAUSED;
        });
    }
    // `unit` lets go of its playing sounds of `groups` (Cues::Release, FUN_004ba790 flag 1): one
    // no unit holds any more stops as FUN_004ba760 has it, fading out over its row's Fade Out
    // (+0x40) when it has one, else at once.
    void release(const GameData& game_data, std::uint64_t unit, std::span<const int> groups) {
        for (auto& channel : sfx) {
            if (!channel.src || !std::ranges::contains(groups, channel.group_base)) continue;
            if (!d2d::rules::release_unit(channel.unit, channel.merged, unit)) continue;
            const auto out = channel.sound > 0 && std::size_t(channel.sound) < game_data.sounds.size()
                           ? std::uint64_t(std::uint8_t(game_data.sounds[std::size_t(channel.sound)].fade_out)) * kTickMs : 0;   // a byte to FUN_004b9ef0: -1 is 255 ticks; 0x4ba840
            if (out > 0) { fade(channel, 0.f, out); channel.released = true; }
            else stop(channel);
        }
    }
    void started(Channel& channel, const GameData& game_data, int index, std::uint64_t unit) {
        channel.group_base = game_data.sounds[std::size_t(index)].group_base;
        channel.unit = unit;
        channel.merged.clear();
        channel.released = false;
        channel.start_tick = sound_tick;
    }
    // AL_SOFT_direct_channels: a split world sound's two buffers go each
    // straight to its speaker, so game.exe's pan law holds (Speakers).
    bool direct_channels = false;
    static constexpr ALenum kDirectChannelsSoft = 0x1033;   // AL_DIRECT_CHANNELS_SOFT (alext.h)
    // A placed sound's mix `screen_x`, `screen_y2` from the listener, under the
    // ducks as FUN_004dfc20 has them (rules::ducked_mix); false past its far range. `gain` is 1
    // but under a release's fade (Audio::release), which scales both sides.
    bool apply_mix(Channel& channel, float screen_x, float screen_y2) {
        channel.screen_x = screen_x;
        channel.screen_y2 = screen_y2;
        // played by path, no Sounds.txt row: never ducked (as `duck`)
        int volume = d2d::rules::master_scaled(channel.volume, master_volume);
        if (channel.sound > 0) volume = biased(d2d::rules::ducked_volume(volume, channel.sound, channel.solo, menu_percent, solo_percent), channel.stereo);
        // A 3D slot (a row that isn't Stereo, the mixer 3D): no 2D distance level or pan; DirectSound3D
        // places it at the instance's x, y, z x 0.003125 (FUN_004dfc20 -> d2d_sample_set_position, vtable
        // +0x4c SetPosition): one unit 320 client pixels, the listener at the origin.
        const bool positional = three_d() && !channel.stereo && !channel.right_src;
        const auto mix = d2d::rules::sound_mix_pixels(volume, channel.falloff, screen_x, screen_y2, positional);
        if (!mix.audible) return false;
        if (positional) {
            // Each 3D buffer's distances as a sample starts (FUN_00516140, the IDirectSound3DBuffer from
            // QueryInterface 0x6de3d0): SetMaxDistance 100 (+0x40, 0x6deb10), SetMinDistance 2 (+0x44,
            // 0x6deb0c), DS3D_IMMEDIATE. The primary buffer is never asked for a listener, so the listener
            // keeps DirectSound's own: the origin, facing +z, up +y, rolloff 1 (dsound.h DS3D_DEFAULT*).
            // OpenAL's inverse-distance-clamped model is DirectSound3D's: 2 / distance between 2 and 100,
            // whole inside 2, held at 100's past it; DirectSound3D's left-handed z is OpenAL's -z.
            alSourcef(channel.src, AL_GAIN, float(mix.volume) / 255.f * channel.gain);
            alSourcef(channel.src, AL_REFERENCE_DISTANCE, 2.f);
            alSourcef(channel.src, AL_ROLLOFF_FACTOR, 1.f);
            alSourcef(channel.src, AL_MAX_DISTANCE, 100.f);
            alSource3f(channel.src, AL_POSITION, screen_x * 0.003125f, screen_y2 * 0.003125f, 0.f);
            return true;
        }
        if (channel.right_src) {
            const auto speakers = d2d::rules::speakers(mix);
            alSourcef(channel.src, AL_GAIN, speakers.left * channel.gain);
            alSourcef(channel.right_src, AL_GAIN, speakers.right * channel.gain);
            return true;
        }
        // Without direct channels (no AL_SOFT_direct_channels) OpenAL pans the
        // mono source by its angle, not FUN_00515890's far-side-down law:
        // deviations.md "Approximations" #13.
        const float pan = std::clamp(float(mix.pan - 128) / 128.f, -1.f, 1.f);
        alSourcef(channel.src, AL_GAIN, float(mix.volume) / 255.f * channel.gain);
        alSource3f(channel.src, AL_POSITION, pan, 0.f, -std::sqrt(std::max(0.f, 1.f - pan * pan)));
        return true;
    }
    // Every frame: Tracking sounds follow their owner (`where(owner)`, a
    // position or nothing) and the listener, and stop past their far range
    // (FUN_004ba020's per-tick pass: FUN_004b97d0, FUN_004dfc20).
    template <class Where> void track(float listener_x, float listener_y, Where&& where) {
        for (auto& channel : sfx) {
            if (!channel.src || !channel.placed || !channel.tracking) continue;
            if (const auto position = where(channel.owner)) { channel.x = position->first; channel.y = position->second; }
            const auto [screen_x, screen_y2] = d2d::rules::screen_offset(channel.x - listener_x, channel.y - listener_y);
            if (!apply_mix(channel, screen_x, screen_y2)) stop(channel);
        }
    }
    // Leaving the game: every world sound, the level's ambience and the rain.
    void stop_quake() { stop(quake_loop); quake_level = 0; }
    // FUN_004769d0 owns a separate, unplaced loop whose instance volume
    // moves six units per rendered frame toward the shake envelope.
    void quake(const GameData& game_data, int strength) {
        if (!ok) return;
        const int volume = d2d::rules::quake_volume(quake_level, strength);
        if (volume == 0) { stop_quake(); return; }
        if (!quake_loop.src) {
            const auto found = game_data.sound_index.find("andariel_quake_loop");
            if (found == game_data.sound_index.end()) return;
            play(quake_loop, game_data, found->second);
            if (!quake_loop.src) return;
        }
        quake_level = volume;
        set_gain(quake_loop, float(volume) / 255.f);
    }
    void stop_world() {
        stop_quake();
        for (auto& channel : sfx) stop(channel);
        for (auto* channel : { &ambience, &ambience_old, &rain }) stop(*channel);
        world_paused = false;
        menu_paused = false;                     // left from the game menu: step_ducks fades back up
        quest_jingle = quest_jingle_playing = 0;                        // a quest's jingle and hold end with the game
        quest_jingle_at = music_held_until = 0;
        heard.clear();                           // a voice line not taken yet ends with its game (subtitles)
    }
    // A cinematic over the game: the world's sounds hold until it ends.
    // (Under the paused game menu they fade out instead: menu_paused.)
    bool world_paused = false;
    void pause_world(bool paused) {
        if (paused == world_paused || !ok) return;
        world_paused = paused;
        for (auto* channel : { &ambience, &ambience_old, &rain, &quake_loop }) if (channel->src) (paused ? alSourcePause : alSourcePlay)(channel->src);
        for (auto& channel : sfx) {
            if (!channel.src) continue;
            ALint state = AL_STOPPED;
            alGetSourcei(channel.src, AL_SOURCE_STATE, &state);
            const std::array<ALuint, 2> both{ channel.src, channel.right_src };
            if (paused && state == AL_PLAYING) alSourcePausev(channel.right_src ? 2 : 1, both.data());
            if (!paused && state == AL_PAUSED) alSourcePlayv(channel.right_src ? 2 : 1, both.data());
        }
    }
    std::optional<std::vector<std::byte>> read_wav(const GameData& game_data, const GameData::Sound& snd, int index) {
        std::optional<std::vector<std::byte>> wav;
        if (unplayable.contains(index)) return wav;
        // One there that won't read (a cut-short MPQ) goes unheard.
        try {
            for (const auto& attempt : sound_reads(snd.file, snd.music)) {
                if (wav) break;
                if (attempt.from_music) {
                    if (music_mpqs_dir != game_data.data_folder->path) {
                        music_mpqs = {};
                        music_mpqs_dir = game_data.data_folder->path;
                        if (game_data.direct) music_mpqs.push_directory(music_mpqs_dir);   // -direct: a loose track first
                        for (const char* name : { "d2xmusic.mpq", "d2music.mpq" })
                            if (const auto mpq = d2d::install::find_file(music_mpqs_dir, name)) {
                                try { music_mpqs.push(*mpq); }
                                catch (const std::exception& error) { d2d::log::warn("music {}: {}", name, error.what()); }
                            }
                    }
                    wav = music_mpqs.try_read(attempt.path);
                } else wav = game_data.mpqs.try_read(attempt.path);
            }
        } catch (const std::exception& error) {
            d2d::log::warn("sound {}: {}", index, error.what());
            unplayable.insert(index);
            return std::nullopt;
        }
        if (!wav) {
            if (!game_data.mpqs.failed(std::string(R"(data\global\sfx\)") + snd.file))   // else logged as unreadable
                d2d::log::warn("sound {}: {} not found", index, snd.file);
            unplayable.insert(index);
        }
        return wav;
    }
    // World sounds (never songs) to have unpacked before they play.
    void load_ahead(const GameData& game_data, std::vector<std::string> files) {
        if (!ok || sounds_ahead_failed) return;
        try {
            if (!sounds_ahead)
                sounds_ahead = std::make_unique<LoadAhead<Decoded>>([archives = std::make_shared<const d2d::mpq::Stack>(game_data.mpqs.reopen())](const std::string& file) {
                    LoadAhead<Decoded>::Ready ready;
                    for (const auto& attempt : sound_reads(file, false)) {
                        if (attempt.from_music) continue;
                        const auto wav = archives->try_read(attempt.path);
                        if (!wav) continue;
                        if (auto decoded = decode(*wav)) {
                            ready.bytes = decoded->pcm.size();
                            ready.value = std::make_shared<const Decoded>(std::move(*decoded));
                        }
                        break;
                    }
                    return ready;
                }, 16u << 20);
        } catch (const std::exception& error) {
            sounds_ahead_failed = true;
            d2d::log::warn("sounds won't load ahead: {}", error.what());
            return;
        }
        std::vector<LoadAhead<Decoded>::Files> list;
        list.emplace_back([files = std::move(files)]() mutable -> std::vector<std::string> { return std::move(files); });   // asked once
        sounds_ahead->want(std::move(list));
    }
    std::shared_ptr<const Decoded> unpacked(const GameData& game_data, const GameData::Sound& snd, int index) {
        if (auto kept = recent_sounds.find(index)) return kept;
        if (sounds_ahead && !snd.music)
            if (auto ready = sounds_ahead->take(snd.file)) {
                recent_sounds.keep(index, ready, ready->pcm.size());
                return ready;
            }
        const auto wav = read_wav(game_data, snd, index);
        if (!wav) return nullptr;
        auto decoded = decode(*wav);
        if (!decoded) {
            d2d::log::warn("sound {}: {}", index, SDL_GetError());
            unplayable.insert(index);
            return nullptr;
        }
        auto sound = std::make_shared<const Decoded>(std::move(*decoded));
        recent_sounds.keep(index, sound, sound->pcm.size());
        return sound;
    }
    void play(Channel& channel, const GameData& game_data, int index) {
        stop(channel);
        if (!ok || index <= 0 || std::size_t(index) >= game_data.sounds.size()) return;
        const auto& snd = game_data.sounds[std::size_t(index)];
        // 0x4818f0
        if (const auto decoded = unpacked(game_data, snd, index); decoded && start(channel, *decoded, float(std::clamp(snd.volume, 0, 255)) / 255.f, snd.loop, index)) {
            channel.solo = snd.solo;
            channel.stereo = snd.stereo;
            set_gain(channel, channel.gain);
        }
    }
    // `index`'s row, or a random one of its group.
    static const GameData::Sound* variant_row(const GameData& game_data, int index, int variant) {
        if (index <= 0 || std::size_t(index) >= game_data.sounds.size()) return nullptr;
        const int group = game_data.sounds[std::size_t(index)].group;   // 0x4818c0
        const int row = group > 1 ? index + variant % group : index;
        return std::size_t(row) < game_data.sounds.size() ? &game_data.sounds[std::size_t(row)] : nullptr;
    }
    // A free world channel (else the oldest), the sound started in it `screen_x`, `screen_y2` from the listener.
    Channel* play_mixed(const GameData& game_data, const GameData::Sound& snd, int index, float screen_x, float screen_y2) {
        const auto mix = d2d::rules::sound_mix_pixels(std::clamp(snd.volume, 0, 255), snd.falloff, screen_x, screen_y2);
        if (!ok || !mix.audible || mix.volume <= 0 || unplayable.contains(index)) return nullptr;
        auto& channel = free_channel();
        stop(channel);
        const auto decoded = unpacked(game_data, snd, index);
        if (!decoded) return nullptr;
        if (direct_channels && (!three_d() || snd.stereo))   // a 3D slot is one buffer DirectSound3D places; a Stereo row's is a stereo slot
            start_split(channel, *decoded, snd.loop, index);
        else
            start(channel, *decoded, 1.f, snd.loop, index);
        if (!channel.src) return nullptr;
        channel.placed = true;
        channel.solo = snd.solo;
        channel.stereo = snd.stereo;
        channel.volume = std::clamp(snd.volume, 0, 255);
        channel.falloff = snd.falloff;
        apply_mix(channel, screen_x, screen_y2);
        if (world_paused) {
            alSourcePause(channel.src);
            if (channel.right_src) alSourcePause(channel.right_src);
        }
        return &channel;
    }
    // A sound as two stereo buffers, one silent side each (S16), playing
    // in step: the left speaker's and the right's.
    bool start_split(Channel& channel, const Decoded& decoded, bool loop, int index) {
        const bool stereo = decoded.format == AL_FORMAT_STEREO8 || decoded.format == AL_FORMAT_STEREO16;
        const bool eight = decoded.format == AL_FORMAT_MONO8 || decoded.format == AL_FORMAT_STEREO8;
        const std::size_t sample_size = eight ? 1 : 2, frames = decoded.pcm.size() / (sample_size * (stereo ? 2 : 1));
        const auto sample = [&](std::size_t frame, int side) -> std::int16_t {
            const std::size_t offset = (frame * (stereo ? 2 : 1) + (stereo ? std::size_t(side) : 0)) * sample_size;
            if (eight) return std::int16_t((int(decoded.pcm[offset]) - 128) * 256);
            return std::int16_t(decoded.pcm[offset] | (decoded.pcm[offset + 1] << 8));
        };
        std::vector<std::int16_t> left(frames * 2, 0), right(frames * 2, 0);
        for (std::size_t frame = 0; frame < frames; ++frame) {
            left[frame * 2] = sample(frame, 0);
            right[frame * 2 + 1] = sample(frame, 1);
        }
        const auto make = [&](ALuint& src, ALuint& buf, const std::vector<std::int16_t>& pcm) {
            alGenBuffers(1, &buf);
            alBufferData(buf, AL_FORMAT_STEREO16, pcm.data(), ALsizei(pcm.size() * sizeof(std::int16_t)), decoded.freq);
            alGenSources(1, &src);
            alSourcei(src, AL_BUFFER, ALint(buf));
            alSourcei(src, kDirectChannelsSoft, AL_TRUE);
            alSourcei(src, AL_LOOPING, loop ? AL_TRUE : AL_FALSE);
            alSourcei(src, AL_SOURCE_RELATIVE, AL_TRUE);
        };
        make(channel.src, channel.buf, left);
        make(channel.right_src, channel.right_buf, right);
        const std::array<ALuint, 2> both{ channel.src, channel.right_src };
        alSourcePlayv(2, both.data());
        if (alGetError() != AL_NO_ERROR) { stop(channel); return false; }
        channel.gain = 1.f;
        channel.fade_t1 = 0;
        channel.sound = index;
        return true;
    }
    void play_voice(const GameData& game_data, int index) { play(voice, game_data, index); }
    // Music from its full path, on the worker. `id` identifies it (a
    // Sounds.txt index for level songs, negative for the frontend list).
    bool music_job_loop = true;
    void play_music_path(const GameData& game_data, std::string path, int id, float gain, bool loop) {
        stop(music);
        if (!ok) return;
        music.sound = id;                        // pending until the job lands
        music_job_sound = id;
        music_job_gain = gain;
        music_job_loop = loop;
        music_job_stereo = false;                // a fixed-path song has no row; play_music sets a row's
        if (music_job.valid()) music_dropped.push_back(std::move(music_job));
        music_job = std::async(std::launch::async, [dir = game_data.data_folder->path, song_path = std::move(path)]() -> std::optional<Loaded> {
            // An MPQ that won't open is left out, one that won't read is no
            // song (update's get() would rethrow it on the main thread).
            try {
                d2d::mpq::Stack song_mpqs;
                for (const char* name : { "d2xmusic.mpq", "d2music.mpq" })
                    if (const auto mpq = d2d::install::find_file(dir, name)) {
                        try { song_mpqs.push(*mpq); }
                        catch (const std::exception& error) { d2d::log::warn("music: {}", error.what()); }
                    }
                const auto wav = song_mpqs.try_read(song_path);
                const auto decoded = wav ? decode(*wav) : std::nullopt;
                if (!decoded) return std::nullopt;
                return Loaded(*decoded);
            } catch (const std::exception& error) {
                d2d::log::warn("music {}: {}", song_path, error.what());
                return std::nullopt;
            }
        });
    }
    void set_gain(Channel& channel, float gain) {
        channel.gain = gain;
        if (channel.src) alSourcef(channel.src, AL_GAIN, out_gain(channel, gain));
    }
    void fade(Channel& channel, float target_gain, std::uint64_t duration_ms) {
        channel.fade_from = channel.gain;
        channel.fade_to = target_gain;
        channel.fade_t0 = SDL_GetTicks();
        channel.fade_t1 = channel.fade_t0 + std::max<std::uint64_t>(duration_ms, 1);
    }
    // A new level's song (FUN_004dcaa0): the playing one fades out while
    // this one, once decoded, fades in.
    // Day to night (or back): the old ambience out and the new one in over
    // 250 sound ticks (10 s).
    void crossfade_ambience(const GameData& game_data, int index) {
        stop(ambience_old);
        if (ambience.src) {
            ambience_old = ambience;
            ambience = {};
            fade(ambience_old, 0.f, 250 * kTickMs);
        }
        play(ambience, game_data, index);
        if (ambience.src) {
            const float target_gain = ambience.gain;
            set_gain(ambience, 0.f);
            fade(ambience, target_gain, 250 * kTickMs);
        }
    }
    void crossfade_music(const GameData& game_data, int index) {
        auto fade_of = [&](int sound, bool fading_in) {
            if (sound <= 0 || std::size_t(sound) >= game_data.sounds.size()) return std::uint64_t(0);
            return std::uint64_t(fading_in ? game_data.sounds[std::size_t(sound)].fade_in : game_data.sounds[std::size_t(sound)].fade_out) * kTickMs;
        };
        stop(music_old);
        if (music.src) {
            const auto out = fade_of(music.sound, false);
            music_old = music;
            music = {};
            fade(music_old, 0.f, out);
        }
        music_fade_in_ms = fade_of(index, true);
        play_music(game_data, index);
    }
    // A quest's music sequence (rules::QuestMusic; FUN_004dcd40, run by
    // FUN_004dcaa0): the song fades out by its Fade Out now (FUN_004ba8f0),
    // its next start set to its Block 1 cue or its beginning; the jingle
    // `jingle_ms` on; no song until `back_ms`, when update starts the level's
    // and the jingle, if it still plays, fades out by its own Fade Out
    // (FUN_004ba890: each playing sound of that row, FUN_004b9ef0(0, +0x40);
    // a row with no Fade Out plays on).
    int quest_jingle = 0, quest_jingle_playing = 0;
    std::uint64_t quest_jingle_at = 0, music_held_until = 0;
    void quest_music(const GameData& game_data, int jingle, std::uint64_t now, int jingle_ms, int back_ms, bool from_block) {
        if (back_ms <= 0) { play_sfx(game_data, jingle, float(music_volume) / 100.f, 0); return; }
        if (music.src && music.sound > 0) {
            song_resume[music.sound] = from_block && music_blocks[0] > 0 ? music_blocks[0] : 0;
            const auto out = std::size_t(music.sound) < game_data.sounds.size() ? std::uint64_t(game_data.sounds[std::size_t(music.sound)].fade_out) * kTickMs : 0;
            stop(music_old);
            music_old = music;
            music = {};
            fade(music_old, 0.f, out);
        } else if (music.sound > 0) {
            music = {};                          // still decoding: update drops it; it starts after the hold
        }
        quest_jingle = jingle;
        quest_jingle_at = now + std::uint64_t(std::max(jingle_ms, 0));
        music_held_until = now + std::uint64_t(back_ms);
    }
    void quest_music_tick(const GameData& game_data, std::uint64_t now) {
        if (quest_jingle > 0 && now >= quest_jingle_at) {
            quest_jingle_playing = std::exchange(quest_jingle, 0);
            play_sfx(game_data, quest_jingle_playing, float(music_volume) / 100.f, 0);
        }
        if (quest_jingle_playing <= 0 || quest_jingle > 0 || now < music_held_until) return;
        const int jingle = std::exchange(quest_jingle_playing, 0);
        const auto out = std::uint64_t(game_data.sounds[std::size_t(jingle)].fade_out) * kTickMs;
        for (auto& channel : sfx)
            if (channel.src && channel.sound == jingle && out > 0) fade(channel, 0.f, out);
    }
    // Where each song picks up (FUN_004dcaa0): every 125 sound ticks (5 s)
    // of play, the next Block cue point past the position — [0, block 1)
    // -> block 1, [1, 2) -> 2, [2, 3) -> 3, else the start. By Sounds.txt
    // index, in sample frames.
    std::unordered_map<int, int> song_resume;
    std::array<int, 3> music_blocks{ -1, -1, -1 };
    std::uint64_t music_mark_ms = 0;
    void play_music(const GameData& game_data, int index) {
        if (index <= 0 || std::size_t(index) >= game_data.sounds.size()) { stop(music); return; }
        const auto& snd = game_data.sounds[std::size_t(index)];
        music_blocks = snd.block;
        play_music_path(game_data, std::string(R"(data\global\music\)") + snd.file, index,
                        float(std::clamp(snd.volume, 0, 255)) / 255.f, true);
        music_job_stereo = snd.stereo;
    }
    // A fixed-path UI sound (game.exe names these directly, not via
    // Sounds.txt); the file is cached, each play restarts the channel.
    void play_file(Channel& channel, const GameData& game_data, const std::string& path) {
        if (!ok) return;
        auto found = file_cache.find(path);
        if (found == file_cache.end()) {
            std::optional<std::vector<std::byte>> bytes;
            try { bytes = game_data.mpqs.try_read(path); }
            catch (const std::exception& error) { d2d::log::warn("sound {}: {}", path, error.what()); }
            if (!bytes) return;
            found = file_cache.emplace(path, std::move(*bytes)).first;
        }
        start(channel, found->second, 1.f, false, -1);
    }
    // Cinematic audio: a streaming source fed 4096-frame S16 stereo chunks.
    ALuint vsrc = 0;
    std::vector<ALuint> vfree, vall;
    int vrate = 0;
    void video_start(int rate) {
        video_stop();
        if (!ok || rate <= 0) return;
        alGenSources(1, &vsrc);
        alSourcei(vsrc, AL_SOURCE_RELATIVE, AL_TRUE);
        vall.resize(8);
        alGenBuffers(ALsizei(vall.size()), vall.data());
        vfree = vall;
        vrate = rate;
    }
    void video_feed(std::vector<std::int16_t>& pcm) {
        if (!vsrc) { pcm.clear(); return; }
        ALint done = 0;
        alGetSourcei(vsrc, AL_BUFFERS_PROCESSED, &done);
        while (done-- > 0) { ALuint buffer = 0; alSourceUnqueueBuffers(vsrc, 1, &buffer); vfree.push_back(buffer); }
        constexpr std::size_t kChunk = 4096 * 2;
        std::size_t offset = 0;
        while (!vfree.empty() && offset < pcm.size()) {
            const std::size_t count = std::min(kChunk, pcm.size() - offset);
            const ALuint buffer = vfree.back(); vfree.pop_back();
            alBufferData(buffer, AL_FORMAT_STEREO16, pcm.data() + offset, ALsizei(count * 2), vrate);
            alSourceQueueBuffers(vsrc, 1, &buffer);
            offset += count;
        }
        pcm.erase(pcm.begin(), pcm.begin() + std::ptrdiff_t(offset));
        ALint state = 0;
        alGetSourcei(vsrc, AL_SOURCE_STATE, &state);
        if (state != AL_PLAYING && vfree.size() < vall.size()) alSourcePlay(vsrc);
    }
    void video_stop() {
        if (vsrc) { alSourceStop(vsrc); alDeleteSources(1, &vsrc); vsrc = 0; }
        if (!vall.empty()) alDeleteBuffers(ALsizei(vall.size()), vall.data());
        vall.clear(); vfree.clear();
    }

    // Each sound tick passed: the ducks step (FUN_004ba020, 0x4ba68f); on a
    // change every channel's gain is redone.
    void step_ducks() {
        const auto now_ms = SDL_GetTicks();
        if (tick_mark_ms == 0) tick_mark_ms = now_ms;
        const auto ticks = d2d::rules::sound_ticks_due(now_ms - tick_mark_ms, menu_paused);
        if (ticks == 0) return;
        tick_mark_ms = menu_paused ? now_ms : tick_mark_ms + ticks * kTickMs;
        sound_tick += std::int64_t(ticks);
        const auto playing = [](const Channel& channel) {
            ALint state = AL_STOPPED;
            if (channel.src) alGetSourcei(channel.src, AL_SOURCE_STATE, &state);
            return state == AL_PLAYING;
        };
        // a Solo row playing and not fading out (game.exe's instance +0x45 / +0x4d)
        const auto fading_out = [](const Channel& channel) { return channel.fade_t1 != 0 && channel.fade_to == 0.f; };   // +0x45 set, +0x4d 0
        bool solo_playing = std::ranges::any_of(sfx, [&](const Channel& channel) { return channel.solo && !fading_out(channel) && playing(channel); });
        for (const auto* channel : { &voice, &ui_sounds }) solo_playing = solo_playing || (channel->solo && playing(*channel));
        const int was_solo = solo_percent, was_menu = menu_percent;
        for (std::uint64_t k = 0; k < ticks; ++k) {
            solo_percent = d2d::rules::solo_duck_step(solo_percent, solo_playing);
            menu_percent = d2d::rules::menu_duck_step(menu_percent, menu_paused);
        }
        if (solo_percent != was_solo || menu_percent != was_menu) regain();
    }
    // Land a finished music job; free one-shots that have played out.
    void update() {
        step_ducks();
        std::erase_if(music_dropped, [](const auto& dropped) { return dropped.wait_for(std::chrono::seconds(0)) == std::future_status::ready; });
        if (music_job.valid() && music_job.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
            auto song = music_job.get();
            if (!song) d2d::log::warn("music {}: not loaded", music_job_sound);
            else if (music.sound == music_job_sound && start(music, std::move(*song), music_job_gain, music_job_loop, music_job_sound)) {
                music.stereo = music_job_stereo;     // start cleared it: a Stereo song is no 3D slot
                set_gain(music, music_job_gain);
                if (const auto found = song_resume.find(music.sound); found != song_resume.end() && found->second > 0)
                    alSourcei(music.src, AL_SAMPLE_OFFSET, found->second);
                music_mark_ms = SDL_GetTicks();
                if (music_fade_in_ms) {
                    set_gain(music, 0.f);
                    fade(music, music_job_gain, music_fade_in_ms);
                }
            }
            music_fade_in_ms = 0;
        }
        const auto now = SDL_GetTicks();
        if (music.src && music.sound > 0 && now - music_mark_ms > 125 * kTickMs) {
            ALint pos = 0;
            alGetSourcei(music.src, AL_SAMPLE_OFFSET, &pos);
            song_resume[music.sound] = next_block(music_blocks, pos);
            music_mark_ms = now;
        }
        for (auto* channel : { &music, &music_old, &ambience, &ambience_old }) {
            if (!channel->fade_t1) continue;
            const float fraction = std::min(1.f, float(now - channel->fade_t0) / float(channel->fade_t1 - channel->fade_t0));
            set_gain(*channel, channel->fade_from + (channel->fade_to - channel->fade_from) * fraction);
            if (fraction < 1.f) continue;
            channel->fade_t1 = 0;
            if (channel == &music_old) stop(music_old);
            if (channel == &ambience_old) stop(ambience_old);
        }
        for (auto& channel : sfx) {              // a quest jingle fading out (quest_music_tick), a released sound (release)
            if (!channel.fade_t1) continue;
            const float fraction = std::min(1.f, float(now - channel.fade_t0) / float(channel.fade_t1 - channel.fade_t0));
            if (fraction >= 1.f) { stop(channel); continue; }
            const float gain = channel.fade_from + (channel.fade_to - channel.fade_from) * fraction;
            if (!channel.placed) { set_gain(channel, gain); continue; }
            channel.gain = gain;                 // placed: through its mix, both sides (a Tracking one's next track keeps it)
            static_cast<void>(apply_mix(channel, channel.screen_x, channel.screen_y2));   // past its far range: track stops it
        }
        for (auto* channel : { &voice, &ui_sounds, &ambience, &rain, &quake_loop, &music, &music_old }) {
            if (!channel->src) continue;
            ALint state = 0;
            alGetSourcei(channel->src, AL_SOURCE_STATE, &state);
            if (state == AL_STOPPED) stop(*channel);
        }
    }
};

// Plays the World's cues (cues.hpp) that are due, by their distance from
// the listener (Audio::play_world).
inline void play_cues(Cues& cues, Audio& audio, float listener_x, float listener_y, d2d::rules::Rng& rng, std::uint32_t now_ms) {
    for (const auto& release : cues.releases) audio.release(*cues.game_data, release.unit, release.groups);
    cues.releases.clear();
    std::erase_if(cues.due, [&](const Cues::Cue& cue) {
        if (cue.sound <= 0) return true;               // released while due (Cues::release_on)
        if (now_ms < cue.when_ms) return false;
        if (cue.hush && audio.speaking(cue.unit)) return true;
        if (cues.repeat_line(cue, now_ms)) return true;
        audio.play_world(*cues.game_data, cue.sound, rng(16), cue.x, cue.y, listener_x, listener_y, cue.owner, cue.unit);
        return true;
    });
}

}  // namespace d2d::client

// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/buzz.hpp"

#include "input/pad_rumble.hpp"
#include "input/touch/feel.hpp"

#include <SDL3/SDL.h>

#include <algorithm>
#include <cstdint>

#ifdef SDL_PLATFORM_ANDROID
#include <jni.h>

#include <cmath>
#include <type_traits>
#endif

namespace d2d::client::touch {
namespace {

#ifdef SDL_PLATFORM_ANDROID
/**
 * Android's vibrator, told that a game asks. SDL gives no reason, and Android takes a short vibration without one for
 * touch feedback, which the phone's own setting switches off (VibratorManagerService.fixupVibrationAttributes).
 */
class Vibrator {
public:
    Vibrator() {
        JNIEnv* env = enter();
        if (!env) return;
        auto* activity = static_cast<jobject>(SDL_GetAndroidActivity());
        jclass context = env->FindClass("android/content/Context");
        jclass builder = env->FindClass("android/media/AudioAttributes$Builder");
        effects_ = kept(env, env->FindClass("android/os/VibrationEffect"));
        if (activity && context && builder && effects_) {
            jstring service = env->NewStringUTF("vibrator");
            vibrator_ = kept(env, env->CallObjectMethod(activity, env->GetMethodID(context, "getSystemService", "(Ljava/lang/String;)Ljava/lang/Object;"), service));
            constexpr jint kUsageGame = 14;
            jobject made = env->NewObject(builder, env->GetMethodID(builder, "<init>", "()V"));
            env->CallObjectMethod(made, env->GetMethodID(builder, "setUsage", "(I)Landroid/media/AudioAttributes$Builder;"), kUsageGame);
            reason_ = kept(env, env->CallObjectMethod(made, env->GetMethodID(builder, "build", "()Landroid/media/AudioAttributes;")));
            one_shot_ = env->GetStaticMethodID(effects_, "createOneShot", "(JI)Landroid/os/VibrationEffect;");
            if (SDL_GetAndroidSDKVersion() >= 29) predefined_ = env->GetStaticMethodID(effects_, "createPredefined", "(I)Landroid/os/VibrationEffect;");
            if (jclass vibrator = env->FindClass("android/os/Vibrator")) vibrate_ = env->GetMethodID(vibrator, "vibrate", "(Landroid/os/VibrationEffect;Landroid/media/AudioAttributes;)V");
        }
        leave(env);
    }

    /** False: it isn't there, or this Android is too old for the effect. */
    bool predefined(int effect) const { return predefined_ && play(predefined_, jint(effect)); }
    bool one_shot(float strength, std::uint32_t length_ms) const {
        return play(one_shot_, jlong(length_ms), jint(std::clamp(int(std::lround(strength * 255.f)), 1, 255)));
    }

private:
    static JNIEnv* enter() {
        auto* env = static_cast<JNIEnv*>(SDL_GetAndroidJNIEnv());
        constexpr jint kRefs = 16;
        return env && env->PushLocalFrame(kRefs) == 0 ? env : nullptr;
    }
    static bool leave(JNIEnv* env) {
        const bool threw = env->ExceptionCheck() == JNI_TRUE;
        if (threw) env->ExceptionClear();
        env->PopLocalFrame(nullptr);
        return !threw;
    }
    template <class Ref>
    static Ref kept(JNIEnv* env, Ref ref) { return ref ? static_cast<Ref>(env->NewGlobalRef(ref)) : nullptr; }
    template <class... Values>
    bool play(jmethodID make, Values... values) const {
        static_assert((std::is_integral_v<Values> && ...));
        JNIEnv* env = vibrator_ && reason_ && make && vibrate_ ? enter() : nullptr;
        if (!env) return false;
        if (jobject effect = env->CallStaticObjectMethod(effects_, make, values...); effect && !env->ExceptionCheck())
            env->CallVoidMethod(vibrator_, vibrate_, effect, reason_);
        return leave(env);
    }

    // Kept for the process's life, as the activity is.
    jclass effects_ = nullptr;
    jobject vibrator_ = nullptr, reason_ = nullptr;
    jmethodID one_shot_ = nullptr, predefined_ = nullptr, vibrate_ = nullptr;
};
const Vibrator& vibrator() {
    static const Vibrator made;
    return made;
}

/** VibrationEffect's EFFECT_ numbers: the phone's own clicks, a step up or down by the setting. */
int effect_of(Feel what, int setting) {
    constexpr int kClick = 0, kDoubleClick = 1, kTick = 2, kHeavyClick = 5;
    if (what == Feel::Refused) return kDoubleClick;
    if (what == Feel::Tick) return setting == 3 ? kClick : kTick;
    return setting == 2 ? kTick : setting == 3 ? kHeavyClick : kClick;
}
#endif

} // namespace

Buzz::~Buzz() {
    if (motor_) SDL_CloseHaptic(motor_);
}

void Buzz::rumble(float strength, std::uint32_t length_ms) {
    if (!tried_) {
        tried_ = true;
        int found = 0;
        SDL_HapticID* devices = SDL_InitSubSystem(SDL_INIT_HAPTIC) ? SDL_GetHaptics(&found) : nullptr;
        if (devices && found > 0) motor_ = SDL_OpenHaptic(devices[0]);
        SDL_free(devices);
        if (motor_ && !SDL_InitHapticRumble(motor_)) { SDL_CloseHaptic(motor_); motor_ = nullptr; }
    }
    if (motor_) static_cast<void>(SDL_PlayHapticRumble(motor_, strength, length_ms));   // false: no buzz this once
}

void Buzz::feel(Feel what, int setting) {
    const float scale = pad::rumble_scale(setting);
    if (scale <= 0.f) return;
#ifdef SDL_PLATFORM_ANDROID
    if (vibrator().predefined(effect_of(what, setting))) return;
#endif
    shake(std::min(1.f, scale * (what == Feel::Tick ? .7f : 1.2f)), what == Feel::Tick ? 12 : what == Feel::Click ? 20 : 45);
}

void Buzz::shake(float strength, std::uint32_t length_ms) {
    if (strength <= 0.f || length_ms == 0) return;
#ifdef SDL_PLATFORM_ANDROID
    if (vibrator().one_shot(std::min(strength, 1.f), length_ms)) return;
#endif
    rumble(std::min(strength, 1.f), length_ms);
}

} // namespace d2d::client::touch

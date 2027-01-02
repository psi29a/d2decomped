// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/keyboard.hpp"

#include <SDL3/SDL_platform_defines.h>

#ifdef SDL_PLATFORM_ANDROID
#include <SDL3/SDL_system.h>

#include <jni.h>
#endif

namespace d2d::client::touch {

#ifdef SDL_PLATFORM_ANDROID
int keyboard_covers() {
    constexpr int kInsetsByType = 30;                        // the Android that first says what is the keyboard's
    constexpr jint kRefs = 16;
    auto* env = SDL_GetAndroidSDKVersion() >= kInsetsByType ? static_cast<JNIEnv*>(SDL_GetAndroidJNIEnv()) : nullptr;
    if (!env || env->PushLocalFrame(kRefs) != 0) return 0;
    const auto failed = [&](const void* got) { return env->ExceptionCheck() == JNI_TRUE || !got; };
    // SDL_GetAndroidActivity().getWindow().getDecorView().getRootWindowInsets().getInsets(WindowInsets.Type.ime()).bottom
    const auto ask = [&](jobject of, const char* name, const char* signature) -> jobject {
        if (failed(of)) return nullptr;
        const auto method = env->GetMethodID(env->GetObjectClass(of), name, signature);
        return failed(method) ? nullptr : env->CallObjectMethod(of, method);
    };
    const auto read = [&]() -> int {
        const auto window = ask(static_cast<jobject>(SDL_GetAndroidActivity()), "getWindow", "()Landroid/view/Window;");
        const auto insets = ask(ask(window, "getDecorView", "()Landroid/view/View;"), "getRootWindowInsets", "()Landroid/view/WindowInsets;");
        if (failed(insets)) return 0;
        const auto types = env->FindClass("android/view/WindowInsets$Type");
        if (failed(types)) return 0;
        const auto ime = env->GetStaticMethodID(types, "ime", "()I");
        const auto by_type = failed(ime) ? nullptr : env->GetMethodID(env->GetObjectClass(insets), "getInsets", "(I)Landroid/graphics/Insets;");
        if (failed(by_type)) return 0;
        const auto taken = env->CallObjectMethod(insets, by_type, env->CallStaticIntMethod(types, ime));
        if (failed(taken)) return 0;
        const auto bottom = env->GetFieldID(env->GetObjectClass(taken), "bottom", "I");
        return failed(bottom) ? 0 : int(env->GetIntField(taken, bottom));
    };
    const int covers = read();
    if (env->ExceptionCheck() == JNI_TRUE) env->ExceptionClear();
    env->PopLocalFrame(nullptr);
    return covers;
}
#else
int keyboard_covers() { return 0; }
#endif

} // namespace d2d::client::touch

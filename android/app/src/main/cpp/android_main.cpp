// What Android needs around the ESPHome host program before it starts: SDL's shell calls SDL_main, and the host
// platform's main() (renamed esphome_host_main by CMakeLists.txt) runs the firmware from there, as on a desktop.
//
// - The host platform keeps its preferences under $ESPHOME_PREFDIR (or $HOME/.esphome/prefs); an app has neither, so
//   both point at the app's own storage.
// - ESPHome's logger writes to stdout, which Android throws away: a thread copies stdout and stderr to logcat
//   (adb logcat -s tessera).
// - SDL stops its event loop while the activity is paused. A screen keeps answering Home Assistant then, so the
//   loop must not block on pause.
// - Each install has a MAC address of its own, made on first start and kept in the app's storage; ESPHome reads it
//   through get_mac_address_raw(), which replaces the host platform's (a MAC fixed in the build).
// - What the host platform cannot do on a tablet goes to the activity (ScreenActivity.java) through JNI: the mDNS
//   announcement, the screen brightness, the media player, the app's updates, and a restart, which relaunches the app
//   instead of ending it.
// - The firmware carries every language of Tessera's; the tablet's, or the one chosen, is picked before it starts.
#include <SDL.h>
#include <android/log.h>
#include <sys/system_properties.h>
#include <jni.h>

#include <atomic>
#include <pthread.h>
#include <unistd.h>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "crash_report.h"
#include "esphome/components/api/api_server.h"
#include "esphome/components/smart_display/screen_text.h"
#include <sodium/crypto_hash_sha256.h>
#include <sodium/utils.h>
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"

int esphome_host_main(int argc, char **argv);

namespace {

uint8_t screen_host_mac[6];
std::atomic<bool> save_wanted{false};
std::atomic<bool> camera_changed{false};
std::atomic<bool> language_changed{false};

// A static method of the activity's class, called from the firmware's thread (SDL attaches it to the JVM) by `call`
// (env, class, method), or `fallback` when there is none. Every local reference is let go: this thread never returns to
// Java, so none would be freed otherwise.
template<typename Result, typename Call>
Result with_activity(const char *method, const char *signature, Result fallback, Call call) {
  auto *env = static_cast<JNIEnv *>(SDL_AndroidGetJNIEnv());
  auto activity = static_cast<jobject>(SDL_AndroidGetActivity());
  if (env == nullptr || activity == nullptr)
    return fallback;
  Result result = fallback;
  jclass type = env->GetObjectClass(activity);
  if (jmethodID id = env->GetStaticMethodID(type, method, signature))
    result = call(env, type, id);
  if (env->ExceptionCheck()) {
    env->ExceptionDescribe();  // to logcat
    env->ExceptionClear();
    result = fallback;
  }
  env->DeleteLocalRef(type);
  env->DeleteLocalRef(activity);
  return result;
}

template<typename... Args> void call_activity(const char *method, const char *signature, Args... args) {
  with_activity(method, signature, 0, [&](JNIEnv *env, jclass type, jmethodID id) {
    env->CallStaticVoidMethod(type, id, args...);
    return 0;
  });
}

// What a static method of the activity without arguments says, "" when it cannot.
std::string activity_text(const char *method) {
  return with_activity(method, "()Ljava/lang/String;", std::string(), [](JNIEnv *env, jclass type, jmethodID id) {
    auto text = static_cast<jstring>(env->CallStaticObjectMethod(type, id));
    std::string result;
    if (text != nullptr) {
      const char *chars = env->GetStringUTFChars(text, nullptr);
      result = chars;
      env->ReleaseStringUTFChars(text, chars);
      env->DeleteLocalRef(text);
    }
    return result;
  });
}

// The first of the languages the activity names ("it-IT,en-US") that Tessera has, else English.
void choose_language() {
  std::istringstream tags(activity_text("languages"));
  for (std::string tag; std::getline(tags, tag, ',') && !screen_text::choose(tag.c_str());) {
  }
  __android_log_print(ANDROID_LOG_INFO, "tessera", "language: %s", screen_text::LANGUAGE);
}

// The install's MAC address from <storage>/mac, made the first time: random, locally administered (bit 1 of the first
// byte) and unicast (bit 0 clear), so it never claims a manufacturer's address. Clearing the app's data makes a new one,
// which Home Assistant sees as a new device.
void load_mac(const std::string &storage) {
  const std::string path = storage + "/mac";
  if (FILE *f = fopen(path.c_str(), "rb")) {
    size_t read = fread(screen_host_mac, 1, sizeof screen_host_mac, f);
    fclose(f);
    if (read == sizeof screen_host_mac)
      return;
  }
  std::random_device random;
  for (uint8_t &byte : screen_host_mac)
    byte = static_cast<uint8_t>(random());
  screen_host_mac[0] = (screen_host_mac[0] & 0xFC) | 0x02;
  // Written whole or not at all (a temporary file, synced, then renamed): half a file would give the tablet a new
  // name at its next start, and Home Assistant a second device.
  const std::string partial = path + ".partial";
  FILE *f = fopen(partial.c_str(), "wb");
  bool written = f != nullptr && fwrite(screen_host_mac, 1, sizeof screen_host_mac, f) == sizeof screen_host_mac &&
                 fflush(f) == 0 && fsync(fileno(f)) == 0;
  if (f != nullptr)
    written = fclose(f) == 0 && written;
  if (!written || rename(partial.c_str(), path.c_str()) != 0)
    __android_log_write(ANDROID_LOG_ERROR, "tessera", "could not keep the MAC address: the next start makes a new one");
}

int log_pipe[2];

void *copy_to_logcat(void *) {
  char buffer[1024];
  std::string line;
  ssize_t n;
  while ((n = read(log_pipe[0], buffer, sizeof buffer)) > 0) {
    for (ssize_t i = 0; i < n; ++i) {
      if (buffer[i] == '\n') {
        __android_log_write(ANDROID_LOG_INFO, "tessera", line.c_str());
        line.clear();
      } else {
        line += buffer[i];
      }
    }
  }
  return nullptr;
}

void logcat_for_stdout() {
  setvbuf(stdout, nullptr, _IOLBF, 0);
  setvbuf(stderr, nullptr, _IONBF, 0);
  if (pipe(log_pipe) != 0)
    return;
  dup2(log_pipe[1], STDOUT_FILENO);
  dup2(log_pipe[1], STDERR_FILENO);
  pthread_t thread;
  if (pthread_create(&thread, nullptr, copy_to_logcat, nullptr) == 0)
    pthread_detach(thread);
}

std::string property(const char *name) {
  char value[PROP_VALUE_MAX] = "";
  __system_property_get(name, value);
  return value;
}

// Which app runs on which tablet, for a crash report.
std::string about() {
#if defined(__aarch64__)
  const char *abi = "arm64-v8a";
#elif defined(__arm__)
  const char *abi = "armeabi-v7a";
#else
  const char *abi = "x86_64";
#endif
  return std::string("Tessera Screen " ESPHOME_PROJECT_VERSION " ") + abi + ", Android " +
         property("ro.build.version.release") + ", " + property("ro.product.manufacturer") + " " +
         property("ro.product.model") + ", chip " + property("ro.board.platform");
}

}  // namespace

namespace screen_host {

std::string last_crash() { return crash_report::last(); }

void announce(const std::string &name, const std::string &type, uint16_t port, const std::vector<std::string> &txt) {
  auto *env = static_cast<JNIEnv *>(SDL_AndroidGetJNIEnv());
  if (env == nullptr)
    return;
  jclass string_type = env->FindClass("java/lang/String");
  jobjectArray records = env->NewObjectArray(static_cast<jsize>(txt.size()), string_type, nullptr);
  for (size_t i = 0; i < txt.size(); ++i) {
    jstring record = env->NewStringUTF(txt[i].c_str());
    env->SetObjectArrayElement(records, static_cast<jsize>(i), record);
    env->DeleteLocalRef(record);
  }
  jstring jname = env->NewStringUTF(name.c_str());
  jstring jtype = env->NewStringUTF(type.c_str());
  call_activity("announce", "(Ljava/lang/String;Ljava/lang/String;I[Ljava/lang/String;)V", jname, jtype,
                static_cast<jint>(port), records);
  env->DeleteLocalRef(jname);
  env->DeleteLocalRef(jtype);
  env->DeleteLocalRef(records);
  env->DeleteLocalRef(string_type);
}

void backlight(float level) {
  // A fade writes the output on every loop; the window needs only the steps a person can see, and the ends exactly.
  static float shown = -1.0f;
  if (level == shown || (std::fabs(level - shown) < 0.01f && level != 0.0f && level != 1.0f))
    return;
  shown = level;
  call_activity("setBacklight", "(F)V", static_cast<jfloat>(level));
}

void kiosk_lock(bool on) { call_activity("setKioskLock", "(Z)V", static_cast<jboolean>(on)); }

bool take_camera_change() { return camera_changed.exchange(false); }

bool camera_enabled() {
  return with_activity("cameraEnabled", "()Z", false,
                       [](JNIEnv *env, jclass type, jmethodID id) { return env->CallStaticBooleanMethod(type, id) == JNI_TRUE; });
}

void enable_camera(bool on) { call_activity("enableCamera", "(Z)V", static_cast<jboolean>(on)); }

// tessera_video/camera.py uses the base64 text stored in Home Assistant. Only its derived RTSP password
// crosses JNI. An unpaired tablet never serves a stream, even if sharing was on before a reset.
void refresh_video_key() {
  static std::string previous;
  std::string password;
  auto &noise = esphome::api::global_api_server->get_noise_ctx();
  if (camera_enabled() && noise.has_psk()) {
    esphome::noise::psk_t key{};
    noise.load_psk(key);
    char input[sizeof("tessera-video:") - 1 + sodium_base64_ENCODED_LEN(32, sodium_base64_VARIANT_ORIGINAL)] =
        "tessera-video:";
    constexpr size_t prefix = sizeof("tessera-video:") - 1;
    sodium_bin2base64(input + prefix, sizeof(input) - prefix, key.data(), key.size(), sodium_base64_VARIANT_ORIGINAL);
    unsigned char hash[crypto_hash_sha256_BYTES];
    crypto_hash_sha256(hash, reinterpret_cast<const unsigned char *>(input), sizeof(input) - 1);
    sodium_memzero(key.data(), key.size());
    sodium_memzero(input, sizeof(input));
    char hex[25];
    sodium_bin2hex(hex, sizeof(hex), hash, 12);
    password = hex;
  }
  if (password == previous) return;
  with_activity("videoPassword", "(Ljava/lang/String;)V", false, [&](JNIEnv *env, jclass type, jmethodID id) {
    jstring value = env->NewStringUTF(password.c_str());
    env->CallStaticVoidMethod(type, id, value);
    env->DeleteLocalRef(value);
    previous = password;
    return true;
  });
}

int battery_level() {
  return with_activity("batteryLevel", "()I", -1,
                       [](JNIEnv *env, jclass type, jmethodID id) { return static_cast<int>(env->CallStaticIntMethod(type, id)); });
}

bool battery_charging() {
  return with_activity("batteryCharging", "()Z", false,
                       [](JNIEnv *env, jclass type, jmethodID id) { return env->CallStaticBooleanMethod(type, id) == JNI_TRUE; });
}

bool take_save() { return save_wanted.exchange(false); }

void media_play(const std::string &url, bool announcement) {
  auto *env = static_cast<JNIEnv *>(SDL_AndroidGetJNIEnv());
  if (env == nullptr)
    return;
  jstring jurl = env->NewStringUTF(url.c_str());
  call_activity("mediaPlay", "(Ljava/lang/String;Z)V", jurl, static_cast<jboolean>(announcement));
  env->DeleteLocalRef(jurl);
}

void media_command(int command) { call_activity("mediaCommand", "(I)V", static_cast<jint>(command)); }

void media_volume(float gain) { call_activity("mediaVolume", "(F)V", static_cast<jfloat>(gain)); }

int media_state() {
  return with_activity("mediaState", "()I", static_cast<int>(MEDIA_IDLE),
                       [](JNIEnv *env, jclass type, jmethodID id) { return static_cast<int>(env->CallStaticIntMethod(type, id)); });
}

void update_check() { call_activity("updateCheck", "()V"); }

void update_install() { call_activity("updateInstall", "()V"); }

std::string update_status() { return activity_text("updateStatus"); }

std::string language() { return activity_text("language"); }

void set_language(const std::string &code) {
  auto *env = static_cast<JNIEnv *>(SDL_AndroidGetJNIEnv());
  if (env == nullptr)
    return;
  jstring jcode = env->NewStringUTF(code.c_str());
  call_activity("setLanguage", "(Ljava/lang/String;)V", jcode);
  env->DeleteLocalRef(jcode);
}

bool take_language_change() { return language_changed.exchange(false); }

}  // namespace screen_host

// ScreenActivity.onStop: the app leaves the screen. The firmware's own thread saves on its next second
// (tools/android/build.py), so the save never runs beside the firmware's own writes to its settings.
extern "C" JNIEXPORT void JNICALL Java_dev_tessera_screen_ScreenActivity_requestSave(JNIEnv *, jclass) {
  save_wanted = true;
}

extern "C" JNIEXPORT void JNICALL Java_dev_tessera_screen_ScreenActivity_cameraChanged(JNIEnv *, jclass) {
  camera_changed = true;
}

extern "C" JNIEXPORT void JNICALL Java_dev_tessera_screen_ScreenActivity_languageChanged(JNIEnv *, jclass) {
  language_changed = true;
}

namespace esphome {

// Home Assistant tells ESPHome devices apart by their MAC address, and the node name ends in it: the install's own.
void get_mac_address_raw(uint8_t *mac) { memcpy(mac, screen_host_mac, sizeof screen_host_mac); }

void __attribute__((noreturn)) esphome_host_arch_restart();  // the host platform's own, renamed in hal.cpp by CMakeLists.txt

// The host platform's restart ends the process, which closes the app. A screen restarts when asked to (its Restart
// button, a factory reset, a new setting that needs one): the activity starts the app again and ends this process.
// Should it not within a few seconds, the host platform's restart ends the process at least, rather than leave a
// screen that answers nothing.
void arch_restart() {
  call_activity("restart", "()V");
  std::this_thread::sleep_for(std::chrono::seconds(10));
  __android_log_write(ANDROID_LOG_ERROR, "tessera", "the app did not restart; ending it");
  esphome_host_arch_restart();
}

}  // namespace esphome

extern "C" int SDL_main(int argc, char *argv[]) {
  logcat_for_stdout();
  const char *storage = SDL_AndroidGetInternalStoragePath();
  if (storage == nullptr) {
    __android_log_write(ANDROID_LOG_FATAL, "tessera", "no app storage: cannot keep settings or a MAC address");
    return 1;
  }
  crash_report::install(storage, about());
  setenv("ESPHOME_PREFDIR", storage, 1);
  setenv("HOME", storage, 1);
  load_mac(storage);
  SDL_SetHint(SDL_HINT_ANDROID_BLOCK_ON_PAUSE, "0");
  SDL_SetHint(SDL_HINT_ANDROID_TRAP_BACK_BUTTON, "1");
  // AAudio where Android has it (8.0 and later): the speaker opens in about 15 ms, OpenSL ES takes 40
  // (components/android_audio).
  SDL_SetHint(SDL_HINT_AUDIODRIVER, "aaudio,openslES");
  // A window with alpha (RGBA_8888). Without it SDL takes RGBX_8888, and some tablets hand out packed 24-bit buffers for
  // that (SDL logs "wanted ...RGBX8888, got ...RGB24"), three bytes a pixel where the GPU's driver was set up for four.
  // SDL forgets the attribute when its video starts, so that starts here; ESPHome's SDL_Init only counts itself in.
  // components/android_display opens no window of SDL's, but its events need the video started all the same.
  SDL_SetMainReady();
  if (SDL_InitSubSystem(SDL_INIT_VIDEO) != 0 || SDL_GL_SetAttribute(SDL_GL_ALPHA_SIZE, 8) != 0)
    __android_log_print(ANDROID_LOG_WARN, "tessera", "could not ask for an RGBA window: %s", SDL_GetError());
  choose_language();
  return esphome_host_main(argc, argv);
}

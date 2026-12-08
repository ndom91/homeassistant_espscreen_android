// What Android needs around the ESPHome host program before it starts: SDL's shell calls SDL_main, and the host
// platform's main() (renamed esphome_host_main by CMakeLists.txt) runs the firmware from there, as on a desktop.
//
// - The host platform keeps its preferences under $ESPHOME_PREFDIR (or $HOME/.esphome/prefs); an app has neither, so
//   both point at the app's own storage.
// - ESPHome's logger writes to stdout, which Android throws away: a thread copies stdout and stderr to logcat
//   (adb logcat -s tessera).
// - SDL stops its event loop while the activity is paused. A screen keeps answering Home Assistant then, so the
//   loop must not block on pause.
// - Each install has a MAC address of its own (screen_host.h), made on first start and kept in the app's storage.
// - What the host platform cannot do on a tablet goes to the activity (ScreenActivity.java) through JNI: the mDNS
//   announcement, the screen brightness, and a restart, which relaunches the app instead of ending it.
#include <SDL.h>
#include <android/log.h>
#include <jni.h>
#include <pthread.h>
#include <unistd.h>

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>
#include <vector>

#include "esphome/core/hal.h"

int esphome_host_main(int argc, char **argv);

uint8_t screen_host_mac[6];

namespace {

// A static method of the activity's class, called from the firmware's thread (SDL attaches it to the JVM). Every
// local reference is let go: this thread never returns to Java, so none would be freed otherwise.
template<typename... Args> void call_activity(const char *method, const char *signature, Args... args) {
  auto *env = static_cast<JNIEnv *>(SDL_AndroidGetJNIEnv());
  auto activity = static_cast<jobject>(SDL_AndroidGetActivity());
  if (env == nullptr || activity == nullptr)
    return;
  jclass type = env->GetObjectClass(activity);
  if (jmethodID id = env->GetStaticMethodID(type, method, signature))
    env->CallStaticVoidMethod(type, id, args...);
  if (env->ExceptionCheck())
    env->ExceptionClear();
  env->DeleteLocalRef(type);
  env->DeleteLocalRef(activity);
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
  if (FILE *f = fopen(path.c_str(), "wb")) {
    fwrite(screen_host_mac, 1, sizeof screen_host_mac, f);
    fclose(f);
  }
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

}  // namespace

namespace screen_host {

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
  // A fade writes the output on every loop; the window needs only the steps a person can see.
  static float shown = -1.0f;
  if (std::fabs(level - shown) < 0.01f && level != 0.0f && level != 1.0f)
    return;
  shown = level;
  call_activity("setBacklight", "(F)V", static_cast<jfloat>(level));
}

}  // namespace screen_host

namespace esphome {

// The host platform's restart (hal.cpp, renamed by CMakeLists.txt) ends the process, which closes the app. A screen
// restarts when asked to (its Restart button, a factory reset, a new setting that needs one): the activity starts the
// app again and ends this process.
void arch_restart() {
  call_activity("restart", "()V");
  for (;;)
    pause();
}

}  // namespace esphome

extern "C" int SDL_main(int argc, char *argv[]) {
  logcat_for_stdout();
  const char *storage = SDL_AndroidGetInternalStoragePath();
  if (storage == nullptr) {
    __android_log_write(ANDROID_LOG_FATAL, "tessera", "no app storage: cannot keep settings or a MAC address");
    return 1;
  }
  setenv("ESPHOME_PREFDIR", storage, 1);
  setenv("HOME", storage, 1);
  load_mac(storage);
  SDL_SetHint(SDL_HINT_ANDROID_BLOCK_ON_PAUSE, "0");
  SDL_SetHint(SDL_HINT_ANDROID_TRAP_BACK_BUTTON, "1");
  return esphome_host_main(argc, argv);
}

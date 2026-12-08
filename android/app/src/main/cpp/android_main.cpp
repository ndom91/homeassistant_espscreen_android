// What Android needs around the ESPHome host program before it starts: SDL's shell calls SDL_main, and the host
// platform's main() (renamed esphome_host_main by CMakeLists.txt) runs the firmware from there, as on a desktop.
//
// - The host platform keeps its preferences under $ESPHOME_PREFDIR (or $HOME/.esphome/prefs); an app has neither, so
//   both point at the app's own storage.
// - ESPHome's logger writes to stdout, which Android throws away: a thread copies stdout and stderr to logcat
//   (adb logcat -s tessera).
// - SDL stops its event loop while the activity is paused. A screen keeps answering Home Assistant then, so the
//   loop must not block on pause.
#include <SDL.h>
#include <android/log.h>
#include <pthread.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <string>

int esphome_host_main(int argc, char **argv);

namespace {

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

extern "C" int SDL_main(int argc, char *argv[]) {
  logcat_for_stdout();
  if (const char *storage = SDL_AndroidGetInternalStoragePath()) {
    setenv("ESPHOME_PREFDIR", storage, 1);
    setenv("HOME", storage, 1);
  }
  SDL_SetHint(SDL_HINT_ANDROID_BLOCK_ON_PAUSE, "0");
  SDL_SetHint(SDL_HINT_ANDROID_TRAP_BACK_BUTTON, "1");
  return esphome_host_main(argc, argv);
}

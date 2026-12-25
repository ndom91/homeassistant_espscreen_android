// What the ESPHome host platform lacks to be a screen on a general-purpose computer: its address on the network, and
// on Android its mDNS announcement, its backlight, its media player, its updates, and the calls Android forbids or
// older releases lack (the MAC address and the restart are android_main.cpp's). Force-included into every C++ source
// of the firmware by CMakeLists.txt, so the code ESPHome generates stays as it writes it (docs/ANDROID.md).
#pragma once

#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cstdint>
#include <string>
#include <vector>

#include "esphome/core/defines.h"

namespace screen_host {

// The media player's states and commands, the same numbers as ScreenMedia.java's. BUSY: Android has not yet done what
// it was last asked, so the state it has is older than the request.
enum MediaState { MEDIA_BUSY = -1, MEDIA_IDLE = 0, MEDIA_PLAYING = 1, MEDIA_PAUSED = 2, MEDIA_ANNOUNCING = 3 };
enum MediaCommand { MEDIA_RESUME = 1, MEDIA_PAUSE = 2, MEDIA_STOP_ANNOUNCEMENT = 3, MEDIA_STOP = 4 };
// Where the app's update is, the same numbers as ScreenUpdate.java's.
enum UpdatePhase {
  UPDATE_IDLE = 0,
  UPDATE_CHECKING = 1,
  UPDATE_UP_TO_DATE = 2,
  UPDATE_AVAILABLE = 3,
  UPDATE_DOWNLOADING = 4,
  UPDATE_INSTALLING = 5,
  UPDATE_FAILED = 6,
};

#ifdef __ANDROID__
// android_main.cpp, through the activity (ScreenActivity.java).
// One mDNS service of the screen, as ESPHome's mDNS component compiled it: `type` such as "_esphomelib._tcp", TXT
// records as "key=value". Announced through Android's NsdManager, again only when something changed.
void announce(const std::string &name, const std::string &type, uint16_t port, const std::vector<std::string> &txt);
// The backlight's output, 0 to 1: the tablet's screen brightness.
void backlight(float level);
// The Kiosk lock switch: the tablet locked to the app, or not (ScreenActivity.setKioskLock).
void kiosk_lock(bool on);
// The camera is enabled only from the tablet's Extras page. Pairing may change while the app runs.
bool camera_enabled();
void enable_camera(bool on);
void refresh_video_key();
bool take_camera_change();
// The tablet's battery: its level in percent (-1 when it does not say), and whether it charges.
int battery_level();
bool battery_charging();
// Whether the app asked for the settings to be saved now (it left the screen, and Android may end it any moment);
// true once per request.
bool take_save();
// The media player (components/android_audio, ScreenMedia.java): a URL to play, as music or as an announcement over
// it; a MediaCommand; the gain of both, 0 to 1; and its MediaState.
void media_play(const std::string &url, bool announcement);
void media_command(int command);
void media_volume(float gain);
int media_state();
// The app's updates (components/android_update, ScreenUpdate.java): a check of the latest release, its install, and
// where they are: the phase, the progress (-1 or 0 to 100), the installed and the latest version, the release's URL
// and its summary, one per line.
void update_check();
void update_install();
std::string update_status();
// The app's last native crash in one line, "None" without one (crash_report.cpp).
std::string last_crash();
// The Language select: the code chosen, "" while the app follows the tablet's language. And whether the app should
// start again to speak another one; true once per change.
std::string language();
void set_language(const std::string &code);
bool take_language_change();
#else
inline void announce(const std::string &, const std::string &, uint16_t, const std::vector<std::string> &) {}
inline void backlight(float) {}
inline void kiosk_lock(bool) {}
inline bool camera_enabled() { return false; }
inline void enable_camera(bool) {}
inline void refresh_video_key() {}
inline bool take_camera_change() { return false; }
inline int battery_level() { return -1; }
inline bool battery_charging() { return false; }
inline bool take_save() { return false; }
inline void media_play(const std::string &, bool) {}
inline void media_command(int) {}
inline void media_volume(float) {}
inline int media_state() { return MEDIA_IDLE; }
inline void update_check() {}
inline void update_install() {}
inline std::string last_crash() { return "None"; }
inline std::string language() { return {}; }
inline void set_language(const std::string &) {}
inline bool take_language_change() { return false; }
inline std::string update_status() { return "2\n-1\ndev\ndev\n\n"; }
#endif

// Whether a text in language `code` is one for a screen that speaks `language`: the same, or its base ("pt" for "pt-BR").
inline bool speaks(const std::string &language, const std::string &code) {
  return language == code || language.compare(0, code.size() + 1, code + "-") == 0;
}

// The address this machine reaches its network from: a UDP socket connected towards an address of the documentation
// range (RFC 5737) takes the default route's source address, and sends nothing. Empty without a network.
inline std::string lan_address() {
  int fd = ::socket(AF_INET, SOCK_DGRAM, 0);
  if (fd < 0)
    return {};
  sockaddr_in to{};
  to.sin_family = AF_INET;
  to.sin_port = htons(9);
  inet_pton(AF_INET, "192.0.2.1", &to.sin_addr);
  sockaddr_in from{};
  socklen_t size = sizeof from;
  char text[INET_ADDRSTRLEN] = "";
  if (::connect(fd, reinterpret_cast<sockaddr *>(&to), sizeof to) == 0 &&
      ::getsockname(fd, reinterpret_cast<sockaddr *>(&from), &size) == 0)
    inet_ntop(AF_INET, &from.sin_addr, text, sizeof text);
  ::close(fd);
  return text;
}

}  // namespace screen_host

#ifdef __ANDROID__
#include <pthread.h>
#include <sys/ioctl.h>
#include <sys/time.h>
#include <termios.h>
#include <time.h>

// Bionic's headers bring Linux kernel macros whose names the firmware and its plugins use for their own: the terminal
// flags of <termios.h>, through <sys/ioctl.h> (module_call.cpp's ECHO), and the clock limits of <linux/time.h>, through
// <time.h> (the world_clock plugin's MAX_CLOCKS). Included here first, their include guards keep later includes from
// defining them again; nothing in an app drives a terminal or a kernel clock table.
#undef ECHO
#undef MAX_CLOCKS
#undef CLOCKS_MASK
#undef CLOCKS_MONO

#include <cerrno>
#include <cstddef>

// Android's seccomp filter kills an app that calls settimeofday (SIGSYS, arm64 system call 170), and ESPHome's
// RealTimeClock calls it whenever Home Assistant sends the time. Android keeps its own clock right, so the call fails
// the way it does for an unprivileged process; ESPHome logs that and keeps the time zone Home Assistant sent.
inline int screen_host_settimeofday(const struct timeval *, const struct timezone *) {
  errno = EPERM;
  return -1;
}
#define settimeofday screen_host_settimeofday
// The same for clock_settime, which ESPHome's clock already uses on another platform (Zephyr).
inline int screen_host_clock_settime(clockid_t, const struct timespec *) {
  errno = EPERM;
  return -1;
}
#define clock_settime screen_host_clock_settime

#if __ANDROID_API__ < 24
#include <dlfcn.h>
#include <ifaddrs.h>
// Bionic has getifaddrs from Android 7 (API 24). ESPHome's sockets ask it only to pick an interface for IPv6 multicast;
// on Android 7 and later the real one is found while the app runs, below it the call fails and none is picked.
inline int screen_host_getifaddrs(struct ifaddrs **list) {
  using Fn = int (*)(struct ifaddrs **);
  static const Fn found = reinterpret_cast<Fn>(dlsym(RTLD_DEFAULT, "getifaddrs"));
  if (found != nullptr)
    return found(list);
  *list = nullptr;
  errno = ENOSYS;
  return -1;
}
inline void screen_host_freeifaddrs(struct ifaddrs *list) {
  using Fn = void (*)(struct ifaddrs *);
  static const Fn found = reinterpret_cast<Fn>(dlsym(RTLD_DEFAULT, "freeifaddrs"));
  if (found != nullptr && list != nullptr)
    found(list);
}
#define getifaddrs screen_host_getifaddrs
#define freeifaddrs screen_host_freeifaddrs
#endif

#if __ANDROID_API__ < 26
// Bionic has pthread_getname_np from Android 8 (API 26). The logger only asks it for the name of a thread other than
// the main one, to prefix that thread's lines; saying "no name" leaves the prefix off.
inline int pthread_getname_np(pthread_t, char *name, size_t size) {
  if (size > 0)
    name[0] = '\0';
  return -1;
}
#endif
#endif

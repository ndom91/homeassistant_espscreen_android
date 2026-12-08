// What the ESPHome host platform lacks to be a screen on a general-purpose computer: its address on the network, and
// on Android its own MAC address, its mDNS announcement, its backlight, and the calls Android forbids or older releases
// lack. Force-included into every C++ source of the firmware by CMakeLists.txt, so the code ESPHome generates stays as
// it writes it (docs/ANDROID.md).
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

#ifdef __ANDROID__
// android_main.cpp, through the activity (ScreenActivity.java).
// One mDNS service of the screen, as ESPHome's mDNS component compiled it: `type` such as "_esphomelib._tcp", TXT
// records as "key=value". Announced through Android's NsdManager, again only when something changed.
void announce(const std::string &name, const std::string &type, uint16_t port, const std::vector<std::string> &txt);
// The backlight's output, 0 to 1: the tablet's screen brightness.
void backlight(float level);
#else
inline void announce(const std::string &, const std::string &, uint16_t, const std::vector<std::string> &) {}
inline void backlight(float) {}
#endif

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
#include <sys/time.h>

#include <cerrno>
#include <cstddef>

// The host platform's MAC is a constant of the build (`host: mac_address:`), the same for every host program unless
// set, and Home Assistant tells ESPHome devices apart by it. On Android each install makes its own on first start
// (android_main.cpp) before the firmware runs, and the host platform's get_mac_address_raw() reads these bytes.
extern uint8_t screen_host_mac[6];
#undef USE_ESPHOME_HOST_MAC_ADDRESS
#define USE_ESPHOME_HOST_MAC_ADDRESS \
  { screen_host_mac[0], screen_host_mac[1], screen_host_mac[2], screen_host_mac[3], screen_host_mac[4], screen_host_mac[5] }

// Android's seccomp filter kills an app that calls settimeofday (SIGSYS, arm64 system call 170), and ESPHome's
// RealTimeClock calls it whenever Home Assistant sends the time. Android keeps its own clock right, so the call fails
// the way it does for an unprivileged process; ESPHome logs that and keeps the time zone Home Assistant sent.
inline int screen_host_settimeofday(const struct timeval *, const struct timezone *) {
  errno = EPERM;
  return -1;
}
#define settimeofday screen_host_settimeofday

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

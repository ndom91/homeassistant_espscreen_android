// Calls ESPHome's host platform makes that older Android releases lack. Force-included into every source of the
// firmware by CMakeLists.txt, so the generated code stays as ESPHome writes it.
#pragma once

#if defined(__ANDROID__) && defined(__cplusplus)
#include <pthread.h>
#include <sys/time.h>
#include <cerrno>
#include <cstddef>

// Android's seccomp filter kills an app that calls settimeofday (SIGSYS, arm64 system call 170), and ESPHome's
// RealTimeClock calls it whenever Home Assistant sends the time. Android keeps its own clock right, so the call fails
// the way it does for an unprivileged process; ESPHome logs that and keeps the time zone Home Assistant sent.
inline int tessera_settimeofday(const struct timeval *, const struct timezone *) {
  errno = EPERM;
  return -1;
}
#define settimeofday tessera_settimeofday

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

#include <stddef.h>

// strnlen for the whole app instead of Android's. Android 5's searches from the text to text + limit, and LVGL's limit
// for "all of it" is 0xFFFFFFFF: on a 32-bit tablet that end lies before the text, so it finds nothing and answers
// 0xFFFFFFFF. LVGL then copied 4 GB for the first text a card draws itself, and the app crashed (lv_strndup).
//
// Hidden, so that the linker settles on this one: a name the library exports would be looked up in Android's libc.
__attribute__((visibility("hidden"))) size_t strnlen(const char *text, size_t limit) {
  size_t length = 0;
  while (length < limit && text[length] != '\0')
    ++length;
  return length;
}

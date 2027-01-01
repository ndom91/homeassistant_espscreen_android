#include "android_display.h"

#include <SDL.h>
#include <android/native_window.h>
#include <android/native_window_jni.h>
#include <jni.h>

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <utility>

#include "esphome/components/display/display_color_utils.h"
#include "esphome/core/log.h"

namespace esphome::android_display {

static const char *const TAG = "android_display";

namespace {

std::mutex window_lock;
ANativeWindow *window = nullptr;
bool window_new = false;  // not drawn in yet: it needs its size, and the whole picture
PanelSize viewport{};
int viewport_dpi = 0;

constexpr int32_t FORMAT_RGB_888 = 3;  // android/native_window.h does not name it, and some tablets hand it out

// 0 for a format write_row does not know.
int bytes_per_pixel(int32_t format) {
  switch (format) {
    case WINDOW_FORMAT_RGB_565:
      return 2;
    case FORMAT_RGB_888:
      return 3;
    case WINDOW_FORMAT_RGBA_8888:
    case WINDOW_FORMAT_RGBX_8888:
      return 4;
    default:
      return 0;
  }
}

// One row of the picture into a buffer of the format Android gave, which need not be the one it was asked for.
void write_row(uint8_t *to, int size, const uint16_t *from, int count) {
  if (size == 2) {
    std::memcpy(to, from, static_cast<size_t>(count) * 2);
    return;
  }
  for (int i = 0; i < count; ++i, to += size) {
    const uint16_t pixel = from[i];
    const uint8_t red = pixel >> 11, green = (pixel >> 5) & 63, blue = pixel & 31;
    to[0] = red << 3 | red >> 2;
    to[1] = green << 2 | green >> 4;
    to[2] = blue << 3 | blue >> 2;
    if (size == 4)
      to[3] = 0xFF;
  }
}

}  // namespace

void AndroidDisplay::setup() {
  {
    std::lock_guard<std::mutex> guard(window_lock);
    if (this->canvas_dpi_ > 0 && viewport.width > 0 && viewport.height > 0) {
      const auto canvas = canvas_for_window(viewport, viewport_dpi, this->canvas_dpi_);
      this->set_dimensions(canvas.width, canvas.height);
      ESP_LOGI(TAG, "viewport: %d x %d at %d dpi, canvas: %d x %d at %d dpi",
               viewport.width, viewport.height, viewport_dpi, canvas.width, canvas.height, this->canvas_dpi_);
    }
  }
  this->picture_.assign(static_cast<size_t>(this->width_) * this->height_, 0);
  this->changed(0, 0, this->width_, this->height_);
}

void AndroidDisplay::dump_config() { LOG_DISPLAY("", "Android window", this); }

void AndroidDisplay::loop() {
  // SDL's shell pauses and resumes its sound, and ends the app, through its events. Touches come to
  // android_touchscreen.cpp without it.
  SDL_Event event;
  while (SDL_PollEvent(&event)) {
    if (event.type == SDL_QUIT)
      exit(0);
  }
  // What LVGL drew was shown when it finished (host_glass); here, what had no window then.
  this->show();
}

void AndroidDisplay::changed(int x, int y, int w, int h) {
  const int right = std::min(x + w, this->width_), bottom = std::min(y + h, this->height_);
  x = std::max(x, 0);
  y = std::max(y, 0);
  if (x >= right || y >= bottom)
    return;
  if (this->left_ >= this->right_) {
    this->left_ = x;
    this->top_ = y;
    this->right_ = right;
    this->bottom_ = bottom;
    return;
  }
  this->left_ = std::min(this->left_, x);
  this->top_ = std::min(this->top_, y);
  this->right_ = std::max(this->right_, right);
  this->bottom_ = std::max(this->bottom_, bottom);
}

void AndroidDisplay::show() {
  std::lock_guard<std::mutex> guard(window_lock);
  if (window == nullptr)
    return;
  if (window_new) {
    if (ANativeWindow_setBuffersGeometry(window, this->width_, this->height_, WINDOW_FORMAT_RGB_565) != 0)
      ESP_LOGW(TAG, "Android refused a window of %d x %d", this->width_, this->height_);
    this->changed(0, 0, this->width_, this->height_);
  }
  if (this->left_ >= this->right_)
    return;
  // Android widens the area when the buffer it gives lacks more than that.
  ARect area{this->left_, this->top_, this->right_, this->bottom_};
  ANativeWindow_Buffer buffer;
  if (ANativeWindow_lock(window, &buffer, &area) != 0)
    return;  // a window on its way out; the area stays for the next one
  if (window_new)
    ESP_LOGI(TAG, "window: %d x %d, format %d, stride %d", (int) buffer.width, (int) buffer.height, (int) buffer.format,
             (int) buffer.stride);
  window_new = false;
  const int left = std::max<int>(area.left, 0), top = std::max<int>(area.top, 0);
  const int right = std::min({static_cast<int>(area.right), this->width_, static_cast<int>(buffer.width)});
  const int bottom = std::min({static_cast<int>(area.bottom), this->height_, static_cast<int>(buffer.height)});
  const int size = bytes_per_pixel(buffer.format);
  if (size == 0) {
    ESP_LOGE(TAG, "Android gave a window of format %d, which this cannot write", (int) buffer.format);
  } else if (left < right) {
    auto *bits = static_cast<uint8_t *>(buffer.bits);
    for (int y = top; y < bottom; ++y) {
      write_row(bits + (static_cast<size_t>(y) * buffer.stride + left) * size, size,
                &this->picture_[static_cast<size_t>(y) * this->width_ + left], right - left);
    }
  }
  ANativeWindow_unlockAndPost(window);
  this->left_ = this->right_ = 0;
}

void AndroidDisplay::draw_pixels_internal(int x_start, int y_start, int w, int h, const uint8_t *ptr,
                                          display::ColorBitness bitness, bool big_endian, int x_offset, int y_offset,
                                          int x_pad) {
  if (this->rotation_ != display::DISPLAY_ROTATION_0_DEGREES || bitness != display::COLOR_BITNESS_565 || big_endian ||
      x_start < 0 || y_start < 0 || x_start + w > this->width_ || y_start + h > this->height_) {
    Display::draw_pixels_internal(x_start, y_start, w, h, ptr, bitness, big_endian, x_offset, y_offset, x_pad);
    return;
  }
  const size_t stride = static_cast<size_t>(x_offset + w + x_pad) * 2;
  const uint8_t *from = ptr + y_offset * stride + static_cast<size_t>(x_offset) * 2;
  for (int y = y_start; y < y_start + h; ++y, from += stride)
    std::memcpy(&this->picture_[static_cast<size_t>(y) * this->width_ + x_start], from, static_cast<size_t>(w) * 2);
  this->changed(x_start, y_start, w, h);
}

void AndroidDisplay::draw_pixel_at(int x, int y, Color color) {
  if (this->is_point_clipped(x, y))
    return;
  switch (this->rotation_) {
    case display::DISPLAY_ROTATION_90_DEGREES:
      std::swap(x, y);
      x = this->width_ - x - 1;
      break;
    case display::DISPLAY_ROTATION_180_DEGREES:
      x = this->width_ - x - 1;
      y = this->height_ - y - 1;
      break;
    case display::DISPLAY_ROTATION_270_DEGREES:
      std::swap(x, y);
      y = this->height_ - y - 1;
      break;
    default:
      break;
  }
  if (x < 0 || y < 0 || x >= this->width_ || y >= this->height_)
    return;
  this->picture_[static_cast<size_t>(y) * this->width_ + x] = display::ColorUtil::color_to_565(color);
  this->changed(x, y, 1, 1);
}

}  // namespace esphome::android_display

// ScreenSurface: a window to draw in, or null when Android takes it back. Once this returned, the old one is not touched.
extern "C" JNIEXPORT void JNICALL Java_dev_tessera_screen_ScreenSurface_setSurface(
    JNIEnv *env, jclass, jobject surface, jint width, jint height, jint dpi) {
  using namespace esphome::android_display;
  std::lock_guard<std::mutex> guard(window_lock);
  if (window != nullptr)
    ANativeWindow_release(window);
  window = surface != nullptr ? ANativeWindow_fromSurface(env, surface) : nullptr;
  window_new = window != nullptr;
  if (window_new && width > 0 && height > 0) {
    viewport = {width, height};
    viewport_dpi = dpi;
  }
}

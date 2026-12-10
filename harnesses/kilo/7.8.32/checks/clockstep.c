// clockstep: an LD_PRELOAD shim that lets the static check step a process's wall clock back, as an NTP or VM time
// sync does (the Kilo CLI 7.8.32 entry, NOTES.md gap 16). The realtime clocks (clock_gettime CLOCK_REALTIME and
// CLOCK_REALTIME_COARSE, gettimeofday, time) read an offset in milliseconds from the first 8 bytes (int64, native
// byte order) of the file named by CLOCKSTEP_FILE, mapped shared; kit_stub.py writes it at a scripted moment. The
// monotonic clocks are untouched, so timers and timeouts run as before. Without CLOCKSTEP_FILE it changes nothing.
//
//   gcc -O2 -shared -fPIC -o clockstep.so clockstep.c -ldl
#define _GNU_SOURCE
#pragma GCC diagnostic ignored "-Wnonnull-compare" // gettimeofday(NULL, …) is legal; glibc marks it nonnull
#include <dlfcn.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

static volatile int64_t *offset_ms;
static int (*real_clock_gettime)(clockid_t, struct timespec *);
static int (*real_gettimeofday)(struct timeval *, void *);

__attribute__((constructor)) static void init(void) {
  real_clock_gettime = dlsym(RTLD_NEXT, "clock_gettime");
  real_gettimeofday = dlsym(RTLD_NEXT, "gettimeofday");
  const char *path = getenv("CLOCKSTEP_FILE");
  if (!path) return;
  int fd = open(path, O_RDONLY);
  if (fd < 0) return;
  void *p = mmap(NULL, 8, PROT_READ, MAP_SHARED, fd, 0);
  close(fd);
  if (p != MAP_FAILED) offset_ms = p;
}

static int64_t off(void) { return offset_ms ? *offset_ms : 0; }

static void shift(struct timespec *ts, int64_t ms) {
  int64_t ns = (int64_t)ts->tv_nsec + (ms % 1000) * 1000000;
  ts->tv_sec += ms / 1000;
  if (ns < 0) { ns += 1000000000; ts->tv_sec -= 1; }
  if (ns >= 1000000000) { ns -= 1000000000; ts->tv_sec += 1; }
  ts->tv_nsec = ns;
}

int clock_gettime(clockid_t id, struct timespec *ts) {
  int r = real_clock_gettime(id, ts);
  if (r == 0 && (id == CLOCK_REALTIME || id == CLOCK_REALTIME_COARSE)) shift(ts, off());
  return r;
}

int gettimeofday(struct timeval *tv, void *tz) {
  int r = real_gettimeofday(tv, tz);
  if (r == 0 && (uintptr_t)tv != 0) {
    struct timespec ts = { tv->tv_sec, tv->tv_usec * 1000 };
    shift(&ts, off());
    tv->tv_sec = ts.tv_sec;
    tv->tv_usec = ts.tv_nsec / 1000;
  }
  return r;
}

time_t time(time_t *t) {
  struct timespec ts;
  clock_gettime(CLOCK_REALTIME, &ts);
  if (t) *t = ts.tv_sec;
  return ts.tv_sec;
}

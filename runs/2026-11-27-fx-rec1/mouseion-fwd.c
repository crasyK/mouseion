/*
 * mouseion-fwd: a byte-for-byte TCP relay for Mouseion's fx 0.0.16 recording run (the user's decision 6/11, 2026-11-26).
 *
 * fx 0.0.16 accepts a plain-http base URL only on loopback (configured_provider.zig validate_url: InsecureBaseUrl), so
 * the wrapper starts this relay inside the trial container on 127.0.0.1:8788 and points fx at
 * http://127.0.0.1:8788/r/<trial>/v1. Every connection is relayed to the recording proxy (192.0.2.1:8788) as raw
 * TCP: no HTTP parsing, no buffering policy, no header or body edits. The proxy receives exactly the bytes fx wrote,
 * including fx's own `host: 127.0.0.1:8788` header (fx writes the host of its base URL); only the TCP peer is this
 * relay instead of fx. Half-closes are passed on (shutdown(SHUT_WR)), so a client that hangs up early still looks like
 * a hang-up to the proxy.
 *
 *     mouseion-fwd [--pidfile FILE] [--log FILE] LISTEN_IPV4:PORT TARGET_IPV4:PORT
 *
 * With --pidfile it binds and listens first, then detaches and writes the daemon's pid: when the command returns 0 the
 * port accepts connections. The log (optional) gets one line per connection with byte counts only, never content.
 * IPv4 literals only (no name resolution). Built static: `gcc -O2 -static -o mouseion-fwd mouseion-fwd.c`.
 * Public domain / CC0 (Mouseion).
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

static int log_fd = -1;

static void logline(const char *fmt, ...) {
  if (log_fd < 0) return;
  char buf[512];
  struct timeval tv;
  gettimeofday(&tv, NULL);
  struct tm tm;
  gmtime_r(&tv.tv_sec, &tm);
  int n = (int)strftime(buf, sizeof buf, "%Y-%m-%dT%H:%M:%S", &tm);
  n += snprintf(buf + n, sizeof buf - n, ".%03ldZ [%d] ", (long)(tv.tv_usec / 1000), (int)getpid());
  va_list ap;
  va_start(ap, fmt);
  n += vsnprintf(buf + n, sizeof buf - n, fmt, ap);
  va_end(ap);
  if (n > (int)sizeof buf - 2) n = (int)sizeof buf - 2;
  buf[n++] = '\n';
  ssize_t w = write(log_fd, buf, (size_t)n);  /* O_APPEND: one write per line */
  (void)w;
}

static int parse_addr(const char *spec, struct sockaddr_in *out) {
  char host[64];
  const char *colon = strrchr(spec, ':');
  if (!colon || colon == spec || (size_t)(colon - spec) >= sizeof host) return -1;
  memcpy(host, spec, (size_t)(colon - spec));
  host[colon - spec] = 0;
  char *end;
  long port = strtol(colon + 1, &end, 10);
  if (*end || port <= 0 || port > 65535) return -1;
  memset(out, 0, sizeof *out);
  out->sin_family = AF_INET;
  out->sin_port = htons((unsigned short)port);
  return inet_pton(AF_INET, host, &out->sin_addr) == 1 ? 0 : -1;
}

static void nodelay(int fd) {
  int one = 1;
  setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
}

/* Relay until both directions are closed. Returns 0 on a clean end. */
static int relay(int a, int b, unsigned long long *up, unsigned long long *down, const char **why) {
  char buf[65536];
  int open_ab = 1, open_ba = 1; /* a->b (client to proxy), b->a */
  *why = "closed";
  while (open_ab || open_ba) {
    struct pollfd p[2];
    int n = 0, ia = -1, ib = -1;
    if (open_ab) { p[n].fd = a; p[n].events = POLLIN; p[n].revents = 0; ia = n++; }
    if (open_ba) { p[n].fd = b; p[n].events = POLLIN; p[n].revents = 0; ib = n++; }
    if (poll(p, (nfds_t)n, -1) < 0) {
      if (errno == EINTR) continue;
      *why = "poll error";
      return -1;
    }
    for (int k = 0; k < 2; k++) {
      int idx = k == 0 ? ia : ib;
      if (idx < 0 || !(p[idx].revents & (POLLIN | POLLHUP | POLLERR))) continue;
      int src = k == 0 ? a : b, dst = k == 0 ? b : a;
      ssize_t r = read(src, buf, sizeof buf);
      if (r < 0 && (errno == EINTR || errno == EAGAIN)) continue;
      if (r <= 0) {
        if (r < 0) *why = k == 0 ? "client reset" : "proxy reset";
        shutdown(dst, SHUT_WR);
        if (k == 0) open_ab = 0; else open_ba = 0;
        if (r < 0) { open_ab = open_ba = 0; }
        continue;
      }
      ssize_t off = 0;
      while (off < r) {
        ssize_t w = write(dst, buf + off, (size_t)(r - off));
        if (w < 0) {
          if (errno == EINTR) continue;
          *why = k == 0 ? "proxy write error" : "client write error";
          return -1;
        }
        off += w;
      }
      if (k == 0) *up += (unsigned long long)r; else *down += (unsigned long long)r;
    }
  }
  return 0;
}

int main(int argc, char **argv) {
  const char *pidfile = NULL, *logfile = NULL;
  int i = 1;
  for (; i < argc && strncmp(argv[i], "--", 2) == 0; i++) {
    if (!strcmp(argv[i], "--pidfile") && i + 1 < argc) pidfile = argv[++i];
    else if (!strcmp(argv[i], "--log") && i + 1 < argc) logfile = argv[++i];
    else { fprintf(stderr, "unknown option %s\n", argv[i]); return 2; }
  }
  struct sockaddr_in listen_addr, target;
  if (argc - i != 2 || parse_addr(argv[i], &listen_addr) || parse_addr(argv[i + 1], &target)) {
    fprintf(stderr, "usage: mouseion-fwd [--pidfile FILE] [--log FILE] LISTEN_IPV4:PORT TARGET_IPV4:PORT\n");
    return 2;
  }
  if (logfile) {
    log_fd = open(logfile, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
    if (log_fd < 0) { perror("log"); return 1; }
  }
  int ls = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
  int one = 1;
  setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  if (ls < 0 || bind(ls, (struct sockaddr *)&listen_addr, sizeof listen_addr) || listen(ls, 128)) {
    perror("listen");
    return 1;
  }
  signal(SIGCHLD, SIG_IGN); /* connection children are reaped automatically */
  signal(SIGPIPE, SIG_IGN);
  if (pidfile) {
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid > 0) {
      FILE *f = fopen(pidfile, "w");
      if (!f) { perror("pidfile"); kill(pid, SIGTERM); return 1; }
      fprintf(f, "%d\n", (int)pid);
      fclose(f);
      return 0;
    }
    setsid();
    int dn = open("/dev/null", O_RDWR);
    if (dn >= 0) { dup2(dn, 0); dup2(dn, 1); dup2(dn, 2); if (dn > 2) close(dn); }
  }
  logline("listening on %s, relaying to %s", argv[i], argv[i + 1]);
  unsigned long n = 0;
  for (;;) {
    struct sockaddr_in peer;
    socklen_t pl = sizeof peer;
    int c = accept4(ls, (struct sockaddr *)&peer, &pl, SOCK_CLOEXEC);
    if (c < 0) {
      if (errno == EINTR || errno == ECONNABORTED) continue;
      logline("accept failed: %s", strerror(errno));
      sleep(1);
      continue;
    }
    n++;
    pid_t pid = fork();
    if (pid < 0) { close(c); continue; }
    if (pid > 0) { close(c); continue; }
    close(ls);
    nodelay(c);
    int u = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (u < 0 || connect(u, (struct sockaddr *)&target, sizeof target)) {
      logline("connection %lu: connect to proxy failed: %s", n, strerror(errno));
      close(c);
      _exit(1);
    }
    nodelay(u);
    unsigned long long up = 0, down = 0;
    const char *why;
    struct timeval t0, t1;
    gettimeofday(&t0, NULL);
    relay(c, u, &up, &down, &why);
    gettimeofday(&t1, NULL);
    logline("connection %lu: %llu bytes to the proxy, %llu bytes back, %.3f s, %s", n, up, down,
            (double)(t1.tv_sec - t0.tv_sec) + (double)(t1.tv_usec - t0.tv_usec) / 1e6, why);
    close(c);
    close(u);
    _exit(0);
  }
}

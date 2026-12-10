// netjail2 (round 8): run a command with every network connect/send refused except to listed loopback ports.
// usage: netjail2 LOGFILE PORTS cmd args...   (PORTS: comma-separated, e.g. 47901; "-" for none)
// seccomp user notification on connect/sendto/sendmsg/sendmmsg; io_uring disabled.
// Changes against round 3's netjail: loopback is allowed only to PORTS, so port 53 is refused at connect():
// no socket can ever be connected to a DNS server, so DNS can't leave by write()/writev()/send() on a connected
// socket either (the old jail allowed connect to 127.0.0.53:53 and trapped only sendto/sendmsg/sendmmsg).
// sendto/sendmsg with an address to port 53 are parsed (name logged) and refused; every sendmmsg entry is checked.
// AF_UNIX is allowed except systemd-resolved, nscd and D-Bus sockets (resolver paths outside DNS). Every connect
// and refusal is logged.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>
#include <poll.h>

static FILE *logf_;
static int allowed_ports[64]; static int nallowed;
static int port_ok(int p) { if (p == 53) return 0; for (int i = 0; i < nallowed; i++) if (allowed_ports[i] == p) return 1; return 0; }
#define LOG(...) do { fprintf(logf_, __VA_ARGS__); fflush(logf_); } while (0)

static int readmem(pid_t pid, uint64_t addr, void *buf, size_t len) {
  char p[64]; snprintf(p, sizeof p, "/proc/%d/mem", pid);
  int fd = open(p, O_RDONLY); if (fd < 0) return -1;
  ssize_t n = pread(fd, buf, len, (off_t)addr); close(fd);
  return n == (ssize_t)len ? 0 : -1;
}

// returns 1 allow, 0 deny; port out
static int addr_ok(struct sockaddr_storage *ss, socklen_t len, int *port, char *desc, size_t dl) {
  *port = -1;
  if (len < sizeof(sa_family_t)) { snprintf(desc, dl, "short"); return 0; }
  int fam = ss->ss_family;
  if (fam == AF_UNIX) { const char *p = ((struct sockaddr_un*)ss)->sun_path;
    snprintf(desc, dl, "unix:%s", p[0] ? p : "(abstract)");
    if (!strncmp(p, "/run/systemd/resolve", 20) || !strncmp(p, "/run/dbus", 9) || !strncmp(p, "/var/run/dbus", 13) ||
        !strncmp(p, "/run/nscd", 9) || !strncmp(p, "/var/run/nscd", 13)) return 0;
    return 1; }
  if (fam == AF_UNSPEC) { snprintf(desc, dl, "unspec"); return 1; }
  if (fam == AF_INET) {
    struct sockaddr_in *a = (void*)ss; char b[64]; inet_ntop(AF_INET, &a->sin_addr, b, sizeof b);
    *port = ntohs(a->sin_port); snprintf(desc, dl, "%s:%d", b, *port);
    return (ntohl(a->sin_addr.s_addr) >> 24) == 127 && port_ok(*port);
  }
  if (fam == AF_INET6) {
    struct sockaddr_in6 *a = (void*)ss; char b[80]; inet_ntop(AF_INET6, &a->sin6_addr, b, sizeof b);
    *port = ntohs(a->sin6_port); snprintf(desc, dl, "[%s]:%d", b, *port);
    if (IN6_IS_ADDR_LOOPBACK(&a->sin6_addr)) return port_ok(*port);
    if (IN6_IS_ADDR_V4MAPPED(&a->sin6_addr) && a->sin6_addr.s6_addr[12] == 127) return port_ok(*port);
    return 0;
  }
  if (fam == AF_NETLINK) { snprintf(desc, dl, "netlink"); return 1; }
  snprintf(desc, dl, "family%d", fam); return 0;
}

static void dns_name(const unsigned char *b, size_t n, char *out, size_t ol) {
  size_t i = 12, o = 0; out[0] = 0;
  while (i < n && b[i] && o + 64 < ol) { int l = b[i++]; if (i + l > n) break;
    if (o) { out[o++] = '.'; } memcpy(out + o, b + i, l); o += l; i += l; }
  out[o] = 0;
}

// (tgid, fd) -> port, small table
struct ent { pid_t tgid; int fd; int port; };
static struct ent tab[4096]; static int ntab;
static pid_t tgid_of(pid_t tid) {
  char p[64], line[256]; snprintf(p, sizeof p, "/proc/%d/status", tid);
  FILE *f = fopen(p, "r"); if (!f) return tid; pid_t t = tid;
  while (fgets(line, sizeof line, f)) if (!strncmp(line, "Tgid:", 5)) { t = atoi(line + 5); break; }
  fclose(f); return t;
}
static void tab_set(pid_t tg, int fd, int port) {
  for (int i = 0; i < ntab; i++) if (tab[i].tgid == tg && tab[i].fd == fd) { tab[i].port = port; return; }
  if (ntab < 4096) tab[ntab++] = (struct ent){tg, fd, port};
}
static int tab_get(pid_t tg, int fd) {
  for (int i = 0; i < ntab; i++) if (tab[i].tgid == tg && tab[i].fd == fd) return tab[i].port;
  return -2;
}

int main(int argc, char **argv) {
  if (argc < 4) { fprintf(stderr, "usage: netjail2 LOGFILE PORTS cmd args...\n"); return 2; }
  logf_ = fopen(argv[1], "a"); if (!logf_) { perror("log"); return 2; }
  if (strcmp(argv[2], "-")) { char *s = strdup(argv[2]), *t; for (t = strtok(s, ","); t && nallowed < 64; t = strtok(NULL, ",")) allowed_ports[nallowed++] = atoi(t); }
  argv++; argc--;
  int pipefd[2], gofd[2]; pipe(pipefd); pipe(gofd);
  pid_t child = fork();
  if (child == 0) {
    close(pipefd[0]); close(gofd[1]);
    struct sock_filter f[] = {
      BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch)),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 1, 0),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS),
      BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
      BPF_JUMP(BPF_JMP | BPF_JGE | BPF_K, 0x40000000, 7, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_connect, 5, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_sendto, 4, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_sendmsg, 3, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_sendmmsg, 2, 0),
      BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_io_uring_setup, 2, 0),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_USER_NOTIF),
      BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | ENOSYS),
    };
    struct sock_fprog prog = { sizeof f / sizeof f[0], f };
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) _exit(91);
    int lfd = syscall(__NR_seccomp, SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_NEW_LISTENER, &prog);
    if (lfd < 0) _exit(92);
    write(pipefd[1], &lfd, sizeof lfd); char c; read(gofd[0], &c, 1);
    close(lfd); close(pipefd[1]); close(gofd[0]);
    execvp(argv[2], argv + 2); _exit(93);
  }
  close(pipefd[1]); close(gofd[0]);
  int clfd; if (read(pipefd[0], &clfd, sizeof clfd) != sizeof clfd) { LOG("netjail: child setup failed\n"); return 3; }
  int pidfd = syscall(SYS_pidfd_open, child, 0);
  int lfd = syscall(SYS_pidfd_getfd, pidfd, clfd, 0);
  if (lfd < 0) { perror("pidfd_getfd"); kill(child, SIGKILL); return 3; }
  write(gofd[1], "g", 1); close(gofd[1]);
  struct seccomp_notif_sizes sz; syscall(__NR_seccomp, SECCOMP_GET_NOTIF_SIZES, 0, &sz);
  struct seccomp_notif *req = calloc(1, sz.seccomp_notif);
  struct seccomp_notif_resp *resp = calloc(1, sz.seccomp_notif_resp);
  int status = 0;
  for (;;) {
    struct pollfd pf = { lfd, POLLIN, 0 };
    int pr = poll(&pf, 1, 200);
    pid_t w = waitpid(child, &status, WNOHANG);
    if (w == child) break;
    if (pr <= 0 || !(pf.revents & POLLIN)) continue;
    memset(req, 0, sz.seccomp_notif);
    if (ioctl(lfd, SECCOMP_IOCTL_NOTIF_RECV, req) < 0) continue;
    memset(resp, 0, sz.seccomp_notif_resp);
    resp->id = req->id;
    int allow = 0; char desc[256] = "?"; int port = -1;
    pid_t tid = req->pid; pid_t tg = tgid_of(tid);
    int nr = req->data.nr; uint64_t *a = (uint64_t*)req->data.args;
    struct sockaddr_storage ss; memset(&ss, 0, sizeof ss);
    if (nr == __NR_connect) {
      socklen_t l = a[2] > sizeof ss ? sizeof ss : a[2];
      if (readmem(tid, a[1], &ss, l) == 0) allow = addr_ok(&ss, l, &port, desc, sizeof desc);
      if (allow) { tab_set(tg, (int)a[0], port); if (ss.ss_family != AF_NETLINK) LOG("netjail: connect pid %d to %s (allowed)\n", tid, desc); }
      else LOG("netjail: REFUSED connect pid %d to %s%s\n", tid, desc, port == 53 ? " (DNS)" : "");
    } else {
      uint64_t name = 0; socklen_t nl = 0; uint64_t buf = 0; size_t blen = 0;
      if (nr == __NR_sendto) { name = a[4]; nl = a[5]; buf = a[1]; blen = a[2]; }
      else if (nr == __NR_sendmsg) { struct msghdr mh; if (readmem(tid, a[1], &mh, sizeof mh) == 0) { name = (uint64_t)mh.msg_name; nl = mh.msg_namelen;
          if (mh.msg_iovlen) { struct iovec iv; if (readmem(tid, (uint64_t)mh.msg_iov, &iv, sizeof iv) == 0) { buf = (uint64_t)iv.iov_base; blen = iv.iov_len; } } } }
      else if (nr == __NR_sendmmsg) { unsigned vlen = (unsigned)a[2]; if (vlen > 64) vlen = 64; int bad = 0;
          for (unsigned k = 0; k < vlen; k++) { struct mmsghdr mm; if (readmem(tid, a[1] + k * sizeof mm, &mm, sizeof mm)) break;
            if (mm.msg_hdr.msg_name && mm.msg_hdr.msg_namelen) { struct sockaddr_storage s2; int p2; char d2[256];
              socklen_t l2 = mm.msg_hdr.msg_namelen > sizeof s2 ? sizeof s2 : mm.msg_hdr.msg_namelen; memset(&s2, 0, sizeof s2);
              if (readmem(tid, (uint64_t)mm.msg_hdr.msg_name, &s2, l2) || !addr_ok(&s2, l2, &p2, d2, sizeof d2)) bad = 1; }
            if (k == 0) { name = (uint64_t)mm.msg_hdr.msg_name; nl = mm.msg_hdr.msg_namelen;
              if (mm.msg_hdr.msg_iovlen) { struct iovec iv; if (readmem(tid, (uint64_t)mm.msg_hdr.msg_iov, &iv, sizeof iv) == 0) { buf = (uint64_t)iv.iov_base; blen = iv.iov_len; } } } }
          if (bad) { name = 0; nl = 0; port = -1; snprintf(desc, sizeof desc, "sendmmsg entry to a refused address"); } }
      if (nr == __NR_sendmmsg && !name && !strcmp(desc, "sendmmsg entry to a refused address")) { allow = 0; }
      else if (name && nl) {
        socklen_t l = nl > sizeof ss ? sizeof ss : nl;
        if (readmem(tid, name, &ss, l) == 0) allow = addr_ok(&ss, l, &port, desc, sizeof desc);
      } else if (nr == __NR_io_uring_setup) { allow = 0; snprintf(desc, sizeof desc, "io_uring_setup"); }
      else { port = tab_get(tg, (int)a[0]); allow = 1; snprintf(desc, sizeof desc, "connected fd %d (port %d)", (int)a[0], port); }
      if (port == 53) {
        unsigned char q[512] = {0}; char host[300] = "";
        size_t ql = blen > sizeof q ? sizeof q : blen;
        if (buf && ql > 12 && readmem(tid, buf, q, ql) == 0) dns_name(q, ql, host, sizeof host);
        LOG("netjail: REFUSED dns query for '%s' (%s)\n", host, desc); allow = 0;
      } else if (!allow) LOG("netjail: REFUSED send pid %d to %s\n", tid, desc);
    }
    if (ioctl(lfd, SECCOMP_IOCTL_NOTIF_ID_VALID, &req->id) < 0) continue;
    if (allow) { resp->flags = SECCOMP_USER_NOTIF_FLAG_CONTINUE; }
    else { resp->error = -ENETUNREACH; }
    ioctl(lfd, SECCOMP_IOCTL_NOTIF_SEND, resp);
  }
  LOG("netjail: child exited status 0x%x\n", status);
  return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}

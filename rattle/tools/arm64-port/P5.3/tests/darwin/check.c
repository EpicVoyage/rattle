// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// Prints, as NAME VALUE lines, the SDK's value of each Darwin constant and layout that P5.3's sys/macos/*.rt
// and os/darwin/process.rt declare; check.py compares them with the .rt files.
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stddef.h>
#include <stdio.h>
#include <sys/event.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>
#include <stdio.h>

#define P(name) printf("%s %lld\n", #name, (long long)(name))
#define Q(label, value) printf("%s %lld\n", label, (long long)(value))

int main(void) {
    P(AF_UNSPEC); P(AF_UNIX); P(AF_INET); P(AF_INET6); P(SOMAXCONN);
    Q("SOCKADDR_IN_BYTES", sizeof(struct sockaddr_in)); Q("SOCKADDR_IN6_BYTES", sizeof(struct sockaddr_in6));
    Q("SOCKADDR_UN_PATH", sizeof(((struct sockaddr_un *)0)->sun_path));
    Q("SOCKADDR_STORAGE_BYTES", sizeof(struct sockaddr_storage));
    P(F_SETFD); P(F_GETFL); P(F_SETFL); P(FD_CLOEXEC); P(F_DUPFD_CLOEXEC); P(F_FULLFSYNC);
    P(MSG_OOB); P(MSG_PEEK); P(MSG_DONTROUTE); P(MSG_EOR); P(MSG_TRUNC); P(MSG_WAITALL); P(MSG_DONTWAIT); P(MSG_NOSIGNAL);
    P(SOL_SOCKET); P(SO_REUSEADDR); P(SO_BROADCAST); P(SO_SNDTIMEO); P(SO_RCVTIMEO); P(SO_ERROR);
    P(IPPROTO_IP); P(IP_TTL); P(IP_MULTICAST_TTL); P(IP_MULTICAST_LOOP); P(IP_ADD_MEMBERSHIP); P(IP_DROP_MEMBERSHIP);
    P(IPPROTO_TCP); P(TCP_NODELAY); P(IPPROTO_IPV6); P(IPV6_MULTICAST_LOOP); P(IPV6_JOIN_GROUP); P(IPV6_LEAVE_GROUP);
    Q("POLLFD_BYTES", sizeof(struct pollfd)); P(POLLIN); P(POLLOUT);
    P(SIG_BLOCK); P(EVFILT_SIGNAL); P(EV_ADD);
    Q("EVENT_BYTES", sizeof(struct kevent)); Q("EVENT_DATA_AT", offsetof(struct kevent, data));
    Q("SIGSET_BYTES", sizeof(sigset_t));
    P(SIGHUP); P(SIGINT); P(SIGQUIT); P(SIGUSR1); P(SIGUSR2); P(SIGTERM); P(SIGWINCH); P(SIGCHLD); P(SIGPIPE); P(SIGKILL);
    P(AT_REMOVEDIR); P(AT_SYMLINK_FOLLOW); P(AT_SYMLINK_NOFOLLOW); P(SEEK_HOLE); P(SEEK_DATA); P(SEEK_END); P(F_GETFD); P(UTIME_NOW); P(UTIME_OMIT);
    P(RENAME_SWAP); P(RENAME_EXCL); P(IOV_MAX); Q("TERMIOS_BYTES", sizeof(struct termios)); Q("PATH_MAX", PATH_MAX);
    Q("IOVEC_BYTES", sizeof(struct iovec));
    P(O_RDONLY); P(O_WRONLY); P(WNOHANG);
    P(POSIX_SPAWN_SETSIGDEF); P(POSIX_SPAWN_SETSIGMASK); P(POSIX_SPAWN_CLOEXEC_DEFAULT);
    Q("POSIX_SPAWN_FILE_ACTIONS_BYTES", sizeof(posix_spawn_file_actions_t)); Q("POSIX_SPAWNATTR_BYTES", sizeof(posix_spawnattr_t));
    return 0;
}

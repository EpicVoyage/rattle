// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// Prints the SDK's value of each constant that std/src/sys/darwin.rt declares, and the layout of the
// structs it declares, for check-darwin.sh to compare with that file.
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdio.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define P(x) printf("%s %ld\n", #x, (long)(x))
#define O(name, t, f) printf("%s %zu\n", name, offsetof(struct t, f))

int main(void) {
  P(EINTR); P(EAGAIN); P(EFAULT); P(ELAST);
  P(CLOCK_REALTIME); P(CLOCK_MONOTONIC); P(CLOCK_UPTIME_RAW);
  P(O_RDWR); P(O_ACCMODE); P(O_NONBLOCK); P(O_APPEND); P(O_ASYNC); P(O_SYNC); P(O_NOFOLLOW); P(O_CREAT);
  P(O_TRUNC); P(O_EXCL); P(O_NOCTTY); P(O_DIRECTORY); P(O_SYMLINK); P(O_DSYNC); P(O_CLOEXEC);
  P(AT_FDCWD); P(AT_SYMLINK_NOFOLLOW); P(F_GETFD); P(F_NOCACHE); P(SEEK_SET); P(SEEK_CUR);
  O("DIRENT_SEEKOFF", dirent, d_seekoff); O("DIRENT_RECLEN", dirent, d_reclen);
  O("DIRENT_NAMLEN", dirent, d_namlen); O("DIRENT_TYPE", dirent, d_type); O("DIRENT_NAME", dirent, d_name);
  // The struct layouts, as darwin.rt's field order gives them under repr(C).
  printf("layout timespec sizeof %zu seconds %zu nanoseconds %zu\n", sizeof(struct timespec),
         offsetof(struct timespec, tv_sec), offsetof(struct timespec, tv_nsec));
  printf("layout stat sizeof %zu device %zu mode %zu links %zu inode %zu owner %zu group %zu special %zu "
         "accessed %zu modified %zu changed %zu born %zu size %zu blocks %zu block_size %zu flags %zu "
         "generation %zu spare %zu more_spare %zu\n",
         sizeof(struct stat), offsetof(struct stat, st_dev), offsetof(struct stat, st_mode),
         offsetof(struct stat, st_nlink), offsetof(struct stat, st_ino), offsetof(struct stat, st_uid),
         offsetof(struct stat, st_gid), offsetof(struct stat, st_rdev), offsetof(struct stat, st_atimespec),
         offsetof(struct stat, st_mtimespec), offsetof(struct stat, st_ctimespec),
         offsetof(struct stat, st_birthtimespec), offsetof(struct stat, st_size), offsetof(struct stat, st_blocks),
         offsetof(struct stat, st_blksize), offsetof(struct stat, st_flags), offsetof(struct stat, st_gen),
         offsetof(struct stat, st_lspare), offsetof(struct stat, st_qspare));
  return 0;
}

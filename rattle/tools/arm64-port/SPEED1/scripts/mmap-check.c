/* mmap-check.c: raw.rs's map() and madvise() calls with Linux's numbers and with Darwin's, on this Mac. */
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
static void try_map(const char *what, int flags) {
  void *p = mmap(0, 1 << 24, 3, flags, -1, 0);
  printf("mmap flags 0x%04x (%s): %s\n", flags, what, p == MAP_FAILED ? strerror(errno) : "ok");
  if (p == MAP_FAILED) return;
  memset(p, 1, 1 << 24);
  int a = madvise((char *)p + (1 << 23), 1 << 23, 14);
  printf("  madvise 14 (Linux MADV_HUGEPAGE): %s\n", a ? strerror(errno) : "ok");
  a = madvise((char *)p + (1 << 23), 1 << 23, MADV_FREE);
  printf("  madvise %d (MADV_FREE): %s\n", MADV_FREE, a ? strerror(errno) : "ok");
  munmap(p, 1 << 24);
}
int main(void) {
  printf("Darwin: MAP_PRIVATE|MAP_ANON|MAP_NORESERVE = 0x%04x, MADV_DONTNEED %d, MADV_FREE %d\n",
         MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, MADV_DONTNEED, MADV_FREE);
  try_map("Linux's MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE", 0x4022);
  try_map("Darwin's MAP_PRIVATE|MAP_ANON|MAP_NORESERVE", MAP_PRIVATE | MAP_ANON | MAP_NORESERVE);
  return 0;
}

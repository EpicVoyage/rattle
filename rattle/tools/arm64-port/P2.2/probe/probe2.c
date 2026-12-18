#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>
#include <errno.h>
extern ssize_t __getdirentries64(int, void *, size_t, off_t *);
int main(int argc, char **argv) {
    int fd = open(argv[1], O_RDONLY | O_DIRECTORY);
    static char b[4096];
    off_t base;
    for (int i = 0; i < 4; i++) {
        off_t at = lseek(fd, 0, SEEK_CUR);
        ssize_t r = __getdirentries64(fd, b, 64, &base);
        printf("64-byte read at %lld -> %zd (errno %d)\n", (long long)at, r, r < 0 ? errno : 0);
    }
    ssize_t r = __getdirentries64(fd, b, 4096, &base);
    printf("then 4096 -> %zd\n", r);
}

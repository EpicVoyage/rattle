#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
extern ssize_t __getdirentries64(int, void *, size_t, off_t *);
int main(int argc, char **argv) {
    printf("sizeof(struct dirent)=%zu\n", sizeof(struct dirent));
    size_t sizes[] = {16, 64, 128, 256, 512, 1023, 1024, 1047, 1048, 1052, 1100, 2048};
    for (int i = 0; i < 12; i++) {
        int fd = open(argv[1], O_RDONLY | O_DIRECTORY);
        static char b[4096];
        off_t base = 0;
        ssize_t r = __getdirentries64(fd, b, sizes[i], &base);
        int e = errno;
        off_t pos = lseek(fd, 0, SEEK_CUR);
        ssize_t r2 = __getdirentries64(fd, b, 4096, &base);
        printf("size %4zu -> %zd (errno %d), pos after %lld, next 4096 read -> %zd\n", sizes[i], r, r < 0 ? e : 0, (long long)pos, r2);
        close(fd);
    }
}

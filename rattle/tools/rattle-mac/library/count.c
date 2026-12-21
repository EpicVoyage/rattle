// SPDX-License-Identifier: Apache-2.0
// Count ASCII spaces in one command-line argument with the kit fixture.
#include "rattle.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

extern size_t kit_count(const uint8_t *, size_t, uint8_t);

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: count 'some text'\n");
        return 2;
    }
    int status = rattle_library_init();
    if (status) {
        fprintf(stderr, "Rattle initialization failed (%d)\n", status);
        return 1;
    }
    const uint8_t *text = (const uint8_t *)argv[1];
    printf("%zu\n", kit_count(text, strlen(argv[1]), ' '));
    return 0;
}

// SPDX-License-Identifier: Apache-2.0
#include "rattle.h"
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <pthread.h>

typedef struct { uint32_t a; uint64_t b; } Pair;
extern uint64_t kit_spawn_sum(uint64_t);
extern size_t kit_argument_count(void);
extern Pair kit_pair(uint32_t);
extern Pair kit_swap(Pair);
extern size_t kit_fill(uint8_t *, size_t, uint8_t);
extern size_t kit_count(const uint8_t *, size_t, uint8_t);

static void *test(void *unused) {
    assert(!rattle_library_init());
    assert(kit_argument_count() == 1);
    assert(kit_spawn_sum(10) == 45);
    Pair p = kit_pair(10000000);
    assert(p.a == 10000000 && p.b == 10000000000ULL);
    assert(kit_swap(p).b == p.a);
    uint8_t data[6] = {0};
    assert(kit_fill(data + 1, 4, 42) == 4);
    assert(!data[0] && !data[5] && kit_count(data, 6, 42) == 4);
    return NULL;
}

int main(void) {
    pthread_t t;
    assert(!pthread_create(&t, NULL, test, NULL));
    test(NULL);
    assert(!pthread_join(t, NULL));
    assert(!rattle_library_init());
}

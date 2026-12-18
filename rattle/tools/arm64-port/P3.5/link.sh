#!/bin/bash
# Links linked.o with the far segments at fixed addresses: __TEXT at 0x110000000, code 120 MiB
# below and above, data 3.875 GiB below and above.
set -e
cd "$(dirname "$0")"
clang -arch arm64 -static -nostdlib -Wl,-e,_main linked.o -o linked \
 -Wl,-pagezero_size,0x4000 \
 -Wl,-segment_order,__PAGEZERO:__DLO:__FARLO:__TEXT:__DATA_CONST:__DATA:__FARHI:__DHI:__LINKEDIT \
 -Wl,-segaddr,__DLO,0x18000000 -Wl,-segaddr,__FARLO,0x108800000 \
 -Wl,-segaddr,__TEXT,0x110000000 \
 -Wl,-segaddr,__FARHI,0x117800000 -Wl,-segaddr,__DHI,0x208000000 \
 -Wl,-segprot,__FARHI,rx,rx -Wl,-segprot,__FARLO,rx,rx -Wl,-no_fixup_chains

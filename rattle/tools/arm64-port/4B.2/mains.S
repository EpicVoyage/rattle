        .text
        .globl _ret42
_ret42:
        movz x6, #42
        ret
        .globl _hello
_hello:
        stp x29, x30, [sp, #-16]!
        mov x29, sp
        movz x0, #1
        adrp x1, _msg@PAGE
        add x1, x1, _msg@PAGEOFF
        movz x2, #22
        bl _write_routine
        sub x6, x6, #22
        add x6, x6, #42
        ldp x29, x30, [sp], #16
        ret
        .globl _mapper
_mapper:
        stp x29, x30, [sp, #-16]!
        mov x29, sp
        movz x0, #0x4000
        bl _map_routine
        movz w9, #42
        add x10, x6, #3, lsl #12
        strb w9, [x10, #4095]
        ldrb w6, [x10, #4095]
        ldp x29, x30, [sp], #16
        ret

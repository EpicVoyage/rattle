# Darwin call encoding

Run ./check.sh on Apple Silicon with the mounts described in M7-branches,
Python 3.10+, Apple command line tools and the adjacent M7-writes directory.

AnTT checks RattleMiniA64.Runtime.assembled on calls_linux followed immediately
by settings_literal. For any 16-bit number, the result is seven exact words
and one zero placeholder with a WordLow relocation to Settings at byte 28.
The first word loads x6. The remaining words locate Settings, load the table
at offset 64 and call entry zero through x16. Missing the literal or exceeding
the immediate field fails assembly in this layout.

compare.py assembles the same sequence with clang for every call number in
shim.h and both immediate endpoints. It checks the instruction bytes and the
placeholder. The relocation is checked in AnTT. A real routine places more
instructions between BLR and its literal. This test layout is for encoding
only and must never be executed. Register preservation, the linker and the
behavior of the C shim require separate checks.

The full system_call routine is checked separately for every mask from 0 to
63 and every 16-bit call number. Lib.antt includes three representative masks.
masks.py generates the remaining 61 proof obligations in a temporary project.
The model expects one MOV Wn,Wn per selected argument, in increasing order,
followed by the frame save, call, result move to x6, frame restore and RET.
The relocation moves by four bytes per selected argument. The full proof run
checks 69 declarations including definitions. The Apple assembler comparison
above covers the shorter layout only.

// Prints the shim's Darwin -> Linux errno map for every Darwin errno, 1..ELAST.
#include <errno.h>
#include <stdio.h>
int rattle_linux_errno(int);
int main(void) { for (int e = 1; e <= ELAST; e++) printf("%d %d\n", e, rattle_linux_errno(e)); return 0; }

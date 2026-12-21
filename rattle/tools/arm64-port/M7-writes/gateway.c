// SPDX-License-Identifier: Apache-2.0
extern int original_site(int);
extern int compact_site(int);

int main(void) {
    if (original_site(0) != 33) return 1;
    if (original_site(1) != 11) return 2;
    if (compact_site(0) != 22) return 3;
    if (compact_site(1) != 33) return 4;
    return 0;
}

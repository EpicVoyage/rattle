// SPDX-License-Identifier: Apache-2.0
#pragma once
#ifdef __cplusplus
extern "C" {
#endif
// Call before any Rattle export. Zero means ready. Failure is permanent.
int rattle_library_init(void);
#ifdef __cplusplus
}
#endif

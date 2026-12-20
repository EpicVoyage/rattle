// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// Aggregates of floats (HFAs) that C returns in v registers, and takes in them.

typedef struct { float x, y; } F2;
typedef struct { float x, y, z; } F3;
typedef struct { float x, y, z, w; } F4;
typedef struct { double x, y; } D2;
typedef struct { double x, y, z; } D3;

F2 make_f2(float x, float y) { return (F2){x, y}; }
F3 make_f3(float x, float y, float z) { return (F3){x, y, z}; }
F4 make_f4(float x, float y, float z, float w) { return (F4){x, y, z, w}; }
D2 make_d2(double x, double y) { return (D2){x, y}; }
D3 make_d3(double x, double y, double z) { return (D3){x, y, z}; }
F2 add_f2(F2 a, F2 b) { return (F2){a.x + b.x, a.y + b.y}; }
float sum_f2(F2 p) { return p.x + 10 * p.y; }
float sum_f3(F3 p) { return p.x + 10 * p.y + 100 * p.z; }
float sum_f4(F4 p) { return p.x + 10 * p.y + 100 * p.z + 1000 * p.w; }

// Through a pointer to a Rattle function: Rattle's `extern "C" fn` returns an aggregate to C.
F3 call_back(F3 (*make)(float, float, float)) { return make(1, 2, 3); }

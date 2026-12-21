// SPDX-License-Identifier: Apache-2.0
include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

fn main() {
    // Deliberately omit unsafe. A wrapper for an unproved export must reject this.
    kit::kit_count(&[1, 2], 1);
}

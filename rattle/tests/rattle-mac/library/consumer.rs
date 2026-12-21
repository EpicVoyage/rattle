// SPDX-License-Identifier: Apache-2.0
include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

fn main() {
    // Safety: kit exports have no extra preconditions for these inputs.
    // The buffer is live and exclusively borrowed throughout the write.
    unsafe {
        assert_eq!(kit::kit_argument_count(), 1);
        assert_eq!(kit::kit_spawn_sum(10), 45);
        let p = kit::kit_pair(10_000_000);
        assert_eq!((p.a, p.b), (10_000_000, 10_000_000_000));
        assert_eq!(kit::kit_swap(p).b, 10_000_000);
        let mut data = [0; 6];
        assert_eq!(kit::kit_fill(&mut data[1..5], 42), 4);
        assert_eq!(data, [0, 42, 42, 42, 42, 0]);
        assert_eq!(kit::kit_count(&data, 42), 4);
    }
}

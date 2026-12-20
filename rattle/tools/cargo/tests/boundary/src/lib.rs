//! A safe Rust layer over the unproved `kit` crate, the way a user would write one by hand.

include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

/// Owns a Rattle `Counter`; frees it on drop.
pub struct Counter(*mut kit::Counter);

impl Counter {
    pub fn new() -> Counter {
        Counter(unsafe { kit::kit_counter_new() })
    }
    pub fn push(&mut self, value: u64) -> usize {
        unsafe { kit::kit_counter_push(&mut *self.0, value) }
    }
    pub fn sum(&self) -> u64 {
        unsafe { kit::kit_counter_sum(&*self.0) }
    }
}

impl Default for Counter {
    fn default() -> Self {
        Counter::new()
    }
}

impl Drop for Counter {
    fn drop(&mut self) {
        unsafe { kit::kit_counter_free(self.0) }
    }
}

/// Bytes that Rattle allocated, copied into a Rust `Vec` and given back to Rattle to free.
pub fn rattle_bytes(len: usize, first: u8) -> Vec<u8> {
    unsafe {
        let bytes = kit::kit_bytes_new(len, first);
        let mut out = vec![0u8; kit::kit_bytes_len(&*bytes)];
        let copied = kit::kit_bytes_copy(&*bytes, &mut out);
        kit::kit_bytes_free(bytes);
        assert_eq!(copied, out.len());
        out
    }
}

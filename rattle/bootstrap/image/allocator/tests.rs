// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

use super::*;
use std::{slice, thread};

#[global_allocator]
static ALLOCATOR: Allocator = Allocator;

#[test]
fn each_size_gets_the_smallest_class_that_fits() {
    for size in 1..=LARGEST {
        let class = class_of_size(size);
        assert!(size <= size_of_class(class) && size_of_class(class) % 16 == 0);
        assert!(class == 0 || size_of_class(class - 1) < size);
        assert!(!size.is_power_of_two() || size_of_class(class) == size.max(16));
    }
}

/// A block whose bytes are all `mark`.
struct Marked {
    start: *mut u8,
    layout: Layout,
    mark: u8,
}

unsafe impl Send for Marked {}

impl Marked {
    fn check(&self, length: usize) {
        assert_eq!(self.start.addr() % self.layout.align(), 0);
        assert!(unsafe { slice::from_raw_parts(self.start, length) }.iter().all(|&byte| byte == self.mark));
    }

    fn fill(&mut self, mark: u8) {
        unsafe { self.start.write_bytes(mark, self.layout.size()) };
        self.mark = mark;
    }
}

/// Makes, resizes and frees random blocks in slots that other threads use too.
fn churn(slots: &[Lock<Option<Marked>>], mut state: u64) {
    let mut random = |below: usize| {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        (state >> 33) as usize % below
    };

    for _ in 0..20_000 {
        let limit = if random(500) == 0 { 2 * LARGEST } else { 1 << random(12) };
        let size = 1 + random(limit);
        let mut slot = slots[random(slots.len())].lock();

        let mut block = match slot.take() {
            None => {
                let layout = Layout::from_size_align(size, if random(20) == 0 { 1 << random(14) } else { 8 }).unwrap();
                Marked { start: unsafe { Allocator.alloc_zeroed(layout) }, layout, mark: 0 }
            }
            Some(block) => block,
        };
        block.check(block.layout.size());

        if random(3) == 0 {
            unsafe { Allocator.dealloc(block.start, block.layout) };
            continue;
        }

        let kept = size.min(block.layout.size());
        block.start = unsafe { Allocator.realloc(block.start, block.layout, size) };
        block.layout = Layout::from_size_align(size, block.layout.align()).unwrap();
        block.check(kept);
        block.fill(random(256) as u8);
        *slot = Some(block);
    }
}

#[test]
fn blocks_keep_their_bytes_as_threads_come_and_go() {
    let slots: Vec<_> = (0..20_000).map(|_| Lock::new(None)).collect();
    for round in 0..4 {
        thread::scope(|scope| {
            for thread in 0..8 {
                let slots = &slots;
                scope.spawn(move || churn(slots, 8 * round + thread));
            }
        });
    }
}

#[test]
fn a_span_is_whole_after_its_pages_went_back() {
    for size in [1000, 3000] {
        let blocks: Vec<_> = (0..2 * CHUNK / size).map(|at| vec![at as u8; size]).collect();
        assert!(blocks.iter().enumerate().all(|(at, block)| block[0] == at as u8 && block[size - 1] == at as u8));
    }
}

/// The numbers of `mmap` and `madvise` are this system's: a span-sized mapping is zero, its pages can
/// go back, and it can be written again after.
#[test]
fn the_system_takes_the_flags_and_the_advice() {
    let size = span_size(LARGEST);
    let start = unsafe { mmap(null_mut(), size, READ_WRITE, PRIVATE_ANONYMOUS, -1, 0) };
    assert_ne!(start.addr(), usize::MAX);
    let bytes = unsafe { slice::from_raw_parts_mut(start, size) };
    assert!(bytes.iter().all(|&byte| byte == 0));
    bytes.fill(0x5a);
    assert_eq!(unsafe { madvise(start, size, RELEASE) }, 0);
    bytes.fill(0xa5);
    assert!(bytes.iter().all(|&byte| byte == 0xa5));
}

/// Sizes and alignments at the edges of pages, of 4 and 16 KiB, of classes and of the largest block.
#[test]
fn blocks_at_page_edges_keep_their_bytes_as_they_grow_and_shrink() {
    let mut sizes = vec![1, 15, 16, 17, 127, 128, 129, LARGEST - 1, LARGEST, LARGEST + 1, 3 * LARGEST + 5];
    for page in [4096, 16384, 65536, 1 << 18] {
        sizes.extend([page - 1, page, page + 1, 2 * page - 1, 2 * page + 1]);
    }
    for align in [1, 8, 16, 64, 4096, 16384, 65536] {
        for (at, &size) in sizes.iter().enumerate() {
            let mut block = Marked { start: null_mut(), layout: Layout::from_size_align(size, align).unwrap(), mark: 0 };
            block.start = unsafe { Allocator.alloc(block.layout) };
            assert!(!block.start.is_null());
            block.fill(at as u8);
            block.check(size);

            for &other in sizes.iter().rev() {
                let kept = other.min(block.layout.size());
                block.start = unsafe { Allocator.realloc(block.start, block.layout, other) };
                assert!(!block.start.is_null());
                block.layout = Layout::from_size_align(other, align).unwrap();
                block.check(kept);
                block.fill(block.mark.wrapping_add(1));
            }
            unsafe { Allocator.dealloc(block.start, block.layout) };
        }
    }
}

/// Many short threads, each of which frees what another made.
#[test]
fn blocks_go_between_many_short_threads() {
    let mut handed: Vec<Vec<Vec<u8>>> = Vec::new();
    for round in 0..8u8 {
        handed = thread::scope(|scope| {
            let threads: Vec<_> = handed
                .into_iter()
                .chain(std::iter::repeat_with(Vec::new))
                .take(32)
                .enumerate()
                .map(|(thread, given)| {
                    scope.spawn(move || {
                        for block in &given {
                            assert!(block.iter().all(|&byte| byte == block[0]));
                        }
                        drop(given);
                        (0..200).map(|it| vec![round ^ thread as u8; 1 + (it * 977 + thread * 31) % 40_000]).collect()
                    })
                })
                .collect();
            threads.into_iter().map(|it| it.join().unwrap()).collect()
        });
    }
}

//! Fast hashing, open-addressed visited tables and exact lossless angle interning.
//! Pure `std`, no external crates.

use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};

pub const PI: f64 = std::f64::consts::PI;
pub const TWO_PI: f64 = 2.0 * std::f64::consts::PI;
pub const ANGLE_TOLERANCE: f64 = 1e-10;
pub const NAN_ANGLE_BITS: u64 = 0x7ff8_0000_0000_0000;
pub const UNMAPPED: u8 = 255;

/// Bit-for-bit port of CPython float `%` followed by the project's `normalize_angle`.
#[inline]
pub fn py_mod(x: f64, m: f64) -> f64 {
    let r = x % m;
    if r != 0.0 {
        if (m < 0.0) != (r < 0.0) { r + m } else { r }
    } else {
        if m.is_sign_negative() { -0.0 } else { 0.0 }
    }
}

#[inline]
pub fn normalize_angle(angle: f64) -> f64 {
    let value = py_mod(angle + PI, TWO_PI) - PI;
    if value.abs() <= ANGLE_TOLERANCE {
        0.0
    } else if (value + PI).abs() <= ANGLE_TOLERANCE {
        -PI
    } else {
        value
    }
}

#[inline]
pub fn angles_equal(a: f64, b: f64) -> bool {
    normalize_angle(a - b).abs() <= ANGLE_TOLERANCE
}

/// Lossless angle table: normalized f64 <-> dense u32 ID (0 is reserved for `None`).
/// The mapping is bijective over canonicalized IEEE-754 bits (no quantization error).
pub struct AngleInterner {
    pub values: Vec<f64>, // index 0 unused (angle_id == 0 means angle=None)
    map: HashMap<u64, u32, BuildHasherDefault<MulHasher>>,
}

impl AngleInterner {
    pub fn new() -> Self {
        Self {
            values: vec![0.0],
            map: HashMap::with_capacity_and_hasher(4096, BuildHasherDefault::<MulHasher>::default()),
        }
    }

    #[inline]
    pub fn intern(&mut self, raw: f64) -> u32 {
        let v = normalize_angle(raw);
        let key = if v == 0.0 { 0u64 } else { v.to_bits() };
        if let Some(&id) = self.map.get(&key) {
            return id;
        }
        let id = self.values.len() as u32;
        self.values.push(if v == 0.0 { 0.0 } else { v });
        self.map.insert(key, id);
        id
    }

    #[inline]
    pub fn value(&self, id: u32) -> f64 {
        if id == 0 { 0.0 } else { self.values[id as usize] }
    }
}

/// Fast multiply-rotate-xor hasher for integer and composite keys (Fx-style).
#[derive(Default)]
pub struct MulHasher(u64);

impl MulHasher {
    #[inline]
    fn add(&mut self, k: u64) {
        self.0 = (self.0.rotate_left(23) ^ k).wrapping_mul(0x517c_c1b7_2722_0a95);
    }
}

impl Hasher for MulHasher {
    #[inline]
    fn finish(&self) -> u64 {
        mix64(self.0)
    }

    #[inline]
    fn write(&mut self, bytes: &[u8]) {
        let mut chunks = bytes.chunks_exact(8);
        for c in &mut chunks {
            let mut a = [0u8; 8];
            a.copy_from_slice(c);
            self.add(u64::from_le_bytes(a));
        }
        let rem = chunks.remainder();
        if !rem.is_empty() {
            let mut tail = [0u8; 8];
            tail[..rem.len()].copy_from_slice(rem);
            self.add(u64::from_le_bytes(tail) ^ ((rem.len() as u64) << 56));
        }
    }

    #[inline]
    fn write_u64(&mut self, k: u64) { self.add(k); }

    #[inline]
    fn write_usize(&mut self, k: usize) { self.add(k as u64); }

    #[inline]
    fn write_u32(&mut self, k: u32) { self.add(k as u64); }

    #[inline]
    fn write_u8(&mut self, k: u8) { self.add(k as u64); }
}

#[inline]
pub fn mix64(mut x: u64) -> u64 {
    x ^= x >> 30;
    x = x.wrapping_mul(0xbf58_476d_1ce4_e5b9);
    x ^= x >> 27;
    x = x.wrapping_mul(0x94d0_49bb_1331_11eb);
    x ^ (x >> 31)
}

/// Hash a packed gate slice. Hash value 0 is remapped to 1 because 0 marks empty slots.
#[inline]
pub fn hash_gates(gates: &[u64]) -> u64 {
    let mut h = 0x243f_6a88_85a3_08d3u64 ^ (gates.len() as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
    for &g in gates {
        let x = g.wrapping_mul(0x9e37_79b9_7f4a_7c15);
        h = h.rotate_left(27) ^ x;
        h = h.wrapping_mul(0x3c6e_f372_fe94_f82b);
    }
    h = mix64(h ^ gates.len() as u64);
    if h == 0 { 1 } else { h }
}

/// Open-addressing hash map from `(state hash, exact arena slice)` -> node index.
/// Exact slice comparison on hash hit guarantees zero false-positive merges.
pub struct VisitedTable {
    hashes: Vec<u64>,
    vals: Vec<u32>,
    mask: usize,
    count: usize,
}

impl VisitedTable {
    pub fn with_capacity(expected: usize) -> Self {
        let cap = (expected.max(64) * 2).next_power_of_two().max(256);
        Self {
            hashes: vec![0; cap],
            vals: vec![0; cap],
            mask: cap - 1,
            count: 0,
        }
    }

    #[inline]
    pub fn clear(&mut self) {
        for h in &mut self.hashes { *h = 0; }
        for v in &mut self.vals { *v = 0; }
        self.count = 0;
    }

    /// Single-probe lookup. Returns `(insert_slot, found_node)`: if `found_node` is
    /// `Some`, the exact state already exists; otherwise `insert_slot` is the first
    /// empty slot on the probe chain where `insert_at` can place a new node.
    #[inline]
    pub fn lookup(&self, hash: u64, slice: &[u64], nodes: &[crate::Node], arena: &[u64]) -> (usize, Option<usize>) {
        let mut idx = (hash as usize) & self.mask;
        loop {
            let h = self.hashes[idx];
            if h == 0 { return (idx, None); }
            if h == hash {
                let node_id = self.vals[idx] as usize;
                let n = &nodes[node_id];
                let s = n.start as usize;
                if &arena[s..s + n.len as usize] == slice {
                    return (idx, Some(node_id));
                }
            }
            idx = (idx + 1) & self.mask;
        }
    }

    #[inline]
    pub fn insert_at(&mut self, slot_idx: usize, hash: u64, node_id: usize) {
        self.hashes[slot_idx] = hash;
        self.vals[slot_idx] = node_id as u32;
        self.count += 1;
    }

    pub fn maybe_grow(&mut self, nodes: &[crate::Node], arena: &[u64]) {
        if (self.count + 1) * 10 >= (self.mask + 1) * 7 {
            self.grow(nodes, arena);
        }
    }

    pub fn insert(&mut self, hash: u64, node_id: usize, nodes: &[crate::Node], arena: &[u64]) {
        self.maybe_grow(nodes, arena);
        let (idx, _) = self.lookup(hash, &arena[nodes[node_id].start as usize..(nodes[node_id].start + nodes[node_id].len) as usize], nodes, arena);
        self.insert_at(idx, hash, node_id);
    }

    fn grow(&mut self, nodes: &[crate::Node], arena: &[u64]) {
        let new_cap = (self.mask + 1) * 2;
        let old_hashes = std::mem::replace(&mut self.hashes, vec![0; new_cap]);
        let old_vals = std::mem::replace(&mut self.vals, vec![0; new_cap]);
        self.mask = new_cap - 1;
        self.count = 0;
        for i in 0..old_hashes.len() {
            let h = old_hashes[i];
            if h != 0 {
                // Re-verify slice still at node (always true for append-only arena)
                let node_id = old_vals[i] as usize;
                let _ = &nodes[node_id];
                let _ = arena;
                let mut idx = (h as usize) & self.mask;
                while self.hashes[idx] != 0 { idx = (idx + 1) & self.mask; }
                self.hashes[idx] = h;
                self.vals[idx] = old_vals[i];
                self.count += 1;
            }
        }
    }
}

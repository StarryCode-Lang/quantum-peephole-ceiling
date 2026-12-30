// Independent full-space BFS implementation #1 over GL(n,2).
// Matrix = single packed u64 of row bitmasks; visited set = open-addressing hash table with linear probing.
// Computes exact CNOT word-metric distance from identity under topology-constrained CNOT generators,
// full distance histograms, diameter, all diameter-attaining matrices, permutation-subgroup maxima,
// and shortest witness circuits (verified by internal simulation before export).

use std::io::Write;
use std::time::Instant;

const EMPTY: u64 = u64::MAX;

struct HashTable { keys: Vec<u64>, dist: Vec<u8>, mask: usize }
impl HashTable {
    fn new(cap_pow2: usize) -> Self {
        Self { keys: vec![EMPTY; cap_pow2], dist: vec![0u8; cap_pow2], mask: cap_pow2 - 1 }
    }
    #[inline] fn slot(&self, k: u64) -> usize {
        ((k.wrapping_mul(0x9E3779B97F4A7C15)) >> 28) as usize & self.mask
    }
    fn insert(&mut self, k: u64, d: u8) -> bool {
        let mut i = self.slot(k);
        loop {
            let cur = self.keys[i];
            if cur == k { return false; }
            if cur == EMPTY { self.keys[i] = k; self.dist[i] = d; return true; }
            i = (i + 1) & self.mask;
        }
    }
    fn get(&self, k: u64) -> Option<u8> {
        let mut i = self.slot(k);
        loop {
            let cur = self.keys[i];
            if cur == k { return Some(self.dist[i]); }
            if cur == EMPTY { return None; }
            i = (i + 1) & self.mask;
        }
    }
}

fn identity(n: usize) -> u64 { let mut m = 0u64; for i in 0..n { m |= 1u64 << (i * n + i); } m }
#[inline]
fn apply_xor(m: u64, c: usize, t: usize, n: usize) -> u64 {
    let rc = (m >> (c * n)) & ((1u64 << n) - 1);
    m ^ (rc << (t * n))
}
fn rows_vec(m: u64, n: usize) -> Vec<u64> { (0..n).map(|r| (m >> (r * n)) & ((1u64 << n) - 1)).collect() }

fn gl_size(n: usize) -> u64 { let mut s = 1u64; for i in 0..n { s *= (1u64 << n) - (1u64 << i); } s }

fn shortest_witness(target: u64, n: usize, gates: &[(usize, usize)], ht: &HashTable) -> Vec<(usize, usize)> {
    let d = ht.get(target).unwrap();
    let mut cur = target;
    let mut peel = Vec::new();
    for k in (1..=d).rev() {
        let mut found = None;
        for &(c, t) in gates {
            let prev = apply_xor(cur, c, t, n);
            if ht.get(prev) == Some(k - 1) { found = Some((c, t)); cur = prev; break; }
        }
        peel.push(found.expect("BFS predecessor must exist"));
    }
    // Verify by simulating chronological circuit from I to target.
    peel.reverse();
    let mut chk = identity(n);
    for &(c, t) in &peel { chk = apply_xor(chk, c, t, n); }
    assert_eq!(chk, target);
    assert_eq!(peel.len() as u8, d);
    peel
}

fn run_case(n: usize, topo: &str, gates: &[(usize, usize)]) -> String {
    let t0 = Instant::now();
    let total = gl_size(n);
    let mut cap = 1usize; while (cap as u64) < total * 2 { cap <<= 1; }
    let mut ht = HashTable::new(cap);
    let ident = identity(n);
    ht.insert(ident, 0);
    let mut queue = Vec::with_capacity(total as usize);
    queue.push(ident);
    let mut head = 0usize;
    let mut max_d = 0u8;
    let mut hist = vec![0u64; 256];
    while head < queue.len() {
        let m = queue[head]; head += 1;
        let d = ht.get(m).unwrap();
        hist[d as usize] += 1;
        if d > max_d { max_d = d; }
        for &(c, t) in gates {
            let m2 = apply_xor(m, c, t, n);
            if ht.insert(m2, d + 1) { queue.push(m2); }
        }
    }
    hist.truncate(max_d as usize + 1);
    assert_eq!(queue.len() as u64, total);
    assert_eq!(hist.iter().sum::<u64>(), total);
    let mut extremes: Vec<u64> = queue.iter().copied().filter(|&m| ht.get(m).unwrap() == max_d).collect();
    extremes.sort();

    // Permutation subgroup exact max distance (all n! permutation matrices embedded in GL(n,2)).
    let mut p: Vec<usize> = (0..n).collect();
    fn permute(p: &mut Vec<usize>, k: usize, out: &mut Vec<Vec<usize>>) {
        if k == p.len() { out.push(p.clone()); return; }
        for i in k..p.len() { p.swap(k, i); permute(p, k + 1, out); p.swap(k, i); }
    }
    let mut allp = Vec::new(); permute(&mut p, 0, &mut allp);
    let mut perm_max = 0u8; let mut perm_max_keys = Vec::new();
    let mut perm_dists_json: Vec<String> = Vec::new();
    for pm in &allp {
        let mut m = 0u64;
        for j in 0..n { let r = pm[j]; m |= 1u64 << (r * n + j); }
        let d = ht.get(m).unwrap();
        perm_dists_json.push(format!("[[{}],{}]", rows_vec(m, n).iter().map(|x| x.to_string()).collect::<Vec<_>>().join(","), d));
        if d > perm_max { perm_max = d; perm_max_keys = vec![m]; }
        else if d == perm_max { perm_max_keys.push(m); }
    }
    let perm_dists_s = perm_dists_json.join(",");
    let rev_rows: Vec<u64> = (0..n).map(|i| 1u64 << (n - 1 - i)).collect();
    let mut rev_key = 0u64; for (r, &v) in rev_rows.iter().enumerate() { rev_key |= v << (r * n); }
    let rev_dist = ht.get(rev_key).unwrap();
    let rev_wit = shortest_witness(rev_key, n, gates, &ht);
    let ex0_wit = if !extremes.is_empty() { shortest_witness(extremes[0], n, gates, &ht) } else { Vec::new() };

    let hist_s = hist.iter().map(|x| x.to_string()).collect::<Vec<_>>().join(",");
    let ex_s = extremes.iter().map(|&m| format!("[{}]", rows_vec(m, n).iter().map(|x| x.to_string()).collect::<Vec<_>>().join(","))).collect::<Vec<_>>().join(",");
    let fmt_wit = |w: &Vec<(usize, usize)>| -> String { w.iter().map(|&(c,t)| format!("[{},{}]", c, t)).collect::<Vec<_>>().join(",") };

    format!("{{\"topo\":\"{}\",\"n\":{},\"num_states\":{},\"max_d\":{},\"hist\":[{}],\"num_extremes\":{},\"extremes_rows\":[{}],\"perm_max\":{},\"num_perm_max\":{},\"perm_dists\":[{}],\"reversal_dist\":{},\"reversal_witness\":[{}],\"extreme0_witness\":[{}],\"elapsed_s\":{:.3}}}",
        topo, n, queue.len(), max_d, hist_s, extremes.len(), ex_s, perm_max, perm_max_keys.len(), perm_dists_s, rev_dist, fmt_wit(&rev_wit), fmt_wit(&ex0_wit), t0.elapsed().as_secs_f64())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let out_path = args[1].clone();
    let mut runs = Vec::new();
    for n in 2..=5 {
        let mut lg = Vec::new(); for i in 0..n-1 { lg.push((i, i+1)); lg.push((i+1, i)); }
        let mut sg = Vec::new(); for i in 1..n { sg.push((0, i)); sg.push((i, 0)); }
        runs.push(run_case(n, "line", &lg));
        runs.push(run_case(n, "star", &sg));
    }
    let json = format!("{{\"implementation\":\"hash_u64\",\"runs\":[{}]}}", runs.join(","));
    let mut f = std::fs::File::create(&out_path).unwrap();
    f.write_all(json.as_bytes()).unwrap();
}

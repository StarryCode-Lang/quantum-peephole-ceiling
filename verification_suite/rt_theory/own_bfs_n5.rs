// Independent red-team BFS over GL(n,2) (own implementation by rt-theory).
// Open-addressing table with exact u64 keys, explicit local shortest-path certificate:
// (1) |visited| == |GL(n,2)| = prod_{i=0}^{n-1}(2^n - 2^i)
// (2) dist(I) == 0
// (3) for every visited m != I, all neighbors have dist >= dist(m)-1 (checked via hash lookup of m2)
//     and at least one neighbor has dist == dist(m)-1.
use std::fs::File;
use std::io::Write;
use std::time::Instant;

const EMPTY: u64 = u64::MAX;

fn pack(rows: &[u64]) -> u64 {
    let n = rows.len();
    let mut k = 0u64;
    for i in 0..n { k |= rows[i] << (n * i); }
    k
}
#[inline]
fn gate(m: u64, c: usize, t: usize, n: usize) -> u64 {
    m ^ (((m >> (c * n)) & ((1u64 << n) - 1)) << (t * n))
}
#[inline]
fn slot_for(k: u64, mask: usize) -> usize {
    let x = k.wrapping_mul(0x9E3779B97F4A7C15);
    ((x ^ (x >> 29)) >> 24) as usize & mask
}
struct HT {
    keys: Vec<u64>,
    dist: Vec<u8>,
    mask: usize,
}
impl HT {
    fn new(bits: usize) -> Self {
        let cap = 1usize << bits;
        Self { keys: vec![EMPTY; cap], dist: vec![0u8; cap], mask: cap - 1 }
    }
    #[inline]
    fn insert(&mut self, k: u64, d: u8) -> bool {
        let mut i = slot_for(k, self.mask);
        while self.keys[i] != EMPTY {
            if self.keys[i] == k { return false; }
            i = (i + 1) & self.mask;
        }
        self.keys[i] = k;
        self.dist[i] = d;
        true
    }
    #[inline]
    fn get(&self, k: u64) -> u8 {
        let mut i = slot_for(k, self.mask);
        while self.keys[i] != EMPTY {
            if self.keys[i] == k { return self.dist[i]; }
            i = (i + 1) & self.mask;
        }
        255
    }
}

fn run(n: usize, name: &str, gates: &[(usize, usize)], out: &mut File) {
    let t0 = Instant::now();
    let mut gl_order: u64 = 1;
    for i in 0..n { gl_order *= (1u64 << n) - (1u64 << i); }
    let mut ht = HT::new(25); // 33.55M slots, ~300MB
    let id: u64 = pack(&(0..n).map(|i| 1u64 << i).collect::<Vec<_>>());
    ht.insert(id, 0);
    let mut q = Vec::with_capacity(gl_order as usize);
    q.push(id);
    let mut head = 0usize;
    let mut hist = vec![0u64; 256];
    while head < q.len() {
        let m = q[head]; head += 1;
        let d = ht.get(m);
        hist[d as usize] += 1;
        for &(c, t) in gates {
            let m2 = gate(m, c, t, n);
            if ht.insert(m2, d + 1) { q.push(m2); }
        }
    }
    assert_eq!(q.len() as u64, gl_order);
    let max_d = q.iter().map(|&m| ht.get(m) as u64).max().unwrap();
    let mut cert_bad = 0u64;
    for &m in &q {
        let d = ht.get(m);
        let mut has_prev = d == 0;
        for &(c, t) in gates {
            let dn = ht.get(gate(m, c, t, n));
            assert!(dn < 255, "reachable neighbor not visited");
            if d > 0 {
                if dn < d - 1 { cert_bad += 1; }
                if dn == d - 1 { has_prev = true; }
            }
        }
        if !has_prev { cert_bad += 1; }
    }
    assert_eq!(cert_bad, 0);
    let mut extremes: Vec<u64> = q.iter().copied().filter(|&m| ht.get(m) as u64 == max_d).collect();
    extremes.sort();
    let rev_key = pack(&(0..n).map(|i| 1u64 << (n - 1 - i)).collect::<Vec<_>>());
    let rev_d = ht.get(rev_key);

    // All permutation matrices and their costs, grouped by cycle structure of (c0, leaf partition)
    fn perms(p: &mut Vec<usize>, k: usize, out: &mut Vec<Vec<usize>>) {
        if k == p.len() { out.push(p.clone()); return; }
        for i in k..p.len() { p.swap(k, i); perms(p, k + 1, out); p.swap(k, i); }
    }
    let mut base: Vec<usize> = (0..n).collect();
    let mut allp = Vec::new();
    perms(&mut base, 0, &mut allp);
    let mut perm_max = 0u8;
    let mut num_perm_max = 0usize;
    let mut orbit_groups = std::collections::BTreeMap::<String, std::collections::BTreeSet<u8>>::new();
    for pm in &allp {
        let mut rows = vec![0u64; n];
        for j in 0..n { rows[pm[j]] |= 1u64 << j; }
        let d = ht.get(pack(&rows));
        if d > perm_max { perm_max = d; num_perm_max = 1; } else if d == perm_max { num_perm_max += 1; }
        // (c0, sorted remaining cycle lengths)
        let mut vis = vec![false; n];
        let mut c0 = 0usize;
        let mut cur = 0usize;
        let mut lenc = 0usize;
        while !vis[cur] { vis[cur] = true; lenc += 1; cur = pm[cur]; }
        c0 = lenc;
        let mut rem = Vec::new();
        for s in 1..n {
            if !vis[s] {
                let mut l = 0; let mut c = s;
                while !vis[c] { vis[c] = true; l += 1; c = pm[c]; }
                rem.push(l);
            }
        }
        rem.sort_by(|a, b| b.cmp(a));
        let key = format!("{}:{:?}", c0, rem);
        orbit_groups.entry(key).or_default().insert(d);
    }
    let mut group_summary: Vec<String> = Vec::new();
    for (k, v) in &orbit_groups {
        group_summary.push(format!("\"{}\":{:?}", k, v.iter().map(|x| *x as u32).collect::<Vec<_>>()));
    }
    let fmt_rows = |m: u64| -> String {
        format!("[{}]", (0..n).map(|i| ((m >> (i * n)) & ((1u64 << n) - 1)).to_string()).collect::<Vec<_>>().join(","))
    };
    let json = format!(
        "{{\"topo\":\"{}\",\"n\":{},\"num_states\":{},\"gl_order\":{},\"max_d\":{},\"num_extremes\":{},\"extremes_rows\":[{}],\"reversal_dist\":{},\"perm_max\":{},\"num_perm_max\":{},\"local_cert_bad\":{},\"perm_class_costs_all_constant\":{},\"hist\":[{}],\"perm_groups\":{{{}}},\"elapsed_s\":{:.2}}}",
        name, n, q.len(), gl_order, max_d, extremes.len(),
        extremes.iter().map(|&m| fmt_rows(m)).collect::<Vec<_>>().join(","),
        rev_d, perm_max, num_perm_max, cert_bad,
        orbit_groups.values().all(|s| s.len() == 1),
        hist[..(max_d as usize + 1)].iter().map(|x| x.to_string()).collect::<Vec<_>>().join(","),
        group_summary.join(","),
        t0.elapsed().as_secs_f64()
    );
    writeln!(out, "{}", json).unwrap();
    out.flush().unwrap();
    println!("done {} n={} D={} states={} time={:.2}s", name, n, max_d, q.len(), t0.elapsed().as_secs_f64());
}

fn main() {
    let out_path = std::env::args().nth(1).unwrap();
    let mut out = File::create(out_path).unwrap();
    for n in [2usize, 3, 4, 5] {
        let mut lg = Vec::new();
        for i in 0..n - 1 { lg.push((i, i + 1)); lg.push((i + 1, i)); }
        run(n, "line", &lg, &mut out);
        let mut sg = Vec::new();
        for i in 1..n { sg.push((0, i)); sg.push((i, 0)); }
        run(n, "star", &sg, &mut out);
    }
}

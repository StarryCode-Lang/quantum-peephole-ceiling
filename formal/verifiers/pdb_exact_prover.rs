// Exact bounded-A* optimality prover for topology-constrained CNOT synthesis using
// column-projection pattern databases (PDBs).
//
// Mathematical specification (proved in formal/proofs/column_pdb_exactness.md):
// - Operators are n x n matrices over F_2 acting on column vectors x by y = M x.
//   Gate CX(c,t) maps state coordinates (x_c, x_t) -> (x_c, x_t ^ x_c), i.e. left-multiplies
//   the running operator M by L_{c,t} = I + e_{t,c}, which updates row t <- row t ^ row c.
// - For a column subset S (|S| = s), pi_S(M) extracts columns S of M. Equivariance:
//   pi_S(L_{c,t} M) = L_{c,t} pi_S(M).
// - Abstract BFS from pi_S(I) explores Omega_{n,s} = {U in F_2^{n x s}: rank(U) = s} with
//   exact size prod_{i=0}^{s-1}(2^n - 2^i), which we assert at runtime.
// - h_S(X) = d_S(pi_S(X)) is an admissible lower bound on the number of topology CNOTs
//   reducing X to I (and h_max = max_S h_S is admissible with h_max(I) = 0).
// - Bounded A* with best-g table, reopening on strictly smaller g, stale-pop discarding,
//   and pruning g+h > bound is EXACT: if it terminates with minimum heap key f > bound
//   (or empty heap) without popping target I, no topology CNOT circuit of length <= bound
//   reduces target to I. (All matrices X with true reduction cost m satisfy h_max(X) <= m,
//   so an A* frontier f > bound with all generated paths pruned only by admissible bounds
//   implies no path of length <= bound.)

use std::collections::BinaryHeap;
use std::cmp::Ordering;
use std::io::{BufRead, Write};
use std::time::{Instant, Duration};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Item { f: u32, g: u32, key: u64 }
impl Ord for Item {
    fn cmp(&self, o: &Self) -> Ordering {
        o.f.cmp(&self.f).then(o.g.cmp(&self.g)).then(o.key.cmp(&self.key))
    }
}
impl PartialOrd for Item { fn partial_cmp(&self, o: &Self) -> Option<Ordering> { Some(self.cmp(o)) } }

fn pack_rows(rows: &[u32], n: usize) -> u64 {
    let mut k = 0u64; for i in 0..n { k |= (rows[i] as u64) << (n * i); } k
}
#[inline]
fn apply_gate_key(key: u64, c: usize, t: usize, n: usize) -> u64 {
    key ^ (((key >> (n * c)) & ((1u64 << n) - 1)) << (n * t))
}
fn splitmix64(mut x: u64) -> u64 {
    x = x.wrapping_add(0x9e3779b97f4a7c15);
    x = (x ^ (x >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94d049bb133111eb);
    x ^ (x >> 31)
}
fn combinations(n: usize, s: usize) -> Vec<Vec<usize>> {
    let mut out = Vec::new();
    fn rec(start: usize, n: usize, s: usize, cur: &mut Vec<usize>, out: &mut Vec<Vec<usize>>) {
        if cur.len() == s { out.push(cur.clone()); return; }
        for i in start..n { cur.push(i); rec(i + 1, n, s, cur, out); cur.pop(); }
    }
    rec(0, n, s, &mut Vec::new(), &mut out);
    out
}

struct Pdb { s: usize, cols: [usize; 5], dist: Vec<u8> }
impl Pdb {
    #[inline]
    fn h(&self, full_key: u64, n: usize) -> u32 {
        let mut pk = 0u32;
        let rmask = (1u64 << n) - 1;
        for r in 0..n {
            let row = (full_key >> (n * r)) & rmask;
            let mut rp = 0u32;
            for j in 0..self.s { if (row >> self.cols[j]) & 1 == 1 { rp |= 1 << j; } }
            pk |= rp << (self.s * r);
        }
        self.dist[pk as usize] as u32
    }
}

fn build_pdb(n: usize, s: usize, cols: &[usize], id_key: u64, gates: &[(usize, usize)]) -> Pdb {
    let cap = 1usize << (n * s);
    let mask_s = (1u64 << s) - 1;
    let mut dist = vec![u8::MAX; cap];
    let mut start_u = 0u32;
    for r in 0..n {
        let row = (id_key >> (n * r)) & ((1u64 << n) - 1);
        let mut rp = 0u32;
        for j in 0..s { if (row >> cols[j]) & 1 == 1 { rp |= 1 << j; } }
        start_u |= rp << (s * r);
    }
    dist[start_u as usize] = 0;
    let mut queue = vec![start_u];
    let mut head = 0usize;
    while head < queue.len() {
        let u = queue[head] as usize; head += 1;
        let d = dist[u];
        for &(c, t) in gates {
            let next = (u as u64) ^ (((u as u64 >> (s * c)) & mask_s) << (s * t));
            let nu = next as usize;
            if dist[nu] == u8::MAX { dist[nu] = d + 1; queue.push(next as u32); }
        }
    }
    // Expected abstract state space cardinality prod_{i=0}^{s-1} (2^n - 2^i)
    let mut expected = 1usize;
    for i in 0..s { expected *= (1usize << n) - (1usize << i); }
    assert_eq!(queue.len(), expected, "abstract PDB state space size mismatch");
    let max_d = *dist.iter().filter(|&&d| d != u8::MAX).max().unwrap();
    println!("PDB s={} cols={:?} states={} expected={} max_d={}", s, &cols, queue.len(), expected, max_d);
    let mut c5 = [0usize; 5]; for j in 0..s { c5[j] = cols[j]; }
    Pdb { s, cols: c5, dist }
}

// Memory-bounded open-addressing best-g table (no parent pointers needed for UNSAT proofs).
struct Table { keys: Vec<u64>, gs: Vec<u8>, mask: usize, count: usize }
const EMPTY: u64 = u64::MAX;
impl Table {
    fn new(cap_pow2: usize) -> Self {
        Self { keys: vec![EMPTY; cap_pow2], gs: vec![255; cap_pow2], mask: cap_pow2 - 1, count: 0 }
    }
    #[inline] fn slot(&self, k: u64) -> usize { (splitmix64(k) >> 28) as usize & self.mask }
    fn find(&self, k: u64) -> usize {
        let mut i = self.slot(k);
        loop { if self.keys[i] == k || self.keys[i] == EMPTY { return i; } i = (i + 1) & self.mask; }
    }
    fn get_g(&self, k: u64) -> Option<u8> { let i = self.find(k); if self.keys[i] == k { Some(self.gs[i]) } else { None } }
    fn contains(&self, k: u64) -> bool { let i = self.find(k); self.keys[i] == k }
    fn at_load_cap(&self) -> bool { (self.count + 1) * 10 > (self.mask + 1) * 7 }
    // Returns true iff newly inserted or strictly improved (reopened). False if full (>62% load).
    fn put(&mut self, k: u64, g: u8) -> bool {
        let i = self.find(k);
        if self.keys[i] == k {
            if self.gs[i] <= g { return false; }
            self.gs[i] = g; return true;
        }
        if (self.count + 1) * 10 > (self.mask + 1) * 7 { return false; } // cap at 70% load (>5.8M states; above max_states budget)
        self.keys[i] = k; self.gs[i] = g; self.count += 1; true
    }
    fn checksums(&self) -> (String, String) {
        let mut cx = 0u64; let mut cs = 0u64;
        for i in 0..self.keys.len() {
            if self.keys[i] != EMPTY {
                let h = splitmix64(self.keys[i] ^ ((self.gs[i] as u64) << 48));
                cx ^= h; cs = cs.wrapping_add(h);
            }
        }
        (format!("{:016x}", cx), format!("{:016x}", cs))
    }
}

struct Solver { n: usize, gates: Vec<(usize, usize)>, pdbs: Vec<Pdb>, id_key: u64 }
impl Solver {
    fn h(&self, key: u64) -> u32 { self.pdbs.iter().map(|p| p.h(key, self.n)).max().unwrap_or(0) }

    // Reduces `target` to I using at most `bound` gates. Returns:
    // ("unsat_bound", count, exp, cx, cs, None) ONLY when exhaustive within budgets;
    // ("sat", ...) with verified witness if a circuit of length <= bound exists;
    // ("budget_exceeded", ...) if any memory/heap/time budget is hit.
    fn exact_bounded(&self, target: u64, bound: u32, max_states: usize, max_heap: usize, time_cap: Duration)
        -> (&'static str, usize, usize, String, String, Option<Vec<(usize, usize)>>) {
        let t0 = Instant::now();
        if target == self.id_key { return ("sat", 0, 0, "0".into(), "0".into(), Some(Vec::new())); }
        let mut seen = Table::new(1 << 23); // 8.4M slots, ~75MB
        let mut heap = BinaryHeap::new();
        let h0 = self.h(target);
        if h0 > bound { let (cx, cs) = seen.checksums(); return ("unsat_bound", 0, 0, cx, cs, None); }
        seen.put(target, 0);
        heap.push(Item { f: h0, g: 0, key: target });
        let mut exp = 0usize;
        while let Some(it) = heap.pop() {
            let si = seen.find(it.key);
            if seen.gs[si] as u32 != it.g { continue; }
            if it.f > bound { let (cx, cs) = seen.checksums(); return ("unsat_bound", seen.count, exp, cx, cs, None); }
            if it.key == self.id_key {
                // A circuit of length <= bound DOES reduce target to I: UNSAT claim fails.
                return ("sat", seen.count, exp, "".into(), "".into(), None);
            }
            exp += 1;
            if (exp & 8191) == 0 {
                if seen.count >= max_states || heap.len() >= max_heap || t0.elapsed() > time_cap {
                    return ("budget_exceeded", seen.count, exp, "".into(), "".into(), None);
                }
            }
            for &(c, t) in &self.gates {
                let nk = apply_gate_key(it.key, c, t, self.n);
                let ng = it.g + 1;
                if let Some(og) = seen.get_g(nk) { if (og as u32) <= ng { continue; } }
                let nh = self.h(nk);
                if ng + nh > bound { continue; }
                if !seen.contains(nk) && seen.at_load_cap() {
                    // Never silently drop states and then claim unsat_bound: abort with budget_exceeded.
                    return ("budget_exceeded", seen.count, exp, "".into(), "".into(), None);
                }
                if seen.put(nk, ng as u8) {
                    heap.push(Item { f: ng + nh, g: ng, key: nk });
                }
            }
        }
        let (cx, cs) = seen.checksums();
        ("unsat_bound", seen.count, exp, cx, cs, None)
    }

    // Independent pure matrix-simulation verifier for a chronological circuit from I to target.
    fn verify_witness(&self, target: u64, circ: &[(usize, usize)]) -> bool {
        let mut m = self.id_key;
        for &(c, t) in circ {
            let legal = self.gates.contains(&(c, t));
            if !legal { return false; }
            m = apply_gate_key(m, c, t, self.n);
        }
        m == target
    }

    // Finds an explicit circuit of length <= bound reducing target to I using bounded A* with parent map.
    fn find_sat_bounded(&self, target: u64, bound: u32, max_states: usize, time_cap: Duration)
        -> (String, Option<Vec<(usize, usize)>>, usize) {
        let t0 = Instant::now();
        let mut best_g = std::collections::HashMap::new();
        let mut parent_map: std::collections::HashMap<u64, (u64, usize)> = std::collections::HashMap::new();
        best_g.insert(target, 0u32);
        parent_map.insert(target, (u64::MAX, 0));
        let mut heap = BinaryHeap::new();
        heap.push(Item { f: self.h(target), g: 0, key: target });
        let mut exp = 0usize;
        while let Some(it) = heap.pop() {
            if best_g.get(&it.key).copied().unwrap_or(u32::MAX) != it.g { continue; }
            if it.f > bound { return ("unsat_bound".into(), None, exp); }
            if it.key == self.id_key {
                let mut rev_red = Vec::new();
                let mut cur = self.id_key;
                while cur != target {
                    let &(pk, gi) = parent_map.get(&cur).unwrap();
                    rev_red.push(self.gates[gi]);
                    cur = pk;
                }
                let c1: Vec<(usize, usize)> = rev_red.iter().rev().cloned().collect();
                if self.verify_witness(target, &c1) { return ("sat".into(), Some(c1), exp); }
                let c2: Vec<(usize, usize)> = rev_red.clone();
                if self.verify_witness(target, &c2) { return ("sat".into(), Some(c2), exp); }
                panic!("witness reconstruction failed");
            }
            exp += 1;
            if exp % 8192 == 0 && (best_g.len() >= max_states || t0.elapsed() > time_cap) {
                return ("budget_exceeded".into(), None, exp);
            }
            for (gi, &(c, t)) in self.gates.iter().enumerate() {
                let nk = apply_gate_key(it.key, c, t, self.n);
                let ng = it.g + 1;
                if let Some(&og) = best_g.get(&nk) { if og <= ng { continue; } }
                let nh = self.h(nk);
                if ng + nh > bound { continue; }
                best_g.insert(nk, ng);
                parent_map.insert(nk, (it.key, gi));
                heap.push(Item { f: ng + nh, g: ng, key: nk });
            }
        }
        ("unsat_bound".into(), None, exp)
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    // Usage: pdb_exact_prover <topo:line|star> <n> <s4_limit> <queries_txt> <out_jsonl>
    // Each query line: label target_key_u64 bound mode("unsat"|"sat")
    let topo = args[1].clone();
    let n: usize = args[2].parse().unwrap();
    let s4_limit: usize = args[3].parse().unwrap();
    let qpath = &args[4];
    let opath = &args[5];

    let gates: Vec<(usize, usize)> = if topo == "star" {
        (1..n).flat_map(|i| vec![(0, i), (i, 0)]).collect()
    } else {
        (0..n - 1).flat_map(|i| vec![(i, i + 1), (i + 1, i)]).collect()
    };
    let mut id_rows = vec![0u32; n]; for i in 0..n { id_rows[i] = 1 << i; }
    let id_key = pack_rows(&id_rows, n);
    let mut pdbs = Vec::new();
    for cols in combinations(n, 3) { pdbs.push(build_pdb(n, 3, &cols, id_key, &gates)); }
    for cols in combinations(n, 4).into_iter().take(s4_limit) { pdbs.push(build_pdb(n, 4, &cols, id_key, &gates)); }
    let solver = Solver { n, gates, pdbs, id_key };

    let f = std::fs::File::open(qpath).unwrap();
    let mut out = std::fs::File::create(opath).unwrap();
    for line in std::io::BufReader::new(f).lines() {
        let line = line.unwrap();
        if line.trim().is_empty() { continue; }
        let parts: Vec<&str> = line.split_whitespace().collect();
        let label = parts[0];
        let target: u64 = parts[1].parse().unwrap();
        let bound: u32 = parts[2].parse().unwrap();
        let mode = parts[3];
        let t0 = Instant::now();
        if mode == "unsat" {
            let (status, unique, exp, cx, cs, _) = solver.exact_bounded(
                target, bound, 5_000_000, 8_000_000, Duration::from_secs(240));
            let json = format!("{{\"label\":\"{}\",\"mode\":\"unsat\",\"bound\":{},\"status\":\"{}\",\"unique_states\":{},\"expanded_pops\":{},\"checksum_xor\":\"{}\",\"checksum_sum\":\"{}\",\"time_s\":{:.2}}}",
                label, bound, status, unique, exp, cx, cs, t0.elapsed().as_secs_f64());
            writeln!(out, "{}", json).unwrap(); out.flush().unwrap();
            println!("UNSAT query {} bound={} -> {} states={} t={:.2}s", label, bound, status, unique, t0.elapsed().as_secs_f64());
        } else {
            let (status, wit, nodes) = solver.find_sat_bounded(
                target, bound, 5_000_000, Duration::from_secs(120));
            let wlen = wit.as_ref().map(|w| w.len()).unwrap_or(0);
            let wstr = wit.map(|w| w.iter().map(|(c, t)| format!("[{},{}]", c, t)).collect::<Vec<_>>().join(",")).unwrap_or_default();
            let json = format!("{{\"label\":\"{}\",\"mode\":\"sat\",\"bound\":{},\"status\":\"{}\",\"length\":{},\"nodes\":{},\"witness\":[{}],\"time_s\":{:.2}}}",
                label, bound, status, wlen, nodes, wstr, t0.elapsed().as_secs_f64());
            writeln!(out, "{}", json).unwrap(); out.flush().unwrap();
            println!("SAT query {} bound={} -> {} len={} t={:.2}s", label, bound, status, wlen, t0.elapsed().as_secs_f64());
        }
    }
}

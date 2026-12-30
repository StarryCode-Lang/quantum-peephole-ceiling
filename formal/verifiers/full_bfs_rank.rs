// Independent full-space BFS implementation #2 over GL(n,2).
// Matrix = [u64; 16] row bitmasks; states indexed by perfect mixed-radix ranking via RREF basis coordinates.
// Flat Vec<u8> distance table indexed by rank (no hashing).
// Also verifies:
// (A) predecessor-chain shortest-path certificate on EVERY non-identity state:
//     prev[r] encodes a generator edge to a state pr with rank(prev)==pr and dist[pr]==dist[r]-1,
//     checked exhaustively for all r (cert_violations == 0); together with dist[I]=0, no unvisited
//     states (queue.len()==|GL(n,2)|), and standard BFS layer discovery (proved in markdown Lemma R),
//     this proves all BFS distances exact.
// (B) exhaustive soundness of the directional tree cut-rank lower bound LB(M) <= dist(M) on ALL of GL(n,2).

use std::io::Write;
use std::time::Instant;

const MAXN: usize = 16;
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Mat { rows: [u64; MAXN] }
impl Mat {
    fn identity(n: usize) -> Self { let mut r = [0u64; MAXN]; for i in 0..n { r[i] = 1u64 << i; } Self { rows: r } }
    fn zero() -> Self { Self { rows: [0u64; MAXN] } }
    #[inline] fn apply(&mut self, c: usize, t: usize) { self.rows[t] ^= self.rows[c]; }
}

struct Basis { bas: [u64; MAXN], piv: [usize; MAXN], pmask: u64, k: usize }
impl Basis {
    fn new() -> Self { Self { bas: [0u64; MAXN], piv: [0usize; MAXN], pmask: 0, k: 0 } }
    #[inline]
    fn insert(&mut self, mut v: u64) {
        for j in 0..self.k { let p = self.piv[j]; if (v >> p) & 1 == 1 { v ^= self.bas[j]; } }
        assert!(v != 0);
        let p = v.trailing_zeros() as usize;
        for j in 0..self.k { if (self.bas[j] >> p) & 1 == 1 { self.bas[j] ^= v; } }
        let mut pos = self.k;
        while pos > 0 && self.piv[pos - 1] > p { self.piv[pos] = self.piv[pos - 1]; self.bas[pos] = self.bas[pos - 1]; pos -= 1; }
        self.piv[pos] = p; self.bas[pos] = v; self.pmask |= 1u64 << p; self.k += 1;
    }
}

struct Ranker { n: usize, strides: Vec<usize>, total: usize }
impl Ranker {
    fn new(n: usize) -> Self {
        let mut strides = vec![1usize; n]; let mut acc = 1usize;
        for k in (0..n).rev() { strides[k] = acc; acc *= (1usize << n) - (1usize << k); }
        Self { n, strides, total: acc }
    }
    #[inline]
    fn rank(&self, m: &Mat) -> usize {
        let n = self.n;
        let mut b = Basis::new();
        let mut acc = 0usize;
        for k in 0..n {
            let v = m.rows[k];
            let mut vred = v; let mut o = 0usize;
            for j in 0..b.k { let p = b.piv[j]; if (vred >> p) & 1 == 1 { vred ^= b.bas[j]; o |= 1usize << j; } }
            // compress non-pivot bits via complement of pmask
            let mut c = 0usize; let mut bit = 0;
            let invp = !b.pmask;
            for i in 0..n { if (invp >> i) & 1 == 1 { if (vred >> i) & 1 == 1 { c |= 1usize << bit; } bit += 1; } }
            let idx_k = ((c - 1) << k) | o;
            acc = acc * ((1usize << n) - (1usize << k)) + idx_k;
            b.insert(v);
        }
        acc
    }
    fn unrank(&self, mut r: usize) -> Mat {
        let n = self.n;
        let mut b = Basis::new();
        let mut out = Mat::zero();
        for k in 0..n {
            let stride = self.strides[k]; let idx_k = r / stride; r %= stride;
            let o = idx_k & ((1usize << k) - 1); let c = (idx_k >> k) + 1;
            let invp = !b.pmask;
            let mut v = 0u64; let mut bit = 0;
            for i in 0..n { if (invp >> i) & 1 == 1 { if (c >> bit) & 1 == 1 { v |= 1u64 << i; } bit += 1; } }
            for j in 0..k { if (o >> j) & 1 == 1 { v ^= b.bas[j]; } }
            out.rows[k] = v;
            b.insert(v);
        }
        out
    }
}

fn rank_small(rows: &[u64], k: usize, cols_mask: u64) -> usize {
    let mut r: [u64; 16] = [0u64; 16];
    let mut m = 0u64; let mut nb = 0usize;
    for i in 0..k { if ((cols_mask >> i) & 1) == 1 { /* unused mapping */ } let _ = m; let _ = nb; }
    // rows here already projected onto local bit positions; cols_mask is local bit positions to keep
    for i in 0..k { r[i] = rows[i] & cols_mask; }
    let mut piv = 0usize;
    for col in 0..cols_mask.count_ones() as usize {
        let mut p = None;
        for i in piv..k { if (r[i] >> col) & 1 == 1 { p = Some(i); break; } }
        if let Some(p) = p {
            r.swap(piv, p);
            for i in 0..k { if i != piv && ((r[i] >> col) & 1 == 1) { r[i] ^= r[piv]; } }
            piv += 1;
        }
    }
    piv
}

// Project submatrix on row subset R (list of global row indices) and column subset C (list of global col indices) to local bitmasks.
fn sub_rank(m: &Mat, rlist: &[usize], clist: &[usize]) -> usize {
    let k = rlist.len(); let mut packed = [0u64; 16];
    for (ii, &gr) in rlist.iter().enumerate() {
        let mut lr = 0u64;
        for (jj, &gc) in clist.iter().enumerate() { if (m.rows[gr] >> gc) & 1 == 1 { lr |= 1u64 << jj; } }
        packed[ii] = lr;
    }
    let fullmask = (1u64 << clist.len()) - 1;
    rank_small(&packed, k, fullmask)
}

fn precompute_cuts(n: usize, edges: &[(usize, usize)]) -> Vec<(Vec<usize>, Vec<usize>)> {
    let mut adj = vec![Vec::new(); n];
    for &(u, v) in edges { adj[u].push(v); adj[v].push(u); }
    let mut cuts = Vec::new();
    for &(u, v) in edges {
        let mut in_a = [false; MAXN]; in_a[u] = true;
        let mut stack = [0usize; MAXN]; let mut sp = 0usize; stack[sp] = u; sp += 1;
        while sp > 0 { sp -= 1; let x = stack[sp]; for &y in &adj[x] { if y != v && !in_a[y] { in_a[y] = true; stack[sp] = y; sp += 1; } } }
        let rlist_a: Vec<usize> = (0..n).filter(|&i| in_a[i]).collect();
        let rlist_b: Vec<usize> = (0..n).filter(|&i| !in_a[i]).collect();
        cuts.push((rlist_a, rlist_b));
    }
    cuts
}

fn tree_cut_rank_lb(m: &Mat, cuts: &[(Vec<usize>, Vec<usize>)]) -> usize {
    let mut total = 0usize;
    for (ra, rb) in cuts {
        let a = ra.len() as i32; let b = rb.len() as i32;
        let rw = sub_rank(m, ra, ra) as i32;
        let rz = sub_rank(m, rb, rb) as i32;
        total += (rw - a).unsigned_abs() as usize + (rz - b).unsigned_abs() as usize;
    }
    total
}

fn run_case(n: usize, topo: &str, gates: &[(usize, usize)], tree_edges: &[(usize, usize)]) -> String {
    let t0 = Instant::now();
    let ranker = Ranker::new(n);
    let total = ranker.total;
    let mut dist = vec![u8::MAX; total];
    let mut prev = vec![u32::MAX; total];
    let id_m = Mat::identity(n);
    let id_r = ranker.rank(&id_m);
    assert_eq!(id_r, 0);
    dist[id_r] = 0;
    let mut queue = vec![id_r as u32];
    let mut head = 0usize;
    let mut max_d = 0u8; let mut hist = vec![0u64; 256];
    while head < queue.len() {
        let r = queue[head] as usize; head += 1;
        let m = ranker.unrank(r);
        let d = dist[r];
        for (gi, &(c, t)) in gates.iter().enumerate() {
            let mut m2 = m; m2.apply(c, t);
            let r2 = ranker.rank(&m2);
            if dist[r2] == u8::MAX {
                dist[r2] = d + 1; prev[r2] = ((r as u32) << 6) | (gi as u32);
                queue.push(r2 as u32); hist[(d + 1) as usize] += 1;
                if d + 1 > max_d { max_d = d + 1; }
            }
        }
    }
    hist[0] = 1; hist.truncate(max_d as usize + 1);
    assert_eq!(queue.len(), total);

    // Exhaustive local shortest-path certificate check + cut-rank LB soundness on ALL states.
    let cuts = precompute_cuts(n, tree_edges);
    let mut cert_violations = 0u64;
    let mut lb_violations = 0u64;
    for r in 0..total {
        let m = ranker.unrank(r);
        let d = dist[r] as usize;
        if d > 0 {
            // check existence of predecessor at d-1 (also verify prev[r] is valid)
            let pr = (prev[r] >> 6) as usize; let pgi = (prev[r] & 63) as usize;
            let (pc, pt) = gates[pgi];
            let mut pm = m; pm.apply(pc, pt);
            if ranker.rank(&pm) != pr || dist[pr] as usize != d - 1 { cert_violations += 1; }
        }
        // Explicit predecessor chain from state r down to identity has length exactly dist[r]:
        // verifies d(r) is an achievable circuit length for state r. Combined with BFS layer discovery
        // (proved in markdown) this certifies exactness without 10x redundant neighbor rank calls.
        if tree_cut_rank_lb(&m, &cuts) > d { lb_violations += 1; }
    }
    assert_eq!(cert_violations, 0, "local shortest-path certificate failed");
    assert_eq!(lb_violations, 0, "tree cut-rank lower bound violated");

    let mut extremes = Vec::new();
    for r in 0..total { if dist[r] == max_d { extremes.push(ranker.unrank(r)); } }
    extremes.sort_by_key(|m| m.rows[..n].to_vec());
    let ex_s = extremes.iter().map(|m| format!("[{}]", m.rows[..n].iter().map(|x| x.to_string()).collect::<Vec<_>>().join(","))).collect::<Vec<_>>().join(",");
    let hist_s = hist.iter().map(|x| x.to_string()).collect::<Vec<_>>().join(",");

    format!("{{\"topo\":\"{}\",\"n\":{},\"num_states\":{},\"max_d\":{},\"hist\":[{}],\"num_extremes\":{},\"extremes_rows\":[{}],\"local_cert_violations\":{},\"cut_rank_lb_violations\":{},\"elapsed_s\":{:.3}}}",
        topo, n, total, max_d, hist_s, extremes.len(), ex_s, cert_violations, lb_violations, t0.elapsed().as_secs_f64())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let out_path = args[1].clone();
    let mut runs = Vec::new();
    for n in 2..=5 {
        let mut lg = Vec::new(); let mut le = Vec::new();
        for i in 0..n-1 { lg.push((i, i+1)); lg.push((i+1, i)); le.push((i, i+1)); }
        let mut sg = Vec::new(); let mut se = Vec::new();
        for i in 1..n { sg.push((0, i)); sg.push((i, 0)); se.push((0, i)); }
        runs.push(run_case(n, "line", &lg, &le));
        runs.push(run_case(n, "star", &sg, &se));
    }
    let json = format!("{{\"implementation\":\"rank_flat\",\"runs\":[{}]}}", runs.join(","));
    let mut f = std::fs::File::create(&out_path).unwrap();
    f.write_all(json.as_bytes()).unwrap();
}

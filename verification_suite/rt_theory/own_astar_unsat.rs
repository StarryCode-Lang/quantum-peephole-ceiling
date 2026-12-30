// Completely independent bounded-A* implementation by rt-theory.
// Uses std HashMap for best-g (no capacity dropping possible), std BinaryHeap<Reverse<...>>,
// and own-built abstract BFS tables. Reads target list from a file: lines "label target_key bound".
// Outputs JSONL per target with status "own_unsat" / "own_sat" / "own_budget" and number of pops.
use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap, VecDeque};
use std::io::{BufRead, Write};
use std::time::Instant;

fn pack_rows(rows: &[u64], n: usize) -> u64 {
    let mut k = 0u64;
    for i in 0..n { k |= rows[i] << (n * i); }
    k
}
#[inline]
fn apply_gate(k: u64, c: usize, t: usize, n: usize) -> u64 {
    let rc = (k >> (n * c)) & ((1u64 << n) - 1);
    k ^ (rc << (n * t))
}

struct AbsTable {
    cols: Vec<usize>,
    row_map: Vec<u32>, // for each n-bit row value -> packed s-bit row value
    dist: Vec<u8>,     // index by packed abstract state (n*s bits)
    s: usize,
}
impl AbsTable {
    fn new(n: usize, cols: Vec<usize>, gates: &[(usize, usize)]) -> Self {
        let s = cols.len();
        let mut row_map = vec![0u32; 1 << n];
        for v in 0..(1usize << n) {
            let mut rp = 0u32;
            for (j, &cj) in cols.iter().enumerate() {
                if (v >> cj) & 1 == 1 { rp |= 1 << j; }
            }
            row_map[v] = rp;
        }
        let cap = 1usize << (n * s);
        let mut dist = vec![255u8; cap];
        // U_0 = projection of I
        let mut u0 = 0u32;
        for r in 0..n {
            u0 |= row_map[1 << r] << (s * r);
        }
        dist[u0 as usize] = 0;
        let mut q = VecDeque::new();
        q.push_back(u0);
        let mut cnt = 0usize;
        while let Some(u) = q.pop_front() {
            cnt += 1;
            let d = dist[u as usize];
            for &(c, t) in gates {
                // apply row t ^= row c on packed s-bit rows
                let rc = (u >> (s * c)) & ((1u32 << s) - 1);
                let un = u ^ (rc << (s * t));
                if dist[un as usize] == 255 {
                    dist[un as usize] = d + 1;
                    q.push_back(un);
                }
            }
        }
        // cardinality check
        let mut expected = 1usize;
        for i in 0..s { expected *= (1usize << n) - (1usize << i); }
        assert_eq!(cnt, expected);
        Self { cols, row_map, dist, s }
    }
    #[inline]
    fn h(&self, key: u64, n: usize) -> u32 {
        let mut pk = 0usize;
        for r in 0..n {
            let row = ((key >> (n * r)) & ((1u64 << n) - 1)) as usize;
            pk |= (self.row_map[row] as usize) << (self.s * r);
        }
        self.dist[pk] as u32
    }
}

struct Ctx {
    n: usize,
    gates: Vec<(usize, usize)>,
    id_key: u64,
    pdbs: Vec<AbsTable>,
}
impl Ctx {
    #[inline]
    fn hmax(&self, k: u64) -> u32 {
        let mut m = 0u32;
        for p in &self.pdbs {
            let h = p.h(k, self.n);
            if h > m { m = h; }
        }
        m
    }

    fn bounded_astar(&self, target: u64, bound: u32, max_exp: usize) -> (&'static str, usize, usize) {
        if target == self.id_key { return ("own_sat", 0, 0); }
        let h0 = self.hmax(target);
        if h0 > bound { return ("own_unsat", 0, 0); }
        let mut gscore: HashMap<u64, u32> = HashMap::new();
        gscore.insert(target, 0);
        let mut heap: BinaryHeap<Reverse<(u32, u32, u64)>> = BinaryHeap::new();
        heap.push(Reverse((h0, 0, target)));
        let mut expanded = 0usize;
        while let Some(Reverse((f, g, k))) = heap.pop() {
            if *gscore.get(&k).unwrap_or(&u32::MAX) != g { continue; }
            if f > bound { return ("own_unsat", expanded, gscore.len()); }
            if k == self.id_key { return ("own_sat", expanded, gscore.len()); }
            expanded += 1;
            if expanded > max_exp { return ("own_budget", expanded, gscore.len()); }
            for &(c, t) in &self.gates {
                let nk = apply_gate(k, c, t, self.n);
                let ng = g + 1;
                if ng > bound { continue; }
                if ng >= *gscore.get(&nk).unwrap_or(&u32::MAX) { continue; }
                let nh = self.hmax(nk);
                if ng + nh > bound { continue; }
                gscore.insert(nk, ng);
                heap.push(Reverse((ng + nh, ng, nk)));
            }
        }
        ("own_unsat", expanded, gscore.len())
    }
}

fn main() {
    // args: topo(line|star) n out_jsonl in_queries
    let args: Vec<String> = std::env::args().collect();
    let topo = args[1].clone();
    let n: usize = args[2].parse().unwrap();
    let outp = &args[3];
    let inp = &args[4];
    let gates: Vec<(usize, usize)> = if topo == "star" {
        (1..n).flat_map(|i| vec![(0, i), (i, 0)]).collect()
    } else {
        (0..n - 1).flat_map(|i| vec![(i, i + 1), (i + 1, i)]).collect()
    };
    let id_rows: Vec<u64> = (0..n).map(|i| 1u64 << i).collect();
    let id_key = pack_rows(&id_rows, n);
    // Use our own independent choice of PDBs: ALL 15 size-4 subsets (skip s=3 entirely to differ from prover!)
    // Plus optionally s=3 if needed? Start with s=4 only to be maximally independent of prover's h mix.
    fn comb_rec(n: usize, s: usize, start: usize, cur: &mut Vec<usize>, out: &mut Vec<Vec<usize>>) {
        if cur.len() == s { out.push(cur.clone()); return; }
        for i in start..n { cur.push(i); comb_rec(n, s, i + 1, cur, out); cur.pop(); }
    }
    let mut c4 = Vec::new();
    comb_rec(n, 4, 0, &mut Vec::new(), &mut c4);
    let mut pdbs = Vec::new();
    for cols in c4 { pdbs.push(AbsTable::new(n, cols, &gates)); }
    eprintln!("built {} s=4 PDBs independently", pdbs.len());
    let ctx = Ctx { n, gates, id_key, pdbs };
    let f = std::fs::File::open(inp).unwrap();
    let mut out = std::fs::File::create(outp).unwrap();
    for line in std::io::BufReader::new(f).lines() {
        let line = line.unwrap();
        if line.trim().is_empty() { continue; }
        let ps: Vec<&str> = line.split_whitespace().collect();
        let label = ps[0];
        let target: u64 = ps[1].parse().unwrap();
        let bound: u32 = ps[2].parse().unwrap();
        let t0 = Instant::now();
        let (st, exp, uniq) = ctx.bounded_astar(target, bound, 8_000_000);
        let dt = t0.elapsed().as_secs_f64();
        writeln!(out, "{{\"label\":\"{}\",\"bound\":{},\"status\":\"{}\",\"expanded\":{},\"unique\":{},\"time_s\":{:.3}}}", label, bound, st, exp, uniq, dt).unwrap();
        out.flush().unwrap();
        println!("{} bound={} -> {} exp={} uniq={} t={:.2}s", label, bound, st, exp, uniq, dt);
    }
}

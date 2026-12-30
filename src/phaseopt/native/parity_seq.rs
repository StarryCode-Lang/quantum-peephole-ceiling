// Sequential per-target weighted-A* parity synthesis with shared evolving basis.
// Goal for each chosen target t: exists wire r with masks[r] == t (other wires free).
// Python replays CNOT sequence deterministically and fires RZs on hits.

use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap};

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }
    fn unit(&mut self) -> f64 {
        ((self.next() >> 11) as f64) / ((1u64 << 53) as f64)
    }
}

#[derive(Clone)]
struct HeapNode {
    f: f64,
    g: usize,
    id: usize,
    masks: Vec<u64>,
}
impl PartialEq for HeapNode {
    fn eq(&self, other: &Self) -> bool { self.id == other.id }
}
impl Eq for HeapNode {}
impl Ord for HeapNode {
    fn cmp(&self, other: &Self) -> Ordering {
        other.f.partial_cmp(&self.f).unwrap_or(Ordering::Equal)
            .then_with(|| other.id.cmp(&self.id))
    }
}
impl PartialOrd for HeapNode {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

fn min_dist(masks: &[u64], target: u64) -> u32 {
    let mut best = 64u32;
    for m in masks {
        let d = (m ^ target).count_ones();
        if d < best { best = d; }
    }
    best
}

fn find_target_astar(
    n: usize,
    edges: &[(usize, usize)],
    start_masks: &[u64],
    target: u64,
    max_expansions: usize,
    h_weight: f64,
    g_weight: f64,
) -> Option<Vec<(usize, usize)>> {
    if min_dist(start_masks, target) == 0 {
        return Some(Vec::new());
    }
    let mut pq = BinaryHeap::new();
    let mut g_score: HashMap<Vec<u64>, usize> = HashMap::new();
    let mut parent: HashMap<Vec<u64>, (Vec<u64>, usize, usize)> = HashMap::new();
    let mut uid = 0usize;
    pq.push(HeapNode { f: h_weight * (min_dist(start_masks, target) as f64), g: 0, id: uid, masks: start_masks.to_vec() });
    g_score.insert(start_masks.to_vec(), 0);
    let mut expansions = 0usize;

    while let Some(node) = pq.pop() {
        if let Some(&best_g) = g_score.get(&node.masks) {
            if node.g > best_g { continue; }
        }
        if expansions >= max_expansions { break; }
        expansions += 1;
        for &(u, v) in edges {
            if node.masks[u] == 0 { continue; }
            let mut ns = node.masks.clone();
            ns[v] ^= ns[u];
            if ns[v] == target {
                let mut seq = vec![(u, v)];
                let mut cur = node.masks.clone();
                while let Some((pm, pu, pv)) = parent.get(&cur) {
                    seq.push((*pu, *pv));
                    cur = pm.clone();
                }
                seq.reverse();
                return Some(seq);
            }
            // avoid zero masks on wires (injective linear map cannot produce 0 anyway)
            let ng = node.g + 1;
            if ng >= *g_score.get(&ns).unwrap_or(&usize::MAX) {
                continue;
            }
            let h = min_dist(&ns, target) as f64;
            // prune hopeless far-away states if budget modest
            g_score.insert(ns.clone(), ng);
            parent.insert(ns.clone(), (node.masks.clone(), u, v));
            let f = h_weight * h + g_weight * (ng as f64);
            uid += 1;
            pq.push(HeapNode { f, g: ng, id: uid, masks: ns });
        }
    }
    None
}

unsafe fn seq_synth_once(
    n: usize,
    edges: &[(usize, usize)],
    all_targets: &[u64],
    l_target: &[u64],
    seed: u64,
    max_expansions: usize,
    h_weight: f64,
    g_weight: f64,
) -> (Vec<(usize, usize)>, usize) {
    let mut rng = Rng(seed | 1);
    let mut masks: Vec<u64> = (0..n).map(|i| 1u64 << i).collect();
    let mut remaining: Vec<bool> = vec![true; all_targets.len()];
    let mut n_rem = all_targets.len();
    for i in 0..n {
        for (ti, &t) in all_targets.iter().enumerate() {
            if remaining[ti] && masks[i] == t {
                remaining[ti] = false;
                n_rem -= 1;
            }
        }
    }
    let mut total_seq: Vec<(usize, usize)> = Vec::new();
    let mut guard = 0usize;

    while n_rem > 0 && guard <= all_targets.len() * 2 {
        guard += 1;
        let mut best_ti = usize::MAX;
        let mut best_d = u32::MAX;
        let mut best_jit = f64::MAX;
        for ti in 0..all_targets.len() {
            if !remaining[ti] { continue; }
            let d = min_dist(&masks, all_targets[ti]);
            let jit = rng.unit() * 0.99;
            if d < best_d || (d == best_d && jit < best_jit) {
                best_d = d;
                best_jit = jit;
                best_ti = ti;
            }
        }
        let t = all_targets[best_ti];
        if let Some(seg) = find_target_astar(n, edges, &masks, t, max_expansions, h_weight, g_weight) {
            for (u, v) in seg {
                masks[v] ^= masks[u];
                total_seq.push((u, v));
                for ti in 0..all_targets.len() {
                    if remaining[ti] && masks[v] == all_targets[ti] {
                        remaining[ti] = false;
                        n_rem -= 1;
                    }
                }
            }
            for i in 0..n {
                for ti in 0..all_targets.len() {
                    if remaining[ti] && masks[i] == all_targets[ti] {
                        remaining[ti] = false;
                        n_rem -= 1;
                    }
                }
            }
        } else {
            // Leave this target unfinished for Python fallback; choose another next iteration.
            // Mark as temporarily skipped by moving to end via a separate skipped counter:
            // simplest: return current sequence so Python fallback finishes remaining cleanly.
            return (total_seq, n_rem);
        }
    }

    // Monotonic local linear cleanup toward l_target
    if !l_target.is_empty() {
        let dist_sum = |ms: &[u64]| -> u32 {
            (0..n).map(|i| (ms[i] ^ l_target[i]).count_ones()).sum()
        };
        let mut cur_d = dist_sum(&masks);
        let mut steps = 0usize;
        while cur_d > 0 && steps < 8 * n * n {
            steps += 1;
            let mut best_move: Option<(usize, usize, u32)> = None;
            for &(u, v) in edges {
                let old_v = masks[v];
                masks[v] ^= masks[u];
                let nd = dist_sum(&masks);
                masks[v] = old_v;
                if nd < cur_d {
                    match best_move {
                        None => best_move = Some((u, v, nd)),
                        Some((_, _, bd)) if nd < bd => best_move = Some((u, v, nd)),
                        _ => {}
                    }
                }
            }
            if let Some((u, v, nd)) = best_move {
                masks[v] ^= masks[u];
                total_seq.push((u, v));
                cur_d = nd;
            } else {
                break;
            }
        }
    }

    (total_seq, n_rem)
}

#[no_mangle]
pub extern "C" fn synth_seq_cnots(
    n: usize,
    edges_ptr: *const u32,
    n_edges: usize,
    targets_ptr: *const u64,
    n_targets: usize,
    l_target_ptr: *const u64,
    param1: usize,
    max_expansions: usize,
    seed: u64,
    out_ptr: *mut u32,
    out_cap: usize,
) -> i64 {
    if n == 0 || n > 64 || n_edges == 0 {
        return -1;
    }
    unsafe {
        let edges_flat = std::slice::from_raw_parts(edges_ptr, n_edges * 2);
        let edges: Vec<(usize, usize)> = edges_flat.chunks_exact(2).map(|p| (p[0] as usize, p[1] as usize)).collect();
        let mut all_targets: Vec<u64> = std::slice::from_raw_parts(targets_ptr, n_targets).to_vec();
        all_targets.sort_unstable();
        all_targets.dedup();
        let l_target: Vec<u64> = if l_target_ptr.is_null() { Vec::new() } else { std::slice::from_raw_parts(l_target_ptr, n).to_vec() };

        let restarts = param1.max(1).min(32);
        let mut best_seq: Vec<(usize, usize)> = Vec::new();
        let mut best_key = (usize::MAX, usize::MAX);
        for r in 0..restarts {
            let (hw, gw) = match r % 3 {
                0 => (3.0, 0.8),
                1 => (2.0, 1.0),
                _ => (4.5, 1.2),
            };
            let (seq, _) = seq_synth_once(n, &edges, &all_targets, &l_target, seed.wrapping_add((r as u64) * 99991 + 17), max_expansions, hw, gw);
            let mut ms: Vec<u64> = (0..n).map(|i| 1u64 << i).collect();
            for &(u, v) in &seq { ms[v] ^= ms[u]; }
            let mut rem = 0usize;
            for &t in &all_targets {
                if !ms.contains(&t) { rem += 1; }
            }
            let key = (rem, seq.len());
            if key < best_key {
                best_key = key;
                best_seq = seq;
            }
        }
        if best_seq.len() * 2 > out_cap {
            return -1;
        }
        for (i, &(u, v)) in best_seq.iter().enumerate() {
            *out_ptr.add(i * 2) = u as u32;
            *out_ptr.add(i * 2 + 1) = v as u32;
        }
        best_seq.len() as i64
    }
}

// Topology-aware parity network search kernel (CNOT sequences on coupling graph).
// Modes:
//   mode = 0: beam search
//   mode = 1: multi-start randomized greedy
// Input target masks are sorted, non-zero, and NOT present on initial wires (1<<i).
// Output: flat array of (u, v) CNOT pairs; Python replays deterministically firing RZs.

use std::collections::HashSet;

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
struct State {
    masks: Vec<u64>,
    todo: Vec<u64>, // sorted
    cnots: Vec<(u32, u32)>,
}

fn is_in_sorted(todo: &[u64], x: u64) -> bool {
    todo.binary_search(&x).is_ok()
}

fn remove_sorted(todo: &mut Vec<u64>, x: u64) {
    if let Ok(pos) = todo.binary_search(&x) {
        todo.remove(pos);
    }
}

// Global proximity heuristic (smaller is better).
fn state_cost(masks: &[u64], todo: &[u64], n: usize) -> f64 {
    if todo.is_empty() {
        return 0.0;
    }
    let sample_stride = if todo.len() > 24 { (todo.len() / 24).max(1) } else { 1 };
    let mut prox = 0.0;
    let mut cnt = 0usize;
    let mut idx = 0usize;
    while idx < todo.len() {
        let t = todo[idx];
        let mut best = 65u32;
        for i in 0..n {
            let d = (masks[i] ^ t).count_ones();
            if d < best {
                best = d;
            }
        }
        prox += (best as f64 - 1.0).max(0.0);
        cnt += 1;
        idx += sample_stride;
    }
    (prox / (cnt as f64)) * (todo.len() as f64)
}

fn cheap_move_score(
    masks: &[u64],
    todo: &[u64],
    u: usize,
    v: usize,
    rng: &mut Rng,
    noise: f64,
) -> f64 {
    let old_v = masks[v];
    let new_v = masks[u] ^ old_v;
    let mut score = 0.0;
    if is_in_sorted(todo, new_v) {
        score -= 10000.0;
    } else {
        // Penalize destroying an already-good mask on v, reward forming low-weight residual.
        score += (new_v.count_ones() as f64) * 0.35;
        let k = todo.len().min(8);
        if k > 0 {
            let stride = (todo.len() / k).max(1);
            let mut local = 0.0;
            let mut idx = 0usize;
            for _ in 0..k {
                if idx >= todo.len() { break; }
                let t = todo[idx];
                let d_new = (t ^ new_v).count_ones() as f64;
                let d_old = (t ^ old_v).count_ones() as f64;
                local += d_new - d_old;
                idx += stride;
            }
            score += local * 0.5;
        }
    }
    if noise > 0.0 {
        score += (rng.unit() - 0.5) * noise;
    }
    score
}

fn run_greedy_once(
    n: usize,
    edges: &[(usize, usize)],
    init_todo: &[u64],
    max_steps: usize,
    noise: f64,
    rng: &mut Rng,
) -> (State, usize) {
    let mut st = State {
        masks: (0..n).map(|i| 1u64 << i).collect(),
        todo: init_todo.to_vec(),
        cnots: Vec::with_capacity(max_steps),
    };
    // Fire initial free targets just in case.
    for i in 0..n {
        let m = st.masks[i];
        if is_in_sorted(&st.todo, m) {
            remove_sorted(&mut st.todo, m);
        }
    }
    let mut last_progress_step = 0usize;
    for step in 0..max_steps {
        if st.todo.is_empty() {
            return (st, 0);
        }
        // If stuck for a while, do a target-directed random walk toward a random target on its best wire.
        if step - last_progress_step > 25 {
            let t_idx = (rng.next() as usize) % st.todo.len();
            let target = st.todo[t_idx];
            // choose wire r with smallest distance to target
            let mut r_best = 0usize;
            let mut d_best = 1000u32;
            for i in 0..n {
                let d = (st.masks[i] ^ target).count_ones();
                if d < d_best { d_best = d; r_best = i; }
            }
            // pick among moves that reduce distance on r_best, or random if none
            let mut best_moves = Vec::new();
            for &(u, v) in edges {
                if v == r_best {
                    let nv = st.masks[u] ^ st.masks[r_best];
                    let nd = (nv ^ target).count_ones();
                    if nd <= d_best {
                        best_moves.push((u, v));
                    }
                }
            }
            let (u, v) = if !best_moves.is_empty() {
                best_moves[(rng.next() as usize) % best_moves.len()]
            } else {
                edges[(rng.next() as usize) % edges.len()]
            };
            let nv = st.masks[u] ^ st.masks[v];
            st.masks[v] = nv;
            st.cnots.push((u as u32, v as u32));
            if is_in_sorted(&st.todo, nv) {
                remove_sorted(&mut st.todo, nv);
                last_progress_step = step;
            }
            continue;
        }

        let mut scored: Vec<(f64, usize, usize)> = Vec::with_capacity(edges.len());
        for &(u, v) in edges {
            let s = cheap_move_score(&st.masks, &st.todo, u, v, rng, noise);
            scored.push((s, u, v));
        }
        // pick among top few with some randomness depending on noise
        scored.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
        let pick_idx = if noise > 2.0 {
            (rng.next() as usize) % scored.len().min(3)
        } else {
            0
        };
        let (_, u, v) = scored[pick_idx];
        let nv = st.masks[u] ^ st.masks[v];
        st.masks[v] = nv;
        st.cnots.push((u as u32, v as u32));
        if is_in_sorted(&st.todo, nv) {
            remove_sorted(&mut st.todo, nv);
            last_progress_step = step;
        }
    }
    let rem = st.todo.len();
    (st, rem)
}

unsafe fn run_search_impl(
    n: usize,
    edges_ptr: *const u32,
    n_edges: usize,
    targets_ptr: *const u64,
    n_targets: usize,
    param1: usize, // beam_width or restarts
    max_steps: usize,
    seed: u64,
    out_ptr: *mut u32,
    out_cap: usize,
    mode: u32,
) -> i64 {
    let edges_flat = std::slice::from_raw_parts(edges_ptr, n_edges * 2);
    let edges: Vec<(usize, usize)> = edges_flat
        .chunks_exact(2)
        .map(|p| (p[0] as usize, p[1] as usize))
        .collect();
    if edges.is_empty() || n == 0 || n > 64 {
        return -1;
    }
    let mut todo: Vec<u64> = std::slice::from_raw_parts(targets_ptr, n_targets).to_vec();
    todo.sort_unstable();
    todo.dedup();

    let best_cnots: Vec<(u32, u32)>;

    if mode == 1 {
        let restarts = param1.max(1).min(256);
        let mut rng = Rng(seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407) | 1);
        let mut best_key = (usize::MAX, usize::MAX);
        let mut best_seq = Vec::new();
        for r in 0..restarts {
            let noise = match r % 4 {
                0 => 0.0,
                1 => 1.5,
                2 => 4.0,
                _ => 9.0,
            };
            let (st, rem) = run_greedy_once(n, &edges, &todo, max_steps, noise, &mut rng);
            let key = (rem, st.cnots.len());
            if key < best_key {
                best_key = key;
                best_seq = st.cnots;
                if rem == 0 && r >= 4 {
                    // continue a few more restarts for shorter CNOT count
                }
            }
        }
        best_cnots = best_seq;
    } else {
        let beam_width = param1.max(4).min(512);
        let branch_per_parent = 8usize;
        let mut init_masks: Vec<u64> = (0..n).map(|i| 1u64 << i).collect();
        let mut init_todo = todo.clone();
        for i in 0..n {
            let m = init_masks[i];
            if is_in_sorted(&init_todo, m) {
                remove_sorted(&mut init_todo, m);
            }
        }
        init_masks.shrink_to_fit();
        let mut beam = vec![State { masks: init_masks, todo: init_todo, cnots: Vec::new() }];
        let mut rng = Rng(seed.wrapping_add(0x9E3779B97F4A7C15) | 1);
        let mut best_final: Option<State> = None;

        for _step in 0..max_steps {
            let mut candidates: Vec<(f64, usize, State)> = Vec::new();
            for (pidx, parent) in beam.iter().enumerate() {
                if parent.todo.is_empty() {
                    best_final = Some(parent.clone());
                    break;
                }
                let mut scored: Vec<(f64, usize, usize)> = Vec::with_capacity(edges.len());
                for &(u, v) in &edges {
                    let s = cheap_move_score(&parent.masks, &parent.todo, u, v, &mut rng, 0.3);
                    scored.push((s, u, v));
                }
                scored.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
                // deduplicate candidate moves producing same new mask on same target wire
                let mut seen_mv: HashSet<(usize, u64)> = HashSet::new();
                let mut taken = 0usize;
                for &(sc, u, v) in &scored {
                    let nv = parent.masks[u] ^ parent.masks[v];
                    if !seen_mv.insert((v, nv)) {
                        continue;
                    }
                    taken += 1;
                    let mut ns = parent.clone();
                    ns.masks[v] = nv;
                    ns.cnots.push((u as u32, v as u32));
                    if is_in_sorted(&ns.todo, nv) {
                        remove_sorted(&mut ns.todo, nv);
                    }
                    if ns.todo.is_empty() {
                        best_final = Some(ns);
                        break;
                    }
                    let cost = (ns.todo.len() as f64) * 1000.0 + state_cost(&ns.masks, &ns.todo, n) - sc * 0.05;
                    candidates.push((cost, pidx * 1000 + taken, ns));
                    if taken >= branch_per_parent {
                        break;
                    }
                }
                if best_final.is_some() {
                    break;
                }
            }
            if let Some(fin) = best_final {
                best_cnots = fin.cnots;
                // return directly
                if best_cnots.len() * 2 > out_cap {
                    return -1;
                }
                for (i, &(u, v)) in best_cnots.iter().enumerate() {
                    *out_ptr.add(i * 2) = u;
                    *out_ptr.add(i * 2 + 1) = v;
                }
                return best_cnots.len() as i64;
            }
            if candidates.is_empty() {
                break;
            }
            candidates.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
            let mut next_beam: Vec<State> = Vec::with_capacity(beam_width);
            let mut seen_keys: HashSet<(Vec<u64>, Vec<u64>)> = HashSet::new();
            for (_, _, st) in candidates.into_iter() {
                let key = (st.todo.clone(), st.masks.clone());
                if seen_keys.insert(key) {
                    next_beam.push(st);
                    if next_beam.len() >= beam_width {
                        break;
                    }
                }
            }
            if next_beam.is_empty() {
                break;
            }
            beam = next_beam;
        }
        // best effort: choose state with fewest remaining, then shortest CNOT list
        let mut best = &beam[0];
        for st in &beam {
            if (st.todo.len(), st.cnots.len()) < (best.todo.len(), best.cnots.len()) {
                best = st;
            }
        }
        best_cnots = best.cnots.clone();
    }

    if best_cnots.len() * 2 > out_cap {
        return -1;
    }
    for (i, &(u, v)) in best_cnots.iter().enumerate() {
        *out_ptr.add(i * 2) = u;
        *out_ptr.add(i * 2 + 1) = v;
    }
    best_cnots.len() as i64
}

#[no_mangle]
pub extern "C" fn synth_cnots(
    n: usize,
    edges_ptr: *const u32,
    n_edges: usize,
    targets_ptr: *const u64,
    n_targets: usize,
    param1: usize,
    max_steps: usize,
    seed: u64,
    out_ptr: *mut u32,
    out_cap: usize,
    mode: u32,
) -> i64 {
    unsafe { run_search_impl(n, edges_ptr, n_edges, targets_ptr, n_targets, param1, max_steps, seed, out_ptr, out_cap, mode) }
}

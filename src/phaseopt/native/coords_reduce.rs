// Coordinate-space Patel-Markov-Hayes style phase polynomial CNOT synthesis.
// Physical wire masks B[v] and target coordinate vectors c (t = XOR_{i in c} B[i]).
// Physical CNOT (u -> v): B[v] ^= B[u]; for each target coord vector c: c[u] ^= c[v] (i.e.
// if bit v of c set then flip bit u). Target t is realized on wire w iff c == (1<<w) (popcount 1).
// This kernel is fast (u64 bitmasks). Allowed CNOT pairs (u -> v, meaning B[v] ^= B[u])
// are passed explicitly by the caller (topology directed edges or complete graph).
// Linear restoration to `l_target` is performed inside this kernel only when the
// complete directed pair set (n*(n-1) pairs) is supplied; otherwise the Python caller
// finishes the remaining parity targets and restores `l_target`.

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

struct Cand {
    // interleaved output encoding: type 0 = cx(u,v), type 1 = rz on wire u with target angle index v
    ops: Vec<(u8, u32, u32)>,
}

fn run_once(
    n: usize,
    pairs: &[(usize, usize)], // candidate CNOT pairs (u, v) with meaning B[v] ^= B[u]
    targets: &[u64],          // unique nonzero target masks, sorted
    l_target: &[u64],         // target final wire masks (len n)
    seed: u64,
    hit_weight: f64,
    w_red_weight: f64,
    noise_scale: f64,
    lambda_drift: f64,
    max_steps: usize,
    pairs_per_step_sample: usize,
) -> (Vec<(u8, u32, u32)>, usize, usize) {
    let mut rng = Rng(seed | 1);
    let mut b: Vec<u64> = (0..n).map(|i| 1u64 << i).collect();
    // store remaining rows as (c_mask, original_target_mask); RZ angle index looked up from target order externally via original mask index
    let mut rows: Vec<(u64, u32)> = targets.iter().enumerate().map(|(i, &m)| (m, i as u32)).collect();
    let mut out: Vec<(u8, u32, u32)> = Vec::new();

    // fire weight-1 rows immediately
    let mut i = 0;
    while i < rows.len() {
        let c = rows[i].0;
        if c.count_ones() <= 1 {
            if c != 0 {
                let w = c.trailing_zeros();
                // apply nothing physical, just RZ on wire w
                out.push((1u8, w, rows[i].1));
            }
            rows.swap_remove(i);
        } else {
            i += 1;
        }
    }

    let mut steps = 0usize;
    let mut stall = 0usize;
    while !rows.is_empty() && steps < max_steps {
        steps += 1;
        let mut best_score = f64::MIN;
        let mut best_move = (0usize, 0usize);
        let mut best_tied: Vec<(usize, usize)> = Vec::new();

        let npairs = pairs.len();
        let sampled = pairs_per_step_sample > 0 && pairs_per_step_sample < npairs;
        let step_stride = if sampled { (npairs / pairs_per_step_sample).max(1) } else { 1 };
        let offset = if sampled { (rng.next() as usize) % step_stride } else { 0 };

        let mut idx = offset;
        while idx < npairs {
            let (u, v) = pairs[idx];
            idx += step_stride;
            let bu = 1u64 << u;
            let bv = 1u64 << v;
            let mut hits = 0usize;
            let mut wred = 0i32;
            for &(c, _) in &rows {
                let cn = if (c & bv) != 0 { c ^ bu } else { c };
                let wn = cn.count_ones() as i32;
                wred += c.count_ones() as i32 - wn;
                if wn == 1 {
                    hits += 1;
                }
            }
            let d_drift = if lambda_drift > 0.0 && !l_target.is_empty() {
                let nb = b[v] ^ b[u];
                ((nb ^ l_target[v]).count_ones() as i32 - (b[v] ^ l_target[v]).count_ones() as i32) as f64
            } else { 0.0 };
            let mut score = hit_weight * (hits as f64) + w_red_weight * (wred as f64) - lambda_drift * d_drift;
            if noise_scale > 0.0 {
                score += (rng.unit() - 0.5) * noise_scale;
            }
            if score > best_score + 1e-9 {
                best_score = score;
                best_move = (u, v);
                best_tied.clear();
                best_tied.push((u, v));
            } else if (score - best_score).abs() <= 1e-9 {
                best_tied.push((u, v));
            }
        }
        if best_score <= -1e17 {
            break;
        }
        if !best_tied.is_empty() {
            best_move = best_tied[(rng.next() as usize) % best_tied.len()];
        }
        // Only escape with randomness when there is no improving move at all (score <= 0)
        if best_score <= 0.0 && !pairs.is_empty() {
            best_move = pairs[(rng.next() as usize) % npairs];
        }

        let (u, v) = best_move;
        b[v] ^= b[u];
        out.push((0u8, u as u32, v as u32));
        let bu = 1u64 << u;
        let bv = 1u64 << v;
        let before_len = rows.len();
        let mut r_i = 0usize;
        while r_i < rows.len() {
            let c = rows[r_i].0;
            let cn = if (c & bv) != 0 { c ^ bu } else { c };
            if cn.count_ones() <= 1 {
                if cn != 0 {
                    let w = cn.trailing_zeros();
                    out.push((1u8, w, rows[r_i].1));
                }
                rows.swap_remove(r_i);
            } else {
                rows[r_i].0 = cn;
                r_i += 1;
            }
        }
        if rows.len() < before_len {
            stall = 0;
        } else {
            stall += 1;
        }
    }

    // Linear restoration of b -> l_target via exact Gauss-Jordan when full pairs present
    // (detect complete pair set by len == n*(n-1)); else leave to caller's exact restoration.
    if !l_target.is_empty() && pairs.len() == n * (n - 1) {
        // Build matrix M where b[i] = XOR_{k in M[i]} l_target[k], i.e. M = B * inv(L_target).
        // Compute inv(L_target) over GF(2).
        let mut inv: Vec<(u64, u64)> = (0..n).map(|i| (l_target[i], 1u64 << i)).collect();
        for c in 0..n {
            let mut piv = usize::MAX;
            for r in c..n {
                if (inv[r].0 >> c) & 1 != 0 { piv = r; break; }
            }
            if piv == usize::MAX { return (out, rows.len(), 0); }
            inv.swap(c, piv);
            let pc = inv[c].0;
            let pi = inv[c].1;
            for r in 0..n {
                if r != c && ((inv[r].0 >> c) & 1 != 0) {
                    inv[r].0 ^= pc;
                    inv[r].1 ^= pi;
                }
            }
        }
        // rows of inv: inv[k].1 has bits j where (L_target^{-1}) row k col j... build M[i]:
        let mut m: Vec<u64> = Vec::with_capacity(n);
        for i in 0..n {
            let mut row = 0u64;
            for j in 0..n {
                if (b[i] >> j) & 1 != 0 { row ^= inv[j].1; }
            }
            m.push(row);
        }
        for col in 0..n {
            if (m[col] >> col) & 1 == 0 {
                let mut piv = usize::MAX;
                for rr in (col + 1)..n {
                    if (m[rr] >> col) & 1 != 0 { piv = rr; break; }
                }
                if piv == usize::MAX { continue; }
                // swap rows col and piv via 3 CNOTs on physical wires
                out.push((0u8, col as u32, piv as u32));
                out.push((0u8, piv as u32, col as u32));
                out.push((0u8, col as u32, piv as u32));
                b[col] ^= b[piv]; b[piv] ^= b[col]; b[col] ^= b[piv];
                m[col] ^= m[piv]; m[piv] ^= m[col]; m[col] ^= m[piv];
            }
            for i in 0..n {
                if i != col && ((m[i] >> col) & 1 != 0) {
                    out.push((0u8, col as u32, i as u32)); // CNOT control=col, target=i -> M[i] ^= M[col]
                    b[i] ^= b[col];
                    m[i] ^= m[col];
                }
            }
        }
        if b != l_target {
            return (out, rows.len(), 0);
        }
    }

    let leftover = rows.len();
    (out, leftover, 0)
}

#[no_mangle]
pub extern "C" fn synth_coords_reduce(
    n: usize,
    pairs_ptr: *const u32,
    n_pairs: usize,
    targets_ptr: *const u64,
    n_targets: usize,
    l_target_ptr: *const u64,
    restarts: usize,
    max_steps: usize,
    seed: u64,
    out_ptr: *mut u32, // triplets (kind, a, b)
    out_cap: usize,
) -> i64 {
    if n == 0 || n > 64 { return -1; }
    unsafe {
        let pf = std::slice::from_raw_parts(pairs_ptr, n_pairs * 2);
        let pairs: Vec<(usize, usize)> = pf.chunks_exact(2).map(|p| (p[0] as usize, p[1] as usize)).collect();
        let mut targets: Vec<u64> = std::slice::from_raw_parts(targets_ptr, n_targets).to_vec();
        targets.sort_unstable();
        targets.dedup();
        let lt: Vec<u64> = if l_target_ptr.is_null() { Vec::new() } else { std::slice::from_raw_parts(l_target_ptr, n).to_vec() };

        let mut best: Vec<(u8, u32, u32)> = Vec::new();
        let mut best_key = (usize::MAX, usize::MAX);
        let rcount = restarts.max(1).min(256);
        for r in 0..rcount {
            let (hw, ww, noise) = match r % 4 {
                0 => (12.0, 1.0, 0.0),
                1 => (10.0, 1.0, 0.8),
                2 => (8.0, 1.0, 2.0),
                _ => (15.0, 1.2, 3.0),
            };
            let lam = [0.0, 0.3, 0.8, 1.5][(r / 4) % 4] as f64;
            let max_s = max_steps.max(50);
            let (ops, leftover, _) = run_once(n, &pairs, &targets, &lt, seed.wrapping_add(977 * (r as u64) + 13), hw, ww, noise, lam, max_s, 0);
            // compute total cx count
            let ncx = ops.iter().filter(|o| o.0 == 0).count();
            let key = (leftover, ncx);
            if key < best_key {
                best_key = key;
                best = ops;
            }
            // early stop if zero leftover and few restarts left not needed; keep searching for shorter cx
        }
        if best.len() * 3 > out_cap {
            return -1;
        }
        for (i, &(k, a, b)) in best.iter().enumerate() {
            *out_ptr.add(i * 3) = k as u32;
            *out_ptr.add(i * 3 + 1) = a;
            *out_ptr.add(i * 3 + 2) = b;
        }
        best.len() as i64
    }
}

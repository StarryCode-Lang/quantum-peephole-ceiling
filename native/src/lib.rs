//! Q-reach native quantum-circuit rewrite search engine.
//! Pure `std` Rust compiled as a `cdylib` and driven via `ctypes` (C ABI).
//!
//! Internal state encoding: 1 x u64 per gate:
//!   bits 0..8   gate_type_id
//!   bits 8..16  q0 (255 = absent)
//!   bits 16..24 q1 (255 = absent)
//!   bits 24..32 q2 (255 = absent)
//!   bits 32..64 lossless interned angle ID (0 = None)
//!
//! External (FFI) encoding: 2 x u64 per gate: (meta32, angle_f64_bits_or_NaN).

mod rule;
mod table;

use std::cell::RefCell;
use std::ffi::CString;
use std::os::raw::c_char;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::ptr;
use std::time::Instant;

use rule::{expand, ExpandEnv, ExpandStats, RuleSet};
use table::{hash_gates, mix64, AngleInterner, VisitedTable, NAN_ANGLE_BITS};

const STATUS_EXACT_ESCAPE: u64 = 1;
const STATUS_EXACT_BEST_AT_BUDGET: u64 = 2;
const STATUS_NO_ESCAPE_WITHIN_EXACT_FRONTIER: u64 = 3;
const STATUS_BEAM_COMPLETE: u64 = 4;
const STATUS_BEAM_BEST_AT_BUDGET: u64 = 5;
const STATUS_SA_COMPLETE: u64 = 6;
const STATUS_SA_BEST_AT_BUDGET: u64 = 7;

const FLAG_TIME_BUDGET: u64 = 1;
const FLAG_EXP_BUDGET: u64 = 2;
const FLAG_LEN_CAP: u64 = 4;
const FLAG_COMPLETE: u64 = 8;
const FLAG_EARLY_ESCAPE: u64 = 16;

thread_local! {
    static LAST_ERROR: RefCell<CString> = RefCell::new(CString::new("").unwrap());
}

fn set_last_error(msg: &str) {
    let clean = msg.replace('\0', " ");
    LAST_ERROR.with(|e| {
        *e.borrow_mut() = CString::new(clean).unwrap_or_else(|_| CString::new("error").unwrap());
    });
}

#[no_mangle]
pub extern "C" fn qreach_last_error_ptr() -> *const c_char {
    LAST_ERROR.with(|e| e.borrow().as_ptr())
}

pub struct Engine {
    ruleset: RuleSet,
    interner: RefCell<AngleInterner>,
}

struct Node {
    start: u32,
    len: u32,
    parent: u32,
    cost: i64,
    depth: u32,
    tag: u32,
    loc: u32,
}

struct Core {
    arena: Vec<u64>,
    nodes: Vec<Node>,
    expanded: u64,
    generated: u64,
    pruned: u64,
    best_cost: i64,
    best_node: usize,
}

impl Core {
    fn new(init: &[u64], cost: i64) -> Self {
        let mut c = Self {
            arena: Vec::with_capacity(init.len() * 64),
            nodes: Vec::new(),
            expanded: 0,
            generated: 0,
            pruned: 0,
            best_cost: cost,
            best_node: 0,
        };
        c.push_node(init, 0, cost, 0, 0, 0);
        c
    }

    fn push_node(&mut self, gates: &[u64], parent: usize, cost: i64, depth: u32, tag: u32, loc: u32) -> usize {
        let start = self.arena.len() as u32;
        self.arena.extend_from_slice(gates);
        let len = gates.len() as u32;
        let id = self.nodes.len();
        self.nodes.push(Node { start, len, parent: parent as u32, cost, depth, tag, loc });
        id
    }

    #[inline]
    fn slice(&self, id: usize) -> &[u64] {
        let n = &self.nodes[id];
        &self.arena[n.start as usize..(n.start + n.len) as usize]
    }

    fn path_nodes(&self, mut id: usize) -> Vec<usize> {
        let mut out = Vec::new();
        while id != 0 {
            out.push(id);
            id = self.nodes[id].parent as usize;
        }
        out.reverse();
        out
    }

    fn path_depth(&self, id: usize) -> u32 { self.nodes[id].depth }
}

fn compute_cost(gates: &[u64], weights: &[i64]) -> i64 {
    let mut c = 0i64;
    for &g in gates { c += weights[(g & 0xff) as usize]; }
    c
}

struct ClockBudget {
    start: Instant,
    time_ms: f64,
    max_exp: u64,
    time_hit: bool,
    exp_hit: bool,
}

impl ClockBudget {
    fn new(max_exp: u64, time_ms: f64) -> Self {
        Self { start: Instant::now(), time_ms, max_exp, time_hit: false, exp_hit: false }
    }
    #[inline]
    fn check(&mut self, expanded: u64) -> bool {
        if self.max_exp > 0 && expanded >= self.max_exp {
            self.exp_hit = true;
            return true;
        }
        if self.time_ms > 0.0 && (expanded & 63) == 0 {
            if self.start.elapsed().as_secs_f64() * 1000.0 >= self.time_ms {
                self.time_hit = true;
                return true;
            }
        }
        false
    }
    fn flags(&self, complete: bool, early: bool, len_pruned: bool) -> u64 {
        let mut f = 0u64;
        if self.time_hit { f |= FLAG_TIME_BUDGET; }
        if self.exp_hit { f |= FLAG_EXP_BUDGET; }
        if len_pruned { f |= FLAG_LEN_CAP; }
        if complete { f |= FLAG_COMPLETE; }
        if early { f |= FLAG_EARLY_ESCAPE; }
        f
    }
}

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: usize) -> usize {
        if n <= 1 { 0 } else { (self.next() % n as u64) as usize }
    }
    fn unit(&mut self) -> f64 {
        (self.next() >> 11) as f64 * (1.0 / 9007199254740992.0)
    }
}

struct SearchOutcome {
    status: u64,
    flags: u64,
    reason: u64, // 0 none, 1 state_budget, 2 time_budget
    extra: u64,
    best_node: usize,
    core: Core,
    bind_calls: u64,
    bind_ok: u64,
}

// ---------------------------------------------------------------- BFS

fn run_bfs(
    rs: &RuleSet, interner: &mut AngleInterner, init: &[u64],
    num_qubits: u32, horizon: u32, max_exp: u64, time_ms: f64,
    stop_on_escape: bool, max_gates_user: u32,
) -> SearchOutcome {
    let initial_cost = compute_cost(init, &rs.weights);
    let mut core = Core::new(init, initial_cost);
    if horizon == 0 {
        return SearchOutcome {
            status: STATUS_NO_ESCAPE_WITHIN_EXACT_FRONTIER,
            flags: FLAG_COMPLETE,
            reason: 0, extra: 0, best_node: 0, core, bind_calls: 0, bind_ok: 0,
        };
    }
    // A state at depth <= horizon has length <= init.len() + horizon * max_step_len_inc.
    // Using this bound means automatic max_gates NEVER prunes a horizon-reachable state.
    let max_gates = if max_gates_user > 0 {
        max_gates_user as usize
    } else {
        (init.len() + (horizon as usize).saturating_mul(rs.max_step_len_inc)).min(65536)
    };

    let mut visited = VisitedTable::with_capacity(if max_exp > 0 { max_exp.min(500_000) as usize } else { 65_536 });
    let root_h = hash_gates(init);
    visited.insert(root_h, 0);

    let mut budget = ClockBudget::new(max_exp, time_ms);
    let mut estats = ExpandStats::default();
    let mut scratch = Vec::with_capacity(init.len() + 16);
    let mut cur_buf: Vec<u64> = Vec::with_capacity(init.len() + 16);
    let mut head = 0usize;
    let mut early_escape = false;
    let mut truncated = false;

    while head < core.nodes.len() {
        if core.nodes.len() >= 1_000_000 || core.arena.len() >= 24_000_000 {
            budget.exp_hit = true;
            truncated = true;
            break;
        }
        let depth = core.nodes[head].depth;
        if depth >= horizon { break; }
        if budget.check(core.expanded) {
            truncated = true;
            break;
        }
        core.expanded += 1;
        cur_buf.clear();
        cur_buf.extend_from_slice(core.slice(head));
        let cur = cur_buf.as_slice();
        let cur_cost = core.nodes[head].cost;
        let cur_depth = depth;

        let env = ExpandEnv { rs, num_qubits, max_gates };
        expand(&env, interner, cur, cur_cost, &mut scratch, &mut estats, &mut |child, ccost, tag, loc| {
            let h = hash_gates(child);
            visited.maybe_grow();
            let (slot_idx, existing) = visited.lookup(h, child, &core.nodes, &core.arena);
            if existing.is_some() {
                core.pruned += 1;
                return true;
            }
            let nid = core.push_node(child, head, ccost, cur_depth + 1, tag as u32, loc);
            visited.insert_at(slot_idx, h, nid);
            if ccost < core.best_cost {
                core.best_cost = ccost;
                core.best_node = nid;
            }
            if stop_on_escape && ccost < initial_cost {
                core.best_cost = ccost;
                core.best_node = nid;
                early_escape = true;
                return false;
            }
            true
        });
        if early_escape { break; }
        head += 1;
    }

    core.generated = estats.generated;
    core.pruned += estats.pruned_len;
    let len_pruned = estats.pruned_len > 0;
    let complete = !truncated;
    let status = if early_escape || (!truncated && core.best_cost < initial_cost) {
        STATUS_EXACT_ESCAPE
    } else if truncated {
        STATUS_EXACT_BEST_AT_BUDGET
    } else {
        STATUS_NO_ESCAPE_WITHIN_EXACT_FRONTIER
    };
    let reason = if budget.time_hit { 2 } else if budget.exp_hit { 1 } else { 0 };
    SearchOutcome {
        status,
        flags: budget.flags(complete && !early_escape, early_escape, len_pruned && max_gates_user > 0),
        reason,
        extra: core.nodes.len() as u64,
        best_node: core.best_node,
        core,
        bind_calls: estats.bind_calls,
        bind_ok: estats.bind_ok,
    }
}

// ---------------------------------------------------------------- IDA* (exact escape depth)

struct TransTable {
    hashes: Vec<u64>,
    nodes: Vec<u32>,
    rems: Vec<u32>,
    mask: usize,
    count: usize,
    arena: Vec<u64>,
    spans: Vec<(u32, u32)>,
}

impl TransTable {
    fn new() -> Self {
        let cap = 65536usize;
        Self {
            hashes: vec![0; cap], nodes: vec![0; cap], rems: vec![0; cap],
            mask: cap - 1, count: 0, arena: Vec::new(), spans: Vec::new(),
        }
    }

    fn slice_of(&self, idx: usize) -> &[u64] {
        let (s, l) = self.spans[idx];
        &self.arena[s as usize..(s + l) as usize]
    }

    /// True if `slice` already failed exhaustively with remaining budget >= `rem`.
    fn failed(&self, hash: u64, slice: &[u64], rem: u32) -> bool {
        let mut idx = (hash as usize) & self.mask;
        loop {
            let h = self.hashes[idx];
            if h == 0 { return false; }
            if h == hash {
                let slot = (self.nodes[idx] - 1) as usize;
                if self.rems[idx] >= rem && self.slice_of(slot) == slice {
                    return true;
                }
            }
            idx = (idx + 1) & self.mask;
        }
    }

    fn record_failure(&mut self, hash: u64, slice: &[u64], rem: u32) {
        if (self.count + 1) * 10 >= (self.mask + 1) * 7 {
            self.grow();
        }
        let mut idx = (hash as usize) & self.mask;
        loop {
            let h = self.hashes[idx];
            if h == 0 {
                let new_span_idx = self.spans.len();
                self.spans.push((self.arena.len() as u32, slice.len() as u32));
                self.arena.extend_from_slice(slice);
                self.hashes[idx] = hash;
                self.nodes[idx] = (new_span_idx + 1) as u32;
                self.rems[idx] = rem;
                self.count += 1;
                return;
            }
            if h == hash {
                let slot = (self.nodes[idx] - 1) as usize;
                if self.slice_of(slot) == slice {
                    if rem > self.rems[idx] { self.rems[idx] = rem; }
                    return;
                }
            }
            idx = (idx + 1) & self.mask;
        }
    }

    fn grow(&mut self) {
        let new_cap = (self.mask + 1) * 2;
        let old_h = std::mem::replace(&mut self.hashes, vec![0; new_cap]);
        let old_n = std::mem::replace(&mut self.nodes, vec![0; new_cap]);
        let old_r = std::mem::replace(&mut self.rems, vec![0; new_cap]);
        self.mask = new_cap - 1;
        for i in 0..old_h.len() {
            if old_h[i] != 0 {
                let mut idx = (old_h[i] as usize) & self.mask;
                while self.hashes[idx] != 0 { idx = (idx + 1) & self.mask; }
                self.hashes[idx] = old_h[i];
                self.nodes[idx] = old_n[i];
                self.rems[idx] = old_r[i];
            }
        }
    }
}

struct DfsCtx<'a> {
    rs: &'a RuleSet,
    interner: &'a mut AngleInterner,
    num_qubits: u32,
    max_gates: usize,
    target_cost: i64, // initial_cost - 1
    max_drop: i64,
    budget: &'a mut ClockBudget,
    trans: TransTable,
    expanded: u64,
    generated: u64,
    pruned: u64,
    len_pruned: u64,
    resource_limited: bool,
    // stack of (gates, cost); actions stack parallel for path witness
    stack_states: Vec<Vec<u64>>,
    stack_actions: Vec<(u32, u32)>,
    best_depth: u32,
    best_cost: i64,
    best_states: Vec<Vec<u64>>,
    best_actions: Vec<(u32, u32)>,
}

impl<'a> DfsCtx<'a> {
    fn lower_bound_steps(&self, cost: i64) -> u32 {
        let need = cost - self.target_cost;
        if need <= 0 { return 0; }
        if self.max_drop <= 0 { return u32::MAX / 4; }
        ((need + self.max_drop - 1) / self.max_drop) as u32
    }

    fn dfs(&mut self, cost: i64, depth: u32, limit: u32) {
        if self.resource_limited { return; }
        if cost <= self.target_cost {
            let better = self.best_states.is_empty()
                || depth < self.best_depth
                || (depth == self.best_depth && cost < self.best_cost);
            if better {
                self.best_depth = depth;
                self.best_cost = cost;
                self.best_states = self.stack_states[1..].to_vec();
                self.best_actions = self.stack_actions.clone();
            }
            return;
        }
        // Prune if we already have an improving path and this branch cannot beat it.
        if !self.best_states.is_empty() && depth >= self.best_depth {
            self.pruned += 1;
            return;
        }
        if depth >= limit { return; }
        if self.budget.check(self.expanded) {
            self.resource_limited = true;
            return;
        }

        let eff_cap = if self.best_states.is_empty() { limit } else { self.best_depth.saturating_sub(1) }.min(limit);
        if depth >= eff_cap { return; }
        let rem = eff_cap - depth;
        let lb = self.lower_bound_steps(cost);
        if lb > rem {
            self.pruned += 1;
            return;
        }

        let cur = self.stack_states.last().unwrap().clone();
        let h = hash_gates(&cur);
        if self.trans.failed(h, &cur, rem) {
            self.pruned += 1;
            return;
        }

        self.expanded += 1;
        let entry_best_depth = self.best_depth;
        let env = ExpandEnv { rs: self.rs, num_qubits: self.num_qubits, max_gates: self.max_gates };
        let mut estats = ExpandStats::default();
        let mut scratch = Vec::with_capacity(cur.len() + 8);
        let parent_cost = cost;
        let mut children_buf: Vec<(Vec<u64>, i64, u32, u32)> = Vec::new();
        expand(&env, self.interner, &cur, parent_cost, &mut scratch, &mut estats, &mut |child, ccost, tag, loc| {
            children_buf.push((child.to_vec(), ccost, tag as u32, loc));
            true
        });
        self.generated += estats.generated;
        self.len_pruned += estats.pruned_len;
        self.pruned += estats.pruned_len;

        for (cg, cc, tg, lc) in children_buf.into_iter() {
            if self.resource_limited { break; }
            let nd = depth + 1;
            self.stack_states.push(cg);
            self.stack_actions.push((tg, lc));
            self.dfs(cc, nd, limit);
            self.stack_states.pop();
            self.stack_actions.pop();
        }

        // Record failure for budget `rem` only if the subtree was exhaustive under the
        // effective depth cap (i.e. best_depth did not tighten mid-loop) and not resource-cut.
        if !self.resource_limited && self.best_depth == entry_best_depth {
            self.trans.record_failure(h, &cur, rem);
        }
    }
}

fn run_ida(
    rs: &RuleSet, interner: &mut AngleInterner, init: &[u64],
    num_qubits: u32, horizon: u32, max_exp: u64, time_ms: f64,
    max_gates_user: u32,
) -> SearchOutcome {
    let initial_cost = compute_cost(init, &rs.weights);
    let max_gates = if max_gates_user > 0 {
        max_gates_user as usize
    } else {
        (init.len() + (horizon as usize).saturating_mul(rs.max_step_len_inc)).min(65536)
    };
    let mut budget = ClockBudget::new(max_exp, time_ms);
    let mut core = Core::new(init, initial_cost);
    let mut ctx = DfsCtx {
        rs,
        interner,
        num_qubits,
        max_gates,
        target_cost: initial_cost - 1,
        max_drop: rs.max_step_cost_drop,
        budget: &mut budget,
        trans: TransTable::new(),
        expanded: 0,
        generated: 0,
        pruned: 0,
        len_pruned: 0,
        resource_limited: false,
        stack_states: vec![init.to_vec()],
        stack_actions: Vec::new(),
        best_depth: u32::MAX,
        best_cost: i64::MAX,
        best_states: Vec::new(),
        best_actions: Vec::new(),
    };

    let mut iterations = 0u64;
    if horizon > 0 {
        let mut limit = 1u32.max(ctx.lower_bound_steps(initial_cost).min(horizon));
        while limit <= horizon {
            iterations += 1;
            ctx.dfs(initial_cost, 0, limit);
            if ctx.resource_limited || !ctx.best_states.is_empty() {
                // If solution found cleanly at this limit, minimum depth is proven provided
                // all smaller limits completed (they did: loop only reaches L after L-1 clean).
                break;
            }
            limit += 1;
        }
    }

    // Materialize best path into core arena so output encoding is uniform.
    if !ctx.best_states.is_empty() {
        let mut parent = 0usize;
        for (step, st) in ctx.best_states.iter().enumerate() {
            let (tg, lc) = ctx.best_actions[step];
            let nid = core.push_node(st, parent, compute_cost(st, &rs.weights), (step + 1) as u32, tg, lc);
            parent = nid;
            if compute_cost(st, &rs.weights) < core.best_cost {
                core.best_cost = compute_cost(st, &rs.weights);
                core.best_node = nid;
            }
        }
    }

    let resource_limited = ctx.resource_limited;
    let found = core.best_cost < initial_cost;
    let status = if found && !resource_limited {
        STATUS_EXACT_ESCAPE
    } else if resource_limited || found {
        STATUS_EXACT_BEST_AT_BUDGET
    } else {
        STATUS_NO_ESCAPE_WITHIN_EXACT_FRONTIER
    };
    core.expanded = ctx.expanded;
    core.generated = ctx.generated;
    core.pruned = ctx.pruned;
    let len_pruned = ctx.len_pruned;
    drop(ctx);
    let reason = if budget.time_hit { 2 } else if budget.exp_hit { 1 } else { 0 };
    let flags = budget.flags(!resource_limited, false, len_pruned > 0 && max_gates_user > 0);
    SearchOutcome { status, flags, reason, extra: iterations, best_node: core.best_node, core, bind_calls: 0, bind_ok: 0 }
}

// ---------------------------------------------------------------- Beam search

fn run_beam(
    rs: &RuleSet, interner: &mut AngleInterner, init: &[u64],
    num_qubits: u32, max_depth: u32, max_exp: u64, time_ms: f64,
    beam_width: u32, seed: u64, max_gates_user: u32,
) -> SearchOutcome {
    let initial_cost = compute_cost(init, &rs.weights);
    let mut core = Core::new(init, initial_cost);
    let max_gates = if max_gates_user > 0 { max_gates_user as usize } else { init.len() + 16 };
    let bw = (beam_width.max(1)) as usize;
    let mut budget = ClockBudget::new(max_exp, time_ms);
    let mut estats = ExpandStats::default();
    let mut scratch = Vec::with_capacity(init.len() + 16);
    let env = ExpandEnv { rs, num_qubits, max_gates };
    let mut beam: Vec<usize> = vec![0];
    let mut layer_seen = VisitedTable::with_capacity(bw * 64);
    let mut cand_ids: Vec<usize> = Vec::new();
    let mut truncated = false;
    let mut completed_layers = 0u64;

    for step in 0..max_depth {
        layer_seen.clear();
        cand_ids.clear();
        for &nid in &beam {
            if budget.check(core.expanded) {
                truncated = true;
                break;
            }
            core.expanded += 1;
            let cur = core.slice(nid).to_vec();
            let ccost = core.nodes[nid].cost;
            expand(&env, interner, &cur, ccost, &mut scratch, &mut estats, &mut |child, cc, tag, loc| {
                let h = hash_gates(child);
                layer_seen.maybe_grow();
                let (slot_idx, existing) = layer_seen.lookup(h, child, &core.nodes, &core.arena);
                if existing.is_some() {
                    core.pruned += 1;
                    return true;
                }
                let cid = core.push_node(child, nid, cc, (step + 1) as u32, tag as u32, loc);
                layer_seen.insert_at(slot_idx, h, cid);
                cand_ids.push(cid);
                true
            });
            if core.nodes.len() > 1_000_000 || core.arena.len() > 24_000_000 {
                budget.exp_hit = true;
                truncated = true;
                break;
            }
        }
        if cand_ids.is_empty() { break; }
        // Track global best across all generated candidates, not only surviving beam.
        for &cid in &cand_ids {
            let c = core.nodes[cid].cost;
            if c < core.best_cost || (c == core.best_cost && core.nodes[cid].depth < core.nodes[core.best_node].depth) {
                core.best_cost = c;
                core.best_node = cid;
            }
        }
        completed_layers = (step + 1) as u64;

        if cand_ids.len() > bw {
            cand_ids.select_nth_unstable_by(bw, |&a, &b| beam_cmp(&core, a, b, seed, step));
            cand_ids.truncate(bw);
        }
        cand_ids.sort_by(|&a, &b| beam_cmp(&core, a, b, seed, step));
        beam.clear();
        beam.extend_from_slice(&cand_ids);
        if truncated { break; }
    }
    core.generated = estats.generated;
    let status = if truncated || budget.exp_hit || budget.time_hit {
        STATUS_BEAM_BEST_AT_BUDGET
    } else {
        STATUS_BEAM_COMPLETE
    };
    let reason = if budget.time_hit { 2 } else if budget.exp_hit { 1 } else { 0 };
    let flags = budget.flags(!truncated && !budget.exp_hit && !budget.time_hit, false, estats.pruned_len > 0 && max_gates_user > 0);
    SearchOutcome { status, flags, reason, extra: completed_layers, best_node: core.best_node, core, bind_calls: 0, bind_ok: 0 }
}

fn beam_cmp(core: &Core, a: usize, b: usize, seed: u64, step: u32) -> std::cmp::Ordering {
    let ca = core.nodes[a].cost;
    let cb = core.nodes[b].cost;
    if ca != cb { return ca.cmp(&cb); }
    let da = core.nodes[a].depth;
    let db = core.nodes[b].depth;
    if da != db { return da.cmp(&db); }
    let ha = mix64(hash_gates(core.slice(a)) ^ seed ^ (step as u64).wrapping_mul(0x9e3779b97f4a7c15));
    let hb = mix64(hash_gates(core.slice(b)) ^ seed ^ (step as u64).wrapping_mul(0x9e3779b97f4a7c15));
    ha.cmp(&hb)
}

// ---------------------------------------------------------------- Simulated annealing / random-restart plateau escape

fn run_sa(
    rs: &RuleSet, interner: &mut AngleInterner, init: &[u64],
    num_qubits: u32, max_steps: u64, time_ms: f64,
    temperature: f64, cooling: f64, restart_steps: u64, seed: u64, max_gates_user: u32,
) -> SearchOutcome {
    let initial_cost = compute_cost(init, &rs.weights);
    let max_gates = if max_gates_user > 0 { max_gates_user as usize } else { init.len() + 24 };
    let steps_limit = if max_steps > 0 {
        max_steps
    } else if time_ms > 0.0 {
        u64::MAX
    } else {
        // No expansion cap and no time budget: keep a finite safety cap so the
        // annealing loop below always terminates (matches the search-layer default).
        200_000
    };
    let mut budget = ClockBudget::new(steps_limit, time_ms);
    let mut rng = Rng(seed ^ 0xa076_1d64_78bd_642f);
    let env = ExpandEnv { rs, num_qubits, max_gates };
    let mut estats = ExpandStats::default();
    let mut scratch = Vec::with_capacity(init.len() + 16);

    // Memory-light walk: never store all random-walk states in an arena. Keep only the
    // current segment stack (cleared on restart) and the best-ever witness path.
    let mut cur_gates: Vec<u64> = init.to_vec();
    let mut cur_cost = initial_cost;
    let mut best_cost = initial_cost;
    let mut best_states: Vec<Vec<u64>> = Vec::new(); // non-root states along best witness path
    let mut best_tags: Vec<u32> = Vec::new();
    let mut best_locs: Vec<u32> = Vec::new();

    let mut walk_states: Vec<Vec<u64>> = Vec::new();
    let mut walk_tags: Vec<u32> = Vec::new();
    let mut walk_locs: Vec<u32> = Vec::new();

    let mut temp = temperature.max(1e-6);
    let cool = if cooling > 0.0 && cooling <= 1.0 { cooling } else { 0.9995 };
    let restart_limit = if restart_steps > 0 { restart_steps } else { 4000 };
    let mut since_best = 0u64;
    let mut restarts = 0u64;
    let mut expanded = 0u64;
    let mut tabu = [0u64; 128];
    let mut tabu_pos = 0usize;

    loop {
        if budget.check(expanded) { break; }
        expanded += 1;
        let mut count = 0usize;
        let mut pick: Vec<u64> = Vec::new();
        let mut pick_cost = cur_cost;
        let mut pick_tag = 0u32;
        let mut pick_loc = 0u32;
        expand(&env, interner, &cur_gates, cur_cost, &mut scratch, &mut estats, &mut |child, cc, tg, lc| {
            count += 1;
            if count == 1 || rng.below(count) == 0 {
                pick.clear();
                pick.extend_from_slice(child);
                pick_cost = cc;
                pick_tag = tg as u32;
                pick_loc = lc;
            }
            true
        });
        if count == 0 || pick.is_empty() {
            since_best += 1;
        } else {
            let h = hash_gates(&pick);
            let mut in_tabu = false;
            for &th in &tabu { if th == h { in_tabu = true; break; } }
            let delta = pick_cost - cur_cost;
            let accept = if in_tabu && pick_cost >= best_cost {
                false
            } else if delta <= 0 {
                true
            } else {
                let p = (-(delta as f64) / temp).exp();
                rng.unit() < p
            };
            if accept {
                cur_gates.clear();
                cur_gates.extend_from_slice(&pick);
                cur_cost = pick_cost;
                tabu[tabu_pos] = h;
                tabu_pos = (tabu_pos + 1) % 128;
                walk_states.push(cur_gates.clone());
                walk_tags.push(pick_tag);
                walk_locs.push(pick_loc);
                if pick_cost < best_cost {
                    best_cost = pick_cost;
                    best_states = walk_states.clone();
                    best_tags = walk_tags.clone();
                    best_locs = walk_locs.clone();
                    since_best = 0;
                } else {
                    since_best += 1;
                }
            } else {
                since_best += 1;
            }
        }
        temp = (temp * cool).max(1e-6);
        if since_best >= restart_limit {
            since_best = 0;
            restarts += 1;
            temp = temperature.max(1e-6);
            tabu = [0u64; 128];
            if !best_states.is_empty() && rng.below(2) == 0 {
                // Restart from best-ever witness endpoint (elite basin).
                walk_states = best_states.clone();
                walk_tags = best_tags.clone();
                walk_locs = best_locs.clone();
                cur_gates = best_states.last().unwrap().clone();
                cur_cost = best_cost;
            } else {
                walk_states.clear();
                walk_tags.clear();
                walk_locs.clear();
                cur_gates.clear();
                cur_gates.extend_from_slice(init);
                cur_cost = initial_cost;
            }
        }
    }

    // Materialize only the best witness path into Core for uniform result encoding.
    let mut core = Core::new(init, initial_cost);
    let mut parent = 0usize;
    let mut best_node = 0usize;
    for (i, st) in best_states.iter().enumerate() {
        let c = compute_cost(st, &rs.weights);
        parent = core.push_node(st, parent, c, (i + 1) as u32, best_tags[i], best_locs[i]);
        best_node = parent;
    }
    core.best_cost = best_cost;
    core.best_node = best_node;
    core.expanded = expanded;
    core.generated = estats.generated;

    let time_hit = budget.time_hit;
    let status = if time_hit || budget.exp_hit { STATUS_SA_BEST_AT_BUDGET } else { STATUS_SA_COMPLETE };
    let reason = if time_hit { 2 } else if budget.exp_hit { 1 } else { 0 };
    SearchOutcome {
        status,
        flags: budget.flags(!time_hit, false, estats.pruned_len > 0 && max_gates_user > 0),
        reason, extra: restarts, best_node, core, bind_calls: 0, bind_ok: 0,
    }
}

// ---------------------------------------------------------------- Serialization & FFI

fn write_external_gates(out: &mut Vec<u64>, gates: &[u64], interner: &AngleInterner) {
    for &g in gates {
        out.push(g & 0xffff_ffff);
        let id = (g >> 32) as u32;
        out.push(if id == 0 { NAN_ANGLE_BITS } else { interner.values[id as usize].to_bits() });
    }
}

fn run_search_inner(
    engine: &Engine,
    input_ptr: *const u64,
    n_input: usize,
    num_qubits: u32,
    method: u32,
    horizon: u32,
    max_expansions: u64,
    time_budget_ms: f64,
    beam_width: u32,
    stop_on_escape: u32,
    max_gates: u32,
    seed: u64,
    sa_temperature: f64,
    sa_cooling: f64,
    sa_restart: u64,
) -> Result<Vec<u64>, String> {
    if input_ptr.is_null() && n_input > 0 { return Err("null_input_pointer".into()); }
    if num_qubits == 0 || num_qubits > 254 { return Err(format!("num_qubits_out_of_range:{num_qubits}")); }
    let n_words = n_input.checked_mul(2).ok_or_else(|| "input_too_large".to_string())?;
    // `from_raw_parts(null, 0)` is UB in Rust, and the Python binding passes a null
    // pointer when n_input == 0; use an empty slice directly in that case.
    let words: &[u64] = if n_input == 0 {
        &[]
    } else {
        unsafe { std::slice::from_raw_parts(input_ptr, n_words) }
    };
    let mut interner = engine.interner.borrow_mut();
    let mut init = Vec::with_capacity(n_input);
    for i in 0..n_input {
        let meta = words[2 * i];
        let abits = words[2 * i + 1];
        let q0v = ((meta >> 8) & 0xff) as u32;
        let q1v = ((meta >> 16) & 0xff) as u32;
        let q2v = ((meta >> 24) & 0xff) as u32;
        if q0v >= num_qubits || (q1v != 255 && q1v >= num_qubits) || (q2v != 255 && q2v >= num_qubits) {
            return Err(format!("gate_qubit_out_of_range:{q0v}"));
        }
        let aid = if abits == NAN_ANGLE_BITS { 0 } else { interner.intern(f64::from_bits(abits)) };
        init.push(meta | ((aid as u64) << 32));
    }

    let rs = &engine.ruleset;
    let outcome = match method {
        0 => run_bfs(rs, &mut interner, &init, num_qubits, horizon, max_expansions, time_budget_ms, stop_on_escape != 0, max_gates),
        1 => run_ida(rs, &mut interner, &init, num_qubits, horizon, max_expansions, time_budget_ms, max_gates),
        2 => run_beam(rs, &mut interner, &init, num_qubits, horizon.max(1), max_expansions, time_budget_ms, beam_width.max(1), seed, max_gates),
        3 => run_sa(rs, &mut interner, &init, num_qubits, max_expansions, time_budget_ms, sa_temperature, sa_cooling, sa_restart, seed, max_gates),
        _ => return Err(format!("unknown_method_code:{method}")),
    };

    let best_gates = outcome.core.slice(outcome.best_node).to_vec();
    let path_ids = outcome.core.path_nodes(outcome.best_node);
    let initial_cost = compute_cost(&init, &rs.weights);

    let mut out = Vec::with_capacity(64 + best_gates.len() * 2 + path_ids.len() * 8);
    out.resize(16, 0u64);
    out[0] = outcome.status;
    out[1] = outcome.flags;
    out[2] = initial_cost as u64;
    out[3] = outcome.core.best_cost as u64;
    out[4] = outcome.core.expanded;
    out[5] = outcome.core.generated;
    out[6] = outcome.core.pruned;
    out[7] = outcome.core.nodes.len() as u64;
    out[8] = path_ids.len() as u64;
    out[9] = best_gates.len() as u64;
    out[10] = outcome.extra;
    out[11] = outcome.reason;
    out[12] = outcome.core.path_depth(outcome.best_node) as u64;
    out[13] = outcome.bind_calls;
    out[14] = outcome.bind_ok;
    out[15] = 0;

    write_external_gates(&mut out, &best_gates, &interner);
    for &nid in &path_ids {
        let n = &outcome.core.nodes[nid];
        out.push(n.tag as u64);
        out.push(n.loc as u64);
    }
    for &nid in &path_ids {
        let sl = outcome.core.slice(nid);
        out.push(sl.len() as u64);
        write_external_gates(&mut out, sl, &interner);
    }
    Ok(out)
}

#[no_mangle]
pub extern "C" fn qreach_engine_new(ptr: *const u8, len: usize) -> *mut Engine {
    let res = catch_unwind(AssertUnwindSafe(|| {
        if ptr.is_null() || len == 0 { return Err("empty_config_buffer".to_string()); }
        let bytes = unsafe { std::slice::from_raw_parts(ptr, len) };
        RuleSet::from_bytes(bytes).map(|ruleset| Engine { ruleset, interner: RefCell::new(AngleInterner::new()) })
    }));
    match res {
        Ok(Ok(engine)) => Box::into_raw(Box::new(engine)),
        Ok(Err(e)) => { set_last_error(&e); ptr::null_mut() }
        Err(_) => { set_last_error("panic_in_qreach_engine_new"); ptr::null_mut() }
    }
}

#[no_mangle]
pub extern "C" fn qreach_engine_free(handle: *mut Engine) {
    if !handle.is_null() {
        unsafe { drop(Box::from_raw(handle)); }
    }
}

#[no_mangle]
pub extern "C" fn qreach_search(
    handle: *mut Engine,
    input_ptr: *const u64,
    n_input: usize,
    num_qubits: u32,
    method: u32,
    horizon: u32,
    max_expansions: u64,
    time_budget_ms: f64,
    beam_width: u32,
    stop_on_escape: u32,
    max_gates: u32,
    seed: u64,
    sa_temperature: f64,
    sa_cooling: f64,
    sa_restart: u64,
) -> *mut Vec<u64> {
    if handle.is_null() {
        set_last_error("null_engine_handle");
        return ptr::null_mut();
    }
    let engine = unsafe { &*handle };
    let res = catch_unwind(AssertUnwindSafe(|| {
        run_search_inner(
            engine, input_ptr, n_input, num_qubits, method, horizon, max_expansions,
            time_budget_ms, beam_width, stop_on_escape, max_gates, seed,
            sa_temperature, sa_cooling, sa_restart,
        )
    }));
    match res {
        Ok(Ok(v)) => Box::into_raw(Box::new(v)),
        Ok(Err(e)) => { set_last_error(&e); ptr::null_mut() }
        Err(_) => { set_last_error("panic_in_qreach_search"); ptr::null_mut() }
    }
}

#[no_mangle]
pub extern "C" fn qreach_result_data(ptr: *const Vec<u64>) -> *const u64 {
    if ptr.is_null() { return ptr::null(); }
    unsafe { (*ptr).as_ptr() }
}

#[no_mangle]
pub extern "C" fn qreach_result_len(ptr: *const Vec<u64>) -> usize {
    if ptr.is_null() { return 0; }
    unsafe { (*ptr).len() }
}

#[no_mangle]
pub extern "C" fn qreach_result_free(ptr: *mut Vec<u64>) {
    if !ptr.is_null() {
        unsafe { drop(Box::from_raw(ptr)); }
    }
}

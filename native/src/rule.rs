//! Rule representation, binary config parser, indexed matching and action expansion.

use std::collections::HashMap;
use std::hash::BuildHasherDefault;

use crate::table::{angles_equal, mix64, AngleInterner, MulHasher, UNMAPPED};

pub type SigMap = HashMap<u64, Vec<u32>, BuildHasherDefault<MulHasher>>;

const MAX_INDEXED_LHS: usize = 16;

/// Canonical qubit-topology + gate-type key: template/local qubit labels are
/// canonicalized by order of first appearance.  Two sequences share this key iff
/// there exists an injective qubit bijection matching operand positions — a true
/// exact prefilter with zero false negatives and zero topology-mismatch candidates.
#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub struct CanonKey {
    pub len: u8,
    pub ops: [u64; MAX_INDEXED_LHS],
}

impl Default for CanonKey {
    fn default() -> Self { Self { len: 0, ops: [0; MAX_INDEXED_LHS] } }
}

// angle_kind codes
pub const AK_NONE: u32 = 0;      // lhs: no constraint; rhs: angle None
pub const AK_SRC: u32 = 1;       // lhs: bind source param slot; rhs: source slot value
pub const AK_FIXED: u32 = 2;     // lhs: match fixed_angles[arg]; rhs: emit fixed_angles[arg]
pub const AK_EXPR: u32 = 3;      // rhs: evaluate target expr slot arg

// token kinds for target parameter expressions (RPN)
pub const TK_SRC: u64 = 0;
pub const TK_CONST: u64 = 1;
pub const TK_ADD: u64 = 2;
pub const TK_SUB: u64 = 3;
pub const TK_MUL: u64 = 4;
pub const TK_NEG: u64 = 5;
pub const TK_DIV: u64 = 6;

pub const BUILTIN_PAIR_SELF: u64 = 0x8000_0001;
pub const BUILTIN_PAIR_TTDG: u64 = 0x8000_0002;
pub const BUILTIN_PAIR_SSDG: u64 = 0x8000_0003;
pub const BUILTIN_PAIR_ROTM: u64 = 0x8000_0004;
pub const BUILTIN_PAIR_ROT0: u64 = 0x8000_0005;
pub const BUILTIN_EXCHANGE: u64 = 0x8001_0000;

pub const MAX_RULE_QUBITS: usize = 64;
pub const MAX_SRC_PARAMS: usize = 64;

#[derive(Clone, Copy, Debug)]
pub struct Token {
    pub kind: u64,
    pub payload: u64,
}

#[derive(Clone, Copy, Debug)]
pub struct TemplateOp {
    pub gt: u32,
    pub arity: u8,
    pub qs: [u8; 3], // 255 for absent
    pub angle_kind: u32,
    pub angle_arg: u32,
}

#[derive(Debug)]
pub struct Rule {
    pub num_qubits: u32,
    pub match_mode: u32, // 0 contiguous, 1 subsequence-safe
    pub lhs: Vec<TemplateOp>,
    pub rhs: Vec<TemplateOp>,
    pub fixed: Vec<f64>,
    pub exprs: Vec<Vec<Token>>,
    pub lhs_cost: i64,
    pub rhs_cost: i64,
}

pub struct RuleSet {
    pub rules: Vec<Rule>,
    pub weights: Vec<i64>,
    pub std_ids: [u32; 14],
    pub exchange_mode: u32,
    pub enable_pair: bool,
    pub sig_map: SigMap,
    pub canon_map: HashMap<CanonKey, Vec<u32>, BuildHasherDefault<MulHasher>>,
    pub has_long_rules: bool,
    pub lhs_lens: Vec<usize>,
    pub subseq_rules: Vec<u32>,
    pub max_step_len_inc: usize,
    pub max_step_cost_drop: i64,
}

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8]) -> Self { Self { buf, pos: 0 } }

    fn take(&mut self, n: usize) -> Result<&'a [u8], String> {
        if self.pos + n > self.buf.len() {
            return Err("config_buffer_truncated".into());
        }
        let s = &self.buf[self.pos..self.pos + n];
        self.pos += n;
        Ok(s)
    }

    fn u32(&mut self) -> Result<u32, String> {
        let b = self.take(4)?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn u64(&mut self) -> Result<u64, String> {
        let b = self.take(8)?;
        let mut a = [0u8; 8];
        a.copy_from_slice(b);
        Ok(u64::from_le_bytes(a))
    }

    fn i64(&mut self) -> Result<i64, String> { Ok(self.u64()? as i64) }

    fn f64(&mut self) -> Result<f64, String> { Ok(f64::from_bits(self.u64()?)) }

    fn string(&mut self) -> Result<String, String> {
        let n = self.u32()? as usize;
        let b = self.take(n)?;
        String::from_utf8(b.to_vec()).map_err(|e| format!("bad_utf8:{e}"))
    }
}

#[inline]
pub fn gt(g: u64) -> u32 { (g & 0xff) as u32 }
#[inline]
pub fn q0(g: u64) -> u8 { ((g >> 8) & 0xff) as u8 }
#[inline]
pub fn q1(g: u64) -> u8 { ((g >> 16) & 0xff) as u8 }
#[inline]
pub fn q2(g: u64) -> u8 { ((g >> 24) & 0xff) as u8 }
#[inline]
pub fn aid(g: u64) -> u32 { (g >> 32) as u32 }

#[inline]
pub fn pack_meta(gt: u32, a: u8, b: u8, c: u8) -> u64 {
    (gt as u64) | ((a as u64) << 8) | ((b as u64) << 16) | ((c as u64) << 24)
}

#[inline]
pub fn pack_gate(meta: u64, angle_id: u32) -> u64 {
    meta | ((angle_id as u64) << 32)
}

#[inline]
pub fn arity_of_qs(qs: [u8; 3]) -> u8 {
    if qs[1] == UNMAPPED { 1 } else if qs[2] == UNMAPPED { 2 } else { 3 }
}

impl RuleSet {
    pub fn from_bytes(buf: &[u8]) -> Result<Self, String> {
        let mut r = Reader::new(buf);
        if r.take(4)? != b"QCFG" {
            return Err("bad_config_magic".into());
        }
        let version = r.u32()?;
        if version != 1 {
            return Err(format!("unsupported_config_version:{version}"));
        }
        let mut std_ids = [0u32; 14];
        for id in &mut std_ids { *id = r.u32()?; }

        let exchange_mode = r.u32()?;
        let enable_pair = r.u32()? != 0;
        let n_names = r.u32()? as usize;
        if n_names > 255 {
            return Err("too_many_gate_types".into());
        }
        // Gate names in the config are only needed to advance/validate the cursor;
        // Rust matches and serializes by numeric gate_type_id.
        for _ in 0..n_names { r.string()?; }
        let mut weights = Vec::with_capacity(n_names);
        for _ in 0..n_names { weights.push(r.i64()?); }

        let n_rules = r.u32()? as usize;
        let mut rules = Vec::with_capacity(n_rules);
        let mut sig_map: SigMap = HashMap::with_capacity_and_hasher(n_rules * 2 + 16, BuildHasherDefault::<MulHasher>::default());
        let mut canon_map: HashMap<CanonKey, Vec<u32>, BuildHasherDefault<MulHasher>> = HashMap::with_capacity_and_hasher(n_rules * 2 + 16, BuildHasherDefault::<MulHasher>::default());
        let mut subseq_rules = Vec::new();
        let mut max_step_len_inc = 0usize;
        let mut max_step_cost_drop = 0i64;

        for _ in 0..n_rules {
            let nq = r.u32()?;
            let match_mode = r.u32()?;
            let lhs_len = r.u32()? as usize;
            let rhs_len = r.u32()? as usize;
            if nq as usize > MAX_RULE_QUBITS {
                return Err(format!("rule_num_qubits_exceeds_{MAX_RULE_QUBITS}"));
            }
            if lhs_len == 0 {
                return Err("empty_lhs_not_allowed".into());
            }
            let n_fixed = r.u32()? as usize;
            let mut fixed = Vec::with_capacity(n_fixed);
            for _ in 0..n_fixed { fixed.push(r.f64()?); }
            let n_exprs = r.u32()? as usize;
            let mut exprs = Vec::with_capacity(n_exprs);
            for _ in 0..n_exprs {
                let nt = r.u32()? as usize;
                let mut toks = Vec::with_capacity(nt);
                for _ in 0..nt { toks.push(Token { kind: r.u64()?, payload: r.u64()? }); }
                exprs.push(toks);
            }
            let mut lhs = Vec::with_capacity(lhs_len);
            let mut rhs = Vec::with_capacity(rhs_len);
            for i in 0..(lhs_len + rhs_len) {
                let gt = r.u32()?;
                let arity = r.u32()? as u8;
                let q0 = r.u32()?;
                let q1 = r.u32()?;
                let q2 = r.u32()?;
                let angle_kind = r.u32()?;
                let angle_arg = r.u32()?;
                if gt as usize >= n_names || !(1..=3).contains(&arity) {
                    return Err("rule_op_invalid_gate_type_or_arity".into());
                }
                let qs_u32 = [q0, q1, q2];
                let mut qs = [UNMAPPED; 3];
                for j in 0..arity as usize {
                    if qs_u32[j] >= nq {
                        return Err("rule_op_qubit_out_of_range".into());
                    }
                    qs[j] = qs_u32[j] as u8;
                }
                if angle_kind == AK_SRC && angle_arg as usize >= MAX_SRC_PARAMS {
                    return Err("too_many_source_params".into());
                }
                let op = TemplateOp { gt, arity, qs, angle_kind, angle_arg };
                if i < lhs_len { lhs.push(op); } else { rhs.push(op); }
            }
            let lhs_cost: i64 = lhs.iter().map(|o| weights[o.gt as usize]).sum();
            let rhs_cost: i64 = rhs.iter().map(|o| weights[o.gt as usize]).sum();
            let drop = lhs_cost - rhs_cost;
            if drop > max_step_cost_drop { max_step_cost_drop = drop; }
            if rhs_len > lhs_len && rhs_len - lhs_len > max_step_len_inc {
                max_step_len_inc = rhs_len - lhs_len;
            }
            let ridx = rules.len() as u32;
            if match_mode == 0 {
                if lhs_len <= MAX_INDEXED_LHS {
                    let key = canon_key_of_lhs(&lhs);
                    canon_map.entry(key).or_default().push(ridx);
                } else {
                    let key = sig_key_from_types(&lhs);
                    sig_map.entry(key).or_default().push(ridx);
                }
            } else {
                subseq_rules.push(ridx);
            }
            rules.push(Rule {
                num_qubits: nq, match_mode, lhs, rhs, fixed, exprs, lhs_cost, rhs_cost,
            });
        }

        let mut lhs_lens: Vec<usize> = rules.iter().filter(|r| r.match_mode == 0).map(|r| r.lhs.len()).collect();
        lhs_lens.sort_unstable();
        lhs_lens.dedup();

        if enable_pair {
            let max_w = weights.iter().copied().max().unwrap_or(1).max(0);
            max_step_cost_drop = max_step_cost_drop.max(2 * max_w);
        }

        let has_long_rules = lhs_lens.iter().any(|&l| l > MAX_INDEXED_LHS);
        Ok(Self {
            rules, weights, std_ids, exchange_mode, enable_pair,
            sig_map, canon_map, has_long_rules, lhs_lens, subseq_rules, max_step_len_inc, max_step_cost_drop,
        })
    }
}

#[inline]
fn pack_canon_op(gt_val: u32, qs: [u8; 3], arity: usize, seen: &mut [u8; 48], nd: &mut usize) -> u64 {
    let mut cq = [63u64; 3];
    for j in 0..arity {
        let q = qs[j];
        let mut found = 63usize;
        for k in 0..*nd {
            if seen[k] == q { found = k; break; }
        }
        if found == 63 {
            if *nd < 48 {
                seen[*nd] = q;
                found = *nd;
                *nd += 1;
            } else {
                found = 62;
            }
        }
        cq[j] = found as u64;
    }
    (gt_val as u64) | (cq[0] << 16) | (cq[1] << 22) | (cq[2] << 28)
}

fn canon_key_of_lhs(lhs: &[TemplateOp]) -> CanonKey {
    let mut key = CanonKey { len: lhs.len() as u8, ops: [0; MAX_INDEXED_LHS] };
    let mut seen = [0u8; 48];
    let mut nd = 0usize;
    for (i, op) in lhs.iter().enumerate() {
        key.ops[i] = pack_canon_op(op.gt, op.qs, op.arity as usize, &mut seen, &mut nd);
    }
    key
}

struct CanonStateBuf {
    map: [u8; 256],
    stamp_arr: [u32; 256],
    stamp: u32,
}

impl CanonStateBuf {
    fn new() -> Self { Self { map: [0; 256], stamp_arr: [0; 256], stamp: 0 } }

    #[inline]
    fn key_of(&mut self, slice: &[u64]) -> CanonKey {
        self.stamp = self.stamp.wrapping_add(1);
        if self.stamp == 0 {
            self.stamp_arr = [0; 256];
            self.stamp = 1;
        }
        let st = self.stamp;
        let mut key = CanonKey { len: slice.len() as u8, ops: [0; MAX_INDEXED_LHS] };
        let mut nd = 0u64;
        for (i, &g) in slice.iter().enumerate() {
            let qs = [q0(g) as usize, q1(g) as usize, q2(g) as usize];
            let arity = if qs[1] == UNMAPPED as usize { 1 } else if qs[2] == UNMAPPED as usize { 2 } else { 3 };
            let mut cq = [63u64; 3];
            for j in 0..arity {
                let q = qs[j];
                let v = if self.stamp_arr[q] == st {
                    self.map[q] as u64
                } else {
                    let v = nd;
                    nd += 1;
                    self.map[q] = v as u8;
                    self.stamp_arr[q] = st;
                    v
                };
                cq[j] = v;
            }
            key.ops[i] = (gt(g) as u64) | (cq[0] << 16) | (cq[1] << 22) | (cq[2] << 28);
        }
        key
    }
}

#[inline]
fn sig_key_from_types(ops: &[TemplateOp]) -> u64 {
    let mut h = 0x517c_c1b7_2722_0a95u64 ^ (ops.len() as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
    for op in ops {
        h ^= op.gt as u64;
        h = h.wrapping_mul(0xbf58_476d_1ce4_e5b9);
        h ^= h >> 29;
    }
    mix64(h)
}

#[inline]
fn sig_key_from_state(state: &[u64]) -> u64 {
    let mut h = 0x517c_c1b7_2722_0a95u64 ^ (state.len() as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
    for &g in state {
        h ^= gt(g) as u64;
        h = h.wrapping_mul(0xbf58_476d_1ce4_e5b9);
        h ^= h >> 29;
    }
    mix64(h)
}

pub fn eval_expr(tokens: &[Token], src_vals: &[f64; MAX_SRC_PARAMS]) -> f64 {
    let mut stack = [0.0f64; 64];
    let mut sp = 0usize;
    for t in tokens {
        match t.kind {
            TK_SRC => {
                let idx = t.payload as usize;
                if idx < MAX_SRC_PARAMS && sp < stack.len() { stack[sp] = src_vals[idx]; sp += 1; }
            }
            TK_CONST => {
                if sp < stack.len() { stack[sp] = f64::from_bits(t.payload); sp += 1; }
            }
            TK_ADD if sp >= 2 => { let b = stack[sp - 1]; stack[sp - 2] += b; sp -= 1; }
            TK_SUB if sp >= 2 => { let b = stack[sp - 1]; stack[sp - 2] -= b; sp -= 1; }
            TK_MUL if sp >= 2 => { let b = stack[sp - 1]; stack[sp - 2] *= b; sp -= 1; }
            TK_DIV if sp >= 2 => { let b = stack[sp - 1]; stack[sp - 2] /= b; sp -= 1; }
            TK_NEG if sp >= 1 => { stack[sp - 1] = -stack[sp - 1]; }
            _ => {}
        }
    }
    if sp > 0 { stack[sp - 1] } else { 0.0 }
}

#[derive(Default)]
pub struct ExpandStats {
    pub generated: u64,
    pub pruned_len: u64,
    pub bind_calls: u64,
    pub bind_ok: u64,
}

pub struct ExpandEnv<'a> {
    pub rs: &'a RuleSet,
    pub num_qubits: u32,
    pub max_gates: usize,
}

type EmitResult = bool; // true = keep expanding, false = stop expansion immediately

struct Emitter<'a, F: FnMut(&[u64], i64, u64, u32) -> EmitResult> {
    state: &'a [u64],
    scratch: &'a mut Vec<u64>,
    pos: usize,
    lhs_len: usize,
    rhs: &'a [TemplateOp],
    fixed: &'a [f64],
    exprs: &'a [Vec<Token>],
    src_vals: &'a [f64; MAX_SRC_PARAMS],
    interner: &'a mut AngleInterner,
    child_cost: i64,
    rule_tag: u64,
    location: u32,
    max_gates: usize,
    stats: &'a mut ExpandStats,
    emit: &'a mut F,
}

impl<'a, F: FnMut(&[u64], i64, u64, u32) -> EmitResult> Emitter<'a, F> {
    fn emit_mapping(&mut self, qmap: &[u8]) -> EmitResult {
        self.scratch.clear();
        self.scratch.extend_from_slice(&self.state[..self.pos]);
        for op in self.rhs {
            let qa = qmap[op.qs[0] as usize];
            let qb = if op.arity > 1 { qmap[op.qs[1] as usize] } else { UNMAPPED };
            let qc = if op.arity > 2 { qmap[op.qs[2] as usize] } else { UNMAPPED };
            let meta = pack_meta(op.gt, qa, qb, qc);
            let angle_id = match op.angle_kind {
                AK_NONE => 0,
                AK_SRC => self.interner.intern(self.src_vals[op.angle_arg as usize]),
                AK_FIXED => self.interner.intern(self.fixed[op.angle_arg as usize]),
                AK_EXPR => {
                    let val = eval_expr(&self.exprs[op.angle_arg as usize], self.src_vals);
                    self.interner.intern(val)
                }
                _ => 0,
            };
            self.scratch.push(pack_gate(meta, angle_id));
        }
        self.scratch.extend_from_slice(&self.state[self.pos + self.lhs_len..]);
        if self.scratch.len() > self.max_gates {
            self.stats.pruned_len += 1;
            return true;
        }
        if self.scratch.as_slice() == self.state {
            return true;
        }
        self.stats.generated += 1;
        (self.emit)(self.scratch.as_slice(), self.child_cost, self.rule_tag, self.location)
    }
}

/// Generation-stamped binding buffers: avoids clearing ~800 bytes per candidate rule.
struct BindBuf {
    fwd: [u8; MAX_RULE_QUBITS],
    fwd_s: [u32; MAX_RULE_QUBITS],
    rev: [u8; 256],
    rev_s: [u32; 256],
    src_vals: [f64; MAX_SRC_PARAMS],
    stamp: u32,
}

impl BindBuf {
    fn new() -> Self {
        Self {
            fwd: [UNMAPPED; MAX_RULE_QUBITS],
            fwd_s: [0; MAX_RULE_QUBITS],
            rev: [UNMAPPED; 256],
            rev_s: [0; 256],
            src_vals: [0.0; MAX_SRC_PARAMS],
            stamp: 0,
        }
    }

    fn next_stamp(&mut self) -> u32 {
        self.stamp = self.stamp.wrapping_add(1);
        if self.stamp == 0 {
            self.fwd_s = [0; MAX_RULE_QUBITS];
            self.rev_s = [0; 256];
            self.stamp = 1;
        }
        self.stamp
    }

    #[inline]
    fn fwd_at(&self, t: usize) -> u8 {
        if self.fwd_s[t] == self.stamp { self.fwd[t] } else { UNMAPPED }
    }

    #[inline]
    fn rev_at(&self, q: usize) -> u8 {
        if self.rev_s[q] == self.stamp { self.rev[q] } else { UNMAPPED }
    }

    fn base_map(&self, nq: usize) -> [u8; MAX_RULE_QUBITS] {
        let mut m = [UNMAPPED; MAX_RULE_QUBITS];
        for t in 0..nq { m[t] = self.fwd_at(t); }
        m
    }
}

fn bind_positions(
    r: &Rule,
    state: &[u64],
    positions: &[usize],
    interner: &AngleInterner,
    buf: &mut BindBuf,
) -> bool {
    let st = buf.next_stamp();
    let BindBuf { fwd, fwd_s, rev, rev_s, src_vals, .. } = buf;
    let mut seen: u64 = 0;

    for (op_idx, &pos) in positions.iter().enumerate() {
        let op = &r.lhs[op_idx];
        let g = state[pos];
        if gt(g) != op.gt { return false; }
        let aq = [q0(g), q1(g), q2(g)];
        for j in 0..op.arity as usize {
            let t = op.qs[j] as usize;
            let a = aq[j] as usize;
            if fwd_s[t] == st {
                if fwd[t] != a as u8 { return false; }
            } else {
                fwd_s[t] = st;
                fwd[t] = a as u8;
            }
            if rev_s[a] == st {
                if rev[a] != t as u8 { return false; }
            } else {
                rev_s[a] = st;
                rev[a] = t as u8;
            }
        }
        match op.angle_kind {
            AK_NONE => {}
            AK_SRC => {
                let id = aid(g);
                if id == 0 { return false; }
                let val = interner.value(id);
                let slot = op.angle_arg as usize;
                if slot >= MAX_SRC_PARAMS { return false; }
                let bit = 1u64 << slot;
                if seen & bit != 0 && !angles_equal(src_vals[slot], val) {
                    return false;
                }
                src_vals[slot] = val;
                seen |= bit;
            }
            AK_FIXED => {
                let id = aid(g);
                if id == 0 { return false; }
                if !angles_equal(interner.value(id), r.fixed[op.angle_arg as usize]) {
                    return false;
                }
            }
            _ => return false,
        }
    }
    true
}

fn gen_perms<F: FnMut(&[u8]) -> bool>(avail: &mut [u8], k: usize, pos: usize, chosen: &mut [u8], f: &mut F) -> bool {
    if pos == k {
        return f(&chosen[..k]);
    }
    for i in pos..avail.len() {
        avail.swap(pos, i);
        chosen[pos] = avail[pos];
        let cont = gen_perms(avail, k, pos + 1, chosen, f);
        avail.swap(pos, i);
        if !cont { return false; }
    }
    true
}

#[allow(clippy::too_many_arguments)]
fn emit_matched_rule<F: FnMut(&[u64], i64, u64, u32) -> EmitResult>(
    r: &Rule,
    ridx: u32,
    positions: &[usize],
    state: &[u64],
    parent_cost: i64,
    buf: &BindBuf,
    interner: &mut AngleInterner,
    env: &ExpandEnv,
    scratch: &mut Vec<u64>,
    stats: &mut ExpandStats,
    emit: &mut F,
) -> EmitResult {
    let src_vals: &[f64; MAX_SRC_PARAMS] = &buf.src_vals;
    let mut needed = [0u8; MAX_RULE_QUBITS];
    let mut nu = 0usize;
    for op in &r.rhs {
        for j in 0..op.arity as usize {
            let tq = op.qs[j];
            if buf.fwd_at(tq as usize) == UNMAPPED && !needed[..nu].contains(&tq) {
                needed[nu] = tq;
                nu += 1;
            }
        }
    }
    let mut avail_buf = [0u8; 256];
    let mut na = 0usize;
    for q in 0..env.num_qubits {
        if buf.rev_at(q as usize) == UNMAPPED {
            avail_buf[na] = q as u8;
            na += 1;
        }
    }
    if nu > na { return true; }

    let p0 = positions[0];
    let contig = positions.len() == 1 || positions[1..].iter().enumerate().all(|(i, &p)| p == positions[0] + i + 1);
    let child_cost = parent_cost - r.lhs_cost + r.rhs_cost;

    if contig {
        let mut emitter = Emitter {
            state,
            scratch,
            pos: p0,
            lhs_len: r.lhs.len(),
            rhs: &r.rhs,
            fixed: &r.fixed,
            exprs: &r.exprs,
            src_vals,
            interner,
            child_cost,
            rule_tag: ridx as u64,
            location: p0 as u32,
            max_gates: env.max_gates,
            stats,
            emit,
        };
        if nu == 0 {
            let base_map = buf.base_map(r.num_qubits as usize);
            emitter.emit_mapping(&base_map)
        } else {
            let mut base_map = buf.base_map(r.num_qubits as usize);
            let mut chosen = [0u8; MAX_RULE_QUBITS];
            gen_perms(&mut avail_buf[..na], nu, 0, &mut chosen, &mut |perm: &[u8]| {
                for j in 0..nu { base_map[needed[j] as usize] = perm[j]; }
                emitter.emit_mapping(&base_map)
            })
        }
    } else {
        // Subsequence-safe splice: place rhs at positions[0], delete selected positions.
        // Soundness precondition checked by caller: intervening unselected gates act on
        // qubits disjoint from all matched gates, so matched gates can be commuted left.
        //
        // RHS-only template qubits (nu > 0) are bound to arbitrary unmapped physical
        // qubits from `avail_buf`; `positions_disjoint_safe` only checks disjointness
        // from qubits used by the matched LHS gates, so an intervening unselected gate
        // may act on one of those newly chosen physical qubits. Placing the RHS before
        // such a gate reorders non-commuting gates -> unsound. Reject non-contiguous
        // matches for rules with RHS-only qubits. Contiguous matches (branch above)
        // skip no gates and remain unaffected.
        if nu > 0 {
            return true;
        }
        let n = state.len();
        let mut rhs_buf = Vec::with_capacity(r.rhs.len());
        let base_map = buf.base_map(r.num_qubits as usize);
        let build_and_emit = |qmap: &[u8],
                              rhs_buf: &mut Vec<u64>,
                              scratch: &mut Vec<u64>,
                              stats: &mut ExpandStats,
                              emit: &mut F,
                              interner: &mut AngleInterner| -> bool {
            rhs_buf.clear();
            for op in &r.rhs {
                let qa = qmap[op.qs[0] as usize];
                let qb = if op.arity > 1 { qmap[op.qs[1] as usize] } else { UNMAPPED };
                let qc = if op.arity > 2 { qmap[op.qs[2] as usize] } else { UNMAPPED };
                let meta = pack_meta(op.gt, qa, qb, qc);
                let angle_id = match op.angle_kind {
                    AK_NONE => 0,
                    AK_SRC => interner.intern(src_vals[op.angle_arg as usize]),
                    AK_FIXED => interner.intern(r.fixed[op.angle_arg as usize]),
                    AK_EXPR => {
                        let val = eval_expr(&r.exprs[op.angle_arg as usize], src_vals);
                        interner.intern(val)
                    }
                    _ => 0,
                };
                rhs_buf.push(pack_gate(meta, angle_id));
            }
            scratch.clear();
            scratch.extend_from_slice(&state[..p0]);
            scratch.extend_from_slice(rhs_buf);
            for (i, item) in state.iter().enumerate().take(n).skip(p0) {
                if !positions.contains(&i) { scratch.push(*item); }
            }
            if scratch.len() > env.max_gates {
                stats.pruned_len += 1;
                return true;
            }
            if scratch.as_slice() == state { return true; }
            stats.generated += 1;
            emit(scratch.as_slice(), child_cost, ridx as u64, p0 as u32)
        };
        build_and_emit(&base_map, &mut rhs_buf, scratch, stats, emit, interner)
    }
}

fn positions_disjoint_safe(positions: &[usize], state: &[u64]) -> bool {
    let mut bits = [0u64; 4];
    for &p in positions {
        let g = state[p];
        for q in [q0(g), q1(g), q2(g)] {
            if q != UNMAPPED {
                bits[(q / 64) as usize] |= 1u64 << (q % 64);
            }
        }
    }
    let p_first = positions[0];
    let p_last = *positions.last().unwrap_or(&p_first);
    for k in (p_first + 1)..p_last {
        if positions.contains(&k) { continue; }
        let g = state[k];
        for q in [q0(g), q1(g), q2(g)] {
            if q != UNMAPPED && (bits[(q / 64) as usize] & (1u64 << (q % 64))) != 0 {
                return false;
            }
        }
    }
    true
}

#[allow(clippy::too_many_arguments)]
fn subseq_dfs<F: FnMut(&[u64], i64, u64, u32) -> EmitResult>(
    r: &Rule, ridx: u32, depth: usize, start: usize,
    state: &[u64], parent_cost: i64,
    interner: &mut AngleInterner, env: &ExpandEnv,
    scratch: &mut Vec<u64>, stats: &mut ExpandStats, emit: &mut F,
    positions: &mut Vec<usize>,
    buf: &mut BindBuf,
) -> EmitResult {
    let m = r.lhs.len();
    let n = state.len();
    if depth == m {
        if positions_disjoint_safe(positions, state) && bind_positions(r, state, positions, interner, buf) {
            return emit_matched_rule(r, ridx, positions, state, parent_cost, buf, interner, env, scratch, stats, emit);
        }
        return true;
    }
    let remaining = m - depth;
    if n - start < remaining { return true; }
    let target_gt = r.lhs[depth].gt;
    for p in start..=(n - remaining) {
        if gt(state[p]) != target_gt { continue; }
        positions.push(p);
        let cont = subseq_dfs(r, ridx, depth + 1, p + 1, state, parent_cost, interner, env, scratch, stats, emit, positions, buf);
        positions.pop();
        if !cont { return false; }
    }
    true
}

#[inline]
fn qs_overlap(a: [u8; 3], b: [u8; 3]) -> bool {
    for &x in &a {
        if x == UNMAPPED { continue; }
        for &y in &b {
            if y == UNMAPPED { continue; }
            if x == y { return true; }
        }
    }
    false
}

#[inline]
fn same_qubit_set(a: [u8; 3], b: [u8; 3]) -> bool {
    let a_ar = arity_of_qs(a);
    let b_ar = arity_of_qs(b);
    if a_ar != b_ar { return false; }
    for i in 0..a_ar as usize {
        if !b[..b_ar as usize].contains(&a[i]) { return false; }
    }
    true
}

#[inline]
fn in_set(val: u32, set: &[u32]) -> bool { set.contains(&val) }

fn commutes_syntactic(l: u64, r: u64, std_ids: &[u32; 14], mode: u32) -> bool {
    let lq = [q0(l), q1(l), q2(l)];
    let rq = [q0(r), q1(r), q2(r)];
    let lg = gt(l);
    let rg = gt(r);
    let zfam = [std_ids[3], std_ids[10], std_ids[4], std_ids[5], std_ids[6], std_ids[7]];
    let xfam = [std_ids[1], std_ids[8]];

    if !qs_overlap(lq, rq) { return true; }
    if lg == rg && lq == rq && arity_of_qs(lq) == 1 { return true; }
    if lg == rg && lq == rq && in_set(lg, &[std_ids[8], std_ids[9], std_ids[10]]) { return true; }
    if in_set(lg, &zfam) && in_set(rg, &zfam) && lq == rq { return true; }
    if lg == std_ids[11] && in_set(rg, &zfam) && arity_of_qs(rq) == 1 && rq[0] == lq[0] { return true; }
    if rg == std_ids[11] && in_set(lg, &zfam) && arity_of_qs(lq) == 1 && lq[0] == rq[0] { return true; }
    if lg == std_ids[11] && in_set(rg, &xfam) && arity_of_qs(rq) == 1 && rq[0] == lq[1] { return true; }
    if rg == std_ids[11] && in_set(lg, &xfam) && arity_of_qs(lq) == 1 && lq[0] == rq[1] { return true; }
    if lg == std_ids[12] && in_set(rg, &zfam) && arity_of_qs(rq) == 1 && (rq[0] == lq[0] || rq[0] == lq[1]) { return true; }
    if rg == std_ids[12] && in_set(lg, &zfam) && arity_of_qs(lq) == 1 && (lq[0] == rq[0] || lq[0] == rq[1]) { return true; }
    if lg == std_ids[13] && rg == std_ids[13] && same_qubit_set(lq, rq) { return true; }
    if lg == std_ids[12] && rg == std_ids[12] && same_qubit_set(lq, rq) { return true; }

    if mode >= 2 && lg == std_ids[11] && rg == std_ids[11] {
        if lq[0] == rq[0] && lq[1] != rq[1] { return true; }
        if lq[1] == rq[1] && lq[0] != rq[0] { return true; }
    }
    false
}

/// Expand all legal successors of `state`, invoking `emit(child, cost, rule_tag, location)`
/// for each distinct splice candidate. `emit` returning `false` stops expansion immediately.
pub fn expand<F: FnMut(&[u64], i64, u64, u32) -> EmitResult>(
    env: &ExpandEnv,
    interner: &mut AngleInterner,
    state: &[u64],
    parent_cost: i64,
    scratch: &mut Vec<u64>,
    stats: &mut ExpandStats,
    emit: &mut F,
) {
    let n = state.len();
    let rs = env.rs;
    let mut stopped = false;
    let mut bind_buf = BindBuf::new();
    let mut canon_buf = CanonStateBuf::new();

    // 1. Indexed contiguous pattern rules via exact canonical qubit-topology index.
    {
        for &l_len in &rs.lhs_lens {
            if stopped { break; }
            if l_len == 0 || l_len > n || l_len > MAX_INDEXED_LHS { continue; }
            for pos in 0..=(n - l_len) {
                if stopped { break; }
                let key = canon_buf.key_of(&state[pos..pos + l_len]);
                if let Some(cands) = rs.canon_map.get(&key) {
                    for &ridx in cands {
                        let r = &rs.rules[ridx as usize];
                        if r.lhs.len() != l_len { continue; }
                        if !r.lhs.iter().zip(&state[pos..pos + l_len]).all(|(op, &g)| op.gt == gt(g)) {
                            continue;
                        }
                        if r.num_qubits > env.num_qubits { continue; }
                        let mut positions = [0usize; MAX_RULE_QUBITS];
                        for (i, p) in positions[..l_len].iter_mut().enumerate() { *p = pos + i; }
                        stats.bind_calls += 1;
                        if bind_positions(r, state, &positions[..l_len], interner, &mut bind_buf) {
                            stats.bind_ok += 1;
                            if !emit_matched_rule(r, ridx, &positions[..l_len], state, parent_cost, &bind_buf, interner, env, scratch, stats, emit) {
                                stopped = true;
                                break;
                            }
                        }
                    }
                }
            }
        }
    }

    // 1b. Long rules (lhs_len > 16) fallback gate-type signature index.
    if rs.has_long_rules && !stopped {
        for &l_len in &rs.lhs_lens {
            if l_len <= MAX_INDEXED_LHS || l_len > n { continue; }
            for pos in 0..=(n - l_len) {
                let key = sig_key_from_state(&state[pos..pos + l_len]);
                if let Some(cands) = rs.sig_map.get(&key) {
                    for &ridx in cands {
                        let r = &rs.rules[ridx as usize];
                        if r.lhs.len() != l_len { continue; }
                        if !r.lhs.iter().zip(&state[pos..pos + l_len]).all(|(op, &g)| op.gt == gt(g)) { continue; }
                        if r.num_qubits > env.num_qubits { continue; }
                        let positions: Vec<usize> = (pos..pos + l_len).collect();
                        stats.bind_calls += 1;
                        if bind_positions(r, state, &positions, interner, &mut bind_buf) {
                            stats.bind_ok += 1;
                            if !emit_matched_rule(r, ridx, &positions, state, parent_cost, &bind_buf, interner, env, scratch, stats, emit) {
                                stopped = true;
                                break;
                            }
                        }
                    }
                }
                if stopped { break; }
            }
            if stopped { break; }
        }
    }

    // 2. Optional subsequence-safe rules (explicit opt-in per rule).
    if !stopped {
        for &ridx in &rs.subseq_rules {
            let r = &rs.rules[ridx as usize];
            if r.num_qubits > env.num_qubits || r.lhs.len() > n { continue; }
            let mut positions = Vec::with_capacity(r.lhs.len());
            if !subseq_dfs(r, ridx, 0, 0, state, parent_cost, interner, env, scratch, stats, emit, &mut positions, &mut bind_buf) {
                stopped = true;
                break;
            }
        }
    }

    // 3. Pair simplifications (baseline pair_v1).
    if !stopped && rs.enable_pair && n >= 2 {
        let std = &rs.std_ids;
        for i in 0..(n - 1) {
            let l = state[i];
            let r = state[i + 1];
            if q0(l) != q0(r) || q1(l) != q1(r) || q2(l) != q2(r) { continue; }
            let lg = gt(l);
            let rg = gt(r);
            let self_inv = [std[0], std[1], std[2], std[3], std[11], std[12], std[13]];
            if lg == rg && in_set(lg, &self_inv) {
                scratch.clear();
                scratch.extend_from_slice(&state[..i]);
                scratch.extend_from_slice(&state[i + 2..]);
                if scratch.len() <= env.max_gates {
                    stats.generated += 1;
                    if !emit(scratch.as_slice(), parent_cost - 2 * rs.weights[lg as usize], BUILTIN_PAIR_SELF, i as u32) { return; }
                }
            } else if (lg == std[6] && rg == std[7]) || (lg == std[7] && rg == std[6]) {
                scratch.clear();
                scratch.extend_from_slice(&state[..i]);
                scratch.extend_from_slice(&state[i + 2..]);
                if scratch.len() <= env.max_gates {
                    stats.generated += 1;
                    if !emit(scratch.as_slice(), parent_cost - rs.weights[lg as usize] - rs.weights[rg as usize], BUILTIN_PAIR_TTDG, i as u32) { return; }
                }
            } else if (lg == std[4] && rg == std[5]) || (lg == std[5] && rg == std[4]) {
                scratch.clear();
                scratch.extend_from_slice(&state[..i]);
                scratch.extend_from_slice(&state[i + 2..]);
                if scratch.len() <= env.max_gates {
                    stats.generated += 1;
                    if !emit(scratch.as_slice(), parent_cost - rs.weights[lg as usize] - rs.weights[rg as usize], BUILTIN_PAIR_SSDG, i as u32) { return; }
                }
            } else if lg == rg && in_set(lg, &[std[8], std[9], std[10]]) {
                let la = if aid(l) == 0 { 0.0 } else { interner.value(aid(l)) };
                let ra = if aid(r) == 0 { 0.0 } else { interner.value(aid(r)) };
                let merged = crate::table::normalize_angle(la + ra);
                if merged.abs() <= crate::table::ANGLE_TOLERANCE {
                    scratch.clear();
                    scratch.extend_from_slice(&state[..i]);
                    scratch.extend_from_slice(&state[i + 2..]);
                    if scratch.len() <= env.max_gates {
                        stats.generated += 1;
                        if !emit(scratch.as_slice(), parent_cost - 2 * rs.weights[lg as usize], BUILTIN_PAIR_ROT0, i as u32) { return; }
                    }
                } else {
                    scratch.clear();
                    scratch.extend_from_slice(&state[..i]);
                    scratch.push(pack_gate(l & 0xffff_ffff, interner.intern(merged)));
                    scratch.extend_from_slice(&state[i + 2..]);
                    if scratch.len() <= env.max_gates {
                        stats.generated += 1;
                        if !emit(scratch.as_slice(), parent_cost - rs.weights[lg as usize], BUILTIN_PAIR_ROTM, i as u32) { return; }
                    }
                }
            }
        }
    }

    // 4. Adjacent commuting exchange (baseline structural_exchange_v1).
    if !stopped && rs.exchange_mode > 0 && n >= 2 {
        for i in 0..(n - 1) {
            if commutes_syntactic(state[i], state[i + 1], &rs.std_ids, rs.exchange_mode) {
                scratch.clear();
                scratch.extend_from_slice(&state[..i]);
                scratch.push(state[i + 1]);
                scratch.push(state[i]);
                scratch.extend_from_slice(&state[i + 2..]);
                if scratch.len() > env.max_gates { continue; }
                if scratch.as_slice() == state { continue; }
                stats.generated += 1;
                if !emit(scratch.as_slice(), parent_cost, BUILTIN_EXCHANGE, i as u32) { return; }
            }
        }
    }
}

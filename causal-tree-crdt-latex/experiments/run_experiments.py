"""Reproducible experiment suite for the Causal Tree CRDT paper.

Runs four deterministic verification and benchmark workloads:
0. Minimal semantic counterexamples (concurrent delete + insert / replacement / clock skew)
   and invariant validation rejection checks (missing precursor, causal timestamp, per-site timestamp).
1. Multi-topology, partition, out-of-order, and duplicate-delivery convergence fuzz suite
   plus CvRDT algebraic law checks (idempotence, commutativity, associativity) using
   canonical global atom sequence equivalence across baseline, hash-ablation, and indexed merges.
2. Time-scaling benchmarks (warmup + multi-replicate median/IQR + phase breakdown):
   (a) Divergent two-replica merge: naive linear O(W^3), hash-position ablation O(W^2),
       and binary-lifting indexed O(W log W), plus phase breakdown with cross-revision remapping.
   (b) Pure kernel InsertLocal O(N), end-to-end single-char edit O(N), update_cache O(N),
       char_index_for_atom O(V), and batch paste/replace O((k + l_del) * (N + k + l_del)).
3. Serialization size (S=5 sites, unified UTF-8 framing) & long-horizon tombstone accumulation study
   reporting both pure delete tombstone ratio and non-visible history ratio.
"""

from __future__ import annotations

import gc
import json
import os
import platform
import random
import statistics
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from causal_tree import (
    Atom,
    AtomKind,
    AtomValue,
    CausalTree,
    CausalTreeString,
    ValidationError,
    Weave,
    canonical_global_atoms,
    decode_compact_varint,
    encode_compact_varint,
    encode_mapped_fixed,
    encode_unmapped_uuid_fixed,
)


def _collect_env_metadata() -> Dict[str, object]:
    cpu_model = platform.processor() or "unknown"
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    return {
        "python_version": platform.python_version(),
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "cpu_model": cpu_model,
        "cpu_count": os.cpu_count(),
        "timer": "time.perf_counter",
        "gc_enabled": gc.isenabled(),
    }


def _summarize_samples(samples: List[float], digits: int = 3) -> Dict[str, float]:
    n = len(samples)
    med = statistics.median(samples)
    if n >= 4:
        q25, _, q75 = statistics.quantiles(samples, n=4)
        iqr = q75 - q25
    else:
        iqr = max(samples) - min(samples)
    return {
        "n": n,
        "median": round(med, digits),
        "iqr": round(iqr, digits),
        "mean": round(statistics.mean(samples), digits),
        "std": round(statistics.stdev(samples), digits) if n > 1 else 0.0,
    }


def make_uuid(idx: int) -> str:
    return f"site-{idx:04d}-uuid"


def verify_minimal_counterexamples() -> Dict[str, object]:
    """Construct and execute minimal counterexamples showing intention non-preservation."""
    # Example A: Site 1 deletes "bc" and inserts 'Y' after 'a' ("abcd" -> "aYd");
    # concurrently Site 2 inserts 'X' between 'b' and 'c' ("abXcd").
    base = CausalTree(make_uuid(1), clock=1)
    s_base = CausalTreeString(base)
    s_base.replace_range(0, 0, "abcd")

    r1 = base.copy()
    r1.site_index.add_site(make_uuid(2), clock=2)
    r2 = r1.copy()
    r2.weave.owner = r2.site_index.site_for_uuid(make_uuid(2))

    # Sync r1 and r2 initial state check
    assert CausalTreeString(r1).visible_text() == "abcd"
    assert CausalTreeString(r2).visible_text() == "abcd"

    # Site 1: delete 'b' and 'c' (e.g. two backspaces on "bc"), then insert 'Y' after 'a'
    s1 = CausalTreeString(r1)
    s1.replace_range(1, 2, "")  # deletes b, c -> "ad"
    s1.replace_range(1, 0, "Y")  # inserts Y after a -> "aYd"

    # Site 2 (concurrent): insert 'X' between 'b' and 'c' (cursor pos 2)
    s2 = CausalTreeString(r2)
    s2.replace_range(2, 0, "X")  # "abXcd"

    r1_view = s1.visible_text()
    r2_view = s2.visible_text()

    m12 = r1.copy()
    m12.integrate(r2, indexed=False)
    m21 = r2.copy()
    m21.integrate(r1, indexed=True)

    seq12 = [
        (
            a.atom_id,
            a.cause_id,
            a.timestamp,
            a.value.priority,
            a.value.kind.name,
            a.value.char,
        )
        for a in m12.weave.atoms
    ]
    seq21 = [
        (
            a.atom_id,
            a.cause_id,
            a.timestamp,
            a.value.priority,
            a.value.kind.name,
            a.value.char,
        )
        for a in m21.weave.atoms
    ]
    assert seq12 == seq21

    merged_text_a = CausalTreeString(m12).visible_text()

    # Example B: Pure range deletion ("abcd" -> "ad") vs concurrent insertion inside deleted span ("abXcd")
    base_p = CausalTree(make_uuid(1), clock=1)
    CausalTreeString(base_p).replace_range(0, 0, "abcd")
    base_p.site_index.add_site(make_uuid(2), clock=2)
    rp1 = base_p.copy()
    rp2 = base_p.copy()
    rp2.weave.owner = rp2.site_index.site_for_uuid(make_uuid(2))
    CausalTreeString(rp1).replace_range(1, 2, "")  # deletes "bc" -> "ad"
    CausalTreeString(rp2).replace_range(2, 0, "X")  # inserts 'X' between 'b' and 'c' -> "abXcd"
    mp12 = rp1.copy()
    mp12.integrate(rp2, indexed=True)
    pure_del_merged = CausalTreeString(mp12).visible_text()  # "aXd"

    # Example C: Timestamp skew without awareness: Site 1 inserts "bc" after 'a' (higher clock),
    # Site 3 deletes 'b' ("acd"); offline Site 2 (lower clock) inserts 'X' after 'a' ("aXd") -> "acXd".
    base_b = CausalTree(make_uuid(1), clock=1)
    CausalTreeString(base_b).replace_range(0, 0, "ad")
    base_b.site_index.add_site(make_uuid(2), clock=2)
    base_b.site_index.add_site(make_uuid(3), clock=3)

    # Site 2 stays at "ad" (clock t=3), offline from Site 1 and Site 3
    site2 = base_b.copy()
    site2.weave.owner = site2.site_index.site_for_uuid(make_uuid(2))

    # Site 1 advances clock with dummy edit elsewhere (inserts & deletes '!' after 'd')
    site1 = base_b.copy()
    s1b = CausalTreeString(site1)
    s1b.replace_range(2, 0, "!")
    s1b.replace_range(2, 1, "")
    # Now Site 1 inserts "bc" after 'a'
    s1b.replace_range(1, 0, "bc")
    assert s1b.visible_text() == "abcd"

    # Site 3 receives Site 1's "abcd" and deletes only 'b' -> "acd"
    site3 = site1.copy()
    site3.weave.owner = site3.site_index.site_for_uuid(make_uuid(3))
    s3b = CausalTreeString(site3)
    s3b.replace_range(1, 1, "")
    assert s3b.visible_text() == "acd"

    # Meanwhile Site 2 (at "ad", lower Lamport clock) inserts 'X' right after 'a'
    s2b = CausalTreeString(site2)
    s2b.replace_range(1, 0, "X")
    assert s2b.visible_text() == "aXd"

    merged_b = site3.copy()
    merged_b.integrate(site2, indexed=True)
    seq_b = [
        (
            a.atom_id,
            a.cause_id,
            a.timestamp,
            a.value.priority,
            a.value.kind.name,
            a.value.char,
        )
        for a in merged_b.weave.atoms
    ]
    merged_text_b = CausalTreeString(merged_b).visible_text()

    # Example D: Negative test - missing precursor must raise ValidationError
    corrupted = m12.copy()
    # Drop the 'b' atom while keeping its children
    corrupted.weave.atoms = [
        a for a in corrupted.weave.atoms if not (a.value.kind == AtomKind.INSERT and a.value.char == "b")
    ]
    missing_rejected = False
    missing_msg = ""
    try:
        m_target = r1.copy()
        m_target.integrate(corrupted, validate_inputs=True)
    except ValidationError as exc:
        missing_rejected = True
        missing_msg = str(exc)

    # Example E: Negative tests - causal timestamp <= parent and per-site non-monotonic timestamp
    local_ts_rejected = False
    try:
        bad_weave = Weave(owner=1)
        bad_weave.insert_local(Atom(1, 0, 0, 0, 1, AtomValue.insert("x")))
    except ValidationError:
        local_ts_rejected = True

    per_site_ts_rejected = False
    try:
        bad_site_weave = Weave(owner=1)
        bad_site_weave.insert_local(Atom(1, 0, 0, 0, 5, AtomValue.delete()))
        bad_site_weave.insert_local(Atom(1, 0, 1, 0, 5, AtomValue.insert("x")))
        bad_site_weave.validate()
    except ValidationError:
        per_site_ts_rejected = True

    return {
        "example_a": {
            "site1_view": r1_view,
            "site2_view": r2_view,
            "merged_view": merged_text_a,
            "weave": seq12,
        },
        "example_pure_del": {
            "site1_view": "ad",
            "site2_view": "abXcd",
            "merged_view": pure_del_merged,
        },
        "example_b": {
            "site1_after_bc": "abcd",
            "site3_after_del": "acd",
            "site2_view": "aXd",
            "merged_view": merged_text_b,
            "weave": seq_b,
        },
        "missing_precursor_rejected": missing_rejected,
        "missing_precursor_error": missing_msg,
        "causal_timestamp_rejected": local_ts_rejected,
        "per_site_timestamp_rejected": per_site_ts_rejected,
    }


def _random_edit(rng: random.Random, tree_str: CausalTreeString) -> None:
    cur_len = tree_str.length()
    op = rng.random()
    if cur_len == 0 or op < 0.65:
        pos = rng.randint(0, cur_len)
        burst = 1 if rng.random() < 0.85 else rng.randint(2, 5)
        chars = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(burst))
        tree_str.replace_range(pos, 0, chars)
    elif op < 0.90:
        pos = rng.randint(0, cur_len - 1)
        del_len = min(cur_len - pos, 1 if rng.random() < 0.8 else rng.randint(2, 4))
        tree_str.replace_range(pos, del_len, "")
    else:
        pos = rng.randint(0, cur_len - 1)
        del_len = min(cur_len - pos, rng.randint(1, 3))
        chars = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(del_len))
        tree_str.replace_range(pos, del_len, chars)


def _topology_edges(topology: str, n: int, rng: random.Random) -> List[Tuple[int, int]]:
    edges: List[Tuple[int, int]] = []
    if topology == "star":
        for i in range(1, n):
            edges.append((0, i))
            edges.append((i, 0))
    elif topology == "ring":
        for i in range(n):
            nxt = (i + 1) % n
            edges.append((i, nxt))
            edges.append((nxt, i))
    elif topology == "line":
        for i in range(n - 1):
            edges.append((i, i + 1))
            edges.append((i + 1, i))
    elif topology == "random_sparse":
        # Start with a random spanning tree so eventual full sync is reachable, plus extra edges
        order = list(range(n))
        rng.shuffle(order)
        for idx in range(1, n):
            u = order[idx]
            v = order[rng.randrange(0, idx)]
            edges.append((u, v))
            edges.append((v, u))
        for u in range(n):
            for v in range(u + 1, n):
                if rng.random() < 0.3:
                    edges.append((u, v))
                    edges.append((v, u))
    else:
        raise ValueError(f"unknown topology: {topology}")
    return edges


def run_convergence_fuzz_suite() -> Dict[str, object]:
    """Experiment 1: multi-topology convergence under partitions, reordering, and duplicates."""
    configs = [
        ("line", 4, 240),
        ("ring", 5, 300),
        ("star", 6, 360),
        ("random_sparse", 8, 480),
    ]
    seeds_per_config = 15
    total_trials = 0
    total_ops = 0
    total_merges = 0
    total_duplicates = 0
    divergences = 0
    algebraic_checks = 0
    algebraic_failures = 0

    per_topo = []
    for topo, n_sites, n_ops in configs:
        topo_ops = 0
        topo_merges = 0
        topo_dups = 0
        topo_div = 0
        topo_alg_ok = 0
        topo_alg_tot = 0
        for s_idx in range(seeds_per_config):
            seed = 202600 + total_trials
            rng = random.Random(seed)
            total_trials += 1

            # Each site starts independently (concurrent site registrations -> tests site remapping!)
            nodes: List[CausalTree] = [
                CausalTree(make_uuid(k + 1), clock=rng.randint(1, 10))
                for k in range(n_sites)
            ]
            wrappers = [CausalTreeString(t) for t in nodes]
            edges = _topology_edges(topo, n_sites, rng)
            in_flight: List[Tuple[int, CausalTree]] = []

            # Phase 1: Interleaved concurrent edits + partial partitions + out-of-order/dup delivery
            steps = n_ops
            for step in range(steps):
                actor = rng.randrange(n_sites)
                _random_edit(rng, wrappers[actor])
                total_ops += 1
                topo_ops += 1

                # Sample up to 3 topology links per step and randomly partition ~35% of them
                if rng.random() < 0.50:
                    sampled = rng.sample(edges, min(len(edges), 3))
                    for u, v in sampled:
                        if rng.random() < 0.35:
                            continue  # partitioned link
                        if not nodes[v].is_superset(nodes[u]):
                            snap = nodes[u].copy()
                            in_flight.append((v, snap))
                            if rng.random() < 0.30:  # 30% duplicate delivery
                                in_flight.append((v, snap.copy()))
                                total_duplicates += 1
                                topo_dups += 1

                # Deliver a random subset out-of-order
                deliver_count = min(len(in_flight), rng.randint(0, 3))
                for _ in range(deliver_count):
                    idx = rng.randrange(len(in_flight))
                    dst, pkt = in_flight.pop(idx)
                    merge_mode = ("baseline", "hash", "indexed")[total_merges % 3]
                    nodes[dst].integrate(pkt, mode=merge_mode, validate_inputs=True)
                    wrappers[dst].invalidate_cache()
                    total_merges += 1
                    topo_merges += 1

            # Flush remaining in-flight messages out-of-order
            rng.shuffle(in_flight)
            for dst, pkt in in_flight:
                merge_mode = ("baseline", "hash", "indexed")[total_merges % 3]
                nodes[dst].integrate(pkt, mode=merge_mode, validate_inputs=True)
                wrappers[dst].invalidate_cache()
                total_merges += 1
                topo_merges += 1
            in_flight.clear()

            # Sample algebraic laws (full canonical global atom sequence + active weft equivalence)
            a, b, c = nodes[0].copy(), nodes[1].copy(), nodes[2 % n_sites].copy()
            # Idempotence
            idem = a.copy()
            idem.integrate(a, mode="indexed")
            topo_alg_tot += 1
            algebraic_checks += 1
            if (
                canonical_global_atoms(idem) != canonical_global_atoms(a)
                or idem.active_absolute_weft() != a.active_absolute_weft()
            ):
                algebraic_failures += 1
            else:
                topo_alg_ok += 1

            # Commutativity + baseline == hash == indexed
            ab_base = a.copy()
            ab_base.integrate(b, mode="baseline")
            ab_hash = a.copy()
            ab_hash.integrate(b, mode="hash")
            ab_idx = a.copy()
            ab_idx.integrate(b, mode="indexed")
            ba_idx = b.copy()
            ba_idx.integrate(a, mode="indexed")
            seq_ab_base = canonical_global_atoms(ab_base)
            seq_ab_hash = canonical_global_atoms(ab_hash)
            seq_ab_idx = canonical_global_atoms(ab_idx)
            seq_ba_idx = canonical_global_atoms(ba_idx)
            topo_alg_tot += 1
            algebraic_checks += 1
            if (
                not (seq_ab_base == seq_ab_hash == seq_ab_idx == seq_ba_idx)
                or ab_base.active_absolute_weft() != ab_idx.active_absolute_weft()
            ):
                algebraic_failures += 1
            else:
                topo_alg_ok += 1

            # Associativity
            abc_1 = ab_idx.copy()
            abc_1.integrate(c, mode="indexed")
            bc_hash = b.copy()
            bc_hash.integrate(c, mode="hash")
            abc_2 = a.copy()
            abc_2.integrate(bc_hash, mode="indexed")
            topo_alg_tot += 1
            algebraic_checks += 1
            if (
                canonical_global_atoms(abc_1) != canonical_global_atoms(abc_2)
                or abc_1.active_absolute_weft() != abc_2.active_absolute_weft()
            ):
                algebraic_failures += 1
            else:
                topo_alg_ok += 1

            # Phase 2: Partition heals -> propagate over topology until all sites reach fixpoint
            changed = True
            rounds = 0
            while changed and rounds < n_sites * 3:
                changed = False
                rounds += 1
                for u, v in edges:
                    if not nodes[v].is_superset(nodes[u]):
                        merge_mode = ("baseline", "hash", "indexed")[total_merges % 3]
                        nodes[v].integrate(nodes[u], mode=merge_mode, validate_inputs=True)
                        wrappers[v].invalidate_cache()
                        total_merges += 1
                        topo_merges += 1
                        changed = True

            # Verify 100% convergence across all replicas (visible text + active weft + canonical atom sequence)
            texts = [w.visible_text() for w in wrappers]
            wefts = [t.active_absolute_weft() for t in nodes]
            seqs = [canonical_global_atoms(t) for t in nodes]
            if len(set(texts)) != 1 or any(w != wefts[0] for w in wefts) or any(s != seqs[0] for s in seqs):
                divergences += 1
                topo_div += 1

        per_topo.append(
            {
                "topology": topo,
                "sites": n_sites,
                "trials": seeds_per_config,
                "ops": topo_ops,
                "merges": topo_merges,
                "duplicates": topo_dups,
                "alg_checks_ok": topo_alg_ok,
                "alg_checks_total": topo_alg_tot,
                "divergences": topo_div,
            }
        )

    return {
        "total_trials": total_trials,
        "per_topology": per_topo,
        "total_ops": total_ops,
        "total_merges": total_merges,
        "total_duplicates": total_duplicates,
        "divergences": divergences,
        "algebraic_checks": algebraic_checks,
        "algebraic_failures": algebraic_failures,
        "pass_rate_pct": 100.0 if (divergences == 0 and algebraic_failures == 0) else 0.0,
    }


def _build_divergent_pair(total_w: int, seed: int) -> Tuple[CausalTree, CausalTree]:
    """Create two replicas with shared prefix and divergent concurrent edits totaling ~total_w atoms."""
    rng = random.Random(seed)
    shared = CausalTree(make_uuid(1), clock=1)
    shared.site_index.add_site(make_uuid(2), clock=2)
    s_shared = CausalTreeString(shared)
    prefix_len = max(10, total_w // 10)
    s_shared.replace_range(0, 0, "a" * prefix_len)

    a = shared.copy()
    b = shared.copy()
    b.weave.owner = b.site_index.site_for_uuid(make_uuid(2))

    wa = CausalTreeString(a)
    wb = CausalTreeString(b)
    per_side = max(10, (total_w - prefix_len) // 2)
    # Concurrent insertions/deletions clustered near multiple shared positions
    for _ in range(per_side):
        if wa.length() == 0 or rng.random() < 0.82:
            pos = rng.randint(0, wa.length())
            wa.replace_range(pos, 0, rng.choice("abcde"))
        else:
            pos = rng.randint(0, wa.length() - 1)
            wa.replace_range(pos, 1, "")

        if wb.length() == 0 or rng.random() < 0.82:
            pos = rng.randint(0, wb.length())
            wb.replace_range(pos, 0, rng.choice("vwxyz"))
        else:
            pos = rng.randint(0, wb.length() - 1)
            wb.replace_range(pos, 1, "")

    return a, b


def _build_unshared_divergent_pair(total_w: int, seed: int) -> Tuple[CausalTree, CausalTree]:
    """Create two replicas with unshared extra sites so cross-revision SiteIndex remapping is exercised."""
    rng = random.Random(seed)
    shared = CausalTree(make_uuid(1), clock=10)
    s_shared = CausalTreeString(shared)
    prefix_len = max(10, total_w // 10)
    s_shared.replace_range(0, 0, "a" * prefix_len)

    a = shared.copy()
    # Add sites with clocks < 10 so both local and remote site indices shift on merge
    s_a_extra = a.site_index.add_site(make_uuid(3), clock=5)
    a.weave.owner = s_a_extra

    b = shared.copy()
    s_b_extra = b.site_index.add_site(make_uuid(2), clock=2)
    b.weave.owner = s_b_extra

    wa = CausalTreeString(a)
    wb = CausalTreeString(b)
    per_side = max(10, (total_w - prefix_len) // 2)
    for _ in range(per_side):
        if wa.length() == 0 or rng.random() < 0.82:
            pos = rng.randint(0, wa.length())
            wa.replace_range(pos, 0, rng.choice("abcde"))
        else:
            pos = rng.randint(0, wa.length() - 1)
            wa.replace_range(pos, 1, "")

        if wb.length() == 0 or rng.random() < 0.82:
            pos = rng.randint(0, wb.length())
            wb.replace_range(pos, 0, rng.choice("vwxyz"))
        else:
            pos = rng.randint(0, wb.length() - 1)
            wb.replace_range(pos, 1, "")

    return a, b


def _measure_merge_phase_breakdown(
    w_target: int, seed: int, warmups: int = 2, repeats: int = 21
) -> Dict[str, object]:
    """Decompose validated end-to-end merge into validate, copy+remap, index build, core merge, and visibility."""
    a_orig, b_orig = _build_unshared_divergent_pair(w_target, seed=seed)
    actual_w = len(a_orig.weave.atoms) + len(b_orig.weave.atoms)
    remap_l = CausalTree._compute_remap(a_orig.site_index, b_orig.site_index)
    remap_r = CausalTree._compute_remap(b_orig.site_index, a_orig.site_index)
    assert remap_l or remap_r

    val_times: List[float] = []
    remap_times: List[float] = []
    idx_build_times: List[float] = []
    core_merge_times: List[float] = []
    vis_times: List[float] = []
    e2e_times: List[float] = []

    for rep in range(warmups + repeats):
        a = a_orig.copy()
        b = b_orig.copy()

        t_start = time.perf_counter()
        # 1. Input validation
        t0 = time.perf_counter()
        a.validate()
        b.validate()
        t_val_in = time.perf_counter() - t0

        # 2. Copy + site index remapping
        t1 = time.perf_counter()
        remote_copy = b.copy()
        rm_l = CausalTree._compute_remap(a.site_index, remote_copy.site_index)
        rm_r = CausalTree._compute_remap(remote_copy.site_index, a.site_index)
        if rm_l:
            a.weave.remap_indices(rm_l)
        if rm_r:
            remote_copy.weave.remap_indices(rm_r)
        a.site_index.integrate_returning_first_diff(remote_copy.site_index)
        t_remap = time.perf_counter() - t1

        # 3. Transient index build (pos, parent, depth, blockEnd, binary lifting)
        t2 = time.perf_counter()
        L = a.weave.atoms
        R = remote_copy.weave.atoms
        l_pos, l_par, l_depth, l_end = Weave._build_preorder_index(L)
        r_pos, r_par, r_depth, r_end = Weave._build_preorder_index(R)
        l_up = Weave._build_binary_lifting(L, l_par)
        r_up = Weave._build_binary_lifting(R, r_par)
        t_idx_build = time.perf_counter() - t2

        # 4. Core two-pointer merge loop (using precomputed indices)
        t3 = time.perf_counter()
        i = 0
        j = 0
        out: List[Atom] = []
        while i < len(L) or j < len(R):
            if i == len(L):
                out.extend(x.copy() for x in R[j:])
                break
            if j == len(R):
                out.extend(x.copy() for x in L[i:])
                break
            la, rb = L[i], R[j]
            if la.atom_id == rb.atom_id:
                out.append(la.copy())
                i += 1
                j += 1
            elif la.atom_id == (0, 0):
                out.append(la.copy())
                i += 1
            elif rb.atom_id == (0, 0):
                out.append(rb.copy())
                j += 1
            elif a.weave.weft_includes(rb.atom_id):
                target = l_pos[rb.atom_id]
                out.extend(x.copy() for x in L[i:target])
                i = target
            elif remote_copy.weave.weft_includes(la.atom_id):
                target = r_pos[la.atom_id]
                out.extend(x.copy() for x in R[j:target])
                j = target
            else:
                cmp_res = Weave._compare_indexed(L, i, l_depth, l_up, R, j, r_depth, r_up)
                if cmp_res < 0:
                    end_i = l_end[i]
                    out.extend(x.copy() for x in L[i:end_i])
                    i = end_i
                else:
                    end_j = r_end[j]
                    out.extend(x.copy() for x in R[j:end_j])
                    j = end_j
        a.weave._finalize_merge(out, remote_copy.weave)
        t_core = time.perf_counter() - t3

        # Post-merge validation
        t4 = time.perf_counter()
        a.validate()
        t_val_out = time.perf_counter() - t4

        # 5. Visibility cache rebuild
        ts_merged = CausalTreeString(a)
        t5 = time.perf_counter()
        _ = ts_merged.update_cache()
        t_vis = time.perf_counter() - t5
        t_total = time.perf_counter() - t_start

        if rep >= warmups:
            val_times.append((t_val_in + t_val_out) * 1000.0)
            remap_times.append(t_remap * 1000.0)
            idx_build_times.append(t_idx_build * 1000.0)
            core_merge_times.append(t_core * 1000.0)
            vis_times.append(t_vis * 1000.0)
            e2e_times.append(t_total * 1000.0)

    val_s = _summarize_samples(val_times)
    remap_s = _summarize_samples(remap_times)
    idx_s = _summarize_samples(idx_build_times)
    core_s = _summarize_samples(core_merge_times)
    vis_s = _summarize_samples(vis_times)
    e2e_s = _summarize_samples(e2e_times)
    denom = max(1e-9, e2e_s["median"])

    return {
        "target_W": w_target,
        "actual_W": actual_w,
        "merged_N": len(a.weave.atoms),
        "remapped_local_sites": len(remap_l),
        "remapped_remote_sites": len(remap_r),
        "validate_ms": val_s,
        "copy_and_remap_ms": remap_s,
        "index_build_ms": idx_s,
        "core_merge_ms": core_s,
        "visibility_rebuild_ms": vis_s,
        "end_to_end_ms": e2e_s,
        "share_pct": {
            "validate": round(100.0 * val_s["median"] / denom, 1),
            "copy_and_remap": round(100.0 * remap_s["median"] / denom, 1),
            "index_build": round(100.0 * idx_s["median"] / denom, 1),
            "core_merge": round(100.0 * core_s["median"] / denom, 1),
            "visibility_rebuild": round(100.0 * vis_s["median"] / denom, 1),
        },
    }


def run_scaling_benchmarks() -> Dict[str, object]:
    """Experiment 2: latency scaling for merge (O(W^3) baseline, O(W^2) hash ablation, O(W log W) indexed), ops, paste."""
    merge_sizes = [400, 800, 1200, 2000, 3000, 4000]
    fast_warmups = 2
    fast_repeats = 21
    merge_results = []

    for w_target in merge_sizes:
        base_warmups = 2 if w_target <= 2000 else 1
        base_repeats = 15 if w_target <= 2000 else 9
        base_times: List[float] = []
        hash_times: List[float] = []
        idx_times: List[float] = []
        actual_w = 0
        merged_len = 0

        a, b = _build_divergent_pair(w_target, seed=1000 + w_target)
        actual_w = len(a.weave.atoms) + len(b.weave.atoms)

        for rep in range(base_warmups + base_repeats):
            a1 = a.copy()
            t0 = time.perf_counter()
            a1.integrate(b, mode="baseline", validate_inputs=False)
            t1 = time.perf_counter()
            if rep >= base_warmups:
                base_times.append((t1 - t0) * 1000.0)
            merged_len = len(a1.weave.atoms)

        for rep in range(fast_warmups + fast_repeats):
            a_h = a.copy()
            t0 = time.perf_counter()
            a_h.integrate(b, mode="hash", validate_inputs=False)
            t1 = time.perf_counter()

            a_i = a.copy()
            t2 = time.perf_counter()
            a_i.integrate(b, mode="indexed", validate_inputs=False)
            t3 = time.perf_counter()

            if rep == 0:
                assert canonical_global_atoms(a_h) == canonical_global_atoms(a_i)
            if rep >= fast_warmups:
                hash_times.append((t1 - t0) * 1000.0)
                idx_times.append((t3 - t2) * 1000.0)

        base_stats = _summarize_samples(base_times)
        hash_stats = _summarize_samples(hash_times)
        idx_stats = _summarize_samples(idx_times)
        merge_results.append(
            {
                "target_W": w_target,
                "actual_W": actual_w,
                "merged_N": merged_len,
                "baseline_ms": base_stats,
                "hash_ms": hash_stats,
                "indexed_ms": idx_stats,
                "speedup_indexed_vs_baseline": round(base_stats["median"] / idx_stats["median"], 2),
                "speedup_hash_vs_baseline": round(base_stats["median"] / hash_stats["median"], 2),
                "speedup_indexed_vs_hash": round(hash_stats["median"] / idx_stats["median"], 2),
            }
        )

    # Large-scale ablation: O(W^2) hash vs O(W log W) indexed up to W=17602
    ablation_large = []
    for w_target in [4000, 8000, 12000, 16000]:
        hash_times = []
        idx_times = []
        a, b = _build_divergent_pair(w_target, seed=2000 + w_target)
        actual_w = len(a.weave.atoms) + len(b.weave.atoms)
        merged_len = 0
        for rep in range(fast_warmups + fast_repeats):
            a_h = a.copy()
            t0 = time.perf_counter()
            a_h.integrate(b, mode="hash", validate_inputs=False)
            t1 = time.perf_counter()

            a_i = a.copy()
            t2 = time.perf_counter()
            a_i.integrate(b, mode="indexed", validate_inputs=False)
            t3 = time.perf_counter()

            if rep == 0:
                assert canonical_global_atoms(a_h) == canonical_global_atoms(a_i)
            if rep >= fast_warmups:
                hash_times.append((t1 - t0) * 1000.0)
                idx_times.append((t3 - t2) * 1000.0)
            merged_len = len(a_i.weave.atoms)

        hash_s = _summarize_samples(hash_times)
        idx_s = _summarize_samples(idx_times)
        ablation_large.append(
            {
                "target_W": w_target,
                "actual_W": actual_w,
                "merged_N": merged_len,
                "hash_ms": hash_s,
                "indexed_ms": idx_s,
                "speedup_indexed_vs_hash": round(hash_s["median"] / idx_s["median"], 2),
            }
        )

    phase_breakdown = [
        _measure_merge_phase_breakdown(4000, seed=3400),
        _measure_merge_phase_breakdown(16000, seed=31600),
    ]

    # Single-operation benchmarks across N
    op_sizes = [500, 1000, 2000, 4000, 8000]
    op_results = []
    op_warmups = 2
    op_repeats = 21
    for n_target in op_sizes:
        rng = random.Random(5000 + n_target)
        tree = CausalTree(make_uuid(1), clock=1)
        ts = CausalTreeString(tree)
        ts.replace_range(0, 0, "x" * n_target)

        vis_atoms = [tree.weave.atoms[i].atom_id for i in ts.visible_indices]
        insert_parents = [rng.choice(vis_atoms) for _ in range(50)]
        insert_positions = [rng.randint(0, ts.length()) for _ in range(50)]

        # 1. Pure kernel insert_local (add_atom without cache rebuild)
        pure_ins_times: List[float] = []
        for rep in range(op_warmups + op_repeats):
            t_copy = tree.copy()
            t0 = time.perf_counter()
            for pid in insert_parents:
                t_copy.weave.add_atom(pid, AtomValue.insert("a"))
            t1 = time.perf_counter()
            if rep >= op_warmups:
                pure_ins_times.append(((t1 - t0) * 1000.0) / len(insert_parents))

        # 2. End-to-end single-char edit (replace_range + visibility cache rebuild)
        e2e_ins_times: List[float] = []
        for rep in range(op_warmups + op_repeats):
            t_copy = tree.copy()
            ts_copy = CausalTreeString(t_copy)
            _ = ts_copy.length()  # ensure initial cache warm
            t0 = time.perf_counter()
            for pos in insert_positions:
                ts_copy.replace_range(pos, 0, "a")
                _ = ts_copy.length()
            t1 = time.perf_counter()
            if rep >= op_warmups:
                e2e_ins_times.append(((t1 - t0) * 1000.0) / len(insert_positions))

        # 3. Visibility rebuild O(N)
        vis_times: List[float] = []
        for rep in range(op_warmups + op_repeats):
            ts.invalidate_cache()
            tv0 = time.perf_counter()
            _ = ts.update_cache()
            tv1 = time.perf_counter()
            if rep >= op_warmups:
                vis_times.append((tv1 - tv0) * 1000.0)

        # 4. Reverse char_index_for_atom lookup O(V)
        sample_targets = [rng.choice(vis_atoms) for _ in range(50)]
        lookup_times: List[float] = []
        for rep in range(op_warmups + op_repeats):
            tl0 = time.perf_counter()
            for aid in sample_targets:
                _ = ts.char_index_for_atom(aid)
            tl1 = time.perf_counter()
            if rep >= op_warmups:
                lookup_times.append(((tl1 - tl0) * 1000.0) / len(sample_targets))

        # 5. k=200 pure paste on document of size N
        paste200_times: List[float] = []
        for rep in range(op_warmups + 15):
            tree_p = tree.copy()
            tsp = CausalTreeString(tree_p)
            _ = tsp.length()
            tp0 = time.perf_counter()
            tsp.replace_range(tsp.length() // 2, 0, "p" * 200)
            tp1 = time.perf_counter()
            if rep >= op_warmups:
                paste200_times.append((tp1 - tp0) * 1000.0)

        op_results.append(
            {
                "N": n_target,
                "pure_insert_local_ms": _summarize_samples(pure_ins_times, 4),
                "e2e_single_insert_ms": _summarize_samples(e2e_ins_times, 4),
                "visibility_ms": _summarize_samples(vis_times, 4),
                "reverse_lookup_ms": _summarize_samples(lookup_times, 4),
                "paste200_ms": _summarize_samples(paste200_times, 2),
            }
        )

    # Paste / batch replace scaling with k on fixed base N=2000 (both l_del=0 and l_del=k//2)
    paste_k_results = []
    base_tree = CausalTree(make_uuid(1), clock=1)
    CausalTreeString(base_tree).replace_range(0, 0, "x" * 2000)
    for k_len in [50, 100, 200, 400, 800, 1600]:
        pure_paste_times: List[float] = []
        replace_paste_times: List[float] = []
        l_del = k_len // 2
        for rep in range(op_warmups + 15):
            t_p = base_tree.copy()
            ts_p = CausalTreeString(t_p)
            _ = ts_p.length()
            t0 = time.perf_counter()
            ts_p.replace_range(1000, 0, "k" * k_len)
            t1 = time.perf_counter()

            t_r = base_tree.copy()
            ts_r = CausalTreeString(t_r)
            _ = ts_r.length()
            t2 = time.perf_counter()
            ts_r.replace_range(1000, l_del, "k" * k_len)
            t3 = time.perf_counter()

            if rep >= op_warmups:
                pure_paste_times.append((t1 - t0) * 1000.0)
                replace_paste_times.append((t3 - t2) * 1000.0)

        paste_k_results.append(
            {
                "base_N": 2000,
                "k": k_len,
                "l_del": l_del,
                "pure_paste_ms": _summarize_samples(pure_paste_times, 2),
                "replace_paste_ms": _summarize_samples(replace_paste_times, 2),
            }
        )

    return {
        "merge_scaling": merge_results,
        "ablation_large_scaling": ablation_large,
        "phase_breakdown": phase_breakdown,
        "op_scaling": op_results,
        "paste_k_scaling": paste_k_results,
    }


def run_serialization_and_tombstone_study() -> Dict[str, object]:
    """Experiment 3: serialization size comparisons and long-horizon tombstone accumulation."""
    # Part A: Encoding size at N=1000, 5000, 10000 with 20% vs 50% of inserted characters deleted
    encoding_results = []
    for n_atoms in [1000, 5000, 10000]:
        for del_ratio in [0.20, 0.50]:
            rng = random.Random(9000 + n_atoms + int(del_ratio * 100))
            tree = CausalTree(make_uuid(1), clock=1)
            for s in range(2, 5):
                tree.site_index.add_site(make_uuid(s), clock=s)
            assert tree.site_index.site_count() == 5  # control site 0 + sites 1..4
            ts = CausalTreeString(tree)
            # Allocate inserts and deletes so total non-root atoms == n_atoms and del_ops / init_chars ~= del_ratio
            init_chars = round(n_atoms / (1.0 + del_ratio))
            ts.replace_range(0, 0, "a" * init_chars)
            del_ops = n_atoms - init_chars
            for _ in range(del_ops):
                pos = rng.randint(0, ts.length() - 1)
                ts.replace_range(pos, 1, "")

            vis_bytes = len(ts.visible_text().encode("utf-8"))
            unmapped_bytes = len(encode_unmapped_uuid_fixed(tree))
            mapped_fixed_bytes = len(encode_mapped_fixed(tree))
            compact_blob = encode_compact_varint(tree)
            compact_bytes = len(compact_blob)
            decoded = decode_compact_varint(compact_blob)
            assert CausalTreeString(decoded).visible_text() == ts.visible_text()
            assert decoded.absolute_weft() == tree.absolute_weft()
            assert len(decoded.weave.atoms) == len(tree.weave.atoms)

            encoding_results.append(
                {
                    "N_atoms": len(tree.weave.atoms),
                    "del_ratio": del_ratio,
                    "visible_chars": ts.length(),
                    "plain_utf8_bytes": vis_bytes,
                    "unmapped_uuid_bytes": unmapped_bytes,
                    "mapped_fixed_bytes": mapped_fixed_bytes,
                    "compact_varint_bytes": compact_bytes,
                    "reduction_vs_unmapped_pct": round(
                        100.0 * (1.0 - compact_bytes / unmapped_bytes), 1
                    ),
                    "reduction_vs_fixed_pct": round(
                        100.0 * (1.0 - compact_bytes / mapped_fixed_bytes), 1
                    ),
                    "overhead_vs_plain_x": round(compact_bytes / max(1, vis_bytes), 2),
                }
            )

    # Part B: Long-horizon churn keeping visible length ~500 chars across 0..5000 edit-delete pairs
    rng = random.Random(7777)
    churn_tree = CausalTree(make_uuid(1), clock=1)
    churn_tree.site_index.add_site(make_uuid(2), clock=2)
    churn_str = CausalTreeString(churn_tree)
    churn_str.replace_range(0, 0, "m" * 500)
    churn_results = []
    checkpoints = [0, 500, 1000, 2000, 3500, 5000]
    for step in range(5001):
        if step in checkpoints:
            vis_len = churn_str.length()
            n_hist = len(churn_tree.weave.atoms)
            n_del = sum(1 for a in churn_tree.weave.atoms if a.value.kind == AtomKind.DELETE)
            pure_tomb_pct = round(100.0 * n_del / max(1, n_hist - 1), 1)
            non_vis_pct = round(100.0 * (n_hist - 1 - vis_len) / max(1, n_hist - 1), 1)
            compact_kb = round(len(encode_compact_varint(churn_tree)) / 1024.0, 2)
            # Measure visibility rebuild latency (2 warmups + 21 repeats -> median/IQR)
            vis_samples: List[float] = []
            for rep in range(2 + 21):
                churn_str.invalidate_cache()
                t0 = time.perf_counter()
                _ = churn_str.update_cache()
                t1 = time.perf_counter()
                if rep >= 2:
                    vis_samples.append((t1 - t0) * 1000.0)
            vis_stats = _summarize_samples(vis_samples, 3)
            churn_results.append(
                {
                    "churn_cycles": step,
                    "history_atoms": n_hist,
                    "delete_atoms": n_del,
                    "visible_chars": vis_len,
                    "pure_tombstone_pct": pure_tomb_pct,
                    "non_visible_history_pct": non_vis_pct,
                    "compact_kb": compact_kb,
                    "visibility_ms": vis_stats["median"],
                    "visibility_iqr_ms": vis_stats["iqr"],
                }
            )
        # Perform 1 replace_range(pos, 1, ch) (inserts replacement then tombstones deleted char)
        pos = rng.randint(0, churn_str.length() - 1)
        churn_str.replace_range(pos, 1, rng.choice("abcdefghij"))

    return {
        "encoding_comparison": encoding_results,
        "tombstone_churn": churn_results,
    }


def main() -> None:
    env = _collect_env_metadata()
    print("=== Environment ===")
    print(json.dumps(env, ensure_ascii=False, indent=2))

    print("\n=== 0. Minimal Counterexamples & Validation ===")
    ce = verify_minimal_counterexamples()
    print(json.dumps(ce, ensure_ascii=False, indent=2))

    print("\n=== 1. Multi-Topology Convergence Fuzz Suite ===")
    fuzz = run_convergence_fuzz_suite()
    print(json.dumps(fuzz, ensure_ascii=False, indent=2))

    print("\n=== 2. Latency Scaling Benchmarks ===")
    scale = run_scaling_benchmarks()
    print(json.dumps(scale, ensure_ascii=False, indent=2))

    print("\n=== 3. Serialization & Long-Horizon Tombstone Study ===")
    ser = run_serialization_and_tombstone_study()
    print(json.dumps(ser, ensure_ascii=False, indent=2))

    out_path = Path(__file__).resolve().parent / "results.json"
    out_path.write_text(
        json.dumps(
            {
                "environment": env,
                "counterexamples": ce,
                "convergence_fuzz": fuzz,
                "scaling_benchmarks": scale,
                "serialization_and_tombstones": ser,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nSaved full results to {out_path}")


if __name__ == "__main__":
    main()

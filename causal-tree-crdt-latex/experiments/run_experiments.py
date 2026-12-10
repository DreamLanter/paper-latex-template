"""Reproducible experiment suite for the Causal Tree CRDT paper.

Runs four deterministic verification and benchmark workloads:
0. Minimal semantic counterexamples (concurrent delete + insert / replacement / clock skew)
   and missing-precursor validation rejection checks.
1. Multi-topology, partition, out-of-order, and duplicate-delivery convergence fuzz suite
   plus CvRDT algebraic law checks (idempotence, commutativity, associativity) and
   baseline vs indexed merge equivalence.
2. Time-scaling benchmarks:
   (a) Divergent two-replica merge: baseline O(W*c)/O(W^2) vs indexed O(W log W)
   (b) Single-atom insert_local O(N), update_cache O(N), char_index_for_atom O(V),
       and paste replace_range O(k * (N + k)).
3. Serialization size & long-horizon tombstone accumulation study comparing:
   plain UTF-8 visible text, compact Varint+1B-enum, mapped fixed-width binary,
   and unmapped UUID baseline.
"""

from __future__ import annotations

import json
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
    decode_compact_varint,
    encode_compact_varint,
    encode_mapped_fixed,
    encode_unmapped_uuid_fixed,
)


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
                    use_indexed = (total_merges % 2 == 1)
                    nodes[dst].integrate(pkt, indexed=use_indexed, validate_inputs=True)
                    wrappers[dst].invalidate_cache()
                    total_merges += 1
                    topo_merges += 1

            # Flush remaining in-flight messages out-of-order
            rng.shuffle(in_flight)
            for dst, pkt in in_flight:
                nodes[dst].integrate(pkt, indexed=(total_merges % 2 == 1), validate_inputs=True)
                wrappers[dst].invalidate_cache()
                total_merges += 1
                topo_merges += 1
            in_flight.clear()

            # Sample algebraic laws (idempotence, commutativity, associativity, baseline==indexed)
            a, b, c = nodes[0].copy(), nodes[1].copy(), nodes[2 % n_sites].copy()
            # Idempotence
            idem = a.copy()
            idem.integrate(a, indexed=True)
            topo_alg_tot += 1
            algebraic_checks += 1
            if CausalTreeString(idem).visible_text() != CausalTreeString(a).visible_text():
                algebraic_failures += 1
            else:
                topo_alg_ok += 1

            # Commutativity + baseline == indexed
            ab_base = a.copy()
            ab_base.integrate(b, indexed=False)
            ab_idx = a.copy()
            ab_idx.integrate(b, indexed=True)
            ba_idx = b.copy()
            ba_idx.integrate(a, indexed=True)
            t_ab_base = CausalTreeString(ab_base).visible_text()
            t_ab_idx = CausalTreeString(ab_idx).visible_text()
            t_ba_idx = CausalTreeString(ba_idx).visible_text()
            topo_alg_tot += 1
            algebraic_checks += 1
            if not (t_ab_base == t_ab_idx == t_ba_idx) or ab_base.absolute_weft() != ab_idx.absolute_weft():
                algebraic_failures += 1
            else:
                topo_alg_ok += 1

            # Associativity
            abc_1 = ab_idx.copy()
            abc_1.integrate(c, indexed=True)
            bc_idx = b.copy()
            bc_idx.integrate(c, indexed=False)
            abc_2 = a.copy()
            abc_2.integrate(bc_idx, indexed=True)
            topo_alg_tot += 1
            algebraic_checks += 1
            if CausalTreeString(abc_1).visible_text() != CausalTreeString(abc_2).visible_text():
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
                        nodes[v].integrate(nodes[u], indexed=(total_merges % 2 == 1), validate_inputs=True)
                        wrappers[v].invalidate_cache()
                        total_merges += 1
                        topo_merges += 1
                        changed = True

            # Verify 100% convergence across all replicas
            texts = [w.visible_text() for w in wrappers]
            wefts = [t.absolute_weft() for t in nodes]
            atom_counts = [len(t.weave.atoms) for t in nodes]
            if len(set(texts)) != 1 or any(w != wefts[0] for w in wefts) or len(set(atom_counts)) != 1:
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


def run_scaling_benchmarks() -> Dict[str, object]:
    """Experiment 2: latency scaling for merge (baseline vs indexed), insert, visibility, lookup, paste."""
    merge_sizes = [400, 800, 1200, 2000, 3000, 4000]
    repeats = 3
    merge_results = []

    for w_target in merge_sizes:
        base_times: List[float] = []
        idx_times: List[float] = []
        actual_w = 0
        merged_len = 0
        for rep in range(repeats):
            a, b = _build_divergent_pair(w_target, seed=1000 + w_target + rep)
            actual_w = len(a.weave.atoms) + len(b.weave.atoms)

            a1 = a.copy()
            t0 = time.perf_counter()
            a1.integrate(b, indexed=False, validate_inputs=False)
            t1 = time.perf_counter()
            base_times.append((t1 - t0) * 1000.0)

            a2 = a.copy()
            t2 = time.perf_counter()
            a2.integrate(b, indexed=True, validate_inputs=False)
            t3 = time.perf_counter()
            idx_times.append((t3 - t2) * 1000.0)

            assert CausalTreeString(a1).visible_text() == CausalTreeString(a2).visible_text()
            merged_len = len(a1.weave.atoms)

        merge_results.append(
            {
                "target_W": w_target,
                "actual_W": actual_w,
                "merged_N": merged_len,
                "baseline_ms_mean": round(statistics.mean(base_times), 3),
                "baseline_ms_std": round(statistics.stdev(base_times), 3),
                "indexed_ms_mean": round(statistics.mean(idx_times), 3),
                "indexed_ms_std": round(statistics.stdev(idx_times), 3),
                "speedup": round(statistics.mean(base_times) / statistics.mean(idx_times), 2),
            }
        )

    # Large-scale indexed merge verification up to W=16000
    indexed_large = []
    for w_target in [4000, 8000, 12000, 16000]:
        idx_times = []
        actual_w = 0
        merged_len = 0
        for rep in range(3):
            a, b = _build_divergent_pair(w_target, seed=2000 + w_target + rep)
            actual_w = len(a.weave.atoms) + len(b.weave.atoms)
            a2 = a.copy()
            t2 = time.perf_counter()
            a2.integrate(b, indexed=True, validate_inputs=False)
            t3 = time.perf_counter()
            idx_times.append((t3 - t2) * 1000.0)
            merged_len = len(a2.weave.atoms)
        indexed_large.append(
            {
                "target_W": w_target,
                "actual_W": actual_w,
                "merged_N": merged_len,
                "indexed_ms_mean": round(statistics.mean(idx_times), 3),
                "indexed_ms_std": round(statistics.stdev(idx_times), 3),
            }
        )

    # Single-operation benchmarks across N
    op_sizes = [500, 1000, 2000, 4000, 8000]
    op_results = []
    for n_target in op_sizes:
        rng = random.Random(5000 + n_target)
        tree = CausalTree(make_uuid(1), clock=1)
        ts = CausalTreeString(tree)
        ts.replace_range(0, 0, "x" * n_target)

        # Measure 100 local single-char insertions at random positions (insert_local)
        t0 = time.perf_counter()
        ins_count = 100
        for _ in range(ins_count):
            pos = rng.randint(0, ts.length())
            ts.replace_range(pos, 0, "a")
        t1 = time.perf_counter()
        insert_ms = ((t1 - t0) * 1000.0) / ins_count

        # Measure visibility rebuild O(N)
        vis_times: List[float] = []
        for _ in range(20):
            ts.invalidate_cache()
            tv0 = time.perf_counter()
            _ = ts.update_cache()
            tv1 = time.perf_counter()
            vis_times.append((tv1 - tv0) * 1000.0)

        # Measure reverse char_index_for_atom lookup O(V) (mean over 50 random targets)
        vis_atoms = [tree.weave.atoms[i].atom_id for i in ts.visible_indices]
        sample_targets = [rng.choice(vis_atoms) for _ in range(50)]
        tl0 = time.perf_counter()
        for aid in sample_targets:
            _ = ts.char_index_for_atom(aid)
        tl1 = time.perf_counter()
        lookup_ms = ((tl1 - tl0) * 1000.0) / len(sample_targets)

        # Measure k=200 character paste on document of size N
        tree_p = tree.copy()
        tsp = CausalTreeString(tree_p)
        tp0 = time.perf_counter()
        tsp.replace_range(tsp.length() // 2, 0, "p" * 200)
        tp1 = time.perf_counter()
        paste200_ms = (tp1 - tp0) * 1000.0

        op_results.append(
            {
                "N": n_target,
                "insert_local_ms": round(insert_ms, 4),
                "visibility_ms": round(statistics.mean(vis_times), 4),
                "reverse_lookup_ms": round(lookup_ms, 4),
                "paste200_ms": round(paste200_ms, 2),
            }
        )

    # Paste scaling with k on fixed base N=2000
    paste_k_results = []
    for k_len in [50, 100, 200, 400, 800, 1600]:
        tree = CausalTree(make_uuid(1), clock=1)
        ts = CausalTreeString(tree)
        ts.replace_range(0, 0, "x" * 2000)
        t0 = time.perf_counter()
        ts.replace_range(1000, 0, "k" * k_len)
        t1 = time.perf_counter()
        paste_k_results.append(
            {"base_N": 2000, "k": k_len, "paste_ms": round((t1 - t0) * 1000.0, 2)}
        )

    return {
        "merge_scaling": merge_results,
        "indexed_large_scaling": indexed_large,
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
            for s in range(2, 6):
                tree.site_index.add_site(make_uuid(s), clock=s)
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
            tomb_pct = round(100.0 * (n_hist - 1 - vis_len) / max(1, n_hist - 1), 1)
            compact_kb = round(len(encode_compact_varint(churn_tree)) / 1024.0, 2)
            # Measure visibility rebuild + single insert latency
            t0 = time.perf_counter()
            churn_str.invalidate_cache()
            _ = churn_str.update_cache()
            vis_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            churn_results.append(
                {
                    "churn_cycles": step,
                    "history_atoms": n_hist,
                    "visible_chars": vis_len,
                    "tombstone_share_pct": tomb_pct,
                    "compact_kb": compact_kb,
                    "visibility_ms": vis_ms,
                }
            )
        # Perform 1 delete + 1 insert to keep visible length constant at 500
        pos = rng.randint(0, churn_str.length() - 1)
        churn_str.replace_range(pos, 1, rng.choice("abcdefghij"))

    return {
        "encoding_comparison": encoding_results,
        "tombstone_churn": churn_results,
    }


def main() -> None:
    print("=== 0. Minimal Counterexamples & Validation ===")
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

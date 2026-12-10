"""Reference Python implementation of the Causal Tree CRDT formalized in the paper.

This module implements:
1. SiteIndex with (clock, uuid) total order, control site 0, and index remapping.
2. Atom, AtomId, LocalWeft / AbsoluteWeft, and AtomValue (Null, Insert, Delete).
3. Weave with:
   - local insertion (skipping preceding sibling causal blocks and checking t > t_cause),
   - naive linear baseline merge (O(W^3) worst-case without position map),
   - hash-position ablation baseline merge (O(W^2) worst-case with O(1) parent lookup),
   - indexed two-pointer merge with O(W) precomputed positions/blocks + binary-lifting
     LCA comparison (O(W log W)),
   - full structural, causal, and strict per-site timestamp validation (`validate`).
4. CausalTree combining SiteIndex and Weave with cross-revision complete weft checks.
5. CausalTreeString with O(N) visibility cache, O(1) index->atom, O(V) atom->index,
   and anchor + chain + tombstone range replacement.
6. Serialization encoders comparing unified UTF-8 unmapped UUID baseline, fixed-width
   mapped binary, and compact enum + Varint encoding.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Dict, List, Optional, Sequence, Tuple


CONTROL_SITE = 0
NULL_SITE = 0x7FFF
NULL_INDEX = -1
ROOT_ID = (CONTROL_SITE, 0)


class ValidationError(Exception):
    """Raised when structural, causal, or ordering invariants fail."""


class AtomKind(IntEnum):
    NULL = 0
    INSERT = 1
    DELETE = 2


@dataclass(frozen=True)
class AtomValue:
    kind: AtomKind
    char: str = ""

    @property
    def priority(self) -> int:
        return 1 if self.kind == AtomKind.DELETE else 0

    @property
    def childless(self) -> bool:
        return self.kind == AtomKind.DELETE

    @classmethod
    def null(cls) -> "AtomValue":
        return cls(AtomKind.NULL, "")

    @classmethod
    def insert(cls, char: str) -> "AtomValue":
        return cls(AtomKind.INSERT, char)

    @classmethod
    def delete(cls) -> "AtomValue":
        return cls(AtomKind.DELETE, "")


@dataclass
class Atom:
    site: int
    cause_site: int
    index: int
    cause_index: int
    timestamp: int
    value: AtomValue

    @property
    def atom_id(self) -> Tuple[int, int]:
        return (self.site, self.index)

    @property
    def cause_id(self) -> Tuple[int, int]:
        return (self.cause_site, self.cause_index)

    def copy(self) -> "Atom":
        return Atom(
            site=self.site,
            cause_site=self.cause_site,
            index=self.index,
            cause_index=self.cause_index,
            timestamp=self.timestamp,
            value=self.value,
        )

    def remap(self, mapping: Dict[int, int]) -> None:
        if self.site in mapping:
            self.site = mapping[self.site]
        if self.cause_site in mapping:
            self.cause_site = mapping[self.cause_site]


@dataclass(frozen=True, order=True)
class SiteKey:
    clock: int
    uuid: str


class SiteIndex:
    """Ordered mapping from integer SiteId (index) to (clock, uuid)."""

    def __init__(self, entries: Optional[Sequence[SiteKey]] = None) -> None:
        if entries is None:
            self.mapping: List[SiteKey] = [SiteKey(0, "")]
        else:
            self.mapping = list(entries)
            self.validate()

    def copy(self) -> "SiteIndex":
        return SiteIndex(self.mapping)

    def site_count(self) -> int:
        return len(self.mapping)

    def uuid_for_site(self, site: int) -> Optional[str]:
        if 0 <= site < len(self.mapping):
            return self.mapping[site].uuid
        return None

    def site_for_uuid(self, uuid: str) -> Optional[int]:
        for idx, key in enumerate(self.mapping):
            if key.uuid == uuid:
                return idx
        return None

    def add_site(self, uuid: str, clock: int) -> int:
        existing = self.site_for_uuid(uuid)
        if existing is not None:
            return existing
        new_key = SiteKey(clock, uuid)
        pos = len(self.mapping)
        for idx, key in enumerate(self.mapping):
            if key >= new_key:
                pos = idx
                break
        self.mapping.insert(pos, new_key)
        return pos

    def integrate_returning_first_diff(self, other: "SiteIndex") -> Optional[int]:
        i = 0
        j = 0
        first_edit: Optional[int] = None
        while j < len(other.mapping):
            if i == len(self.mapping) or self.mapping[i] > other.mapping[j]:
                self.mapping.insert(i, other.mapping[j])
                if first_edit is None:
                    first_edit = i
                i += 1
                j += 1
            elif self.mapping[i] < other.mapping[j]:
                i += 1
            else:
                i += 1
                j += 1
        return first_edit

    def validate(self) -> bool:
        if not self.mapping or self.mapping[0] != SiteKey(0, ""):
            raise ValidationError("missing control site at index 0")
        seen = set()
        for idx, key in enumerate(self.mapping):
            if key.uuid in seen:
                raise ValidationError(f"duplicate site uuid: {key.uuid}")
            seen.add(key.uuid)
            if idx > 0 and not (self.mapping[idx - 1] < key):
                raise ValidationError("site index ordering violated")
        return True


def sibling_precedes(a1: Atom, a2: Atom) -> bool:
    """Strict total order among siblings with the same parent: (priority, timestamp, site) descending."""
    k1 = (a1.value.priority, a1.timestamp, a1.site)
    k2 = (a2.value.priority, a2.timestamp, a2.site)
    return k1 > k2


class Weave:
    """Core Causal Tree weave storing atoms in canonical preorder sequence."""

    def __init__(self, owner: int = 1) -> None:
        self.owner = owner
        root = Atom(
            site=CONTROL_SITE,
            cause_site=CONTROL_SITE,
            index=0,
            cause_index=0,
            timestamp=1,
            value=AtomValue.null(),
        )
        self.atoms: List[Atom] = [root]
        self.weft: Dict[int, int] = {CONTROL_SITE: 0}
        self.lamport: int = 1

    def copy(self) -> "Weave":
        w = Weave(self.owner)
        w.atoms = [a.copy() for a in self.atoms]
        w.weft = dict(self.weft)
        w.lamport = self.lamport
        return w

    def weft_includes(self, atom_id: Tuple[int, int]) -> bool:
        s, idx = atom_id
        return idx <= self.weft.get(s, NULL_INDEX)

    def complete_weft(self, site_count: int) -> Dict[int, int]:
        return {s: self.weft.get(s, NULL_INDEX) for s in range(site_count)}

    def find_atom_index_linear(
        self, atom_id: Tuple[int, int], reverse: bool = True
    ) -> Optional[int]:
        if reverse:
            for idx in range(len(self.atoms) - 1, -1, -1):
                if self.atoms[idx].atom_id == atom_id:
                    return idx
        else:
            for idx, atom in enumerate(self.atoms):
                if atom.atom_id == atom_id:
                    return idx
        return None

    def causal_block_end_linear(self, start_idx: int) -> int:
        """Return exclusive end index of causal block rooted at atoms[start_idx] via linear scan."""
        subtree_ids = {self.atoms[start_idx].atom_id}
        idx = start_idx + 1
        while idx < len(self.atoms):
            if self.atoms[idx].cause_id in subtree_ids:
                subtree_ids.add(self.atoms[idx].atom_id)
                idx += 1
            else:
                break
        return idx

    def _ancestor_chain_linear(self, atom: Atom) -> List[Atom]:
        chain: List[Atom] = [atom]
        cur = atom
        while cur.atom_id != ROOT_ID:
            p_idx = self.find_atom_index_linear(cur.cause_id, reverse=True)
            if p_idx is None:
                raise ValidationError(f"missing cause {cur.cause_id} for {cur.atom_id}")
            cur = self.atoms[p_idx]
            chain.append(cur)
        chain.reverse()
        return chain

    def add_atom(
        self,
        cause_id: Tuple[int, int],
        value: AtomValue,
        site: Optional[int] = None,
    ) -> Atom:
        use_site = self.owner if site is None else site
        next_idx = self.weft.get(use_site, NULL_INDEX) + 1
        self.lamport += 1
        atom = Atom(
            site=use_site,
            cause_site=cause_id[0],
            index=next_idx,
            cause_index=cause_id[1],
            timestamp=self.lamport,
            value=value,
        )
        self.insert_local(atom)
        return atom

    def insert_local(self, atom: Atom) -> int:
        p_idx = self.find_atom_index_linear(atom.cause_id, reverse=True)
        if p_idx is None:
            raise ValidationError(f"missing causal parent {atom.cause_id}")
        parent = self.atoms[p_idx]
        if parent.value.childless:
            raise ValidationError(f"cannot attach child to childless atom {parent.atom_id}")
        if atom.timestamp <= parent.timestamp:
            raise ValidationError(
                f"timestamp violation: {atom.atom_id} (t={atom.timestamp}) <= cause {parent.atom_id} (t={parent.timestamp})"
            )

        ins_idx = p_idx + 1
        while ins_idx < len(self.atoms):
            cand = self.atoms[ins_idx]
            if cand.cause_id != parent.atom_id:
                break
            if sibling_precedes(cand, atom):
                ins_idx = self.causal_block_end_linear(ins_idx)
            else:
                break

        self.atoms.insert(ins_idx, atom)
        if atom.index > self.weft.get(atom.site, NULL_INDEX):
            self.weft[atom.site] = atom.index
        if atom.timestamp > self.lamport:
            self.lamport = atom.timestamp
        return ins_idx

    def remap_indices(self, mapping: Dict[int, int]) -> None:
        if self.owner in mapping:
            self.owner = mapping[self.owner]
        for atom in self.atoms:
            atom.remap(mapping)
        new_weft: Dict[int, int] = {}
        for s, idx in self.weft.items():
            ns = mapping.get(s, s)
            new_weft[ns] = max(new_weft.get(ns, NULL_INDEX), idx)
        self.weft = new_weft

    @staticmethod
    def _compare_linear(
        local: "Weave",
        a1: Atom,
        remote: "Weave",
        a2: Atom,
    ) -> int:
        if a1.atom_id == a2.atom_id:
            return 0
        if a1.atom_id == ROOT_ID:
            return -1
        if a2.atom_id == ROOT_ID:
            return 1
        c1 = local._ancestor_chain_linear(a1)
        c2 = remote._ancestor_chain_linear(a2)
        min_len = min(len(c1), len(c2))
        k = 0
        while k < min_len and c1[k].atom_id == c2[k].atom_id:
            k += 1
        if k == len(c1):
            return -1
        if k == len(c2):
            return 1
        return -1 if sibling_precedes(c1[k], c2[k]) else 1

    def _finalize_merge(self, out: List[Atom], remote: "Weave") -> None:
        self.atoms = out
        for s, idx in remote.weft.items():
            if idx > self.weft.get(s, NULL_INDEX):
                self.weft[s] = idx
        self.lamport = max(self.lamport, remote.lamport)

    def integrate_baseline(self, remote: "Weave") -> None:
        """Naive linear merge without position map (worst-case O(W^3))."""
        L = self.atoms
        R = remote.atoms
        i = 0
        j = 0
        out: List[Atom] = []

        while i < len(L) or j < len(R):
            if i == len(L):
                out.extend(a.copy() for a in R[j:])
                break
            if j == len(R):
                out.extend(a.copy() for a in L[i:])
                break

            a = L[i]
            b = R[j]
            if a.atom_id == b.atom_id:
                out.append(a.copy())
                i += 1
                j += 1
                continue

            if a.atom_id == ROOT_ID:
                out.append(a.copy())
                i += 1
                continue
            if b.atom_id == ROOT_ID:
                out.append(b.copy())
                j += 1
                continue

            if self.weft_includes(b.atom_id):
                while i < len(L) and L[i].atom_id != b.atom_id:
                    out.append(L[i].copy())
                    i += 1
                continue

            if remote.weft_includes(a.atom_id):
                while j < len(R) and R[j].atom_id != a.atom_id:
                    out.append(R[j].copy())
                    j += 1
                continue

            cmp_res = self._compare_linear(self, a, remote, b)
            if cmp_res < 0:
                end_i = self.causal_block_end_linear(i)
                out.extend(x.copy() for x in L[i:end_i])
                i = end_i
            elif cmp_res > 0:
                end_j = remote.causal_block_end_linear(j)
                out.extend(x.copy() for x in R[j:end_j])
                j = end_j
            else:
                raise ValidationError("incomparable distinct atoms compared equal")

        self._finalize_merge(out, remote)

    def integrate_hash_baseline(self, remote: "Weave") -> None:
        """Ablation baseline: O(W) hash position map, linear ancestor walk & block scan (worst-case O(W^2))."""
        L = self.atoms
        R = remote.atoms
        l_pos = {a.atom_id: idx for idx, a in enumerate(L)}
        r_pos = {a.atom_id: idx for idx, a in enumerate(R)}

        def chain(atoms: List[Atom], pos: Dict[Tuple[int, int], int], start: int) -> List[Atom]:
            res = [atoms[start]]
            cur = atoms[start]
            while cur.atom_id != ROOT_ID:
                cur = atoms[pos[cur.cause_id]]
                res.append(cur)
            res.reverse()
            return res

        i = 0
        j = 0
        out: List[Atom] = []
        while i < len(L) or j < len(R):
            if i == len(L):
                out.extend(a.copy() for a in R[j:])
                break
            if j == len(R):
                out.extend(a.copy() for a in L[i:])
                break

            a = L[i]
            b = R[j]
            if a.atom_id == b.atom_id:
                out.append(a.copy())
                i += 1
                j += 1
                continue

            if a.atom_id == ROOT_ID:
                out.append(a.copy())
                i += 1
                continue
            if b.atom_id == ROOT_ID:
                out.append(b.copy())
                j += 1
                continue

            if self.weft_includes(b.atom_id):
                target = l_pos[b.atom_id]
                if target < i:
                    raise ValidationError("local fast-forward pointer regression")
                out.extend(x.copy() for x in L[i:target])
                i = target
                continue

            if remote.weft_includes(a.atom_id):
                target = r_pos[a.atom_id]
                if target < j:
                    raise ValidationError("remote fast-forward pointer regression")
                out.extend(x.copy() for x in R[j:target])
                j = target
                continue

            c1 = chain(L, l_pos, i)
            c2 = chain(R, r_pos, j)
            k = 0
            min_len = min(len(c1), len(c2))
            while k < min_len and c1[k].atom_id == c2[k].atom_id:
                k += 1
            if k == len(c1):
                cmp_res = -1
            elif k == len(c2):
                cmp_res = 1
            else:
                cmp_res = -1 if sibling_precedes(c1[k], c2[k]) else 1

            if cmp_res < 0:
                end_i = self.causal_block_end_linear(i)
                out.extend(x.copy() for x in L[i:end_i])
                i = end_i
            else:
                end_j = remote.causal_block_end_linear(j)
                out.extend(x.copy() for x in R[j:end_j])
                j = end_j

        self._finalize_merge(out, remote)

    @staticmethod
    def _build_preorder_index(atoms: List[Atom]) -> Tuple[
        Dict[Tuple[int, int], int],
        List[int],
        List[int],
        List[int],
    ]:
        """Precompute O(W) atom->pos map, parent pos, depth, and causal-block end indices."""
        n = len(atoms)
        pos_map: Dict[Tuple[int, int], int] = {}
        parent_pos = [-1] * n
        depth = [0] * n
        block_end = [n] * n

        for idx, atom in enumerate(atoms):
            pos_map[atom.atom_id] = idx
            if atom.atom_id == ROOT_ID:
                parent_pos[idx] = -1
                depth[idx] = 0
            else:
                p = pos_map.get(atom.cause_id)
                if p is None:
                    raise ValidationError(f"missing parent {atom.cause_id} during index build")
                parent_pos[idx] = p
                depth[idx] = depth[p] + 1

        stack: List[int] = []
        for idx in range(n):
            d = depth[idx]
            while stack and depth[stack[-1]] >= d:
                finished = stack.pop()
                block_end[finished] = idx
            stack.append(idx)
        while stack:
            block_end[stack.pop()] = n

        return pos_map, parent_pos, depth, block_end

    @staticmethod
    def _build_binary_lifting(
        atoms: List[Atom],
        parent_pos: List[int],
    ) -> List[List[int]]:
        n = len(atoms)
        max_log = max(1, n.bit_length())
        up = [[-1] * n for _ in range(max_log)]
        up[0] = parent_pos[:]
        for k in range(1, max_log):
            prev = up[k - 1]
            curr = up[k]
            for v in range(n):
                mid = prev[v]
                curr[v] = -1 if mid == -1 else prev[mid]
        return up

    @staticmethod
    def _kth_ancestor_above(
        idx: int, target_depth: int, depth: List[int], up: List[List[int]]
    ) -> int:
        diff = depth[idx] - target_depth
        bit = 0
        while diff > 0:
            if diff & 1:
                idx = up[bit][idx]
            diff >>= 1
            bit += 1
        return idx

    @classmethod
    def _compare_indexed(
        cls,
        L: List[Atom],
        i: int,
        l_depth: List[int],
        l_up: List[List[int]],
        R: List[Atom],
        j: int,
        r_depth: List[int],
        r_up: List[List[int]],
    ) -> int:
        """Compare L[i] and R[j] in O(log W) using precomputed binary lifting tables."""
        a = L[i]
        b = R[j]
        if a.atom_id == b.atom_id:
            return 0
        if a.atom_id == ROOT_ID:
            return -1
        if b.atom_id == ROOT_ID:
            return 1

        ui, uj = i, j
        di, dj = l_depth[ui], r_depth[uj]
        if di > dj:
            ui = cls._kth_ancestor_above(ui, dj, l_depth, l_up)
            if L[ui].atom_id == b.atom_id:
                return 1
        elif dj > di:
            uj = cls._kth_ancestor_above(uj, di, r_depth, r_up)
            if R[uj].atom_id == a.atom_id:
                return -1

        if L[ui].atom_id == R[uj].atom_id:
            return -1 if di < dj else 1

        max_log = min(len(l_up), len(r_up))
        for k in range(max_log - 1, -1, -1):
            pi = l_up[k][ui]
            pj = r_up[k][uj]
            if pi != -1 and pj != -1 and L[pi].atom_id != R[pj].atom_id:
                ui = pi
                uj = pj

        return -1 if sibling_precedes(L[ui], R[uj]) else 1

    def integrate_indexed(self, remote: "Weave") -> None:
        """Two-pointer merge with O(W log W) precomputed block bounds and binary-lifting LCA."""
        L = self.atoms
        R = remote.atoms
        l_pos, l_par, l_depth, l_end = self._build_preorder_index(L)
        r_pos, r_par, r_depth, r_end = self._build_preorder_index(R)
        l_up = self._build_binary_lifting(L, l_par)
        r_up = self._build_binary_lifting(R, r_par)

        i = 0
        j = 0
        out: List[Atom] = []

        while i < len(L) or j < len(R):
            if i == len(L):
                out.extend(a.copy() for a in R[j:])
                break
            if j == len(R):
                out.extend(a.copy() for a in L[i:])
                break

            a = L[i]
            b = R[j]
            if a.atom_id == b.atom_id:
                out.append(a.copy())
                i += 1
                j += 1
                continue

            if a.atom_id == ROOT_ID:
                out.append(a.copy())
                i += 1
                continue
            if b.atom_id == ROOT_ID:
                out.append(b.copy())
                j += 1
                continue

            if self.weft_includes(b.atom_id):
                target = l_pos[b.atom_id]
                if target < i:
                    raise ValidationError("local fast-forward pointer regression")
                out.extend(x.copy() for x in L[i:target])
                i = target
                continue

            if remote.weft_includes(a.atom_id):
                target = r_pos[a.atom_id]
                if target < j:
                    raise ValidationError("remote fast-forward pointer regression")
                out.extend(x.copy() for x in R[j:target])
                j = target
                continue

            cmp_res = self._compare_indexed(
                L, i, l_depth, l_up, R, j, r_depth, r_up
            )
            if cmp_res < 0:
                end_i = l_end[i]
                out.extend(x.copy() for x in L[i:end_i])
                i = end_i
            elif cmp_res > 0:
                end_j = r_end[j]
                out.extend(x.copy() for x in R[j:end_j])
                j = end_j
            else:
                raise ValidationError("incomparable distinct atoms compared equal")

        self._finalize_merge(out, remote)

    def integrate(
        self, remote: "Weave", indexed: bool = False, mode: Optional[str] = None
    ) -> None:
        use_mode = mode if mode is not None else ("indexed" if indexed else "baseline")
        if use_mode == "indexed":
            self.integrate_indexed(remote)
        elif use_mode == "hash":
            self.integrate_hash_baseline(remote)
        elif use_mode == "baseline":
            self.integrate_baseline(remote)
        else:
            raise ValueError(f"unknown integrate mode: {use_mode}")

    def validate(self) -> bool:
        if not self.atoms or self.atoms[0].atom_id != ROOT_ID:
            raise ValidationError("missing root atom at index 0")

        seen: Dict[Tuple[int, int], int] = {}
        atom_by_id: Dict[Tuple[int, int], Atom] = {}
        computed_weft: Dict[int, int] = {}
        open_parents: List[Tuple[Tuple[int, int], Optional[Atom]]] = []

        for idx, atom in enumerate(self.atoms):
            aid = atom.atom_id
            if aid in seen:
                raise ValidationError(f"duplicate atom id {aid}")
            seen[aid] = idx
            atom_by_id[aid] = atom

            prev_max = computed_weft.get(atom.site, NULL_INDEX)
            if atom.index > prev_max:
                computed_weft[atom.site] = atom.index

            if idx == 0:
                if atom.cause_id != ROOT_ID:
                    raise ValidationError("root atom cause must be (0,0)")
                open_parents.append((aid, None))
                continue

            cid = atom.cause_id
            if cid not in seen:
                raise ValidationError(f"missing or non-preceding causal precursor {cid} for {aid}")
            parent = atom_by_id[cid]
            if parent.value.childless:
                raise ValidationError(f"childless atom {cid} cannot have child {aid}")
            if atom.timestamp <= parent.timestamp:
                raise ValidationError(
                    f"timestamp violation: {aid} (t={atom.timestamp}) <= cause {cid} (t={parent.timestamp})"
                )

            while open_parents and open_parents[-1][0] != cid:
                open_parents.pop()
            if not open_parents:
                raise ValidationError(f"causal block nesting broken before {aid}")

            _, prev_sib = open_parents[-1]
            if prev_sib is not None and not sibling_precedes(prev_sib, atom):
                raise ValidationError(
                    f"sibling order violated under {cid}: {prev_sib.atom_id} before {aid}"
                )
            open_parents[-1] = (cid, atom)
            open_parents.append((aid, None))

        all_sites = set(computed_weft.keys()) | set(self.weft.keys())
        for s in all_sites:
            cw = computed_weft.get(s, NULL_INDEX)
            sw = self.weft.get(s, NULL_INDEX)
            if cw != sw:
                raise ValidationError(f"weft mismatch on site {s}: expected {cw}, got {sw}")

        per_site_atoms: Dict[int, List[Atom]] = {}
        for atom in self.atoms:
            per_site_atoms.setdefault(atom.site, []).append(atom)
        for s, s_atoms in per_site_atoms.items():
            s_atoms.sort(key=lambda a: a.index)
            if [a.index for a in s_atoms] != list(range(len(s_atoms))):
                raise ValidationError(f"non-contiguous yarn indices for site {s}")
            for k in range(1, len(s_atoms)):
                if s_atoms[k].timestamp <= s_atoms[k - 1].timestamp:
                    raise ValidationError(
                        f"non-monotonic per-site timestamp on site {s}: "
                        f"idx {s_atoms[k-1].index}(t={s_atoms[k-1].timestamp}) >= "
                        f"idx {s_atoms[k].index}(t={s_atoms[k].timestamp})"
                    )

        return True


class CausalTree:
    """Full Causal Tree CRDT combining SiteIndex and Weave."""

    def __init__(self, site_uuid: str, clock: int = 0) -> None:
        self.site_index = SiteIndex()
        owner_site = self.site_index.add_site(site_uuid, clock)
        self.weave = Weave(owner=owner_site)
        self.owner_uuid = site_uuid

    def copy(self) -> "CausalTree":
        ct = CausalTree.__new__(CausalTree)
        ct.site_index = self.site_index.copy()
        ct.weave = self.weave.copy()
        ct.owner_uuid = self.owner_uuid
        return ct

    def absolute_weft(self) -> Dict[str, int]:
        res: Dict[str, int] = {}
        for s in range(self.site_index.site_count()):
            uuid = self.site_index.uuid_for_site(s)
            if uuid is not None:
                res[uuid] = self.weave.weft.get(s, NULL_INDEX)
        return res

    def active_absolute_weft(self) -> Dict[str, int]:
        return {u: idx for u, idx in self.absolute_weft().items() if idx >= 0}

    def is_superset(self, other: "CausalTree") -> bool:
        a = self.absolute_weft()
        b = other.absolute_weft()
        for uuid, idx in b.items():
            if idx > a.get(uuid, NULL_INDEX):
                return False
        return True

    @staticmethod
    def _compute_remap(local_idx: SiteIndex, remote_idx: SiteIndex) -> Dict[int, int]:
        merged = local_idx.copy()
        first_diff = merged.integrate_returning_first_diff(remote_idx)
        if first_diff is None:
            return {}
        remap: Dict[int, int] = {}
        for old_site in range(first_diff, len(local_idx.mapping)):
            uuid = local_idx.mapping[old_site].uuid
            new_site = merged.site_for_uuid(uuid)
            assert new_site is not None
            if new_site != old_site:
                remap[old_site] = new_site
        return remap

    def validate(self) -> bool:
        self.site_index.validate()
        self.weave.validate()
        for atom in self.weave.atoms:
            if not (0 <= atom.site < self.site_index.site_count()):
                raise ValidationError(f"atom site {atom.site} out of siteIndex bounds")
        return True

    def integrate(
        self,
        incoming: "CausalTree",
        indexed: bool = False,
        validate_inputs: bool = True,
        mode: Optional[str] = None,
    ) -> None:
        if validate_inputs:
            self.validate()
            incoming.validate()

        remote_copy = incoming.copy()
        remap_local = self._compute_remap(self.site_index, remote_copy.site_index)
        remap_remote = self._compute_remap(remote_copy.site_index, self.site_index)

        if remap_local:
            self.weave.remap_indices(remap_local)
        if remap_remote:
            remote_copy.weave.remap_indices(remap_remote)

        self.site_index.integrate_returning_first_diff(remote_copy.site_index)
        self.weave.integrate(remote_copy.weave, indexed=indexed, mode=mode)
        if validate_inputs:
            self.validate()


def canonical_global_atoms(
    tree: CausalTree,
) -> List[Tuple[str, int, str, int, int, int, str]]:
    """Return canonical atom sequence keyed by global UUIDs for exact cross-replica checks."""
    si = tree.site_index
    return [
        (
            si.uuid_for_site(a.site) or "",
            a.index,
            si.uuid_for_site(a.cause_site) or "",
            a.cause_index,
            a.timestamp,
            int(a.value.kind),
            a.value.char,
        )
        for a in tree.weave.atoms
    ]


class CausalTreeString:
    """Collaborative text wrapper implementing visibility cache, anchor+chain+tombstone edits, and lookups."""

    def __init__(self, tree: CausalTree) -> None:
        self.ct = tree
        self._visible_indices: Optional[List[int]] = None

    def invalidate_cache(self) -> None:
        self._visible_indices = None

    def update_cache(self) -> List[int]:
        atoms = self.ct.weave.atoms
        vis: List[int] = []
        i = 0
        n = len(atoms)
        while i < n:
            atom = atoms[i]
            if atom.value.kind == AtomKind.INSERT:
                j = i + 1
                while j < n and atoms[j].value.kind == AtomKind.DELETE:
                    j += 1
                if j == i + 1:
                    vis.append(i)
                i = j
            else:
                i += 1
        self._visible_indices = vis
        return vis

    @property
    def visible_indices(self) -> List[int]:
        if self._visible_indices is None:
            return self.update_cache()
        return self._visible_indices

    def visible_text(self) -> str:
        atoms = self.ct.weave.atoms
        return "".join(atoms[idx].value.char for idx in self.visible_indices)

    def length(self) -> int:
        return len(self.visible_indices)

    def atom_for_char_index(self, char_idx: int) -> Tuple[int, int]:
        vis = self.visible_indices
        if char_idx <= 0:
            return self.ct.weave.atoms[0].atom_id
        return self.ct.weave.atoms[vis[char_idx - 1]].atom_id

    def char_index_for_atom(self, atom_id: Tuple[int, int]) -> Optional[int]:
        atoms = self.ct.weave.atoms
        if atom_id == atoms[0].atom_id:
            return 0
        vis = self.visible_indices
        for c_idx, weave_idx in enumerate(vis):
            if atoms[weave_idx].atom_id == atom_id:
                return c_idx + 1
        return None

    def replace_range(self, start: int, delete_len: int, text: str) -> None:
        vis = self.visible_indices
        atoms = self.ct.weave.atoms
        anchor = atoms[0].atom_id if start == 0 else atoms[vis[start - 1]].atom_id
        to_delete = [atoms[vis[pos]].atom_id for pos in range(start, start + delete_len)]

        prev = anchor
        for ch in text:
            added = self.ct.weave.add_atom(prev, AtomValue.insert(ch))
            prev = added.atom_id

        for target_id in to_delete:
            self.ct.weave.add_atom(target_id, AtomValue.delete())

        self.invalidate_cache()


def encode_varint(n: int) -> bytes:
    """Unsigned LEB128 varint."""
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def decode_varint(buf: bytes, offset: int) -> Tuple[int, int]:
    val = 0
    shift = 0
    while True:
        b = buf[offset]
        offset += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, offset
        shift += 7


def encode_zigzag(n: int) -> int:
    return (n << 1) ^ (n >> 63)


def decode_zigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


def encode_unmapped_uuid_fixed(tree: CausalTree) -> bytes:
    """Size-equivalent unmapped baseline: 20B header (16B owner UUID + 4B atom count) + 45B fixed metadata per atom + 1B len + UTF-8 char."""
    buf = bytearray()
    buf.extend(b"\x00" * 16)
    buf.extend(len(tree.weave.atoms).to_bytes(4, "little"))
    for atom in tree.weave.atoms:
        buf.extend(b"\x00" * 45)
        if atom.value.kind == AtomKind.INSERT:
            c_bytes = atom.value.char.encode("utf-8")
            buf.append(len(c_bytes))
            buf.extend(c_bytes)
    return bytes(buf)


def encode_mapped_fixed(tree: CausalTree) -> bytes:
    """Fixed-width mapped binary: siteIndex + 17B fixed metadata per atom + char payload."""
    buf = bytearray()
    buf.extend(len(tree.site_index.mapping).to_bytes(4, "little"))
    for key in tree.site_index.mapping:
        u_bytes = key.uuid.encode("utf-8")
        buf.extend(key.clock.to_bytes(8, "little", signed=True))
        buf.extend(len(u_bytes).to_bytes(2, "little"))
        buf.extend(u_bytes)
    buf.extend(tree.weave.owner.to_bytes(2, "little"))
    buf.extend(len(tree.weave.atoms).to_bytes(4, "little"))
    for atom in tree.weave.atoms:
        buf.extend(atom.site.to_bytes(2, "little"))
        buf.extend(atom.cause_site.to_bytes(2, "little"))
        buf.extend(atom.index.to_bytes(4, "little", signed=True))
        buf.extend(atom.cause_index.to_bytes(4, "little", signed=True))
        buf.extend(atom.timestamp.to_bytes(4, "little", signed=True))
        buf.append(int(atom.value.kind))
        if atom.value.kind == AtomKind.INSERT:
            c_bytes = atom.value.char.encode("utf-8")
            buf.append(len(c_bytes))
            buf.extend(c_bytes)
    return bytes(buf)


def encode_compact_varint(tree: CausalTree) -> bytes:
    """Compact encoding: siteIndex table + varint metadata + 1B value kind + UTF-8 char."""
    buf = bytearray()
    buf.extend(encode_varint(len(tree.site_index.mapping)))
    for key in tree.site_index.mapping:
        u_bytes = key.uuid.encode("utf-8")
        buf.extend(encode_varint(encode_zigzag(key.clock)))
        buf.extend(encode_varint(len(u_bytes)))
        buf.extend(u_bytes)
    buf.extend(encode_varint(tree.weave.owner))
    buf.extend(encode_varint(len(tree.weave.atoms)))
    for atom in tree.weave.atoms:
        buf.extend(encode_varint(atom.site))
        buf.extend(encode_varint(atom.cause_site))
        buf.extend(encode_varint(atom.index))
        buf.extend(encode_varint(atom.cause_index))
        buf.extend(encode_varint(atom.timestamp))
        buf.append(int(atom.value.kind))
        if atom.value.kind == AtomKind.INSERT:
            c_bytes = atom.value.char.encode("utf-8")
            buf.append(len(c_bytes))
            buf.extend(c_bytes)
    return bytes(buf)


def decode_compact_varint(data: bytes) -> CausalTree:
    """Lossless decoder for compact varint format."""
    off = 0
    s_count, off = decode_varint(data, off)
    site_entries: List[SiteKey] = []
    for _ in range(s_count):
        z_clk, off = decode_varint(data, off)
        clk = decode_zigzag(z_clk)
        u_len, off = decode_varint(data, off)
        uuid = data[off : off + u_len].decode("utf-8")
        off += u_len
        site_entries.append(SiteKey(clk, uuid))
    owner, off = decode_varint(data, off)
    a_count, off = decode_varint(data, off)
    atoms: List[Atom] = []
    weft: Dict[int, int] = {}
    max_t = 1
    for _ in range(a_count):
        site, off = decode_varint(data, off)
        c_site, off = decode_varint(data, off)
        idx, off = decode_varint(data, off)
        c_idx, off = decode_varint(data, off)
        ts, off = decode_varint(data, off)
        kind = AtomKind(data[off])
        off += 1
        ch = ""
        if kind == AtomKind.INSERT:
            clen = data[off]
            off += 1
            ch = data[off : off + clen].decode("utf-8")
            off += clen
        val = (
            AtomValue.null()
            if kind == AtomKind.NULL
            else (AtomValue.insert(ch) if kind == AtomKind.INSERT else AtomValue.delete())
        )
        atoms.append(Atom(site, c_site, idx, c_idx, ts, val))
        if idx > weft.get(site, NULL_INDEX):
            weft[site] = idx
        if ts > max_t:
            max_t = ts
    ct = CausalTree.__new__(CausalTree)
    ct.site_index = SiteIndex(site_entries)
    ct.weave = Weave(owner=owner)
    ct.weave.atoms = atoms
    ct.weave.weft = weft
    ct.weave.lamport = max_t
    ct.owner_uuid = ct.site_index.uuid_for_site(owner) or ""
    ct.validate()
    return ct

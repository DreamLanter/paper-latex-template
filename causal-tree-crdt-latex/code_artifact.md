# 《基于因果树 CRDT 的多端协同编辑系统设计与实现》论文修改意见与源码漏洞修复清单

> **总体判断**：导师给出的**“大修后再审”**结论成立且切中要害。当前版本较初稿已有实质性进步，但在**定理证明严密性、模型边界界定、实验可复现性以及源码基准测试准确性**上仍存在影响核心主张成立的硬伤。本文档汇总了导师意见核验、论文隐蔽问题、源码漏洞及可直接落地的修复方案。

---

## 一、导师意见逐条核验与评判

### （一）主要问题（1–7 条）

1. **定理前提表述与实际证明不完全吻合** — **完全正确，依据充分**
   - **现状问题**：4.4 节前置条件 (P3) 将 $<_{sib}$ 仅定义为满足反自反性、非对称性与传递性（严格偏序），无法保证任意两不同兄弟必可比较；但引理 2 与 3.3 节实际使用了**严格全序**（需补入完全性/三分律）。
   - **补充发现**：原文在“同站点时间戳严格递增”这一唯一性前提上还存在更深一层的规范脱节（见第二节第 3 条）。

2. **定理证明的关键归并步骤仍需补强** — **完全正确，且实际问题比导师指出的更严重**
   - **现状问题**：定理 1 证明在并发分支（$a \notin \mathcal{S}_R$ 且 $b \notin \mathcal{S}_L$）中不仅存在跳步，其关键断言“故必有 $u_a = a$ 且 $u_b = b$”在数学上**直接不成立**（见第二节第 2 条反例）。
   - **范围限定**：定理 1 仅证明了原子序列的集合求并等价与规范线性序，未证明站点表、织线与 Lamport 时钟的合并构成完整副本状态的半格归并，需明确限定范围或补全证明。

3. **删除可见性规则的适用边界应定义得更严格** — **基本正确，需结合泛型定义精确区分**
   - **现状问题**：3.5 节文本原子为三态枚举（`NULL`、`INSERT`、`DELETE`），若单棵因果树严格受泛型约束则不会被其他高优先级原子打断。但全文反复强调“同一核心树引擎承载文本、矢量图形与区间控制语义”，未显式声明“单树类型同构约束”或跨类型兼容规则。

4. **作者承认的意图偏差，不只是理论上的语义差异** — **完全正确，依据充分**
   - **现状问题**：3.4 节给出了清晰的最小反例（`aYXd`、`aXd`、`acXd`），但仅以一句话概括为“用确定性全序与低复杂度替代高昂的意图维护开销”。缺少对“用户可见破坏后果”“适用产品场景边界”以及“与 YATA/RGA/Fugue 等现代序列 CRDT 权衡对比”的深入讨论。

5. **实验结果有数量，但独立复现条件仍不充分** — **完全正确，依据充分**
   - **现状问题**：未提供代码仓库地址或补充材料；环境仅写“Python 3.13.5, WSL2 Linux 环境, 单线程 CPU 执行”，缺少 CPU/内存规格、计时函数、GC 控制与预热策略；合并基准每规模点仅重复 3 次，离散度大；`$2870.8\times$` 加速比不仅受限于特定场景，其基线实现还存在严重的算法退化（见第二节第 4 条）。

6. **渐近复杂度结论应与实现和测量范围分开表述** — **基本正确，需补全对称披露**
   - **现状问题**：摘要未提及本地编辑的 $O(N)$、批量粘贴的 $O(N^2)$ 及合并的 $O(W\log W)$ 额外空间代价；6.3 节未交代图 5(a) 合并耗时是否包含 `Validate`、站点重映射、倍增表构建及上层可见性缓存重建。

7. **部分实验与方法描述还需补齐** — **完全正确，已倒推出明确口径矛盾**
   - **现状问题**：5000 轮替换后，纯删除墓碑占比实为 $5000/10501 \approx 47.6\%$，而文中报出的 `95.2%` 实为“已删插入原子 + 删除原子”之和（非可见历史占比），摘要与结论存在概念混用。同时，“等长替换”未说明操作顺序与采样方式，三种编码对比也仅属内部纵向对照。

### （二）次要修改建议（4 条）

- **统一批量替换复杂度符号口径（正确）**：表 4 与 6.3 节写 $O(k\cdot(N+k))$，5.1 节写 $O((k+l_{del})\cdot(N+k+l_{del}))$，需统一并明确实验中 $l_{del}$ 的取值。
- **说明注册时钟 `(clock, UUID)` 的产生、持久化与不可变性（正确）**：需明确生产环境中 `clock` 来源及设备重装/时钟回拨下的不可变保障，否则破坏前置条件 (P1)。
- **突出区分“强最终一致性（SEC）”与“用户意图一致性”（正确）**：1.1 节用“结果收敛性”，定理 1 突然切换为“强最终一致性”，需明确界定二者边界。
- **收敛对矢量图形与通用构件的“已验证”表述（正确）**：全文实验仅覆盖 `CausalTreeString`，图形与构件应明确定位为“模型设计与数据类型扩展”。

---

## 二、导师意见中遗漏或表述不清的关键问题（论文层面）

1. **与核心参考文献 `[11]` 的原创性及贡献边界未厘清（重大风险）**
   - 表 2 脚注注明工程思路参考自文献 `[11]`（Baboulevitch, 2018），图 4 展示了英文界面的 macOS 模拟器（`"Birdliness"`、`"Fork Site"` 等），且 6.1 节坦言 Swift/iOS 端未做联调压测。必须在引言、表 2 和 6.1 节明确划分**继承/复现自 `[11]` 的部分**与**本文独立原创贡献**（形式化公理与收敛证明、最小反例、倍增 LCA 优化、紧凑变长编码、可复现 Python 实验台）。

2. **定理 1 证明中“$u_a = a$ 且 $u_b = b$”是错误命题（数学硬伤）**
   - **反例**：设 $L = [r_0, u_a, a]$、$R = [r_0, u_a, b]$，其中 $cause(u_a)=r_0$、$cause(a)=u_a$、$cause(b)=r_0$，且 $u_a <_{sib} b$。算法 2 先输出 $r_0, u_a$，随后停在 $a$（$a \notin R$）与 $b$（$b \notin L$）。此时 $LCA(a,b)=r_0$，分叉子节点为 $u_a$ 与 $b$，显然 $u_a \neq a$。
   - **修复思路**：删除该错误断言，改用**因果闭合性**证明 $block_L(a) \cap \mathcal{S}_R = \emptyset$ 及 $block_L(a)$ 整体严格先于 $R[j..]$（详见第五节修订稿）。

3. **同站点时间戳严格单调不变式缺失**
   - 3.3 节与引理 2 依赖“同站点不同原子时间戳 $t$ 严格递增”保证 $<_{sib}$ 全序性，但表 3 与 `Validate` 仅检查了 $t(a) > t(cause(a))$，未检查同站点内 $t(s, i) > t(s, i-1)$。

4. **性能对比基线退化为 $O(W^3)$，缺少消融实验**
   - 6.3(1) 节中 $W$ 放大 10 倍，基线耗时暴增 $1285.7\times$（立方级 $O(W^3)$），原因在于基线连 `atom_id -> index` 哈希表都未建。直接对比倍增优化与 $O(W^3)$ 朴素基线易被质疑为“稻草人对比”，必须补充**仅含位置哈希表（$O(W^2)$）的中间消融基线**。

5. **文献引用硬伤与前沿缺失**
   - **文献 `[6]` 严重误引**：正文 1.2 节称 `[6]` 为 WOOT，但文末 `[6]` 实为 Preguiça 等人（2009）的 **Treedoc** 论文（WOOT 应为 Oster et al., CSCW 2006）。
   - **近五年文献缺失**：缺少 RGA（2011）、Kleppmann 等人关于 CRDT 交错异常的研究（PaPoC 2019）、Fugue（2023）以及现代压缩/树索引实现（Automerge 列式编码、Diamond Types 等）。

6. **跨章节技术口径不一致与排版笔误**
   - **同步流程矛盾**：2.3 节文字写“判差—校验—编码—合并”，正文实际描述为发送方编码、接收方解码校验再判差合并，图 1 底部写“判差 $\to$ 编码 $\to$ 合并 $\to$ 校验”。
   - **矢量图形并发语义**：5.2 节区间变换未讨论一般几何变换（如旋转与缩放）不满足交换律的问题。
   - **排版校对**：表 3 字段列错位、表 5 表头“收效率”应为“收敛率”、1.2 节“巴CRDT”、6.2 节“Python 1验证实验台”、算法 2 右侧行号跳号、图 4 截图模糊、图 5(a) 图例遮挡曲线。

---

## 三、源码逐行核查发现的漏洞与测偏

核查文件：`causal_tree.py` 与 `run_experiments.py`

| 编号 | 核查项 | 源码实际实现 | 漏洞/测偏影响 |
| :--- | :--- | :--- | :--- |
| **1** | **合并基线复杂度与计时口径** | `integrate_baseline` 每次回溯调用 $O(N)$ 的 `find_atom_index_linear`，整体退化为 **$O(W^3)$**；基准中 `validate_inputs=False`，且双副本预共享 `SiteIndex` 未触发重映射，仅重复 3 次无预热 | 论文将基线标为 $O(W\cdot c)$（最坏 $O(W^2)$），未披露跳过校验与重映射，放大了 $2870.8\times$ 加速比 |
| **2** | **`insert_local` 耗时严重测偏** | `op_scaling` 循环调用 `ts.replace_range(pos, 0, "a")`，每次末尾 `invalidate_cache()`，导致下一次 `ts.length()` 强制触发全量 $O(N)$ 的 `update_cache()` | 图 5(b) 中 $N=8000$ 时 `insert_local` 报 `1.104 ms`、`visibility` 报 `0.814 ms`，实测 `insert_local` 中 **超过 73% 是缓存重建耗时**，非纯内核插入耗时 |
| **3** | **编码字节口径与站点数矛盾** | `encode_unmapped_uuid_fixed` 用 `b"\x00" * 45` 占位、无头部、无字符长度前缀，直接写 UTF-8（ASCII 占 1B）；`encode_mapped_fixed` 有表头 + 1B 长度前缀 + UTF-8（ASCII 占 2B）；序列化实验实际注册了 **6 个站点表项**（控制站点 0 + 站点 1–5） | 与论文声称的“UTF-16 码元（2B）”及表 6 脚注“5 个站点表项”矛盾，且各编码格式间字节口径不统一 |
| **4** | **墓碑占比与等长替换顺序** | 占比公式 `(n_hist - 1 - vis_len) / (n_hist - 1)` 分子含已删字符与删除墓碑；`replace_range(pos, 1, ch)` 实际是**先插入新字符、再删除旧字符**；`visibility_ms` 仅测 1 次 | 论文将 `95.2%` 误称为“墓碑占比”（纯墓碑为 `47.6%`）；正文“先删后插”与源码相反 |
| **5** | **核心不变式漏检与 `is_superset` 偏差** | `Weave.insert_local` 未检查 `atom.timestamp <= parent.timestamp`；`Weave.validate` 未检查同站点内时间戳严格递增；`CausalTree.is_superset` 对本地缺失但远端序号为 `-1` 的站点返回 `False` | 源码漏掉算法 1 第 2 行时间戳校验，`validate` 无法拦截同站点同时间戳兄弟；`is_superset` 与 4.3 节文字不一致 |
| **6** | **代数律与批量粘贴测试不严密** | 60 轮压测的幂等律、交换律、结合律仅比对 `visible_text()`（未比对完整规范原子序列）；`paste_k_scaling` 实测 `delete_len=0`（纯插入）且仅测 1 次 | 可见文本一致不能排除墓碑或隐藏原子序发散；纯插入实验与正文“批量粘贴替换”表述不符 |

---

## 四、源码精准修改方案

### 1. `causal_tree.py` 必改项

#### (1) 补齐 `insert_local` 与 `validate` 的时间戳不变式
```python
# 在 Weave.insert_local 中 parent.value.childless 检查之后新增：
if atom.timestamp <= parent.timestamp:
    raise ValidationError(
        f"timestamp violation: {atom.atom_id} (t={atom.timestamp}) <= cause {parent.atom_id} (t={parent.timestamp})"
    )
```

```python
# 在 Weave.validate 末尾，替换原 per_site_indices 校验逻辑：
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
```

#### (2) 新增中间消融基线 `integrate_hash_baseline`（$O(W^2)$）
```python
def integrate_hash_baseline(self, remote: "Weave") -> None:
    """Ablation baseline: O(W) hash position map, linear ancestor walk & block scan (worst-case O(W^2))."""
    L, R = self.atoms, remote.atoms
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

    i = j = 0
    out: List[Atom] = []
    while i < len(L) or j < len(R):
        if i == len(L):
            out.extend(a.copy() for a in R[j:])
            break
        if j == len(R):
            out.extend(a.copy() for a in L[i:])
            break
        a, b = L[i], R[j]
        if a.atom_id == b.atom_id:
            out.append(a.copy()); i += 1; j += 1
        elif a.atom_id == ROOT_ID:
            out.append(a.copy()); i += 1
        elif b.atom_id == ROOT_ID:
            out.append(b.copy()); j += 1
        elif self.weft_includes(b.atom_id):
            target = l_pos[b.atom_id]
            out.extend(x.copy() for x in L[i:target]); i = target
        elif remote.weft_includes(a.atom_id):
            target = r_pos[a.atom_id]
            out.extend(x.copy() for x in R[j:target]); j = target
        else:
            c1, c2 = chain(L, l_pos, i), chain(R, r_pos, j)
            k = 0
            while k < min(len(c1), len(c2)) and c1[k].atom_id == c2[k].atom_id:
                k += 1
            cmp_res = -1 if (k == len(c1) or (k < len(c2) and sibling_precedes(c1[k], c2[k]))) else 1
            if cmp_res < 0:
                end_i = self.causal_block_end_linear(i)
                out.extend(x.copy() for x in L[i:end_i]); i = end_i
            else:
                end_j = remote.causal_block_end_linear(j)
                out.extend(x.copy() for x in R[j:end_j]); j = end_j

    self.atoms = out
    for s, idx in remote.weft.items():
        if idx > self.weft.get(s, NULL_INDEX):
            self.weft[s] = idx
    self.lamport = max(self.lamport, remote.lamport)
```

#### (3) 统一编码口径与 `is_superset` 语义
- **`encode_unmapped_uuid_fixed`**：补齐头部（16B owner UUID + 4B 原子数）与字符长度前缀（1B `len(c_bytes)` + `c_bytes`），与 `encode_mapped_fixed` 和 `encode_compact_varint` 保持统一的可无损解码 UTF-8 口径。
- **`CausalTree.is_superset`**：将 `if uuid not in a: return False` 改为 `if idx > a.get(uuid, NULL_INDEX): return False`。

### 2. `run_experiments.py` 必改项

1. **修正 `insert_local` 基准测偏**：预先生成目标父原子列表，在计时循环内直接调用 `tree.weave.add_atom(parent_id, AtomValue.insert("a"))` 测量纯内核插入耗时；可单独报告“端到端单字符编辑（`insert_local + update_cache`）”作为对照。
2. **升级合并性能基准与阶段拆解**：
   - 增加 2 次预热 + **15–30 次有效重复**，输出 **Median 与 IQR / 95% CI**；在 `results.json` 中自动记录 CPU、核数、OS 与 Python 版本。
   - 同图对比三条曲线：朴素无索引基线 $O(W^3)$、哈希位置消融基线 $O(W^2)$、倍增索引优化 $O(W\log W)$。
   - 在 $W=4402$ 与 $W=17602$ 处拆分统计 `validate`、站点重映射（需构造未预共享站点表的测试对）、瞬态索引构建、核心归并和可见性缓存重建的耗时占比。
3. **升级代数律校验、站点数与墓碑统计**：
   - 新增 `canonical_global_atoms(tree)`（将 `site`/`cause_site` 还原为全局 UUID），在幂等律、交换律、结合律及终态收敛中比对**完整全局原子序列相等**。
   - 序列化实验中将 `for s in range(2, 6)` 改为 `for s in range(2, 5)`（5 站点表项含控制站点 0），或在论文表 6 中如实改为“6 个站点表项”。
   - 墓碑实验同时输出 `pure_tombstone_pct`（纯删除原子占比，5000 轮时为 `47.6%`）与 `non_visible_history_pct`（非可见历史占比 `95.2%`），每检查点重复测 `update_cache()` 20 次取中位数。

---

## 五、论文核心理论与边界修订参考稿

### 1. 第 4.4 节前置条件与定理 1 严格证明

> **前置条件（替换 4.4 节 P1–P4）**：
> - **(P1) 站点全序与不可变性**：全网任意站点的注册键 $(clk, u)$ 一经生成即持久化且不可修改，所有设备 UUID 互异，控制站点 $(0, \text{""})$ 恒占 0 号位。
> - **(P2) 副本良构、前驱完整与同站点时钟单调**：参与合并的副本均通过 `Validate` 检验，满足因果无环、任意非根原子的全部祖先均在副本内、非根原子满足 $t(a) > t(cause(a))$，且同一站点内随序号 $i$ 严格递增的原子满足时间戳严格递增（$i_1 < i_2 \implies t(s, i_1) < t(s, i_2)$）。
> - **(P3) 兄弟严格全序性**：同父不同兄弟集合上的比较算子 $<_{sib}$ 满足反自反性、非对称性、传递性与完全性（即严格全序）。在 (P1)–(P2) 下，同站点不同原子的 $t$ 严格递增，不同站点的绝对站点号 $s$ 互异，故三元组 $(priority, t, s)$ 在同父兄弟上全局唯一，式 (1) 严格满足 (P3)。
> - **(P4) 跨副本重映射对齐**：进入算法 2 前，双方已按合并后的全局 `SiteIndex` 完成原子站点号与织线键的保序重映射。

> **引理 3（并发分支的因果闭合与不交错性，新增独立引理）**：
> 设 $L, R$ 满足 (P1)–(P4)，在算法 2 某轮迭代开始时，循环不变式成立且当前队首 $a = L[i] \notin \mathcal{S}_R$、$b = R[j] \notin \mathcal{S}_L$。则：
> 1. $block_L(a) \cap \mathcal{S}_R = \emptyset$ 且 $block_R(b) \cap \mathcal{S}_L = \emptyset$；
> 2. $a$ 与 $b$ 互不为祖先，且二者的最近公共祖先 $p = LCA(a, b) \in \mathcal{S}_L \cap \mathcal{S}_R$；
> 3. 若 $cmp(a, b) < 0$，则 $block_L(a)$ 中所有原子在全局规范序 $\mathcal{L}(\mathcal{S}_L \cup \mathcal{S}_R)$ 下均严格先于 $R[j..]$ 中的任意原子。
>
> **证明**：
> 1. 因 $R$ 满足前驱完整闭环 (P2)，若 $block_L(a)$ 中存在任意原子 $x \in \mathcal{S}_R$，则 $x$ 的祖先 $a$ 必属于 $\mathcal{S}_R$，与 $a \notin \mathcal{S}_R$ 矛盾，故 $block_L(a) \cap \mathcal{S}_R = \emptyset$；同理 $block_R(b) \cap \mathcal{S}_L = \emptyset$。
> 2. 若 $a$ 是 $b$ 的祖先，由 $b \in \mathcal{S}_R$ 及 (P2) 必有 $a \in \mathcal{S}_R$，矛盾；反之亦然。故 $a, b$ 互不为祖先。因双方均以 $r_0$ 为根，$a$ 与 $b$ 必存在最近公共祖先 $p = LCA(a, b)$，且 $p$ 同时为 $a$ 和 $b$ 的真祖先，由因果闭合性得 $p \in \mathcal{S}_L \cap \mathcal{S}_R$。
> 3. 设 $u_a, u_b$ 分别为 $p$ 下包含 $a, b$ 的直接子节点（允许 $u_a \neq a$ 或 $u_b \neq b$）。由 $cmp(a, b) < 0$ 得 $u_a <_{sib} u_b$。对任意 $x \in block_L(a)$，因 $a$ 位于 $block(u_a)$ 内，故 $x$ 亦属于 $block(u_a)$；在全局规范序 $\mathcal{L}(\mathcal{S}_L \cup \mathcal{S}_R)$ 中，子树块 $block(u_a)$ 整体严格先于 $block(u_b)$，从而对任意 $x \in block_L(a)$ 均有 $x <_{\mathcal{L}} b$。又因 $R$ 本身按规范序排列，对任意 $y \in R[j..]$ 有 $b \le_{\mathcal{L}} y$，由传递性立得 $x <_{\mathcal{L}} y$。 $\blacksquare$

> **定理 1 证明修订要点**：
> - 在并发分支中直接引用引理 3，证明整块输出 $block_L(a)$ 不重、不漏、不错序、不交错。
> - 明确界定范围：上述归纳证明了**原子序列归并**与集合求并规范排序同构；结合引理 1（站点表归并为有序集合并，满足交换、结合、幂等律）以及织线逐站点取大（$\max$）与 Lamport 时钟取大（$\max$）构成有界并半格，由此整体保证**完整副本状态**（`SiteIndex`、`Weave`、局部织线与时钟）及纯确定性上层视图的强最终一致性（SEC）。

### 2. 第 3.5 节删除扫描规则的类型封闭边界

> **适用边界声明**：上述“单遍扫描紧随插入原子之后的连续 `DELETE` 原子”规则成立的前提是**单树实例的类型封闭性约束**——即协同文本所绑定的核心因果树仅允许写入 `AtomKind ∈ {NULL, INSERT, DELETE}` 三态原子，其中仅有 `DELETE` 具有 `priority = 1` 且 `childless = true`。当核心因果树用于矢量图形或未来在文本层扩展同为 `priority = 1` 的区间格式控制原子时，需采用二选一的接口约束：（1）按优先级分层保留 `priority(DELETE) > priority(control) > priority(INSERT)`，或（2）在可见性扫描阶段遍历被删插入原子之后所有高优先级无子兄弟段，只要其中存在至少一个 `DELETE` 原子即判定不可见，从而避免跨类型控制原子打断扫描逻辑。

---

## 六、修改优先级清单与执行顺序

| 优先级 | 修改项 | 具体修改动作 | 涉及章节/文件 |
| :--- | :--- | :--- | :--- |
| **P0（必须解决）** | 修正定理 1 错误命题并补强引理 | 删除“$u_a=a$ 且 $u_b=b$”，增补引理 3；限定定理范围并补全站点表/织线/时钟半格归并证明 | 论文 4.4 节 |
| **P0（必须解决）** | 补齐严格全序前提与时间戳不变式 | (P3) 写入严格全序；表 3、`insert_local`、`validate` 补齐同站点 $t$ 严格递增校验；补全 (P1) 不可变说明 | 论文 3.1/3.2/4.2/4.4 节；`causal_tree.py` |
| **P0（必须解决）** | 修复源码测偏并补做消融与多轮统计 | 修复 `insert_local` 测偏；新增 $O(W^2)$ 哈希消融基线；合并测试增至 15–30 次报中位数/IQR 及阶段耗时拆解；代数律改比对完整全局原子序列 | 论文 6.1–6.3 节，图 5；`causal_tree.py`、`run_experiments.py` |
| **P0（必须解决）** | 厘清与文献 `[11]` 的原创性边界 | 明确区分继承/复现自 `[11]` 的工程思路及图 4 原型归属与本文独立贡献 | 论文 0/1.2/6.1 节，表 2 |
| **P0（必须解决）** | 更正文献 `[6]` 误引、墓碑与编码口径 | 修正 WOOT/Treedoc 误引；区分非可见历史占比（95.2%）与纯墓碑占比（47.6%）；统一三种编码 UTF-8 字节口径与站点数 | 论文摘要/1.2/6.3/8 节，表 6，参考文献；源码 |
| **P1（重要补强）** | 界定删除扫描边界与意图偏差影响 | 写入 3.5 节类型封闭约束；补充并发交错的用户后果、适用场景及与 YATA/Fugue 的权衡分析 | 论文 3.4/3.5/7 节 |
| **P1（重要补强）** | 平衡复杂度披露与非文本模块定位 | 摘要与结论补全本地 $O(N)$、批量 $O(N^2)$ 与辅助空间 $O(W\log W)$；将图形/构件明确表述为设计扩展并补提几何变换非交换性 | 论文摘要/5.2/5.3/7/8 节 |
| **P1（重要补强）** | 补齐实验细节与近五年核心文献 | 说明等长替换先插后删顺序、编码对比内部边界、统一 $k$ 与 $l_{del}$；增引 RGA、Kleppmann (2019)、Fugue (2023) | 论文 1.2/4.5/5.1/6.3 节，表 4，参考文献 |
| **P2（规范润色）** | 统一图示流程、高清截图与全文校对 | 对齐图 1 与 2.3 节流程；替换高清图 4、调整图 5(a) 图例；校对表 3/表 5/算法 2 行号及笔误；清晰区分 SEC 与意图一致性 | 论文 1.1/2.3/4.2/6.1 节，图 1/4/5，表 3/5 |

### 建议执行顺序
1. **第一步（源码修复与重跑实验）**：按第四节修改 `causal_tree.py` 与 `run_experiments.py`，重跑生成最新 `results.json`，更新表 5、表 6、图 5、图 6。
2. **第二步（论文正文大修）**：按第五节与 P0/P1 清单修订理论证明、原创性声明、意图偏差讨论、文献引用与口径表述。
3. **第三步（复现材料与审稿回复）**：将修订后的代码与数据上传至公开仓库或随文附件，并撰写逐条对应导师 7 条主要意见 + 4 条次要意见的 Rebuttal。
# 青年优秀论文发布会论文 LaTeX 模板

本模板根据 `附件：青年优秀论文发布会论文格式要求.docx` 完整转换生成，严格对齐原 Word 模板的页面、字体、字号、行距、段距、标题层级、图表题注、三线表、页眉页脚与参考文献规则，并补全了可选的目录、附录、英文摘要与投稿元数据配置。

## 文件说明

- `youthpaper.cls`：自定义论文文档类（封装全部版式与宏包配置）
- `main.tex`：主 `.tex` 文档（含与原 Word 一致的完整示例与注释说明）
- `references.bib`：BibTeX 参考文献数据库（含原模板 J/M/C/N 与补充的 D/R/P 类型示例）
- `latexmkrc`：`latexmk` 一键编译配置（`XeLaTeX + Biber`）

## 编译方式

本模板使用 **XeLaTeX + Biber** 编译（支持中文字体与 GB/T 7714 参考文献规则）：

```bash
# 方式一：使用 latexmk 一键编译（推荐）
latexmk main.tex

# 方式二：分步手动编译
xelatex main.tex
biber main
xelatex main.tex
xelatex main.tex
```

> **字体说明**：默认开启 `auto` 自动探测：优先使用系统 `SimSun / SimHei / FangSong / KaiTi` 与 `Times New Roman`（兼容 Windows 与 WSL）；在纯 Linux / Overleaf 环境下自动回退为 TeX Live 内置 `Fandol` 字体与 `TeX Gyre Termes`。可在 `\documentclass[...]{youthpaper}` 中显式指定 `winfonts` 或 `fandolfonts`。

## 原 Word 模板格式对应关系一览

| 格式项 | 原 Word 模板设置（XML 实测与批注） | LaTeX 实现对应 |
| --- | --- | --- |
| **纸张与页边距** | A4（210×297 mm）；上 `2.54 cm`、下 `1.50 cm`、左 `3.17 cm`、右 `3.17 cm`、装订线 `0 cm` | `geometry`：`a4paper, top=2.54cm, left=3.17cm, right=3.17cm`；因页脚距底端 `1.75 cm` 大于下边距 `1.50 cm`，设 `bottom=2.25cm, footskip=0.50cm` 保证页脚基线位于距底 `1.75 cm` 且正文不与页脚重叠 |
| **页眉与页眉线** | 距顶端 `1.50 cm`；小五号（`9 pt`）黑体居中，`工程院青年优秀论文交流`；`thinThickSmallGap`（`sz=24`）上细下粗双线 | `fancyhdr`：`headheight=16pt, headsep=0.48cm`（上沿距顶 `1.50 cm`）；`\paperrunningheader` 配置文字；自定义 `\headrule` 绘制上细下粗双线（文武线） |
| **页脚与页码** | 距底端 `1.75 cm`；小五号（`9 pt`）宋体/Times New Roman 居中，阿拉伯数字连续页码（起始为 `1`），无页脚线 | `fancyhdr`：`\fancyfoot[C]{\zihao{-5}\songti \thepage}`，`plain` 与正文页样式统一 |
| **论文题目** | 小二号（`18 pt`）黑体加粗居中，固定行距 `18 pt`，题下空一行（`18 pt`） | `\papertitle`，`\fontsize{18pt}{22pt}\bfseries\heiti`，下方 `\vspace{18pt}` |
| **作者与单位** | 作者：小四号（`12 pt`）仿宋居中，固定行距 `22 pt`；单位：小五号（`9 pt`）楷体居中，单位下空一行（`15.6 pt`） | `\paperauthor`（12pt 仿宋，行距 22pt），`\paperaffiliation`（9pt 楷体，行距 15.6pt），下方 `\vspace{15.6pt}` |
| **摘要与关键词** | 首行缩进 2 字符；“摘要：”“关键词：”五号（`10.5 pt`）黑体加粗；内容五号楷体；行距按网格 `15.6 pt`，段前段后 `0 pt` | `cnabstract` 环境与 `\cnkeywords` 命令，`\hspace*{2\ccwd}` 首行缩进 |
| **正文与数学** | 五号（`10.5 pt`）宋体，西文 `Times New Roman`，首行缩进 2 字符，两端对齐，网格行距 `15.6 pt`，段前段后 `0 pt`；变量斜体、函数名正体 | `\linespread{1.2381}`（`12.6pt × 1.2381 = 15.6pt`），`\parindent=2\ccwd`；`unicode-math` + `\st`（正体 `s.t.`） |
| **标题层级** | `0 引言` 起步；一级：小四号（`12 pt`）黑体，节前空一行；二级：五号黑体；三级：五号楷体 | `ctexset` + `\setcounter{section}{-1}`（可通过类选项 `oneintro` 改为从 `1` 开始） |
| **目录（补充）** | 原 Word 模板未包含 | 通过类选项 `toc` 或 `\tableofcontents` 启用：小四号黑体居中标题“目　录”，五号黑体/宋体层级目录项 |
| **表题、三线表与表注** | 表题置顶：六号（`7.5 pt`）黑体加粗居中，`表1  名称`；三线表（顶线/底线 `1.0 pt`、栏线 `0.5 pt`），表内六号宋体；`注：`/`资料来源：` 六号宋体加粗开头 | `caption` + `booktabs`（`\heavyrulewidth=1.0pt`, `\lightrulewidth=0.5pt`）+ `yptablebody` + `\tablenote` / `\tablesource` |
| **图题与图内标注** | 图题置底：六号（`7.5 pt`）黑体加粗居中，`图1 名称`；图内标注六号宋体，变量斜体 | `caption` + 示例 TikZ 矢量图（支持替换为 `\includegraphics`） |
| **参考文献** | 标题“参考文献：”五号黑体居中（红字要求），节前空一行；条目小五号（`9 pt`）宋体；GB/T 7714 顺序编码制，正文上标 `[1]`；外文姓前名后、姓不大写、名缩写无点无空格、超 3 人加斜体 *et al.* | `biblatex`（`style=gb7714-2015, gbnamefmt=lowercase, gbalign=left, gbpub=false`）+ `\bibinitdelim` 清空 + 斜体 *et al.*；`\cite` / `\upcite` 上标，`\parencite` / `\inlinecite` 行内 |
| **附录（补充）** | 原 Word 模板未包含 | 在 `\printbibliography` 后使用 `\appendix`，自动切换为 `附录A`、`A.1`、`表A1`、`图A1`、`(A1)` |

## 需要根据学校或期刊要求补充/确认的字段

1. **页眉名称**：`\paperrunningheader{...}`（默认保留 `工程院青年优秀论文交流`）。
2. **论文题目与作者信息**：`\papertitle`、`\paperauthor`、`\paperaffiliation`（若有多位作者、多单位或通信作者标注，可按目标刊物要求改用上标序号并删去“学号”字段，补充城市与邮编）。
3. **可选学术元数据（原 Word 模板未含）**：
   - 英文题目/作者/单位/摘要/关键词：`\paperentitle`、`\paperenauthor`、`\paperenaffiliation`、`enabstract`、`\enkeywords`。
   - 中图分类号与文献标志码：`\paperclc`、`\paperdoccode` + `\makeclcline`。
   - 基金项目、作者简介与通信作者邮箱：`\paperfunding`（自动以首页无编号脚注输出）。
4. **版式可选项**：
   - 章节是否从 `0 引言` 开始：默认 `zerointro`，若需从 `1` 开始改为 `oneintro`。
   - 是否需要目录页：默认 `notoc`，需要时改为 `toc`。
   - “参考文献：”对齐方式：原 Word 批注写明“五黑，居中”，示例段落 XML 遗留为左对齐；模板默认按文字要求居中（`refcenter`），如需左对齐可改为 `refleft`。
   - 参考文献标准细则：默认隐藏 DOI/URL（`nobibdoi`），若期刊严格执行 GB/T 7714-2015 含联机信息可改为 `bibdoi`；另原模板示例 `[4]` 会议论文集析出文献采用早年 `[A]` 标识与 `.页码`，模板依现行国标采用 `[C]//` 与 `:页码`。

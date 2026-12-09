%==============================================================================
% youthpaper.cls
% 根据《青年优秀论文发布会论文格式要求.docx》完整转换的 LaTeX 论文模板文档类
% 编译引擎：XeLaTeX（推荐配合 biber + latexmk 编译）
%==============================================================================
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{youthpaper}[2026/12/09 v1.0 Youth Excellent Paper LaTeX Template]

\RequirePackage{iftex}
\ifXeTeX\else
  \ClassError{youthpaper}{%
    This template requires XeLaTeX (current engine is not XeTeX)%
  }{%
    Please switch your compiler/recipe from pdfLaTeX to XeLaTeX (e.g. `xelatex` or `latexmk (xelatex)`).%
  }
\fi

%------------------------------------------------------------------------------
% 1. 类选项定义
%------------------------------------------------------------------------------
\newif\if@yp@toc        \@yp@tocfalse       % 是否自动输出目录（原 Word 模板无目录）
\newif\if@yp@zerointro  \@yp@zerointrotrue  % 是否从“0 引言”开始编号（原模板为 0）
\newif\if@yp@refcenter  \@yp@refcentertrue  % 参考文献标题是否居中（原模板红字要求居中）
\newif\if@yp@bibdoi     \@yp@bibdoifalse    % 参考文献是否显示 DOI/URL（默认按原模板隐藏）
\newif\if@yp@fandolonly \@yp@fandolonlyfalse
\newif\if@yp@winonly    \@yp@winonlyfalse

\DeclareOption{toc}{\@yp@toctrue}
\DeclareOption{notoc}{\@yp@tocfalse}
\DeclareOption{zerointro}{\@yp@zerointrotrue}
\DeclareOption{oneintro}{\@yp@zerointrofalse}
\DeclareOption{refcenter}{\@yp@refcentertrue}
\DeclareOption{refleft}{\@yp@refcenterfalse}
\DeclareOption{bibdoi}{\@yp@bibdoitrue}
\DeclareOption{nobibdoi}{\@yp@bibdoifalse}
\DeclareOption{fandolfonts}{\@yp@fandolonlytrue}
\DeclareOption{winfonts}{\@yp@winonlytrue}

% 其余未识别选项透传给 ctexart
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{ctexart}}
\ProcessOptions\relax

% 基于 ctexart，默认五号字（10.5pt），UTF-8 编码
\LoadClass[zihao=5,UTF8]{ctexart}

%------------------------------------------------------------------------------
% 2. 基础宏包加载
%------------------------------------------------------------------------------
\RequirePackage{xparse}
\RequirePackage{etoolbox}
\RequirePackage{geometry}
\RequirePackage{fancyhdr}
\RequirePackage{amsmath}
\RequirePackage{unicode-math}
\RequirePackage{graphicx}
\RequirePackage{tikz}
\RequirePackage{booktabs}
\RequirePackage{array}
\RequirePackage{tabularx}
\RequirePackage{multirow}
\RequirePackage{caption}
\RequirePackage{float}
\RequirePackage{enumitem}
\RequirePackage{tocloft}
\RequirePackage{chngcntr}
\RequirePackage[colorlinks=false,hidelinks,bookmarksnumbered=true]{hyperref}

%------------------------------------------------------------------------------
% 3. 页面尺寸与页边距（严格对应 Word sectPr 设置）
%    Word 原值（单位 dxa，1 cm = 566.93 dxa）：
%      纸张 A4: w=11906 (210mm), h=16838 (297mm)
%      上边距 top=1440 (2.54cm), 下边距 bottom=851 (1.50cm)
%      左边距 left=1797 (3.17cm), 右边距 right=1797 (3.17cm)
%      装订线 gutter=0cm
%      页眉距顶端 header=851 (1.50cm), 页脚距底端 footer=992 (1.75cm)
%    注：由于 Word 中页脚距底端(1.75cm)大于下边距(1.50cm)，Word 排版时会自动
%        将正文下边界上推至页脚上方以避免正文与页脚重叠；此处设 bottom=2.25cm、
%        footskip=0.50cm，使页脚基线精确位于距纸底 1.75cm 处且与正文互不遮挡。
%------------------------------------------------------------------------------
\geometry{
  a4paper,
  top=2.54cm,
  bottom=2.25cm,
  left=3.17cm,
  right=3.17cm,
  bindingoffset=0cm,
  headheight=16pt,
  headsep=0.48cm,
  footskip=0.50cm
}

%------------------------------------------------------------------------------
% 4. 字体配置（中文字体 + 西文 Times New Roman 体系，兼顾跨平台自动回退）
%    Word docDefaults：西文 Times New Roman；中文默认宋体，支持黑体/仿宋/楷体。
%------------------------------------------------------------------------------
\newcommand{\@yp@setup@win@pathfonts}{%
  \setmainfont{times.ttf}[
    Path=/mnt/c/Windows/Fonts/,
    BoldFont=timesbd.ttf,
    ItalicFont=timesi.ttf,
    BoldItalicFont=timesbi.ttf
  ]%
  \setCJKmainfont{simsun.ttc}[
    Path=/mnt/c/Windows/Fonts/,
    FontIndex=0,
    AutoFakeBold=2.0,
    ItalicFont=simkai.ttf
  ]%
  \setCJKfamilyfont{zhsong}{simsun.ttc}[
    Path=/mnt/c/Windows/Fonts/,
    FontIndex=0,
    AutoFakeBold=2.0
  ]%
  \setCJKfamilyfont{zhhei}{simhei.ttf}[
    Path=/mnt/c/Windows/Fonts/,
    AutoFakeBold=2.0
  ]%
  \setCJKfamilyfont{zhfs}{simfang.ttf}[
    Path=/mnt/c/Windows/Fonts/,
    AutoFakeBold=2.0
  ]%
  \setCJKfamilyfont{zhkai}{simkai.ttf}[
    Path=/mnt/c/Windows/Fonts/,
    AutoFakeBold=2.0
  ]%
}

\newcommand{\@yp@setup@sys@winfonts}{%
  \setmainfont{Times New Roman}%
  \setCJKmainfont{SimSun}[AutoFakeBold=2.0,ItalicFont=KaiTi]%
  \setCJKfamilyfont{zhsong}{SimSun}[AutoFakeBold=2.0]%
  \setCJKfamilyfont{zhhei}{SimHei}[AutoFakeBold=2.0]%
  \IfFontExistsTF{FangSong}{%
    \setCJKfamilyfont{zhfs}{FangSong}[AutoFakeBold=2.0]%
  }{%
    \IfFontExistsTF{FangSong_GB2312}{%
      \setCJKfamilyfont{zhfs}{FangSong_GB2312}[AutoFakeBold=2.0]%
    }{}%
  }%
  \IfFontExistsTF{KaiTi}{%
    \setCJKfamilyfont{zhkai}{KaiTi}[AutoFakeBold=2.0]%
  }{%
    \IfFontExistsTF{KaiTi_GB2312}{%
      \setCJKfamilyfont{zhkai}{KaiTi_GB2312}[AutoFakeBold=2.0]%
    }{}%
  }%
}

\newcommand{\@yp@setup@fandolfonts}{%
  \IfFontExistsTF{TeX Gyre Termes}{%
    \setmainfont{TeX Gyre Termes}%
  }{%
    \IfFontExistsTF{Liberation Serif}{\setmainfont{Liberation Serif}}{}%
  }%
  \IfFontExistsTF{FandolSong-Regular.otf}{%
    \setCJKmainfont{FandolSong-Regular.otf}[
      BoldFont=FandolSong-Bold.otf,
      ItalicFont=FandolKai-Regular.otf
    ]%
    \setCJKfamilyfont{zhsong}{FandolSong-Regular.otf}[BoldFont=FandolSong-Bold.otf]%
    \setCJKfamilyfont{zhhei}{FandolHei-Regular.otf}[BoldFont=FandolHei-Bold.otf]%
    \setCJKfamilyfont{zhfs}{FandolFang-Regular.otf}[AutoFakeBold=2.0]%
    \setCJKfamilyfont{zhkai}{FandolKai-Regular.otf}[AutoFakeBold=2.0]%
  }{}%
}

\ExplSyntaxOn
\newcommand{\@yp@if@windows@os}[2]{
  \sys_if_platform_windows:TF {#1} {#2}
}
\ExplSyntaxOff

\if@yp@fandolonly
  \@yp@setup@fandolfonts
\else
  \if@yp@winonly
    \@yp@if@windows@os{%
      \@yp@setup@sys@winfonts
    }{%
      \IfFileExists{/mnt/c/Windows/Fonts/simsun.ttc}{%
        \@yp@setup@win@pathfonts
      }{\@yp@setup@fandolfonts}%
    }%
  \else
    % auto：原生 Windows -> WSL Windows 字体目录 -> TeX Live 内置 Fandol（无 mktextfm 报错）
    \@yp@if@windows@os{%
      \@yp@setup@sys@winfonts
    }{%
      \IfFileExists{/mnt/c/Windows/Fonts/simsun.ttc}{%
        \@yp@setup@win@pathfonts
      }{%
        \@yp@setup@fandolfonts
      }%
    }%
  \fi
\fi

% 数学字体（与 Times New Roman 风格一致，确保变量斜体、算子正体）
\IfFontExistsTF{TeX Gyre Termes Math}{%
  \setmathfont{TeX Gyre Termes Math}%
}{}
\DeclareMathOperator{\st}{s.t.}

%------------------------------------------------------------------------------
% 5. 全局行距、段前段后与缩进设置
%    Word docGrid: linePitch="312" dxa (15.6pt)，Normal 字号 21 (10.5pt)
%    ctex zihao=5 基础 baselineskip=12.6pt，12.6 * 1.2381 = 15.60pt
%------------------------------------------------------------------------------
\linespread{1.2381}\selectfont
\setlength{\parskip}{0pt}
\setlength{\parindent}{2\ccwd}
\sloppy

%------------------------------------------------------------------------------
% 6. 页眉、页脚与页码设置（fancyhdr）
%    - 页眉：小五号(9pt)黑体，居中，内容可由 \paperrunningheader 修改
%      页眉线：上细下粗双线（文武线），还原 Word thinThickSmallGap (sz=24)
%    - 页脚：小五号(9pt)宋体/Times New Roman，居中阿拉伯数字页码，无页脚线
%------------------------------------------------------------------------------
\newcommand{\@paperrunningheader}{工程院青年优秀论文交流}
\newcommand{\paperrunningheader}[1]{\renewcommand{\@paperrunningheader}{#1}}

\newcommand{\@yp@drawheadrule}{%
  \vspace{1.5pt}%
  \hrule height 0.6pt width \headwidth
  \vspace{1.2pt}%
  \hrule height 1.8pt width \headwidth
}

\fancypagestyle{ypstyle}{%
  \fancyhf{}%
  \fancyhead[C]{\zihao{-5}\heiti \@paperrunningheader}%
  \fancyfoot[C]{\zihao{-5}\songti \thepage}%
  \renewcommand{\headrule}{\@yp@drawheadrule}%
  \renewcommand{\footrulewidth}{0pt}%
}
\fancypagestyle{plain}{%
  \fancyhf{}%
  \fancyhead[C]{\zihao{-5}\heiti \@paperrunningheader}%
  \fancyfoot[C]{\zihao{-5}\songti \thepage}%
  \renewcommand{\headrule}{\@yp@drawheadrule}%
  \renewcommand{\footrulewidth}{0pt}%
}
\pagestyle{ypstyle}
\pagenumbering{arabic}

%------------------------------------------------------------------------------
% 7. 标题层级格式（ctexset）
%    - 一级标题：小四号(12pt)黑体（不加粗），左对齐，节前空一行(15.6pt)，节后 0 空行
%    - 二级标题：五号(10.5pt)黑体（不加粗），左对齐，段前段后 0
%    - 三级标题：五号(10.5pt)楷体（不加粗），左对齐，段前段后 0
%    注：afterskip 设为 1sp（极小正值）以保证标题独立成行而避免变成行内标题
%------------------------------------------------------------------------------
\setcounter{secnumdepth}{3}
\setcounter{tocdepth}{3}

\ctexset{
  section = {
    format     = \zihao{-4}\heiti\raggedright,
    name       = {,},
    number     = \arabic{section},
    aftername  = {\ },
    beforeskip = 15.6pt,
    afterskip  = 1sp,
  },
  subsection = {
    format     = \zihao{5}\heiti\raggedright,
    aftername  = {\ },
    beforeskip = 1sp,
    afterskip  = 1sp,
  },
  subsubsection = {
    format     = \zihao{5}\kaishu\raggedright,
    aftername  = {\ },
    beforeskip = 1sp,
    afterskip  = 1sp,
  },
}

\if@yp@zerointro
  \AtBeginDocument{\setcounter{section}{-1}}
\fi

%------------------------------------------------------------------------------
% 8. 题目、作者、单位、摘要、关键词及可选补充字段
%------------------------------------------------------------------------------
\newcommand{\@papertitle}{请填写论文题目}
\newcommand{\@paperauthor}{作者姓名}
\newcommand{\@paperaffiliation}{（1.学校及学院，专业，学号）}
\newcommand{\@paperentitle}{}
\newcommand{\@paperenauthor}{}
\newcommand{\@paperenaffiliation}{}
\newcommand{\@paperclc}{}
\newcommand{\@paperdoccode}{}
\newcommand{\@paperfunding}{}

\newcommand{\papertitle}[1]{\renewcommand{\@papertitle}{#1}}
\newcommand{\paperauthor}[1]{\renewcommand{\@paperauthor}{#1}}
\newcommand{\paperaffiliation}[1]{\renewcommand{\@paperaffiliation}{#1}}
\newcommand{\paperentitle}[1]{\renewcommand{\@paperentitle}{#1}}
\newcommand{\paperenauthor}[1]{\renewcommand{\@paperenauthor}{#1}}
\newcommand{\paperenaffiliation}[1]{\renewcommand{\@paperenaffiliation}{#1}}
\newcommand{\paperclc}[1]{\renewcommand{\@paperclc}{#1}}
\newcommand{\paperdoccode}[1]{\renewcommand{\@paperdoccode}{#1}}
\newcommand{\paperfunding}[1]{\renewcommand{\@paperfunding}{#1}}

% 首页无标号脚注（用于可选基金项目、作者简介、通信作者）
\newcommand{\@yp@blfootnote}[1]{%
  \begingroup
  \renewcommand\thefootnote{}%
  \footnote{\zihao{6}\songti #1}%
  \addtocounter{footnote}{-1}%
  \endgroup
}

\newcommand{\makepapertitle}{%
  {\centering
    \setlength{\parskip}{0pt}%
    % 题目：小二号(18pt)黑体加粗，居中；单行行高 18pt，多行留适当行距防重叠
    {\fontsize{18pt}{22pt}\selectfont\bfseries\heiti \@papertitle\par}%
    % 题下空一行（Word P1: line=360 exact = 18pt）
    \vspace{18pt}%
    % 作者：小四号(12pt)仿宋，居中，固定行距 22pt（Word P2: line=440 exact）
    \ifdefempty{\@paperauthor}{}{{\fontsize{12pt}{22pt}\selectfont\fangsong \@paperauthor\par}}%
    % 单位/专业/学号：小五号(9pt)楷体，居中，网格单倍行距 15.6pt
    \ifdefempty{\@paperaffiliation}{}{{\fontsize{9pt}{15.6pt}\selectfont\kaishu \@paperaffiliation\par}}%
  }%
  % 单位下空一行（Word P4: 15.6pt）
  \vspace{15.6pt}%
  \ifdefempty{\@paperfunding}{}{\@yp@blfootnote{\@paperfunding}}%
}

% 中文摘要环境（Word P5：首行缩进2字符，“摘要：”五号黑体加粗，内容五号楷体）
\newenvironment{cnabstract}{%
  \par\noindent\hspace*{2\ccwd}%
  {\zihao{5}\bfseries\heiti 摘要：}\hspace{0.5em}%
  \begingroup\zihao{5}\kaishu\ignorespaces
}{%
  \endgroup\par
}

% 中文关键词命令（Word P6：首行缩进2字符，“关键词：”五号黑体加粗，内容五号楷体）
\newcommand{\cnkeywords}[1]{%
  \par\noindent\hspace*{2\ccwd}%
  {\zihao{5}\bfseries\heiti 关键词：}{\zihao{5}\kaishu #1}\par
}

% 可选：英文前置信息块（按学校或期刊要求按需调用，原 Word 模板无此部分）
\newcommand{\makeenfrontmatter}{%
  \ifdefempty{\@paperentitle}{}{%
    \vspace{10pt}%
    {\centering
      {\fontsize{14pt}{18pt}\selectfont\bfseries \@paperentitle\par}%
      \ifdefempty{\@paperenauthor}{}{\vspace{6pt}{\fontsize{10.5pt}{15pt}\selectfont \@paperenauthor\par}}%
      \ifdefempty{\@paperenaffiliation}{}{{\fontsize{9pt}{13pt}\selectfont\itshape \@paperenaffiliation\par}}%
    }%
    \vspace{6pt}%
  }%
}

\newenvironment{enabstract}{%
  \par\noindent\hspace*{2\ccwd}%
  {\zihao{5}\bfseries Abstract: }\hspace{0.25em}%
  \begingroup\zihao{5}\ignorespaces
}{%
  \endgroup\par
}

\newcommand{\enkeywords}[1]{%
  \par\noindent\hspace*{2\ccwd}%
  {\zihao{5}\bfseries Key words: }{\zihao{5} #1}\par
}

% 可选：中图分类号与文献标志码行
\newcommand{\makeclcline}{%
  \ifboolexpr{ not test {\ifdefempty{\@paperclc}} or not test {\ifdefempty{\@paperdoccode}} }{%
    \par\noindent\hspace*{2\ccwd}%
    {\zihao{5}\bfseries\heiti 中图分类号：}{\zihao{5}\songti \@paperclc}\hspace{2em}%
    {\zihao{5}\bfseries\heiti 文献标志码：}{\zihao{5}\songti \@paperdoccode}\par
  }{}%
}

%------------------------------------------------------------------------------
% 9. 目录格式（按需启用，原 Word 模板无目录页）
%------------------------------------------------------------------------------
\renewcommand{\contentsname}{目\quad 录}
\renewcommand{\cfttoctitlefont}{\hfill\zihao{-4}\heiti}
\renewcommand{\cftaftertoctitle}{\hfill\mbox{}\par\vspace{6pt}}
\setlength{\cftbeforetoctitleskip}{0pt}
\setlength{\cftaftertoctitleskip}{0pt}

\renewcommand{\cftsecfont}{\zihao{5}\heiti}
\renewcommand{\cftsecpagefont}{\zihao{5}\songti}
\renewcommand{\cftsecleader}{\cftdotfill{\cftdotsep}}
\renewcommand{\cftsubsecfont}{\zihao{5}\songti}
\renewcommand{\cftsubsecpagefont}{\zihao{5}\songti}
\renewcommand{\cftsubsubsecfont}{\zihao{5}\songti}
\renewcommand{\cftsubsubsecpagefont}{\zihao{5}\songti}
\setlength{\cftsecindent}{0em}
\setlength{\cftsubsecindent}{1.5em}
\setlength{\cftsubsubsecindent}{3em}
\setlength{\cftsecnumwidth}{1.8em}
\setlength{\cftsubsecnumwidth}{2.5em}
\setlength{\cftsubsubsecnumwidth}{3.2em}

\newcommand{\makepapertoc}{%
  \if@yp@toc
    \par\vspace{15.6pt}%
    \begingroup
    \tableofcontents
    \endgroup
    \newpage
  \fi
}

%------------------------------------------------------------------------------
% 10. 图表题注、三线表及表注/资料来源格式
%     - 表题注：置于表上方，六号(7.5pt)黑体加粗，居中，格式“表1  名称”
%     - 图题注：置于图下方，六号(7.5pt)黑体加粗，居中，格式“图1 名称”
%     - 三线表：顶线 1.0pt、栏线 0.5pt、底线 1.0pt，表内六号(7.5pt)宋体居中
%     - 表注/资料来源：六号(7.5pt)宋体，“注：”“资料来源：”加粗
%------------------------------------------------------------------------------
\DeclareCaptionFont{liuhaohei}{\zihao{6}\bfseries\heiti}
\DeclareCaptionLabelFormat{yptblfmt}{#1#2\hspace{0.5em}}
\DeclareCaptionLabelFormat{ypfigfmt}{#1#2\hspace{0.35em}}

\captionsetup{
  font=liuhaohei,
  justification=centering,
  singlelinecheck=false
}
\captionsetup[table]{
  position=top,
  labelformat=yptblfmt,
  labelsep=none,
  aboveskip=4pt,
  belowskip=4pt
}
\captionsetup[figure]{
  position=bottom,
  labelformat=ypfigfmt,
  labelsep=none,
  aboveskip=4pt,
  belowskip=4pt
}

% 三线表线宽配置（对应 Word sz=8 (1.0pt), sz=4 (0.5pt)）
\setlength{\heavyrulewidth}{1.0pt}
\setlength{\lightrulewidth}{0.5pt}
\setlength{\cmidrulewidth}{0.5pt}

% 表格正文样式辅助环境（自动设六号宋体、紧凑行距）
\newenvironment{yptablebody}{%
  \centering\zihao{6}\songti
  \renewcommand{\arraystretch}{1.25}%
  \linespread{1.05}\selectfont
}{}

% 表注与资料来源（对应 Word P20/P21：六号宋体，首行缩进 21pt，注/资料来源加粗）
\newcommand{\tablenote}[1]{%
  \par\vspace{2pt}%
  {\raggedright\noindent\hspace*{21pt}{\zihao{6}\songti\textbf{注：}#1}\par}%
}
\newcommand{\tablesource}[1]{%
  \par\vspace{1pt}%
  {\raggedright\noindent\hspace*{21pt}{\zihao{6}\songti\textbf{资料来源：}#1}\par}%
}

%------------------------------------------------------------------------------
% 11. 列表间距微调
%------------------------------------------------------------------------------
\setlist{nosep, leftmargin=2\ccwd}

%------------------------------------------------------------------------------
% 12. 参考文献设置（biblatex + biber，GB/T 7714 顺序编码制）
%     - 标题：五号(10.5pt)黑体，居中（可用 refleft 类选项切换左对齐），节前空一行(15.6pt)
%     - 条目：小五号(9pt)宋体，西文 Times New Roman
%     - 外文著者：姓前名后，姓不全部大写，多字母名缩写无点无空格，超过3人加斜体 et al.
%     - 正文引用：\cite{key} / \upcite{key} / \supercite{key}（上标 [1]）；
%                 \parencite{key} / \inlinecite{key}（行内 [1]）
%------------------------------------------------------------------------------
\if@yp@bibdoi
  \RequirePackage[
    backend=biber,
    style=gb7714-2015,
    gbnamefmt=lowercase,
    gbalign=left,
    gbpub=false,
    maxbibnames=3,
    minbibnames=3,
    doi=true,
    url=true
  ]{biblatex}
\else
  \RequirePackage[
    backend=biber,
    style=gb7714-2015,
    gbnamefmt=lowercase,
    gbalign=left,
    gbpub=false,
    maxbibnames=3,
    minbibnames=3,
    doi=false,
    url=false
  ]{biblatex}
\fi

% 多个英文名缩写字母之间不留空格与缩写点（如 Eber JM, Ramanantsoa BG）
\renewrobustcmd*{\bibinitdelim}{}
\renewrobustcmd*{\bibinithyphendelim}{}

% 超过 3 位作者的英文“et al.”使用斜体；页码区间短横线不换行拆分
\DefineBibliographyStrings{english}{
  andothers = {\emph{et al\adddot}},
  andothersincite = {\emph{et al\adddot}},
}
\DefineBibliographyExtras{english}{\renewcommand*{\bibrangedash}{\mbox{-}}}
\DeclareFieldFormat{urldate}{\mbox{#1}}

\renewcommand*{\bibfont}{\fontsize{9pt}{14pt}\selectfont\songti}
\setlength{\bibitemsep}{0pt}
\setlength{\bibparsep}{0pt}

% 统一上标引用与行内引用命令（gb7714-2015.cbx 已内置 \upcite 与 \inlinecite）
\renewrobustcmd*{\supercite}{\cite}
\providecommand{\inlinecite}[1]{\parencite{#1}}

% 参考文献标题格式
\newcommand{\@yp@refheading}{%
  \vspace{15.6pt}%
  \noindent
  \if@yp@refcenter
    \parbox{\linewidth}{\centering\zihao{5}\heiti 参考文献：}%
  \else
    {\zihao{5}\heiti 参考文献：}%
  \fi
  \par\vspace{2pt}%
}

\defbibheading{bibliography}[参考文献]{%
  \@yp@refheading
  \phantomsection
  \addcontentsline{toc}{section}{#1}%
}

%------------------------------------------------------------------------------
% 13. 附录设置（原 Word 模板未含，按正文标题层级与图表编号规则补全）
%     使用方式：在 \printbibliography 之后调用 \appendix
%------------------------------------------------------------------------------
\g@addto@macro\appendix{%
  \setcounter{section}{0}%
  \ctexset{
    section = {
      name   = {附录,},
      number = \Alph{section},
    },
  }%
  \counterwithin{table}{section}%
  \counterwithin{figure}{section}%
  \counterwithin{equation}{section}%
  \renewcommand{\thetable}{\Alph{section}\arabic{table}}%
  \renewcommand{\thefigure}{\Alph{section}\arabic{figure}}%
  \renewcommand{\theequation}{\Alph{section}\arabic{equation}}%
  \addtocontents{toc}{\protect\setlength{\cftsecnumwidth}{3.6em}}%
}

\endinput

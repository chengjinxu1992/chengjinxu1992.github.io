"""Automated bilingual (EN & ZH) PDF CV generator for Chengjin Xu.

Reads live metrics and recent publications directly from `index.html`, combines
them with curated career/education/historical publication records, renders
clean modern academic A4 HTML, and prints to crisp PDFs via headless Chrome.
"""

from __future__ import annotations

import html as html_lib
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

from bs4 import BeautifulSoup

REPO_ROOT = Path(__file__).resolve().parents[2]
INDEX_HTML = REPO_ROOT / "index.html"
CV_DIR = REPO_ROOT / "cv"

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    shutil.which("google-chrome") or "",
    shutil.which("chromium") or "",
]


def _find_chrome() -> str:
    for c in CHROME_CANDIDATES:
        if c and Path(c).is_file():
            return c
    raise RuntimeError(
        "Google Chrome / Chromium not found. Install Chrome to render PDF CVs."
    )


def extract_live_data(index_path: Path) -> Dict[str, object]:
    """Parse current stats, badges, and recent publications from index.html."""
    raw = index_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(raw, "html.parser")

    stats: Dict[str, str] = {}
    for card in soup.select(".stat-card"):
        num_el = card.select_one(".stat-number")
        lbl_el = card.select_one(".stat-label")
        if num_el and lbl_el:
            stats[lbl_el.get_text(strip=True)] = num_el.get_text(strip=True)

    # Extract LLM-as-a-Judge citations & DataArc stars
    judge_m = re.search(
        r"A Survey on LLM-as-a-Judge[\s\S]*?<b>\((\d+)\s+citations\)</b>", raw
    )
    stars_m = re.search(
        r"DataArc-SynData-Toolkit\">GitHub</a>\]\s*<b>\(([^)]+?)\s+stars\)</b>",
        raw,
    )

    # Extract recent publications (2025+) directly from index.html so monthly runs stay synced
    pub_anchor = soup.find("a", attrs={"name": "publication"})
    recent_pubs: List[Tuple[str, str]] = []
    if pub_anchor:
        container = pub_anchor.find_next_sibling("div", class_="container")
        if container:
            current_year = ""
            for child in container.find_all(["div"], recursive=False):
                classes = child.get("class") or []
                if "publication-year" in classes:
                    current_year = child.get_text(strip=True)
                elif "publication-item" in classes and current_year in {
                    "2028",
                    "2027",
                    "2026",
                    "2025",
                }:
                    li = child.find("li")
                    if li:
                        inner = " ".join(li.decode_contents().split())
                        # Skip non-paper Open Source Project entry in academic pub list
                        if "Open Source Project" in inner:
                            continue
                        recent_pubs.append((current_year, inner))

    return {
        "papers": stats.get("Papers", "70+"),
        "citations": stats.get("Citations", "7600+"),
        "h_index": stats.get("h-index", "29"),
        "i10_index": stats.get("i10-index", "48"),
        "judge_citations": judge_m.group(1) if judge_m else "2969",
        "toolkit_stars": stars_m.group(1) if stars_m else "1.7k+",
        "recent_pubs": recent_pubs,
        "updated_en": datetime.now().strftime("%B %Y"),
        "updated_zh": datetime.now().strftime("%Y 年 %m 月"),
    }


CLASSIC_CONFERENCE_PUBS = [
    "Xuhui Jiang*, <b>Chengjin Xu</b>*, Yinghan Shen, Fenglong Su, Yuanzhuo Wang, Fei Sun, Zixuan Li, Huawei Shen. Toward Practical Entity Alignment Method Design: Insights from New Highly Heterogeneous Knowledge Graph Datasets. In <i>WWW 2024</i>. <b>(Oral Paper)</b>",
    "Jiashuo Sun*, <b>Chengjin Xu</b>*, Lumingyuan Tang*, Saizhuo Wang, Chen Lin, Yeyun Gong, Heung-Yeung Shum, Jian Guo#. Think-on-Graph: Deep and Responsible Reasoning of Large Language Model with Knowledge Graph. In <i>ICLR 2024</i>.",
    "Xuhui Jiang, Yinghan Shen, Zhichao Shi, <b>Chengjin Xu</b>, Wei Li, Zixuan Li, Jian Guo, Huawei Shen, Yuanzhuo Wang. Unlocking the Power of Large Language Models for Entity Alignment. In <i>ACL 2024</i>.",
    "Xuhui Jiang, Yinghan Shen, Zhichao Shi, <b>Chengjin Xu</b>, Wei Li, Huixuan Zihe, Jian Guo, Yuanzhuo Wang. MM-ChatAlign: A Novel Multimodal Reasoning Framework based on Large Language Models for Entity Alignment. In <i>EMNLP 2024</i>.",
    "Xueyuan Lin, <b>Chengjin Xu</b>#, Haihong E, Fenglong Su, Gengxian Zhou, Tianyi Hu, Ningyuan Li, Mingzhi Sun, Haoran Luo. TFLEX: Temporal Feature-Logic Embedding Framework for Complex Reasoning over Temporal Knowledge Graph. In <i>NeurIPS 2023</i>.",
    "Baogui Xu, <b>Chengjin Xu</b>*, Bing Su. Cross-Modal Graph Attention Network for Entity Alignment. In <i>ACM MM 2023</i>.",
    "Ziyang Chen, <b>Chengjin Xu</b>#, Fenglong Su, Zhen Huang, Yong Dou. Incorporating Structured Sentences with Time-enhanced BERT for Fully-inductive Temporal Relation Prediction. In <i>SIGIR 2023</i>.",
    "Ziyang Chen, <b>Chengjin Xu</b>#, Fenglong Su, Zhen Huang, Yong Dou. Meta-Learning Based Knowledge Extrapolation for Temporal Knowledge Graph. In <i>WWW 2023</i>.",
    "Ziyang Chen, <b>Chengjin Xu</b>#, Fenglong Su, Zhen Huang, Yong Dou. Temporal Extrapolation and Knowledge Transfer for Lifelong Temporal Knowledge Graph Reasoning. In <i>EMNLP 2023</i>.",
    "<b>Chengjin Xu</b>, Fenglong Su, Bo Xiong, Jens Lehmann. Time-aware Entity Alignment using Temporal Relational Attention. In <i>WWW 2022</i>.",
    "Bo Xiong, Shichao Zhu, Mojtaba Nayyeri, <b>Chengjin Xu</b>, Shirui Pan, Chuan Zhou, Steffen Staab. Ultrahyperbolic Knowledge Graph Embeddings. In <i>KDD 2022</i>.",
    "<b>Chengjin Xu</b>, Fenglong Su, Jens Lehmann. Time-aware Graph Neural Network for Entity Alignment between Temporal Knowledge Graphs. In <i>EMNLP 2021</i>.",
    "Mojtaba Nayyeri, <b>Chengjin Xu</b>, Franca Hoffmann, Mirza Mohtashim Alam, Jens Lehmann, Sahar Vahdati. Knowledge Graph Representation Learning using Ordinary Differential Equations. In <i>EMNLP 2021</i>. <b>(Oral Paper)</b>",
    "<b>Chengjin Xu</b>, Yung-Yu Chen, Mojtaba Nayyeri, Jens Lehmann. Temporal Knowledge Graph Completion using a Linear Temporal Regularizer and Multivector Embeddings. In <i>NAACL 2021</i>.",
    "<b>Chengjin Xu</b>, Mojtaba Nayyeri, Yung-Yu Chen, Jens Lehmann. Knowledge Graph Embeddings in Geometric Algebras. In <i>COLING 2020</i>. <b>(Oral Paper)</b>",
    "<b>Chengjin Xu</b>, Mojtaba Nayyeri, Fouad Alkhoury, Hamed Shariat Yazdi, Jens Lehmann. TeRo: A Time-aware Knowledge Graph Embedding via Temporal Rotation. In <i>COLING 2020</i>.",
    "<b>Chengjin Xu</b>, Mojtaba Nayyeri, Fouad Alkhoury, Hamed Shariat Yazdi, Jens Lehmann. Temporal Knowledge Graph Completion Based on Time Series Gaussian Embedding. In <i>ISWC 2020</i>. <b>(Spotlight Paper, Best Student Paper Nominee)</b>",
]

CLASSIC_JOURNAL_PUBS = [
    "Fenglong Su, <b>Chengjin Xu</b>#, H. Yang. Iterative Neural Entity Alignment with Cross-modal Supervision. In <i>Information Processing &amp; Management (IPM)</i>, 2023.",
    "<b>Chengjin Xu</b>#, Mojtaba Nayyeri, Yung-Yu Chen, Jens Lehmann. Geometric Algebra based Embeddings for Static and Temporal Knowledge Graph Completion. In <i>IEEE Transactions on Knowledge and Data Engineering (TKDE)</i>, 2022.",
    "Mojtaba Nayyeri, <b>Chengjin Xu</b>, Jens Lehmann, Hamed Shariat Yazdi. LogicENN: A Neural Based Knowledge Graphs Embedding Model with Logical Rules. In <i>IEEE Transactions on Pattern Analysis and Machine Intelligence (TPAMI)</i>, 2021.",
]

SHARED_CSS = """
@page {
  size: A4;
  margin: 15mm 16mm 15mm 16mm;
}
* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}
body {
  font-family: "Times New Roman", Georgia, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", serif;
  color: #111111;
  font-size: 9.8pt;
  line-height: 1.5;
  background: #ffffff;
}
a {
  color: #111111;
  text-decoration: underline;
  text-decoration-color: #9ca3af;
  text-underline-offset: 2px;
}
.header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding-bottom: 10px;
  margin-bottom: 12px;
  border-bottom: 1.8px solid #111111;
}
.header-left h1 {
  font-size: 22pt;
  font-weight: 700;
  color: #000000;
  letter-spacing: 0.2px;
  line-height: 1.15;
}
.header-left .subtitle {
  font-size: 9.8pt;
  font-weight: 500;
  color: #333333;
  margin-top: 5px;
}
.header-right {
  text-align: right;
  font-size: 9pt;
  color: #222222;
  line-height: 1.55;
}
section {
  margin-bottom: 12px;
}
h2 {
  font-size: 11.2pt;
  font-weight: 700;
  color: #000000;
  text-transform: uppercase;
  letter-spacing: 0.6px;
  border-bottom: 1.2px solid #111111;
  padding-bottom: 2.5px;
  margin-bottom: 7px;
  page-break-after: avoid;
}
.summary p {
  margin-bottom: 5px;
  text-align: justify;
}
.entry {
  margin-bottom: 9px;
  break-inside: avoid;
}
.entry-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
}
.entry-org {
  font-size: 10pt;
  font-weight: 700;
  color: #000000;
}
.entry-date {
  font-size: 9.2pt;
  font-weight: 700;
  font-style: italic;
  color: #222222;
  white-space: nowrap;
}
.entry-role {
  font-size: 9.5pt;
  font-style: italic;
  font-weight: 500;
  color: #222222;
  margin: 1px 0 3px;
}
ul.bullets {
  margin-left: 16px;
  margin-top: 2px;
}
ul.bullets li {
  margin-bottom: 3px;
  text-align: justify;
}
.pub-group-title {
  font-size: 9.6pt;
  font-weight: 700;
  color: #000000;
  margin: 7px 0 4px;
  page-break-after: avoid;
}
ul.pub-list {
  margin-left: 16px;
}
ul.pub-list li {
  font-size: 9pt;
  line-height: 1.44;
  margin-bottom: 3.5px;
  text-align: justify;
  break-inside: avoid;
}
.two-col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.note {
  font-size: 8.6pt;
  color: #444444;
  font-style: italic;
  margin-bottom: 5px;
}
.footer {
  margin-top: 12px;
  padding-top: 6px;
  border-top: 0.8px solid #bbbbbb;
  font-size: 8pt;
  color: #555555;
  display: flex;
  justify-content: space-between;
}
"""


def _render_recent_pub_items(recent_pubs: List[Tuple[str, str]]) -> str:
    items = []
    for _, inner_html in recent_pubs:
        # Remove bracketed [PDF]/[Link] UI chrome so print CV reads cleanly
        cleaned = re.sub(r"\s*\[<a [^>]+>[^<]+</a>\]", "", inner_html).strip()
        items.append(f"<li>{cleaned}</li>")
    return "\n".join(items)


def render_cv_en(data: Dict[str, object]) -> str:
    recent_html = _render_recent_pub_items(data["recent_pubs"])  # type: ignore[arg-type]
    classic_conf = "\n".join(f"<li>{p}</li>" for p in CLASSIC_CONFERENCE_PUBS)
    classic_jour = "\n".join(f"<li>{p}</li>" for p in CLASSIC_JOURNAL_PUBS)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Chengjin Xu - Curriculum Vitae</title>
<style>{SHARED_CSS}</style>
</head>
<body>
  <div class="header">
    <div class="header-left">
      <h1>Chengjin Xu</h1>
      <div class="subtitle">Co-founder &amp; CTO, DataArc Tech. Ltd. &nbsp;|&nbsp; AI Financial Research Scientist, IDEA (GBA)</div>
    </div>
    <div class="header-right">
      <div>Shenzhen, China</div>
      <div><a href="mailto:xuchengjin@dataarctech.com">xuchengjin@dataarctech.com</a> &nbsp;/&nbsp; <a href="mailto:xuchengjin@idea.edu.cn">xuchengjin@idea.edu.cn</a></div>
      <div>Homepage: <a href="https://chengjinxu1992.github.io/">chengjinxu1992.github.io</a> &nbsp;|&nbsp; <a href="https://scholar.google.com/citations?user=sIts5VgAAAAJ&amp;hl=en">Google Scholar</a></div>
    </div>
  </div>

  <section class="summary">
    <h2>Profile</h2>
    <p>
      Co-founder &amp; CTO of <b>DataArc Tech. Ltd. (数创弧光)</b>, incubated by the International Digital Economy Academy (IDEA), and AI Financial Research Scientist at IDEA (GBA). Approved as a <b>Category B Talent</b> under the Shenzhen "Pengcheng Peacock Plan." Currently, my research focuses on <b>knowledge-driven LLM reasoning, agentic systems, and synthetic data</b> (building on my Ph.D. research in temporal knowledge graph representation learning and reasoning).
    </p>
    <p>
      Earned a Ph.D. in Computer Science from the <b>University of Bonn</b> under Prof. Jens Lehmann (AMiner Most Influential Scholar for Knowledge Engineering, Chief Scientist of Amazon AlexaAI, Co-Founder of DBpedia) and B.Eng./M.Eng. degrees from <b>Zhejiang University</b> (Chu Kochen Honors College). Selected for the <b>Huawei "Genius Youth" Program</b> prior to graduation. Published <b>30+ papers</b> as first or corresponding author in top-tier venues (ICLR, NeurIPS, WWW, SIGIR, ACL, EMNLP, ICCV, AAAI, TKDE, TPAMI), with <b>{data['papers']} total papers</b> and <b>{data['citations']} Google Scholar citations</b>.
    </p>
  </section>

  <section>
    <h2>Education</h2>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">University of Bonn, Germany</span>
        <span class="entry-date">Oct 2018 – Jan 2023</span>
      </div>
      <div class="entry-role">Ph.D. in Computer Science (Supervisor: Prof. Jens Lehmann)</div>
      <ul class="bullets">
        <li>Research focus: Temporal Knowledge Graph Representation Learning, Reasoning, Entity Alignment, and QA.</li>
      </ul>
    </div>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">Zhejiang University, Hangzhou, China</span>
        <span class="entry-date">Sep 2014 – Jul 2017</span>
      </div>
      <div class="entry-role">M.Eng. in Control Science and Engineering (Recommended Postgraduate)</div>
    </div>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">Zhejiang University (Chu Kochen Honors College), Hangzhou, China</span>
        <span class="entry-date">Sep 2010 – Jun 2014</span>
      </div>
      <div class="entry-role">B.Eng. in Control Science and Engineering</div>
    </div>
  </section>

  <section>
    <h2>Professional &amp; Research Experience</h2>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">DataArc Tech. Ltd. (数创弧光), Shenzhen, China</span>
        <span class="entry-date">Jan 2025 – Present</span>
      </div>
      <div class="entry-role">Co-founder &amp; Chief Technology Officer (CTO)</div>
      <ul class="bullets">
        <li><b>Enterprise Knowledge Systems &amp; Ontology (Context Graph / LivingKB):</b> Architected <b>LivingKB</b>, an engineering productization of Context Graphs that unifies enterprise knowledge, business rules, entity states, and tool permissions into a queryable domain ontology—achieving <b>8-minute</b> enterprise KB construction (100x speedup) and <b>+15%</b> QA accuracy (delivered to TCL Honghu Lab and enterprise clients).</li>
        <li><b>Multi-Scenario Synthetic Data Productization (DataArc-SDT &amp; Embodied AI):</b> Productized end-to-end synthetic data generation, filtering, and quality-control pipelines into <b>DataArc-SDT</b> (open-sourced as <b>DataArc-SynData-Toolkit</b>, ACL'26 Demo Track, <b>{data['toolkit_stars']} GitHub stars</b>, Top-100 Product at 2026 Hong Kong Electronics Fair). Engineered privacy-preserving production workflows across diverse verticals—finance &amp; insurance, low-resource multilingual AI, and <b>embodied AI / robotic manipulation</b> (<i>Bayesian-RUA</i>)—cutting data generation cost by <b>85.7%</b> with <b>7.4x</b> effective sample efficiency while keeping raw enterprise data strictly on-premise.</li>
        <li><b>Agentic Systems, RL Environments &amp; Agent Evaluation (Arc-Gym):</b> Built <b>Arc-Gym</b>, a closed-loop RL training and agent evaluation platform integrating state simulation, rollout, and automated LLM-as-a-Judge verification. Lifted insurance decision benchmark accuracy from <b>0.307 to 0.708</b> (+40.1 pp, <b>21.6 ms</b> P50 latency) and achieved <b>14.5% WER</b> on low-resource multilingual speech AI (vs. 55.9% Google), deployed across enterprise partners in finance/insurance and Southeast Asia.</li>
        <li><b>National Infrastructure &amp; Standards:</b> Directed data &amp; post-training framework delivery for a national NDRC large-model program (sole selected startup; adapted <b>15 leading open-source models across 3+ domestic AI chips</b>); co-authored China's national standard draft <i>High-Quality Datasets — Technical Requirements for Data Synthesis</i> and group standard <i>T/AIIA 014—2025</i>.</li>
      </ul>
    </div>

    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">International Digital Economy Academy (IDEA), Shenzhen, China</span>
        <span class="entry-date">Jul 2022 – Present</span>
      </div>
      <div class="entry-role">AI Financial Research Scientist</div>
      <ul class="bullets">
        <li><b>Full-Pipeline Synthetic Data for LLMs:</b> Developed synthetic data algorithms spanning continual pretraining, RL post-training, and RAG enhancement. Our pretraining synthesis framework outperformed Stanford's EntiGraph by <b>25.4%</b> in downstream performance with nearly <b>9x</b> higher efficiency; process-supervised synthesis achieved <b>&gt;90%</b> alignment with human-annotated CoT reasoning data; synthetic-data-enhanced RAG reached a <b>93%</b> answer acceptance rate in enterprise PoC evaluations.</li>
        <li><b>Knowledge-Driven LLM Reasoning (Think-on-Graph Series):</b> Co-proposed Think-on-Graph (ToG ICLR'24, ToG 2.0 ICLR'25, ToG 3.0 EACL'27) with Academician Harry Shum, tightly coupling LLMs with knowledge graphs to improve deep reasoning accuracy, interpretability, and traceability. Widely cited by Google, Amazon, and UIUC and featured by People's Daily; ToG 2.0 achieved <b>100x faster</b> graph construction and higher reasoning accuracy than Microsoft's GraphRAG.</li>
        <li><b>Context Graphs &amp; Large-Scale Financial Behavior KG:</b> Proposed Context Graphs—indexing graph and vector databases while preserving knowledge metadata as contextual links—eliminating information loss during KG construction. Led construction of a <b>300M-entity, 500M-relation</b> financial behavior KG with an LLM-powered distributed construction pipeline raising entity recognition and knowledge fusion accuracy above <b>90%</b>.</li>
        <li><b>Financial Knowledge-Driven LLM (with SAIF, Shanghai Jiao Tong University):</b> Led development of a domain-specialized financial LLM targeting financial education, advisory, and investment analysis, integrating retrieval, QA, information extraction, intent recognition, code generation, and tool use. Outperformed <b>GPT-4</b> overall on CPA, CFA, and the FinEval benchmark.</li>
        <li><b>Temporal Neuro-Symbolic Reasoning &amp; Financial Applications:</b> Developed deep neuro-symbolic temporal knowledge fusion and reasoning models uncovering causal links between economic events and entities, powering financial QA, risk assessment, sentiment factor mining, and financial report analysis systems.</li>
      </ul>
    </div>

    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">Smart Data Analytics Group (University of Bonn), Germany</span>
        <span class="entry-date">Oct 2018 – Dec 2022</span>
      </div>
      <div class="entry-role">Doctoral Researcher</div>
      <ul class="bullets">
        <li>Researched static and temporal knowledge graph representation learning and reasoning, including rule-based and time-aware KG completion, temporal rule mining, and complex logical query reasoning over temporal KGs.</li>
        <li>Developed algorithms for time-aware, multimodal, and noise-aware cross-KG entity alignment as well as temporal/event-centric QA systems, publishing <b>20+ papers</b> in top international NLP and DM conferences and journals.</li>
      </ul>
    </div>

    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">State Key Lab of Industrial Control Technology, Zhejiang University, China</span>
        <span class="entry-date">Jun 2015 – Jun 2018</span>
      </div>
      <div class="entry-role">Research Assistant</div>
      <ul class="bullets">
        <li>Participated in NSFC Key Project (No. 61590925) on distributed fiber-optic vibration signal detection and pattern recognition (denoising, time-frequency/wavelet analysis, CNN/RNN), publishing multiple papers (100+ citations per paper), delivering production-validated monitoring software, and obtaining 1 invention patent.</li>
        <li>Participated in the CAS Strategic Priority Research Program, researching TDOA-based multi-source localization algorithms for acoustic sensor networks.</li>
      </ul>
    </div>
  </section>

  <section>
    <h2>Honors &amp; Academic Service</h2>
    <div class="two-col">
      <div>
        <div class="pub-group-title">Honors &amp; Awards</div>
        <ul class="bullets">
          <li><b>Area Chair</b> for <b>ACL 2026</b> and <b>WWW 2027</b></li>
          <li><b>HICOOL 2026 Global Entrepreneurship Competition</b> — Third Prize</li>
          <li>Selected for <b>Huawei "Genius Youth" Program</b></li>
          <li><b>Shenzhen "Pengcheng Peacock Plan"</b> Category B Distinguished Talent (2023–2026)</li>
          <li>Ranked <b>27th Worldwide</b>, AI 2000 / AMiner Most Influential Scholars in Knowledge Engineering (2020–2023)</li>
          <li><b>ISWC 2020 Best Student Paper Nominee</b> (Top 3/170)</li>
          <li>China Scholarship Council (CSC) Scholarship (2018)</li>
        </ul>
      </div>
      <div>
        <div class="pub-group-title">Academic Service &amp; Skills</div>
        <ul class="bullets">
          <li><b>Area Chairs:</b> ACL 2026, WWW 2027</li>
          <li><b>PC Members:</b> NeurIPS, ICLR, ACL, EMNLP, WWW, KDD, AAAI, ECAI</li>
          <li><b>Journal Reviewers:</b> IEEE TKDE, IEEE TNNLS, IEEE/ACM TASLP, ESWA, IJIS</li>
          <li><b>Languages:</b> English (Working Proficiency, IELTS 7.0), Mandarin (Native)</li>
          <li><b>Technical Stack:</b> Python, C++, PyTorch, TensorFlow, Neo4j, Nebula Graph, SPARQL, SQL, LaTeX</li>
        </ul>
      </div>
    </div>
  </section>

  <section>
    <h2>Selected Publications</h2>
    <div class="note">Full publication list ({data['papers']} papers, {data['citations']} citations) available at <a href="https://scholar.google.com/citations?user=sIts5VgAAAAJ&amp;hl=en">Google Scholar</a>. (*equal contribution, #corresponding author)</div>
    <div class="pub-group-title">Recent Publications (2025 – 2027)</div>
    <ul class="pub-list">
      {recent_html}
    </ul>
    <div class="pub-group-title">Selected Prior Conference Publications (2020 – 2024)</div>
    <ul class="pub-list">
      {classic_conf}
    </ul>
    <div class="pub-group-title">Selected Prior Journal Publications</div>
    <ul class="pub-list">
      {classic_jour}
    </ul>
  </section>

  <div class="footer">
    <span>Chengjin Xu &mdash; Curriculum Vitae</span>
    <span>Last updated: {data['updated_en']} &nbsp;|&nbsp; https://chengjinxu1992.github.io/</span>
  </div>
</body>
</html>
"""


def render_cv_zh(data: Dict[str, object]) -> str:
    recent_html = _render_recent_pub_items(data["recent_pubs"])  # type: ignore[arg-type]
    classic_conf = "\n".join(f"<li>{p}</li>" for p in CLASSIC_CONFERENCE_PUBS)
    classic_jour = "\n".join(f"<li>{p}</li>" for p in CLASSIC_JOURNAL_PUBS)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>徐铖晋 - 个人简历</title>
<style>{SHARED_CSS}</style>
</head>
<body>
  <div class="header">
    <div class="header-left">
      <h1>徐铖晋 <span style="font-size:13pt;font-weight:500;color:#333333;">(Chengjin Xu)</span></h1>
      <div class="subtitle">数创弧光（DataArc Tech. Ltd.）联合创始人兼 CTO &nbsp;|&nbsp; IDEA 研究院 AI 金融研究科学家</div>
    </div>
    <div class="header-right">
      <div>现居地：中国深圳（南山区前海）</div>
      <div>邮箱：<a href="mailto:xuchengjin@dataarctech.com">xuchengjin@dataarctech.com</a> / <a href="mailto:xuchengjin@idea.edu.cn">xuchengjin@idea.edu.cn</a></div>
      <div>主页：<a href="https://chengjinxu1992.github.io/">chengjinxu1992.github.io</a> &nbsp;|&nbsp; <a href="https://scholar.google.com/citations?user=sIts5VgAAAAJ&amp;hl=en">Google Scholar</a></div>
    </div>
  </div>

  <section class="summary">
    <h2>个人简介</h2>
    <p>
      现为粤港澳大湾区数字经济研究院（IDEA）<b>AI 金融研究科学家</b>，以及由 IDEA 孵化的 <b>数创弧光（DataArc Tech. Ltd.）联合创始人兼 CTO</b>，获批深圳市「鹏城孔雀计划」<b>特聘岗位 B 档人才</b>。目前主要研究方向聚焦于<b>知识驱动的大语言模型推理、智能体系统以及合成数据技术</b>（博士期间主要从事时态知识图谱表示学习与推理研究），长期负责前沿大模型与知识工程技术在金融、高端制造、多语种等企业级场景的研发与产业化落地。
    </p>
    <p>
      毕业于<b>德国波恩大学</b>计算机学院并获博士学位，师从 <b>Jens Lehmann 教授</b>（AMiner 知识工程领域全球最具影响力学者、Amazon AlexaAI 首席科学家、DBpedia 联合创始人）；此前在<b>浙江大学</b>（竺可桢学院）获得本科与硕士学位，毕业前获「<b>华为天才少年</b>」等荣誉 Offer。以第一作者或通讯作者在 ICLR、NeurIPS、WWW、SIGIR、ACL、EMNLP、ICCV、AAAI、TKDE、TPAMI 等顶级会议及期刊发表论文 <b>30 余篇</b>，累计发表论文 <b>{data['papers']} 篇</b>，Google Scholar 总引用 <b>{data['citations']} 次</b>（h-index: {data['h_index']}，i10-index: {data['i10_index']}）。
    </p>
  </section>

  <section>
    <h2>教育背景</h2>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">德国波恩大学（University of Bonn）</span>
        <span class="entry-date">2018/10 – 2023/01</span>
      </div>
      <div class="entry-role">计算机科学博士学位（导师：Prof. Jens Lehmann）</div>
      <ul class="bullets">
        <li>研究领域：时态知识图谱表示学习与推理、知识图谱补全与实体对齐、自然语言处理与机器学习。</li>
      </ul>
    </div>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">浙江大学（杭州）</span>
        <span class="entry-date">2014/09 – 2017/07</span>
      </div>
      <div class="entry-role">控制科学与工程专业硕士学位（保送研究生）</div>
    </div>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">浙江大学 · 竺可桢学院（杭州）</span>
        <span class="entry-date">2010/09 – 2014/06</span>
      </div>
      <div class="entry-role">控制科学与工程专业学士学位</div>
    </div>
  </section>

  <section>
    <h2>工作与研究经历</h2>
    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">数创弧光（DataArc Tech. Ltd.），深圳</span>
        <span class="entry-date">2025/01 – 至今</span>
      </div>
      <div class="entry-role">联合创始人 &amp; CTO</div>
      <ul class="bullets">
        <li><b>企业级知识系统与本体（Context Graph / LivingKB）：</b>主导语境图谱（Context Graph）工程化产品 <b>LivingKB</b> 研发，将复杂企业规则、业务状态、领域本体与工具权限统一表示为可查询业务情境，实现 <b>8 分钟完成企业知识库建库</b>（效率提升百倍）、知识问答准确率提升 <b>+15%</b>，已成功交付 TCL 鸿鹄实验室等行业客户。</li>
        <li><b>多场景合成数据平台产品化与工程落地（DataArc-SDT 与具身智能）：</b>主导合成、筛选与质控全链路产品化平台 <b>DataArc-SDT</b>（开源 <b>DataArc-SynData-Toolkit</b>，ACL'26 Demo Track，GitHub <b>{data['toolkit_stars']} Stars</b>，入选 2026 香港电子展百强产品），面向金融保险、小语种本地化与<b>具身智能机器人操作</b>（<i>Bayesian-RUA</i>）等真实业务场景构建「业务定方向、专家定标准、合成做放大」的隐私合规生产闭环（原始数据不出客户环境、生成成本降低 <b>85.7%</b>、等效样本效率达 <b>7.4×</b>）。</li>
        <li><b>智能体系统、RL 环境与评估系统（Arc-Gym）：</b>主导构建集状态模拟、Rollout 与自动化 Judge 于一体的智能体训练与评估平台 <b>Arc-Gym</b>；在真实保险专业决策 Benchmark 上将准确率从 <b>0.307 提升至 0.708</b>（+40.1 pp，单次决策 P50 延迟 <b>21.6 ms</b>）；在小语种语音与本地化智能体场景词错误率低至 <b>14.5%</b>（优于 Google 55.9%），落地金融保险及东南亚多家行业龙头客户。</li>
        <li><b>国家级工程与行业标准：</b>承担<b>国家发改委大模型重大项目</b>数据与训推框架研发（唯一入选初创企业，完成 <b>15 个主流开源模型 × 3+ 种国产 AI 芯片</b>全链路适配）；参编首个合成数据国家标准计划《高质量数据集 数据合成技术要求》及团体标准 T/AIIA 014—2025。</li>
      </ul>
    </div>

    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">粤港澳大湾区数字经济研究院（IDEA），深圳</span>
        <span class="entry-date">2022/07 – 至今</span>
      </div>
      <div class="entry-role">AI 金融研究科学家</div>
      <ul class="bullets">
        <li><b>面向大语言模型的合成数据技术：</b>研发覆盖预训练、强化学习以及检索增强生成（RAG）全链路的合成数据技术。自研合成预训练算法较斯坦福 EntiGraph 性能提升 <b>25.4%</b>、效率提升近 <b>9 倍</b>；自研过程监督数据合成技术与人类标注思维链数据匹配度超 <b>90%</b>；基于合成数据的知识库增强技术在 PoC 阶段实现 <b>93%</b> 回答良品率。</li>
        <li><b>知识驱动大模型推理算法（Think-on-Graph 系列）：</b>与沈向洋院士共同提出 ToG（ICLR'24）、ToG 2.0（ICLR'25）与 ToG 3.0（EACL'27），以紧耦合方式融合大模型与知识图谱，显著提升深度推理准确性、可解释性与可溯源性。论文被谷歌、亚马逊、UIUC 等机构广泛引用，并获人民日报、新智元报道；ToG 2.0 建图效率较微软 GraphRAG 提升 <b>100 倍</b>且推理精度更高。</li>
        <li><b>新一代知识工程技术——语境图谱与金融行为知识图谱：</b>提出「语境图谱（Context Graphs）」，通过建立图数据库与向量数据库之间的索引保留知识元数据（语境），解决传统图谱构建效率低与信息丢失问题；领导构建 <b>3 亿实体、5 亿关系</b>金融行为知识图谱，基于大模型的分布式自动构建系统将实体识别与知识融合精度提升至 <b>90% 以上</b>。</li>
        <li><b>金融知识大语言模型（与上海交大高级金融学院合作）：</b>负责面向金融教育、金融咨询与金融分析三大场景的金融知识大模型研发，支撑知识检索、知识问答、信息抽取、意图识别、代码智能与工具调用，具备金融试题解析、金融分析计算与金融事件分析能力，在 CPA、CFA 及 FinEval 基准上整体超越 <b>GPT-4</b>。</li>
        <li><b>时态神经符号推理与金融应用落地：</b>研发基于深度学习与神经符号推理的时态知识融合及推理模型，挖掘经济事件与实体间的因果联系，落地金融问答、金融风险评估、新闻情感分析与财报解读等核心业务模块。</li>
      </ul>
    </div>

    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">Smart Data Analytics Group（波恩大学），德国</span>
        <span class="entry-date">2018/10 – 2022/12</span>
      </div>
      <div class="entry-role">博士研究生</div>
      <ul class="bullets">
        <li>深入研究静态与时态知识图谱表示学习及推理，涵盖基于规则/时态信息的知识图谱补全、时间感知的跨图谱实体对齐、时态规则挖掘及复杂逻辑推理。</li>
        <li>研究基于知识图谱与查询嵌入的时态/事件问答系统，以及多模态与噪声感知实体对齐算法，在公开基准上验证并在 NLP/DM 领域国际顶级会议及期刊发表学术论文 <b>20 余篇</b>。</li>
      </ul>
    </div>

    <div class="entry">
      <div class="entry-head">
        <span class="entry-org">浙江大学工业控制技术国家重点实验室，杭州</span>
        <span class="entry-date">2015/06 – 2018/06</span>
      </div>
      <div class="entry-role">科研助理</div>
      <ul class="bullets">
        <li>参与国家自然科学基金重点项目（Nos. 61590925），研究光纤振动信号探测与模式识别算法（降噪、时频分析、小波变换及 CNN/RNN），发表多篇高引论文（单篇引用超 100），开发并通过产品级验证的分布式光纤振动监控软件，获发明专利 1 项。</li>
        <li>参与中国科学院战略性先导科技专项，负责基于 TDOA 算法的声学传感网络多源定位方法研究。</li>
      </ul>
    </div>
  </section>

  <section>
    <h2>学术荣誉与服务</h2>
    <div class="two-col">
      <div>
        <div class="pub-group-title">荣誉与奖项</div>
        <ul class="bullets">
          <li>入选国际顶会 <b>ACL 2026</b> 与 <b>WWW 2027 领域主席（Area Chair）</b></li>
          <li><b>HICOOL 2026 全球创业大赛三等奖</b></li>
          <li>入选<b>华为「天才少年」计划</b></li>
          <li>深圳市「鹏城孔雀计划」<b>特聘岗位 B 档人才</b>（2023–2026）</li>
          <li><b>AMiner 全球 AI 学者榜单</b>知识工程领域全球第 27 名（2020–2023）</li>
          <li><b>ISWC 2020 最佳学生论文提名</b>（3/170）</li>
          <li>国家留学基金委（CSC）公派奖学金（2018）</li>
        </ul>
      </div>
      <div>
        <div class="pub-group-title">学术服务与专业技能</div>
        <ul class="bullets">
          <li><b>领域主席（Area Chair）：</b>ACL 2026、WWW 2027</li>
          <li><b>程序委员会委员（PC）：</b>NeurIPS、ICLR、ACL、EMNLP、WWW、KDD、AAAI、ECAI</li>
          <li><b>期刊审稿人：</b>IEEE TKDE、IEEE TNNLS、IEEE/ACM TASLP、ESWA、IJIS</li>
          <li><b>语言能力：</b>英语（工作语言，雅思 7.0）、中文（母语）</li>
          <li><b>技术栈：</b>Python、C++、PyTorch、TensorFlow、Neo4j、Nebula Graph、SPARQL、SQL、LaTeX</li>
        </ul>
      </div>
    </div>
  </section>

  <section>
    <h2>主要学术论文</h2>
    <div class="note">以下列出代表性工作，全部 {data['papers']} 篇论文（总引用 {data['citations']}）见 <a href="https://scholar.google.com/citations?user=sIts5VgAAAAJ&amp;hl=en">Google Scholar</a>。（*共同第一作者，#通讯作者）</div>
    <div class="pub-group-title">近期论文（2025 – 2027）</div>
    <ul class="pub-list">
      {recent_html}
    </ul>
    <div class="pub-group-title">代表性历史会议论文（2020 – 2024）</div>
    <ul class="pub-list">
      {classic_conf}
    </ul>
    <div class="pub-group-title">代表性历史期刊论文</div>
    <ul class="pub-list">
      {classic_jour}
    </ul>
  </section>

  <div class="footer">
    <span>徐铖晋（Chengjin Xu）&mdash; 个人简历</span>
    <span>更新日期：{data['updated_zh']} &nbsp;|&nbsp; https://chengjinxu1992.github.io/</span>
  </div>
</body>
</html>
"""


def _print_html_to_pdf(chrome_bin: str, html_content: str, out_pdf: Path) -> None:
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_html = Path(tmpdir) / "cv.html"
        tmp_html.write_text(html_content, encoding="utf-8")
        cmd = [
            chrome_bin,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--print-to-pdf={out_pdf}",
            tmp_html.as_uri(),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def build_all_cvs() -> Tuple[Path, Path]:
    chrome = _find_chrome()
    data = extract_live_data(INDEX_HTML)
    en_pdf = CV_DIR / "Chengjin_Xu_CV_EN.pdf"
    zh_pdf = CV_DIR / "Chengjin_Xu_CV_ZH.pdf"
    _print_html_to_pdf(chrome, render_cv_en(data), en_pdf)
    _print_html_to_pdf(chrome, render_cv_zh(data), zh_pdf)
    print(f"Generated EN CV: {en_pdf} ({en_pdf.stat().st_size:,} bytes)")
    print(f"Generated ZH CV: {zh_pdf} ({zh_pdf.stat().st_size:,} bytes)")
    return en_pdf, zh_pdf


if __name__ == "__main__":
    build_all_cvs()

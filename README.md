<div align="center">

<img src="assets/galaxy-guide.png" alt="The Galaxy of AI astronaut guide" width="180">

# 🪐 Galaxy of AI

**A personal, exploratory map of artificial intelligence — and its connections to infrastructure, governance, economics, society, politics and the environment.**

[![Records](https://img.shields.io/badge/📚_source_records-1,001-8b5cf6?style=for-the-badge&labelColor=0b0f1a)](sources/catalogue.csv)
[![Topics](https://img.shields.io/badge/🧭_topics-38_·_7_domains-6366f1?style=for-the-badge&labelColor=0b0f1a)](sources/topics.csv)
[![Topic links](https://img.shields.io/badge/🔗_topic_links-70-3b82f6?style=for-the-badge&labelColor=0b0f1a)](sources/topic_links.csv)
[![Checks](https://img.shields.io/badge/✅_structural_checks-pass-10b981?style=for-the-badge&labelColor=0b0f1a)](#-run-the-checks)
[![Install](https://img.shields.io/badge/💾_install-none_needed-64748b?style=for-the-badge&labelColor=0b0f1a)](#-explore)

*Open `galaxy.html` in a browser and drift. Select a planet for its topics, a topic for its explanation, and the astronaut for search and guided paths.*

</div>

---

## 🌌 What this is

A **learning map, not an authority**. One central AI concept, seven domains, thirty-eight topics that can belong to several domains at once, and source-linked connections between them — each link either **sourced** (tied to a record that was actually read) or an **association** (an open question, not a claim).

The map has seven domains, the same seven labels the interface uses:

- 🤖 **How AI works**: models, training, inference, data, evaluation, agents
- 🔌 **Physical infrastructure**: chips, data centres, electricity, water, land, networks
- 💰 **Economics**: investment, productivity, ownership and market power, AI exposure and jobs
- 👥 **People & society**: health, work, copyright, public attitudes, trust and misuse, participation
- 🏛️ **Governance**: rules and who writes them, public procurement, standards and audit access, oversight after deployment
- ⚖️ **Politics & law**: national approaches, chips and geopolitics, international cooperation, copyright, accountability
- 🌱 **Environment**: energy and emissions, water and cooling, climate goals versus buildout, resources and local place

These areas overlap. A connection means subjects are *related* — it does not automatically mean one causes another.

## 🧭 Three paths to explore

The guided routes in the interface each trace one thread through the map:

```mermaid
flowchart LR
    Q["💬 AI request"] --> I["🧠 model inference"] --> H["🖥️ computing hardware"] --> D["🏭 data centre"] --> E["⚡ electricity & cooling"]
```

```mermaid
flowchart LR
    A["🤖 AI system"] --> G["🏛️ public agency"] --> S["📋 supplier relationship"] --> M["👤 monitoring & human intervention"]
```

```mermaid
flowchart LR
    C["🏗️ data-centre development"] --> W["💧 water & energy systems"] --> P["🗳️ public planning"] --> R["🏘️ residents & businesses"]
```

- **Question → physical infrastructure** — a general learning path; it does not identify where any particular request runs.
- **AI → institutional control** — what a particular agency can do depends on its actual arrangements.
- **Data centres → place** — local effects must be established case by case.

## 📚 How the research holds itself

- **Every record states its read-depth.** Full reads, page-level reads, abstract-level reads, metadata-only — the level is on the record, and metadata-only records are never cited for substantive claims.
- **Author conclusions are reported as author conclusions.** Something becomes "established" only through independent replication — which none of these sources has received.
- **Links are labelled.** Sourced edges name at least one actually-read record; association edges stay visibly open.
- **Corrections are kept, not smoothed over.** Contradicted claims, scope notes and discrepancies stay in the record alongside the original claim.

> [!IMPORTANT]
> Inclusion in the catalogue is **not** a guarantee of accuracy. Follow the linked sources and check their dates, methods and limits before relying on any claim.

## ✅ Run the checks

From the project root:

```bash
python3 sources/checks.py
python3 -m unittest discover -s tests -v
```

```text
1. records: 1001; duplicate ids: none
2. duplicate urls: none
3. topic_links: 70; broken refs: 0
4. topics: 38; topics w/o valid domain: none
   multi-domain topics: 28/38
5. sources missing url: none; missing date: none; missing verification: none
6. source->topic refs broken: none; unmapped sources: none
7. reading-depth tiers: F=90, V=819, O=1, D=10, H=6, S=4, L=71; unclassified (OTHER/?): 0
8. catalogue.csv rows: 1001; fields match json: True
9. topic_sources.json parity: True; links=2227; unknown_tier_links=0
10. HTML & preview snapshots fresh: True

RESULT: STRUCTURAL CHECKS PASS (source claims not verified)
```

To rebuild `sources/topic_sources.json` and refresh embedded `TOPIC_SOURCES` / `RESEARCH_LINKS` snapshots across `galaxy.html`, `public-release/`, and `redesign-preview/`:

```bash
python3 sources/build_topic_sources.py
```

Optional PDF text extraction (`sources/extract_pdf.py`) requires `pypdf` (declared in `pyproject.toml` and `requirements.txt`).

## 📁 Where things live

**Canonical entry point:** open [`galaxy.html`](galaxy.html) directly in a browser (no install or server required). For a self-contained single-file release with expanded reading notes, open [`public-release/index.html`](public-release/index.html). The `redesign-preview/`, `connection-map-preview/`, and `connection-preview/` folders are parallel UI preview snapshots kept in the repo for side-by-side comparison.

```text
galaxy-of-ai/
├─ galaxy.html              canonical interactive map (open directly in a browser)
├─ galaxy-scenes.html       scene-based view
├─ constellation.html       constellation view
├─ public-release/          standalone single-file release (open index.html)
├─ redesign-preview/        UI preview snapshot (paired Galaxy + Catalogue shell)
├─ connection-map-preview/  earlier connection-map UI preview snapshot
├─ connection-preview/      earlier connection UI preview snapshot
├─ sources/
│  ├─ catalogue.json / .csv the 1,001-record source catalogue
│  ├─ graph.json            domains, topics and topic links
│  ├─ topic_sources.json    topic → record bridge
│  ├─ catalogue_utils.py    shared tier classifier, topic parser, and atomic writer
│  ├─ checks.py             structural, tier, bridge, and HTML snapshot validation
│  ├─ build_*.py            scripts that rebuild the graph and sync bridge snapshots
│  └─ notes/                read-depth notes per source
├─ tests/                   automated unit tests (unittest / pytest compatible)
└─ research-500/            batch research outputs and merge/harvest scripts
```

<details>
<summary><b>🔎 Notes and known limits</b></summary>

- Downloaded source documents and extracted texts in `sources/pdfs/` are **excluded from this repository pending rights review**. Some research scripts and notes refer to these local files and may need them to reproduce earlier work.
- The interface contains a **snapshot** of the research data and may need a refresh (`python3 sources/build_topic_sources.py`) when the underlying graph changes.
- The map is a sketch for exploration — not a comprehensive map, not a claim of novelty, and not independently peer-reviewed.
- On smaller screens, topics appear as a list.

</details>

---

<div align="center">

**Start here → open [`galaxy.html`](galaxy.html)** · [Research catalogue](sources/catalogue.csv) · [Topic graph](sources/graph.json) · [Guided intro](START-HERE.md)

*Follow the thread from a question to the power plant.*

</div>

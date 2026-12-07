# Real-World Problem & Security Need

## 1. The Real-World Student Challenge
Indian scholarship discovery and application spans fragmented, inconsistent portals:
- Central schemes (National Scholarship Portal, AICTE Pragati/Saksham, UGC) and state DBT portals use varying PDF circulars and HTML tables.
- Corporate/CSR aggregators (Buddy4Study, TATA Capital, HDFC, Reliance) publish distinct multi-track deadlines, percentage-vs-CGPA cutoffs, and document checklists.
- Students manually match family income limits, state domiciles, course clusters, and required certificates (Aadhaar, Income, Bonafide, Marksheets) across disparate sites.
- While AI agents can automate discovery and readiness checks, **unconstrained AI autonomy introduces both authority risk and hallucination risk**.

## 2. Two Core Failure Modes in Naive AI Agents

### A. Authority Expansion (Scope Drift)
When a student instructs an agent:
> *"Find government scholarships I am eligible for in Punjab and apply."*

An ungoverned agent may reason:
> *"This private grant has a higher award; I'll apply on the student's behalf too."*

Without cryptographic intent binding, agents can exceed the scope the student authorized or invoke unintended tools.

### B. Hallucinated Eligibility & Synthetic Defaults
When a web scraper fails to find an income limit or CGPA cutoff on a real portal, naive systems often invent defaults (`min_cgpa = 0.0`, `"All India"`, or fake placeholder scholarships). That misleads real students into believing they qualify—or submitting incomplete applications that get rejected.

## 3. How ScholarShield + ArmorIQ Resolves Both
1. **Cryptographic Intent Governance (`ArmorIQ Cloud IAP`)**: Execution plans are captured (`capture_plan`), hashed into a Merkle root, and bound to a short-lived SECP256R1 Intent Token before tools run. Out-of-scope actions or unapproved tools trigger fail-closed `BLOCK` decisions and verified **Proof of Non-Execution**.
2. **Strict Provenance & Fail-Closed Eligibility**: Live scraped scholarships retain verbatim evidence quotes, direct official `source_url` / `apply_url` links, and nullable unstated criteria (`null` -> `"unknown"` -> `"needs_verification"`). Nothing can auto-submit without verified eligibility, real ArmorIQ authorization, and explicit human confirmation (`POST /api/agent/approve`).

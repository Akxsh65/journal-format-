# Document Formatting Compliance Checker

## Production Build Plan — Cursor Agent Phase Prompts, Deliverables & KPIs

_Engineering Spec | June 2026_

---

## Why This Tool Exists (Even With Official Templates)

When authors use an official conference template on Overleaf (e.g., `\documentclass{IEEEtran}` or the ACM `acmart` package), the template enforces compilation correctness — nothing more. It does **not** prevent the following class of authoring mistakes that cause real desk rejections:

| Mistake Category          | What the Template Enforces | What It Does Not Enforce                               |
| ------------------------- | -------------------------- | ------------------------------------------------------ |
| Font size override        | Base size via `.cls`       | In-document `\fontsize{}{}` overrides or `\large`      |
| Margin tampering          | Template default           | `\usepackage[margin=0.6in]{geometry}` added by author  |
| Section ordering          | Nothing                    | Abstract before Introduction, Related Work placement   |
| Abstract word count       | Nothing                    | IEEE 250-word limit                                    |
| Page limit                | Nothing                    | 8-page hard limit                                      |
| Bibliography style swap   | Nothing                    | Replacing `\bibliographystyle{IEEEtran}` with `plain`  |
| Column layout break       | Nothing                    | `\onecolumn` inserted for wide table, never closed     |
| Anonymization leaks       | Nothing                    | Author name/affiliation in body, self-citations        |
| Prohibited content        | Nothing                    | Colored figures when forbidden, appendices when banned |
| Template version mismatch | Nothing                    | 2022 template used for 2026 submission                 |

**This system's differentiator:** Template-relative, schema-driven compliance checking at **source file level**, at **authoring time** — before submission. No existing tool (Overleaf, IEEE PDF eXpress, CheckMyManuscript, BibGuard) does this end-to-end.

---

## Architecture Overview

```
Browser (Next.js 15)
  └─ Upload .tex / .docx + Select Conference
        │ HTTPS multipart
FastAPI Gateway (Gunicorn)
  └─ MIME validate → Enqueue Celery job → Return job_id
        │ Celery task
Celery Worker
  ├─ Ingestion Layer (Dual-pass DOCX | Preamble-aware LaTeX)
  ├─ Schema Resolver (Registry lookup → LLM fallback)
  ├─ Deterministic Rule Engine (O(1) per rule, zero LLM cost)
  └─ LLM Semantic Auditor (Section-chunked, Instructor + Claude)
        │
PostgreSQL (audit trail) · Redis (job queue) · MinIO/S3 (files)
```

---

## Technology Stack

### Backend

```
fastapi>=0.115 · uvicorn[standard] · gunicorn
celery[redis]>=5.4 · redis>=5.0
sqlalchemy>=2.0 · alembic · asyncpg · psycopg2-binary

# Document parsing
python-docx>=1.1          # DOCX structural metadata (NOT markitdown)
docx2python>=3.0          # DOCX run-level font/style extraction
pypandoc>=1.13            # LaTeX body → Markdown (body only, never preamble)
pylatexenc>=2.10          # LaTeX preamble parsing
python-magic>=0.4         # MIME type validation

# AI
instructor>=1.7           # Structured LLM output
anthropic>=0.40           # Claude (primary)
openai>=1.55              # OpenAI (fallback)

pydantic>=2.9 · tenacity · boto3
```

### Frontend

```
next.js 15 · tailwindcss 4.0 · lucide-react
react-dropzone · swr
```

### Infrastructure

```
Docker + Docker Compose
PostgreSQL 16 · Redis 7.x
MinIO (local S3-compatible) or AWS S3
Flower (Celery monitoring)
```

---

## Phase Overview

| Phase | Focus                                               | Key Output                                     |
| ----- | --------------------------------------------------- | ---------------------------------------------- |
| 1     | Pydantic Schemas + Schema Registry JSON files       | Data contracts + curated ground-truth schemas  |
| 2     | Dual-pass DOCX parser + Preamble-aware LaTeX parser | Ingestion engine with full formatting metadata |
| 3     | Deterministic Rule Engine                           | Zero-LLM fast-path compliance checker          |
| 4     | Schema Registry lookup + LLM fallback extractor     | Schema resolution pipeline                     |
| 5     | Section-chunked LLM Semantic Auditor                | Semantic compliance layer                      |
| 6     | FastAPI endpoints + Celery + Redis async pipeline   | Production-grade async backend                 |
| 7     | Next.js frontend — upload, polling, report viewer   | Complete user-facing interface                 |

---

## Phase 1 — Pydantic Schemas + Schema Registry

### Cursor Agent Prompt

```
You are building the data contract layer for a conference paper formatting compliance checker.
Do NOT use markitdown, pypandoc, or any LLM at this stage. This phase is pure Python data modeling.

Create the following files:

1. app/models/schemas.py
   Define these Pydantic v2 models exactly as specified:

   class Severity(str, Enum):
       CRITICAL = "critical"   # desk rejection risk
       MAJOR = "major"
       MINOR = "minor"

   class SectionRequirement(BaseModel):
       name: str
       required: bool
       order: int              # 1-indexed ordinal — MUST be present for sequence validation
       max_words: Optional[int]
       heading_level: int = 1

   class PageLayout(BaseModel):
       columns: int            # ge=1, le=3
       margin_top_pt: Optional[float]
       margin_bottom_pt: Optional[float]
       margin_left_pt: Optional[float]
       margin_right_pt: Optional[float]
       column_gap_pt: Optional[float]
       text_width_pt: Optional[float]

   class TypographySpec(BaseModel):
       font_family: str        # "Times New Roman", "Computer Modern"
       body_font_size_pt: float
       line_spacing: Optional[float]
       caption_font_size_pt: Optional[float]

   class BibliographySpec(BaseModel):
       style: str              # "IEEE", "ACM", "natbib", "biblatex"
       package: Optional[str]
       max_references: Optional[int]
       et_al_threshold: int = 3
       include_doi: Optional[bool]

   class LocationHint(BaseModel):
       section_name: Optional[str]
       paragraph_index: Optional[int]
       line_number: Optional[int]
       context_snippet: Optional[str] = Field(None, max_length=200)

   class ComplianceMismatch(BaseModel):
       rule_id: str
       severity: Severity
       check_type: Literal["deterministic", "semantic"]
       expected: str
       actual: str
       location: Optional[LocationHint] = None
       actionable_fix: str

   class ConferenceSchema(BaseModel):
       conference_id: str
       template_source: Literal["registry", "llm_extracted", "hybrid"]
       schema_version: str = "1.0"
       document_class: str
       document_class_options: list[str] = []
       max_pages: Optional[int]
       max_pages_references_included: bool = True
       sections: list[SectionRequirement]
       layout: PageLayout
       typography: TypographySpec
       bibliography: BibliographySpec
       anonymous_submission: bool
       prohibitions: list[str] = []

   class ComplianceReport(BaseModel):
       job_id: str
       conference_id: str
       submission_filename: str
       overall_pass: bool
       desk_rejection_risk: bool
       mismatches: list[ComplianceMismatch]
       deterministic_check_count: int
       semantic_check_count: int
       processing_time_seconds: float
       llm_model_used: str
       schema_version: str

2. app/registry/schemas/ieee_tran_10pt.json
   Hand-craft a ConferenceSchema JSON for IEEE Transactions / IEEE Conference:
   - document_class: "IEEEtran"
   - document_class_options: ["10pt", "twocolumn", "conference"]
   - max_pages: 8
   - typography: font_family="Times New Roman", body_font_size_pt=10.0
   - layout: columns=2, margin_top_pt=54, margin_bottom_pt=54, margin_left_pt=43, margin_right_pt=43
   - bibliography: style="IEEE", package=null
   - anonymous_submission: false
   - sections (in order): Abstract(order=1,max_words=250), Introduction(order=2), Related Work(order=3),
     Methodology(order=4), Results(order=5), Discussion(order=6), Conclusion(order=7), References(order=8)

3. app/registry/schemas/acm_sigconf.json
   Hand-craft ConferenceSchema for ACM SigConf (CHI, FAccT, CSCW):
   - document_class: "acmart", options: ["sigconf"]
   - max_pages: 10
   - typography: font_family="Linux Libertine", body_font_size_pt=9.0
   - layout: columns=2, margin_top_pt=72, margin_bottom_pt=72, margin_left_pt=54, margin_right_pt=54
   - bibliography: style="ACM", package="natbib"
   - anonymous_submission: true

4. app/registry/schemas/neurips_2025.json
   Hand-craft ConferenceSchema for NeurIPS 2025:
   - document_class: "article", options: ["final"]
   - max_pages: 9
   - typography: font_family="Times New Roman", body_font_size_pt=10.0
   - layout: columns=2
   - anonymous_submission: true (during review phase)
   - prohibitions: ["No appendix beyond page 9 for main paper"]

5. app/registry/registry.py
   Implement lookup_schema(doc_class: str, options: list[str]) -> ConferenceSchema | None
   Use a frozenset-keyed dict mapping (doc_class, frozenset(options)) to JSON filenames.
   When there's a registry hit, load and return the ConferenceSchema. Return None on miss.

6. tests/test_schemas.py
   Write pytest tests that:
   - Instantiate each ConferenceSchema from its JSON file and validate with Pydantic
   - Assert ieee_tran_10pt has typography.body_font_size_pt == 10.0
   - Assert acm_sigconf has anonymous_submission == True
   - Assert registry.lookup_schema("IEEEtran", ["10pt","twocolumn","conference"]) returns non-None
   - Assert registry.lookup_schema("unknown_class", []) returns None

Use pydantic>=2.9. No external services, no API calls, no LLM at this stage.
```

### Expected Deliverables

- `app/models/schemas.py` — all 9 Pydantic models
- `app/registry/schemas/ieee_tran_10pt.json`
- `app/registry/schemas/acm_sigconf.json`
- `app/registry/schemas/neurips_2025.json`
- `app/registry/registry.py` — lookup function
- `tests/test_schemas.py` — passing pytest suite

### KPIs

| KPI                                                                | Target                     |
| ------------------------------------------------------------------ | -------------------------- |
| `pytest tests/test_schemas.py` passes                              | 100% (0 failures)          |
| Pydantic validation on all 3 JSON schemas                          | No ValidationError         |
| `registry.lookup_schema("IEEEtran", [...])` returns correct schema | ✓                          |
| `registry.lookup_schema("unknown", [])` returns None               | ✓                          |
| All 9 models have complete field definitions                       | No missing Optional fields |
| `SectionRequirement` includes `order: int`                         | ✓                          |
| `ComplianceMismatch` includes `location: Optional[LocationHint]`   | ✓                          |

---

## Phase 2 — Dual-Pass Ingestion Engine

### Cursor Agent Prompt

```
You are building the document ingestion layer for a formatting compliance checker.
CRITICAL CONSTRAINTS:
- Do NOT use markitdown for DOCX — it discards all formatting metadata
- Do NOT use pypandoc on the full LaTeX file — it discards the preamble
- pypandoc is ONLY allowed on the LaTeX document body (after \begin{document})
- Use python-magic for MIME validation BEFORE any parsing

Create the following files:

1. app/services/ingestion/docx_parser.py
   Implement parse_docx(filepath: str) -> dict using a dual-pass strategy:

   Pass 1 (python-docx): Extract structural metadata
   - page_layout.columns: parse <w:cols> from section._sectPr XML
   - page_layout.margin_*_pt: from section.top_margin.pt, etc.
   - Per-paragraph: index, text, style name, font_name (from runs[0]), font_size_pt (from runs[0].font.size.pt)
   - Set of all style names used

   Pass 2 (docx2python): Extract run-level formatting
   - Scan for inline font overrides that differ from paragraph-level defaults
   - Return list of override incidents: {paragraph_index, run_index, font_name, font_size_pt}

   Before any parsing: validate MIME type with python_magic.from_file(filepath, mime=True)
   Raise ValueError if MIME is not "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

   Return structure:
   {
     "doc_type": "docx",
     "page_layout": { "columns": int, "margin_top_pt": float, ... },
     "paragraphs": [ {"index": int, "text": str, "style": str, "font_name": str|None, "font_size_pt": float|None, "is_heading": bool} ],
     "styles_used": list[str],
     "run_level_overrides": [ {"paragraph_index": int, "font_name": str, "font_size_pt": float} ],
     "sections": [ {"name": str, "content": str, "paragraph_indices": list[int]} ]
   }

2. app/services/ingestion/latex_parser.py
   Implement parse_latex(filepath: str) -> dict using preamble separation:

   Step 1: Read raw file content
   Step 2: Extract preamble using regex:
     PREAMBLE_PATTERN = re.compile(r"(\\documentclass.*?)\\begin\{document\}", re.DOTALL)
   Step 3: Parse preamble with these regex patterns:
     - \documentclass[options]{class} → extract class name and options list
     - \geometry{args} → parse key=value pairs for margin settings
     - \usepackage calls → list of package names
     - bibliography package detection: "biblatex" or "natbib" in packages
     - font size from documentclass options (e.g., "10pt" → 10.0)
     - two_column: "twocolumn" in options
   Step 4: Convert ONLY the body (after \begin{document}) to markdown using pypandoc
   Step 5: Extract section structure from body using regex on \section, \subsection, etc.

   Use python-magic for MIME validation. Accept: "text/x-tex", "text/plain", "application/x-tex"

   Return structure:
   {
     "doc_type": "latex",
     "preamble": {
       "documentclass": {"class": str, "options": list[str], "font_size_pt": float|None, "two_column": bool},
       "geometry": {"margin_top_pt": float|None, ...},
       "packages": list[str],
       "bibliography_package": str|None
     },
     "body_markdown": str,
     "sections": [ {"name": str, "content": str, "level": int} ],
     "raw_preamble": str
   }

3. app/services/ingestion/factory.py
   Implement parse_document(filepath: str) -> tuple[dict, str]
   - First: python_magic MIME sniffing to determine true type
   - Route to parse_docx or parse_latex based on MIME (NOT file extension)
   - Raise ValueError for unsupported types
   - Return (parsed_dict, doc_type) where doc_type is "docx" or "latex"

4. tests/test_ingestion.py
   Create test fixtures:
   - A minimal valid .tex file with \documentclass[10pt,twocolumn]{IEEEtran} preamble
   - A minimal valid .docx file created programmatically with python-docx

   Write tests:
   - parse_latex extracts preamble.documentclass.class == "IEEEtran"
   - parse_latex extracts preamble.documentclass.font_size_pt == 10.0
   - parse_latex extracts preamble.documentclass.two_column == True
   - parse_latex returns sections list with at least one entry
   - parse_docx extracts page_layout keys without raising
   - parse_docx raises ValueError for wrong MIME type
   - factory.parse_document correctly routes .tex → "latex", .docx → "docx"

Install: python-docx>=1.1, docx2python>=3.0, pypandoc>=1.13, pylatexenc>=2.10, python-magic>=0.4
```

### Expected Deliverables

- `app/services/ingestion/docx_parser.py`
- `app/services/ingestion/latex_parser.py`
- `app/services/ingestion/factory.py`
- `tests/test_ingestion.py` — passing pytest suite

### KPIs

| KPI                                       | Target                                                                          |
| ----------------------------------------- | ------------------------------------------------------------------------------- |
| LaTeX preamble extraction accuracy        | `documentclass`, `font_size_pt`, `two_column`, packages all extracted correctly |
| DOCX margin extraction                    | `margin_top_pt` not None for a document with explicit margins                   |
| MIME rejection                            | ValueError raised on a renamed `.exe` file                                      |
| pypandoc NOT called on preamble           | Verified via test that `body_markdown` excludes `\documentclass` content        |
| `sections` list populated                 | ≥1 section extracted from both DOCX and LaTeX fixtures                          |
| `pytest tests/test_ingestion.py` passes   | 100%                                                                            |
| `factory.parse_document` routes correctly | Both format paths return valid dicts                                            |

---

## Phase 3 — Deterministic Rule Engine

### Cursor Agent Prompt

```
You are building the deterministic compliance rule engine for a formatting checker.
This layer runs BEFORE any LLM call. It catches measurable violations with zero API cost.

Implement app/services/rule_engine.py:

Function signature:
run_deterministic_checks(
    parsed_doc: dict,
    schema: ConferenceSchema,
    doc_type: str   # "docx" | "latex"
) -> list[ComplianceMismatch]

Implement these checks (all returning ComplianceMismatch with check_type="deterministic"):

--- LATEX CHECKS (_check_latex_preamble) ---

DOCCLASS_NAME (Severity.CRITICAL):
  Compare parsed_doc["preamble"]["documentclass"]["class"] with schema.document_class
  Actionable fix: exact \documentclass replacement string

FONT_SIZE_BODY (Severity.CRITICAL):
  Compare parsed_doc["preamble"]["documentclass"]["font_size_pt"] with schema.typography.body_font_size_pt
  Tolerance: 0.1pt. Only flag if actual size is present.
  Actionable fix: exact option string to change

COLUMN_COUNT (Severity.CRITICAL):
  two_column=True means 2 columns, False means 1.
  Compare with schema.layout.columns.
  Actionable fix: add "twocolumn" or "onecolumn" to \documentclass options

BIB_PACKAGE (Severity.MAJOR):
  Compare parsed_doc["preamble"]["bibliography_package"] with schema.bibliography.package
  Only flag if schema specifies a required package

--- DOCX CHECKS (_check_docx_typography) and (_check_docx_layout) ---

FONT_SIZE_BODY_DOCX (Severity.CRITICAL):
  Scan paragraphs. For paragraphs with style "Normal" or "Body Text",
  if font_size_pt is set and differs from schema.typography.body_font_size_pt by >0.1, flag it.
  Include LocationHint with paragraph_index and context_snippet (first 80 chars of paragraph text)

FONT_FAMILY_DOCX (Severity.MAJOR):
  If font_name is set and differs from schema.typography.font_family (case-insensitive), flag it.
  LocationHint: first offending paragraph_index

COLUMN_COUNT_DOCX (Severity.CRITICAL):
  Compare parsed_doc["page_layout"]["columns"] with schema.layout.columns

MARGIN_LEFT_DOCX, MARGIN_RIGHT_DOCX, MARGIN_TOP_DOCX, MARGIN_BOTTOM_DOCX (Severity.MAJOR):
  If schema has margin values set and extracted values differ by >5pt, flag each.
  Actionable fix: "Set left margin to X.Xin in Page Layout > Margins"

--- SHARED CHECKS ---

PAGE_LIMIT:
  If schema.max_pages is set, estimate page count from total word count
  using a heuristic: ~250 words/page for single-column, ~400 for double-column.
  If estimated pages > schema.max_pages: flag as CRITICAL
  Note: this is a heuristic estimate; actual page count requires compilation.

SECTION_ORDER:
  From parsed_doc["sections"], extract names in order.
  Compare against schema.sections sorted by order field.
  If a required section is missing: CRITICAL violation (rule_id: SECTION_MISSING_{NAME})
  If required sections appear out of order: MAJOR violation (rule_id: SECTION_ORDER)

ABSTRACT_WORD_COUNT:
  Find the "Abstract" section in parsed_doc["sections"].
  If its word count exceeds schema.sections[Abstract].max_words: flag MAJOR violation.

Implement tests/test_rule_engine.py:
  - Test that a LaTeX doc with wrong font size (11pt vs expected 10pt) → FONT_SIZE_BODY CRITICAL violation
  - Test that correct font size → no FONT_SIZE_BODY violation
  - Test that a doc missing Abstract section → SECTION_MISSING_ABSTRACT CRITICAL
  - Test that all checks return check_type == "deterministic"
  - Test that run_deterministic_checks returns [] for a fully compliant parsed doc
```

### Expected Deliverables

- `app/services/rule_engine.py` with all 12+ rule checks
- `tests/test_rule_engine.py` — passing pytest suite

### KPIs

| KPI                                                     | Target                              |
| ------------------------------------------------------- | ----------------------------------- |
| `pytest tests/test_rule_engine.py` passes               | 100%                                |
| Font size mismatch detected                             | CRITICAL violation for 11pt vs 10pt |
| Missing required section detected                       | CRITICAL violation                  |
| Correct doc produces zero violations                    | Confirmed with a conformant fixture |
| All violations have `check_type == "deterministic"`     | 100%                                |
| All CRITICAL violations have `actionable_fix` non-empty | 100%                                |
| Zero LLM API calls in this module                       | Confirmed by code review            |
| Rule engine runs < 200ms per document                   | Benchmarked on a 15-page fixture    |

---

## Phase 4 — Schema Resolver (Registry + LLM Fallback)

### Cursor Agent Prompt

```
You are building the schema resolution layer that determines the ConferenceSchema for any uploaded document.

Priority order:
1. Registry lookup (deterministic, no LLM) — for known templates
2. LLM extraction (Claude via instructor) — only for unknown templates
3. Cross-validation — LLM output is validated against raw preamble

Implement:

1. app/registry/registry.py (extend from Phase 1)
   Add resolve_schema(parsed_doc: dict, doc_type: str, conference_id: str | None) -> ConferenceSchema

   For latex: attempt lookup_schema(parsed_doc["preamble"]["documentclass"]["class"], options)
   If registry hit: return immediately (log: "Registry hit — LLM skipped")
   If miss: call extract_schema_with_llm(parsed_doc, doc_type)

2. app/services/extractor.py
   Implement extract_schema_with_llm(parsed_doc: dict, doc_type: str) -> ConferenceSchema

   Use instructor.from_anthropic(Anthropic()) with response_model=ConferenceSchema
   Use model="claude-sonnet-4-6"

   Prompt construction for LaTeX:
   - Include ONLY the raw_preamble (not the body markdown)
   - Ask for conference_id, document_class, typography, layout, bibliography, sections
   - Instruct the model: "Extract only what is explicitly stated in the preamble.
     Do NOT infer or hallucinate values not present. Return null for missing fields."

   Cross-validation after LLM extraction:
   - If parsed_doc["preamble"]["documentclass"]["font_size_pt"] is set:
     assert abs(extracted.typography.body_font_size_pt - parsed_doc["preamble"]["documentclass"]["font_size_pt"]) < 0.1
     If assertion fails: override with the deterministic value and set template_source="hybrid"
   - If parsed_doc["preamble"]["documentclass"]["class"] is set:
     assert extracted.document_class == parsed_doc["preamble"]["documentclass"]["class"]
     If mismatch: override with deterministic value

   Set template_source="llm_extracted" if no overrides occurred, "hybrid" if any overrides occurred.
   Wrap in tenacity retry (max 3 attempts, wait_exponential min=1s max=10s)

3. tests/test_extractor.py
   Mock the Anthropic API using unittest.mock.patch
   Test:
   - Registry hit skips LLM call entirely (mock should NOT be called)
   - LLM extraction is called for unknown template
   - Cross-validation overrides LLM font_size when deterministic value differs
   - template_source="registry" for registry hits
   - template_source="hybrid" when cross-validation corrects an LLM value

Note: For the LLM call, set max_tokens=1000. Always pass the full ConferenceSchema Pydantic model
as the response_model to instructor. Do not parse raw JSON manually.
```

### Expected Deliverables

- `app/registry/registry.py` — extended with `resolve_schema`
- `app/services/extractor.py` — LLM extractor with cross-validation
- `tests/test_extractor.py` — mocked tests passing

### KPIs

| KPI                                              | Target                                     |
| ------------------------------------------------ | ------------------------------------------ |
| Registry hit rate for IEEE/ACM/NeurIPS templates | 100% (no LLM call for known templates)     |
| LLM called ONLY for unknown templates            | Verified by mock assertion                 |
| Cross-validation catches font_size hallucination | Override applied, template_source="hybrid" |
| `pytest tests/test_extractor.py` passes          | 100%                                       |
| Tenacity retry triggers on API timeout           | Verified with mocked exception             |
| LLM extraction returns valid ConferenceSchema    | No ValidationError on Pydantic parse       |
| Cross-validation cost saving                     | $0.00 LLM cost for IEEE/ACM submissions    |

---

## Phase 5 — LLM Semantic Auditor

### Cursor Agent Prompt

```
You are building the LLM semantic auditing layer. This runs AFTER the deterministic rule engine.
It handles compliance checks that require language understanding, not just numerical comparison.

ARCHITECTURE RULE: Chunk by section. Never send the full document to the LLM in one call.
Max content per chunk: 4000 characters. This prevents context overflow and reduces cost 60-80%.

Implement app/services/llm_auditor.py:

Function:
run_semantic_checks(
    parsed_doc: dict,
    schema: ConferenceSchema,
    already_found: list[ComplianceMismatch]
) -> list[ComplianceMismatch]

Logic:
1. Get sections from parsed_doc["sections"]
2. For each section, build a focused prompt (see below)
3. Call Claude via instructor with response_model=list[ComplianceMismatch]
4. Collect and deduplicate violations (skip any rule_id already in already_found)
5. Return all semantic violations with check_type="semantic"

Section audit prompt (SECTION_AUDIT_PROMPT):
"""
You are a strict academic conference formatting auditor.

CONFERENCE SCHEMA (ground truth):
{schema_json}

SECTION BEING AUDITED: {section_name}
CONTENT (first 4000 chars):
{section_content}

RULE_IDs ALREADY DETECTED (do NOT re-report):
{already_found_ids}

Check ONLY for these semantic violation types:
1. ANON_AUTHOR_NAME — Any first/last name or institutional affiliation visible in text (for blind review conferences)
2. ANON_SELF_CITE — Self-citations revealing author identity (e.g., "In our prior work [Smith et al., 2024]")
3. SECTION_CONTENT_MISMATCH — Section labeled "Introduction" contains no introductory content
4. PROHIBITED_CONTENT — Content matching any item in the schema's prohibitions list
5. CITATION_STYLE_VIOLATION — Reference format doesn't match required bibliography style
6. CAPTION_COMPLIANCE — Figure/table captions missing required elements

For each violation:
- Set check_type to "semantic"
- Set location.context_snippet to the EXACT text fragment (max 150 chars) that triggered the violation
- Set actionable_fix to a specific, copy-pasteable correction
- Do NOT report numerical/structural issues (font size, margins, page count) — those are handled by the rule engine
- If a section is compliant, return an empty list for it
"""

Use client = instructor.from_anthropic(Anthropic())
Model: "claude-sonnet-4-6", max_tokens=1000 per section call

Implement a cost tracker:
- Count total sections processed
- Count total LLM calls made
- Estimate cost: (total input tokens) * 3e-6 + (total output tokens) * 15e-6
- Log at end: "Semantic audit complete: {n} sections, {calls} LLM calls, ~${cost:.4f}"

Implement tests/test_llm_auditor.py:
- Mock the instructor client
- Test that a section with author name in double-blind schema → ANON_AUTHOR_NAME violation
- Test that already_found rule_ids are not re-reported
- Test that an empty section returns no violations
- Test that check_type == "semantic" on all returned violations
- Test cost tracker logs are produced (mock logging and assert)
```

### Expected Deliverables

- `app/services/llm_auditor.py` — section-chunked auditor with cost tracker
- `tests/test_llm_auditor.py` — mocked test suite passing

### KPIs

| KPI                                                              | Target                                |
| ---------------------------------------------------------------- | ------------------------------------- |
| `pytest tests/test_llm_auditor.py` passes                        | 100%                                  |
| No rule_id duplication between deterministic and semantic layers | Zero duplicates                       |
| Max content per LLM chunk                                        | ≤4000 chars                           |
| Anonymization check fires on author name in blind review         | Confirmed with fixture                |
| `check_type == "semantic"` on all violations from this layer     | 100%                                  |
| Context snippet provided on every violation                      | 100%                                  |
| Estimated cost per 10-section paper                              | < $0.10                               |
| LLM calls reduced vs. single monolithic prompt                   | ≥60% token reduction on 15-page paper |

---

## Phase 6 — FastAPI + Celery + Redis Async Pipeline

### Cursor Agent Prompt

```
You are building the production async API and job pipeline.
This phase wires together all previously built components.

Infrastructure requirement: Docker Compose with services:
- api (FastAPI + Gunicorn, 4 workers)
- worker (Celery worker, concurrency=4)
- redis (Redis 7)
- postgres (PostgreSQL 16)
- minio (MinIO for file storage)
- flower (Celery monitoring, port 5555)

Implement:

1. docker-compose.yml
   Define all 6 services with healthchecks.
   api and worker share the same image (built from Dockerfile).
   Environment variables via .env file (never hardcode credentials).

2. app/core/celery_app.py
   Configure Celery with Redis broker and Redis result backend.
   Task serializer: json. Result expires: 86400 (24 hours).

3. app/core/database.py
   SQLAlchemy async engine for PostgreSQL.
   Define ComplianceJobRecord table:
   - job_id (UUID, primary key)
   - conference_id (str)
   - filename (str)
   - status (str: queued|processing|complete|failed)
   - report_json (Text, nullable) — stores ComplianceReport.model_dump_json()
   - created_at (DateTime)
   - file_key (str) — S3/MinIO key for cleanup

4. app/core/storage.py
   MinIO/S3 wrapper using boto3:
   - upload_file(file_bytes: bytes, key: str) -> str
   - download_file(key: str) -> bytes
   - delete_file(key: str) -> None
   - schedule_deletion(key: str, ttl_hours: int = 24): use Celery eta parameter

5. app/api/v1/submissions.py
   POST /api/v1/submissions/upload
   - Accept: multipart/form-data with file + conference_id
   - Validate file size: reject if > 50MB
   - Validate MIME type (delegate to factory.py)
   - Upload to MinIO: key = f"submissions/{job_id}/{filename}"
   - Enqueue run_compliance_check.delay(...)
   - Return: {"job_id": str, "status": "queued"}

   GET /api/v1/submissions/status/{job_id}
   - Query Celery AsyncResult for live task status
   - Also query DB for persisted data
   - Return: {"job_id", "status", "progress": {"step": str, "percent": int}}

   GET /api/v1/submissions/report/{job_id}
   - Fetch report_json from PostgreSQL
   - Parse and return ComplianceReport
   - Return 404 if job not found or not complete

6. app/tasks.py
   @celery_app.task(bind=True, max_retries=3)
   def run_compliance_check(self, job_id, file_key, conference_id, filename):

   Progress states to emit via self.update_state:
   - 10%: "downloading_file"
   - 25%: "parsing_document"
   - 40%: "loading_schema"
   - 55%: "deterministic_checks"
   - 70%: "semantic_analysis"
   - 90%: "saving_report"
   - 100%: complete

   On completion: save report to DB, schedule file deletion (TTL 24h)
   On exception: self.retry(exc=exc, countdown=30)

7. tests/test_api.py
   Use FastAPI TestClient.
   - Test upload returns 200 with job_id
   - Test upload rejects files > 50MB
   - Test status endpoint returns valid structure
   - Test report endpoint returns 404 for unknown job_id
   Mock Celery tasks with @patch to avoid real task execution.

GDPR note: file deletion must be scheduled. Include a Celery beat task
`purge_expired_files` that runs hourly and deletes any file_key where
created_at < now() - 24h and deletion_scheduled is False.
```

### Expected Deliverables

- `docker-compose.yml` with all 6 services
- `app/core/celery_app.py`, `database.py`, `storage.py`
- `app/api/v1/submissions.py` — 3 endpoints
- `app/tasks.py` — Celery task with progress updates
- `tests/test_api.py` — TestClient tests passing

### KPIs

| KPI                                               | Target                                    |
| ------------------------------------------------- | ----------------------------------------- |
| `docker compose up` starts all 6 services healthy | ✓                                         |
| `POST /upload` returns `job_id` within 200ms      | ✓ (async enqueue only)                    |
| `GET /status` returns progress step correctly     | Verified at each Celery state             |
| `pytest tests/test_api.py` passes                 | 100%                                      |
| File deletion scheduled at task completion        | Verified via DB `deletion_scheduled=True` |
| Celery worker processes 4 concurrent jobs         | Verified via Flower dashboard             |
| Multi-worker safe (no SQLite)                     | PostgreSQL only — no `database is locked` |
| 50MB file size rejection                          | 413 response                              |
| `GET /report` returns ComplianceReport JSON       | Valid against Pydantic schema             |

---

## Phase 7 — Next.js Frontend

### Cursor Agent Prompt

```
You are building the React/Next.js frontend for an academic paper compliance checker.
Stack: Next.js 15, Tailwind CSS 4.0, react-dropzone, swr, lucide-react.

Design aesthetic: clean academic/editorial — think a refined academic journal tool.
Dark navy background (#0f172a), white text, red/amber/green for violation severity.
Typography: Instrument Serif for headings, Inter for body text.
NO generic purple gradients. NO rounded pill buttons everywhere.

Implement these files:

1. app/page.tsx — Landing / Upload page
   Components:
   - Conference selector dropdown: IEEE Transactions, ACM SigConf, NeurIPS 2025, ACL 2025, Other
   - Drag-and-drop file zone (react-dropzone): accepts .tex and .docx only
     Show file type icon (LaTeX "TeX" badge vs Word "W" badge) after selection
   - Upload button: disabled until file + conference are selected
   - On upload: POST to /api/v1/submissions/upload → receive job_id
   - On success: navigate to /report/[job_id]
   - Error states: file too large (show size), wrong file type, network error

2. app/report/[job_id]/page.tsx — Report viewer page
   Use useJobPolling hook (see below) to poll /api/v1/submissions/status/{job_id}

   States:
   - PENDING/STARTED: Show progress bar with current step label
     Steps map: downloading_file→"Downloading", parsing_document→"Parsing document",
     loading_schema→"Loading conference schema", deterministic_checks→"Running format checks",
     semantic_analysis→"Running semantic analysis", saving_report→"Finalizing report"
   - SUCCESS: Fetch /api/v1/submissions/report/{job_id} and render ComplianceReport
   - FAILURE: Show error message with retry option

3. hooks/useJobPolling.ts
   Poll /api/v1/submissions/status/{job_id} every 2 seconds using setInterval.
   Stop polling when status is SUCCESS or FAILURE.
   Expose: { status, progress, isLoading, error }

4. components/ComplianceReport.tsx
   Render a ComplianceReport object:

   Header section:
   - Filename + conference_id
   - Overall pass/fail badge (green checkmark or red X)
   - Desk rejection risk banner (red, prominent):
     "⚠ DESK REJECTION RISK — Critical formatting violations detected"
   - Stats row: total violations, deterministic count, semantic count, processing time

   Violation list — group by severity:
   - CRITICAL: red left border, "🚨 CRITICAL — Desk Rejection Risk" label
   - MAJOR: amber left border, "⚠ MAJOR" label
   - MINOR: yellow left border, "ℹ MINOR" label

   Each ViolationCard shows:
   - rule_id in monospace badge
   - check_type badge: "deterministic" (blue) or "semantic" (purple)
   - Expected vs Actual in two columns
   - context_snippet in monospace code block (if present)
   - actionable_fix in blue callout box

5. components/ProgressTracker.tsx
   Animated progress bar (0–100%) with current step label.
   Show a spinning indicator on the active step.
   Steps displayed as a vertical stepper on desktop, linear bar on mobile.

6. Responsive design:
   - Desktop: sidebar layout — upload form left, compliance report right
   - Mobile: stacked, full-width cards
   - All violation cards fully readable at 375px width

Do NOT use any component library beyond lucide-react.
Do NOT use localStorage or sessionStorage — all state in React useState.
All API calls should handle network errors and show user-friendly messages.
Implement loading skeletons for the report page while polling.
```

### Expected Deliverables

- `app/page.tsx` — Upload page with conference selector and dropzone
- `app/report/[job_id]/page.tsx` — Report viewer with polling
- `hooks/useJobPolling.ts` — 2-second polling hook
- `components/ComplianceReport.tsx` — Full report renderer
- `components/ProgressTracker.tsx` — Animated stepper
- `components/ViolationCard.tsx` — Per-violation display

### KPIs

| KPI                                                      | Target                                       |
| -------------------------------------------------------- | -------------------------------------------- |
| File type validation in dropzone                         | Rejects non-.tex/.docx with message          |
| Upload → job_id flow works end-to-end                    | job_id received and navigated to report      |
| Polling stops when status is SUCCESS                     | No interval leak after completion            |
| Desk rejection risk banner shows for CRITICAL violations | Visible, prominent                           |
| Violations grouped by severity                           | CRITICAL first, then MAJOR, then MINOR       |
| `context_snippet` rendered in monospace                  | Correctly styled code block                  |
| `actionable_fix` visible on every card                   | Blue callout, no missing fixes               |
| Mobile responsive at 375px                               | No horizontal overflow, all content readable |
| Progress bar reflects Celery step                        | Step labels match backend states             |
| Zero console errors in happy path                        | Verified in browser DevTools                 |

---

## Cross-Phase Integration Test

After all 7 phases are complete, run this end-to-end scenario:

```
1. Start all services: docker compose up
2. Upload: tests/fixtures/ieee_noncompliant.tex
   (A .tex file using IEEEtran.cls but with 11pt font, missing Abstract, and an author name)
   Target conference: IEEE Transactions
3. Expected result:
   - desk_rejection_risk: true
   - FONT_SIZE_BODY: CRITICAL, deterministic
   - SECTION_MISSING_ABSTRACT: CRITICAL, deterministic
   - ANON_AUTHOR_NAME: CRITICAL, semantic (if conference is configured as non-anonymous —
     or MAJOR if checked as advisory)
4. Verify all 3 violations appear in the frontend report viewer
5. Verify file is scheduled for deletion after 24h
6. Verify Flower dashboard shows the task as SUCCESS
```

### End-to-End KPIs

| KPI                                               | Target                                    |
| ------------------------------------------------- | ----------------------------------------- |
| Upload → report complete                          | < 30 seconds for a 15-page paper          |
| All 3 expected violations present                 | 100%                                      |
| `desk_rejection_risk: true` on report             | ✓                                         |
| Registry used for IEEE schema (no LLM for schema) | Confirmed in logs                         |
| LLM used only for semantic audit                  | Confirmed in logs                         |
| File deletion scheduled                           | DB record shows `deletion_scheduled=True` |
| Total LLM cost for one submission                 | < $0.10                                   |

---

## Novel Contributions Summary

| #   | Contribution                        | Why It Matters                                                                     |
| --- | ----------------------------------- | ---------------------------------------------------------------------------------- |
| 1   | Schema Registry for known templates | Eliminates LLM hallucination for IEEE/ACM/NeurIPS; zero cost for known conferences |
| 2   | Dual-pass DOCX parser               | Extracts run-level font overrides invisible to markitdown                          |
| 3   | Preamble-aware LaTeX parser         | Captures compliance-critical metadata that pypandoc discards                       |
| 4   | Layered Rule Engine                 | Deterministic checks cost $0 and have zero hallucination risk                      |
| 5   | Section-chunked LLM auditing        | 60–80% token cost reduction vs. monolithic prompt                                  |
| 6   | LocationHint on every violation     | Source-level location — section, paragraph, code snippet                           |
| 7   | Celery + Redis async pipeline       | Production-scale concurrency, no HTTP timeout                                      |
| 8   | GDPR TTL file deletion              | Manuscript confidentiality compliance                                              |
| 9   | MIME-type validation                | Security hardening against renamed executables                                     |
| 10  | `desk_rejection_risk` flag          | High-signal distinction: blocking vs. advisory violations                          |

---

_End of Build Plan_

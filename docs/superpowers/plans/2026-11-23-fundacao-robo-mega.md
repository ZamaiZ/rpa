# Fundação do robô no Mega — Implementation Plan

**Goal:** Implement a safe local foundation and a one-command Windows setup, without enabling real Mega actions before the discovery and access gates.

**Architecture:** Separate domain, config, document processing, persistence, adapters, CLI and operator setup. Dry-run reads only an explicit local JSON input; fictitious scenarios use a simulator; supervised mode fails closed until all required approvals exist.

**Tech Stack:** Python 3.12.10 in the current environment; standard library for CLI, SQLite, logging, locking and diagnostics; PyMuPDF 1.28.2 pinned for PDF text extraction. OCR has no executable adapter in this phase.

**Spec:** [approved design](../specs/2026-11-23-fundacao-robo-mega-design.md), `spec.md`, `PROMPT_EXECUCAO.md`.

## Global Constraints

- No Mega/INMETA APIs, internal endpoints, direct database access, n8n, BigQuery, banking, or email integration.
- Authentication remains manual; do not automate login, CAPTCHA or MFA.
- Never store credentials, cookies or session tokens in code, SQLite, config or logs.
- Do not invent Mega screens, fields, buttons, trigger, business identifier or fiscal rules.
- Never write to Mega production during discovery or simulation.
- Never retry an action whose result is uncertain.
- Keep document processing local; no LLM or cloud OCR.
- One desktop session and one worker at a time.
- Do not persist full PDF content or unnecessary personal data; examples must be fictitious.
- `supervised` remains disabled until flow, key fields, visible postconditions and non-production environment are approved.
- `setup.ps1` must be repeatable, preserve an existing local config, and never alter system-wide PowerShell execution policy.
- The explicit project instruction says not to work with automated tests. Accordingly, this plan omits test files and test commands; evidence will be limited to setup/doctor runs and source review.

## Manual Review Focus

- Invalid or path-escaping JSON input must stop before opening a document.
- PDFs with empty native text stop for OCR; OCR is unavailable because no adapter is implemented. Pages with native text also remain pending until sufficiency rules are approved.
- Duplicate supervised keys and a second process must block before any effectful step.
- Simulated uncertain results must persist `incerto` and never retry.
- Secret-like configuration keys and sensitive log values must be rejected or masked.

---

## File Structure

```text
setup.ps1
mega-rpa.ps1
requirements.txt
config.example.json
.gitignore
examples/fictitious_input.json
src/mega_rpa/
  __init__.py
  __main__.py
  errors.py
  config.py
  domain/{__init__.py,models.py,states.py,validation.py}
  intake/{__init__.py,base.py,json_fixture.py}
  documents/{__init__.py,pdf.py,ocr.py}
  adapters/mega/{__init__.py,base.py,simulated.py}
  adapters/result/{__init__.py,base.py,console.py}
  app/{__init__.py,cli.py,service.py}
  persistence/{__init__.py,db.py,migrations.py,ledger.py,instance_lock.py}
  observability/{__init__.py,logging.py}
```

Modify `README.md`, `GUIA_DE_USO.md`, `DECISOES_E_PENDENCIAS.md` and `plan.md` in place. They currently live at the project root; do not move or delete them. This checkout has no `.git` metadata; leave it that way and do not commit or initialize a repository.

## Task 1: Domain Types and State Machine

**Files:** Create `src/mega_rpa/domain/{__init__.py,models.py,states.py,validation.py}`, `src/mega_rpa/errors.py`.

**Interfaces:**
- `SourceRef(file_name: str, page_number: int | None, method: str)`.
- `FieldValue(name: str, value: str | int | Decimal | date | None, source: SourceRef | None)`.
- `WorkItem(item_id: str, fields: Mapping[str, FieldValue], document_paths: tuple[Path, ...])`.
- `RunMode`: `dry-run`, `simulated`, `supervised`; `RunStatus`: required Portuguese states; `ErrorCategory`: input/document/validation/session/interface/persistence/uncertain.
- `transition(current: RunStatus, target: RunStatus, mode: RunMode) -> None` raises `InvalidTransition` for forbidden transitions.
- `validate_required(fields, required_fields) -> list[ValidationIssue]` checks only configured fields; no business rule is inferred.

- [ ] Implement models and enums with immutable records where practical.
- [ ] Implement the transition table, including a terminal `incerto` state that cannot return to `executando`.
- [ ] Implement generic required-field validation that preserves original value and source.
- [ ] Manually review every state transition against `spec.md`; confirm no Mega-specific business rule was added.

## Task 2: Configuration and Structured Logging

**Files:** Create `src/mega_rpa/config.py`, `src/mega_rpa/observability/{__init__.py,logging.py}`, `config.example.json`.

**Interfaces:**
- `load_config(path: Path | None) -> AppConfig` validates JSON types and returns safe defaults.
- `writes_enabled` defaults to false; the config schema has no credential or session fields.
- `configure_logging(level: str, stream: TextIO) -> None` emits JSON lines; `mask_sensitive(value: object) -> object` masks common secret-like key/value names.

- [ ] Implement strict config parsing and safe defaults.
- [ ] Reject secret-like field names and invalid values.
- [ ] Implement structured logs and recursive masking; ensure document text and values are not logged by default.
- [ ] Manually inspect sample log/config output for secrets and sensitive content.

## Task 3: SQLite Ledger, Migrations, Idempotency and Lock

**Files:** Create `src/mega_rpa/persistence/{__init__.py,db.py,migrations.py,ledger.py,instance_lock.py}`.

**Interfaces:**
- `open_database(path: Path) -> sqlite3.Connection`; `apply_migrations(conn) -> None` uses `PRAGMA user_version`.
- `make_idempotency_key(parts: Sequence[str]) -> str` computes a deterministic SHA-256 digest without storing raw components.
- `RunLedger.create(mode, item_id, idempotency_key_hash=None) -> str`, `.transition(run_id, status, stage=None, category=None) -> None`, `.add_document_reference(run_id, file_sha256, page_count) -> None`, `.get(run_id)`, `.list_recent(limit=50)`.
- Only supervised runs reserve a non-empty business key. Dry-run and simulated entries never reserve it.
- A preflight refusal in supervised mode stores a blocked run without reserving a key; only an approved run immediately before execution may reserve it.
- `InstanceLock(path: Path)` is a context manager using a process-released Windows lock and fails closed when another process owns it.

- [ ] Create versioned tables for runs and sanitized state events; store only status, timestamps, approved identifiers, hash/reference and minimal operational metadata.
- [ ] Add a partial unique index for supervised idempotency keys.
- [ ] Implement one-instance locking for the Windows target.
- [ ] Manually inspect the SQLite schema and sample rows; confirm no raw key components or PDF text are stored.

## Task 4: PDF Text Extraction and OCR Boundary

**Files:** Create `src/mega_rpa/documents/{__init__.py,pdf.py,ocr.py}`; add `PyMuPDF==1.28.2` to `requirements.txt`.

**Interfaces:**
- `OcrEngine.extract_page(path: Path, page_number: int) -> OcrPageText` is a local-only protocol; no cloud implementation.
- `extract_pdf(path: Path, ocr_engine: OcrEngine | None = None) -> DocumentContent` returns per-page text in memory, source page, extraction method and OCR/sufficiency flags.
- Empty native-text pages can request OCR through the injected interface. Non-empty but possibly incomplete pages are marked `sufficiency_unknown`; do not invent a text-density threshold.
- No OCR adapter is implemented in this phase; installing Tesseract alone does not enable OCR.

- [ ] Implement PyMuPDF extraction with page provenance and classified document errors.
- [ ] Keep full text in memory only; do not persist it to SQLite or logs.
- [ ] When no OCR engine is configured, report the affected pages as pending and block them from execution.
- [ ] Manually inspect a synthetic digital PDF and a synthetic empty-text PDF; use no company documents.

## Task 5: Intake, Simulated Mega Adapter and Orchestration

**Files:** Create `src/mega_rpa/intake/{__init__.py,base.py,json_fixture.py}`, `src/mega_rpa/adapters/mega/{__init__.py,base.py,simulated.py}`, `src/mega_rpa/adapters/result/{__init__.py,base.py,console.py}`, `src/mega_rpa/app/service.py`.

**Interfaces:**
- `IntakeSource.load(input_path: Path) -> WorkItem`; JSON intake is for explicit local/fictitious input only.
- `MegaUi.inspect() -> UiSnapshot`; `.perform(action: PlannedAction) -> UiSnapshot`. No real browser or production implementation is supplied.
- `SimulatedMegaUi(scenario)` supports `success`, `timeout`, `session-expired`, `unexpected-response` and `uncertain`.
- `Application.dry_run(item)`, `.simulate(scenario)` and `.supervised(item)`; supervised returns blocked unless all gates are explicitly enabled.
- An uncertain effect records item ID and last confirmed stage, stops once, and cannot be retried automatically.

- [ ] Implement local/fictitious intake and typed Mega/result interfaces.
- [ ] Implement simulated scenarios using the same domain state transitions.
- [ ] Implement orchestration: dry-run never calls `MegaUi`; uncertain outcomes persist `incerto`; supervised refuses by default.
- [ ] Manually inspect simulator output for success and uncertain scenarios; confirm the mode is always labeled simulated.

## Task 6: CLI, One-Command Setup and Documentation

**Files:** Create `src/mega_rpa/{__init__.py,__main__.py}`, `src/mega_rpa/app/{__init__.py,cli.py}`, `setup.ps1`, `mega-rpa.ps1`, `requirements.txt`, `.gitignore`, `examples/fictitious_input.json`; modify `README.md`, `GUIA_DE_USO.md`, `DECISOES_E_PENDENCIAS.md`, and `plan.md`.

**Interfaces:**
- CLI: `powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 doctor`, equivalent dry-run/supervised, simulate and status commands. The wrapper sets UTF-8 and the source path only for the current process.
- `setup.ps1` verifies Python 3.11–3.14, creates `.venv` only when absent, installs pinned requirements, copies `config.example.json` to `config.local.json` only when missing, preserves any existing config and runs `doctor`.
- Setup does not change system execution policy, install Tesseract, open Orion or contact Mega. It prints the fictitious dry-run command and pending OCR/Gate 0/1 requirements.
- `doctor` reports Python, PyMuPDF, OCR support status, config/database paths, and Gate 0/1 status. OCR remains unavailable even if Tesseract is installed until an adapter is implemented.
- `status` reads without migration and shows mode, state, item ID, last confirmed stage and error category without document content; uncertain items include a manual-review instruction.

- [ ] Implement the commands with clear exit codes and safe defaults.
- [ ] Implement the repeatable PowerShell setup and ignored local paths.
- [ ] Update README with the short install path `powershell -ExecutionPolicy Bypass -File .\setup.ps1`, followed by the wrapper doctor and a fictitious dry-run.
- [ ] Update guide, decisions and plan to reflect what is implemented and what remains gated.
- [ ] Run setup and doctor in the current Windows environment; inspect exact output, config preservation, and the supervised-mode refusal.
- [ ] Re-read all four project documents and compare the written setup with the actual commands.

## Plan Self-Review

- Domain/state, configuration/masking, persistence/idempotency/lock, PDF/OCR boundary, interfaces/simulator/failure handling, CLI/setup/docs are each assigned to a task.
- Missing routine/access information remains a gate; no screens, business fields, trigger, key parts, validation thresholds, or Mega actions are assumed.
- Automated tests are intentionally absent under the explicit project instruction; manual evidence is limited to synthetic data, local setup, doctor, dry-run and simulator commands.

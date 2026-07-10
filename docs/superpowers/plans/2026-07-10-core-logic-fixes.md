# Core Logic Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix four core logic problems in the ONVIF bridge and record fixer without changing the deployment model.

**Architecture:** Add regression tests first, then make the smallest code changes needed in `app/app.py` and `app/record_fixer.py`. Keep runtime interfaces stable while tightening the async PTZ path, SOAP action parsing, record scan window logic, and repeated MP4 analysis.

**Tech Stack:** Python 3.12, `unittest`, `unittest.mock`

## Global Constraints

- Preserve current service commands and env variable names.
- Fix root causes, not just logs or documentation.
- Add tests before production code changes.
- Verify with targeted `unittest` runs plus `python3 -m py_compile`.

---

### Task 1: Add regression tests

**Files:**
- Create: `tests/test_app.py`
- Create: `tests/test_record_fixer.py`

**Interfaces:**
- Consumes: `app/app.py`, `app/record_fixer.py`
- Produces: failing tests that encode the expected behavior for the four fixes

- [ ] Add a test that `detect_action()` extracts `ContinuousMove` from a `SOAPAction` value ending with `#ContinuousMove`.
- [ ] Add a test that rapid async PTZ requests do not require one new worker thread per request.
- [ ] Add a test that `scan_once(..., ignore_skip_before=True)` still scans files older than `MAX_LOOKBACK_HOURS`.
- [ ] Add a test that fixer analysis is reused through the fix path instead of reparsing the source file.

### Task 2: Fix ONVIF bridge logic

**Files:**
- Modify: `app/app.py`

**Interfaces:**
- Consumes: existing ONVIF HTTP handler and PTZ client
- Produces: correct SOAP action parsing and bounded async PTZ dispatch

- [ ] Change `detect_action()` to prioritize `#` fragments before `/` suffix parsing.
- [ ] Replace per-request async PTZ thread spawning with a single background worker / bounded pending move path.
- [ ] Keep synchronous PTZ behavior unchanged when `PTZ_ASYNC=false`.

### Task 3: Fix record fixer scan and analysis flow

**Files:**
- Modify: `app/record_fixer.py`

**Interfaces:**
- Consumes: current scan/fix state machine
- Produces: history-aware scan behavior and reused source analysis

- [ ] Split “rolling lookback cutoff” from “explicit history scan” behavior.
- [ ] Ensure `TARGET_DATE`, `TARGET_FILES`, and `ignore_skip_before=True` bypass the rolling lookback cutoff.
- [ ] Introduce a reusable source analysis object so the fixer does not reparse the same source file during analyze/fix.

### Task 4: Verify

**Files:**
- Verify: `tests/test_app.py`
- Verify: `tests/test_record_fixer.py`
- Verify: `app/app.py`
- Verify: `app/record_fixer.py`

**Interfaces:**
- Consumes: all changes from Tasks 1-3
- Produces: fresh evidence the fixes work and syntax still passes

- [ ] Run targeted tests for the two new test modules.
- [ ] Run `python3 -m py_compile app/app.py app/record_fixer.py`.

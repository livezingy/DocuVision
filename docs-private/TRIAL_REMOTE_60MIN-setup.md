# Private deployment setup — Remote 60-Minute Trial

> Moved out of public HEAD under Catalog tier B (Ying 2026-12-29 ruling): bring-up / cleanup details are add-on knowledge.

# Remote 60-Minute Trial Runbook (GLM trial)

> Branch `feat/glm-trial` · Deliverables: trial hardening (P0) + diagnostic
> toolkit (P1). Local companion: `docs/demo/TRIAL_DEMO.md` (30-min, localhost).
> This runbook targets a **remote client** on a public Cloud Studio GPU server.

---

## 1. Bring-up (Cloud Studio, ~15 min before the call)

```bash
# Terminal 1 — Pro server (GPU venv, from repo root)
cd ~/DocuVision && git fetch origin && git switch feat/glm-trial
source ~/docuvision_env/bin/activate
cd backend
grep -q DOCUVISION_TRIAL_API_KEY .env || echo 'DOCUVISION_TRIAL_API_KEY=<generate-a-random-key>' >> .env
grep -q DOCUVISION_CORS_ORIGINS .env || echo 'DOCUVISION_CORS_ORIGINS=<your-frontend-origin>' >> .env
grep -q DOCUVISION_KIE_WARMUP .env || echo 'DOCUVISION_KIE_WARMUP=1' >> .env
DEBUG=false python run.py

# Terminal 2 — samples + preflight
cd ~/DocuVision
python scripts/trial/generate_trial_samples.py
cd backend && python ../scripts/trial/trial_preflight.py
```

Expose the server publicly (Cloud Studio "公网访问" / port forward :8000), then
hand the client: `https://<host>/frontend/index.html?key=<trial-key>`.

**Preflight acceptance**: `summary: 0 failure(s)` — KIE loaded, samples present,
key set, disk OK. Fix any FAIL before the call.

## 4. Rollback / cleanup

- Between prospects: `python ../scripts/trial/trial_reset.py --yes` (from backend/) + restart server
- Kill public exposure (Cloud Studio port forward off)
- Branch rollback: `git switch main` (feature branch untouched)

## 5. Known limits to state honestly in the trial

- Split-figure warnings are geometric heuristics (adjacency/nesting), not semantic "same figure" proofs.
- Proof pack annotation is intentionally skipped for deskewed/unwarped documents (the
  provenance gate keeps such pages unlabeled rather than risk misaligned evidence); the
  report states this instead of drawing boxes.
- GT diff aligns cells by (row, col); merged cells or column drift need manual mapping.
- Symbol benchmark numbers are environment-specific (font, model build) — always report the env.
- KIE routes by document_type; technical drawings get layout/tables, not KIE fields.

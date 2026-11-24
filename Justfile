# Justfile — Deterministic Task Runner
default: verify

# Run all deterministic guardrails
verify:
    @echo "==> Running Gitleaks (Secret Gate)..."
    gitleaks protect --staged
    @echo "==> Running AST Structural Scan..."
    sg scan || true
    @echo "==> Running ASE Output Validation..."
    ase-init --validate

# Quick secret scan of working tree
scan-secrets:
    gitleaks dir . --verbose

# Run AST structural linting
lint-ast:
    sg scan

# Prune dead code and unused exports
prune-dead-code:
    knip

# Benchmark deterministic verification loop
bench:
    hyperfine --warmup 1 'just verify'

# Declarative schema diffing
schema-diff:
    atlas schema diff

# Run v2 Phase 2 + Step 0 critic unit tests
test-v2:
    v2/.venv/bin/python -m unittest v2/tests/test_phase2.py -v
    cd v2 && npm test && npm run typecheck

# Run full autonomous v2 video pipeline
render-v2 topic="rclone" out="v2/out/rclone_v2.mp4":
    v2/.venv/bin/python v2/pipeline/run_v2.py --topic "{{topic}}" --out "{{out}}"

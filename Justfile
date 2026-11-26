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

# Generate JSON Schema and TypeScript types from Pydantic v2 Single Source of Truth
schema-gen:
    v2/.venv/bin/python v2/schema/timeline_model.py --out v2/schema/timeline.schema.json
    cd v2 && npx json2ts -i schema/timeline.schema.json -o src/types/timeline.ts --bannerComment "/* eslint-disable */ /* Auto-generated from v2/schema/timeline_model.py via just schema-gen. DO NOT EDIT BY HAND. */"

# Export EditingSkill Pydantic v2 JSON Schema
skill-schema-gen:
    v2/.venv/bin/python -m v2.skills_compiler.skill_schema --out v2/skills_compiler/editing_skill.schema.json

# Run v2 Phase 1 Deconstructor, Phase 2, Phase 3 Skill Director, Phase 4 & Step 0 critic unit tests
test-v2:
    v2/.venv/bin/python -m unittest v2/tests/test_phase1_deconstructor.py v2/tests/test_phase2.py v2/tests/test_phase3_skill_director.py v2/tests/test_phase4.py v2/tests/test_phase4_visual_critic.py v2/tests/test_style_system.py -v
    cd v2 && npm test && npm run typecheck

# Compile a YouTube editing tutorial or local MP4 into a verified EditingSkill
deconstruct url out_dir="v2/skills":
    v2/.venv/bin/python -m v2.skills_compiler.deconstructor --mode skill --url "{{url}}" --out-dir "{{out_dir}}"

# Compile a YouTube video-creation style tutorial into a verified VideoStyleProfile
deconstruct-style url out_dir="v2/styles":
    v2/.venv/bin/python -m v2.skills_compiler.deconstructor --mode style --url "{{url}}" --out-dir "{{out_dir}}"

# Run full autonomous v2 video pipeline
render-v2 topic="rclone" out="v2/out/rclone_v2.mp4" fps="60" concurrency="2" style="auto":
    v2/.venv/bin/python v2/pipeline/run_v2.py --topic "{{topic}}" --out "{{out}}" --fps {{fps}} --concurrency {{concurrency}} --style "{{style}}"

# Render autonomously from any GitHub URL or local repository
render-repo repo out="" fps="60" concurrency="2" style="auto":
    v2/.venv/bin/python v2/pipeline/run_v2.py --repo "{{repo}}" {{ if out != "" { "--out " + out } else { "" } }} --fps {{fps}} --concurrency {{concurrency}} --style "{{style}}"

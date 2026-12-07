# Agent roster (vendored)

Source: https://github.com/msitarzewski/agency-agents
Pinned commit: `dca2ec4dfad654e7e0b355786aa79566ecdeb7d1`
License: MIT (see the upstream repository)

These are role definitions, not runtimes. Where the harness has a matching
subagent type (e.g. Data Engineer, RAG Pipeline Engineer, Privacy Engineer) it is
invoked directly. Where it does not (e.g. Senior Project Manager, Experiment
Tracker, Reality Checker), a general subagent is given the file path and told to
follow it. The orchestrator (main session) remains accountable for every gate.

## Roster mapped to phases

| Phase | Agent file | Purpose |
|---|---|---|
| 0 | `project-manager-senior.md` | Scope to phased tasks with acceptance criteria |
| 0 | `engineering-software-architect.md` | Component boundaries, tradeoffs |
| 0, 3 | `project-management-experiment-tracker.md` | Experiment log schema, ablations |
| 1 | `engineering-data-engineer.md` | PDF ingestion, OCR, metadata |
| 1 | `engineering-privacy-engineer.md` | PII detection/redaction |
| 2 | `engineering-rag-pipeline-engineer.md` | Chunking, hybrid retrieval, rerank |
| 2 | `engineering-search-relevance-engineer.md` | Retrieval metrics, tuning |
| 2 | `engineering-ai-engineer.md` | LLM integration, translation, cost |
| 2 | `engineering-prompt-engineer.md` | Grounded prompts, citation/refusal |
| 2 | `engineering-i18n-engineer.md` | Tamil/Hindi script + tokenization |
| 2 | `specialized-cultural-intelligence-strategist.md` | Register, terminology |
| 3 | `specialized-model-qa.md` | Eval framework, question set review |
| 3 | `testing-test-automation-engineer.md` | CI regression gate |
| 4 | `engineering-backend-architect.md` | FastAPI service |
| 4 | `engineering-frontend-developer.md` | UI |
| 4 | `engineering-data-visualization-engineer.md` | Metrics dashboard |
| 5 | `security-appsec-engineer.md` | AppSec review |
| 5 | `security-ai-generated-code-auditor.md` | AI-code / injection review |
| 5 | `testing-api-tester.md` | Endpoint/integration tests |
| 5 | `testing-performance-benchmarker.md` | Latency/throughput |
| 6 | `engineering-devops-automator.md` | Docker, CI/CD |
| 6 | `engineering-sre.md` | Logging, alerts, SLOs |
| 6 | `engineering-git-workflow-master.md` | Branching, commits |
| 6 | `engineering-technical-writer.md` | README, setup |
| 6 | `testing-reality-checker.md` | Evidence certification |
| 6 | `resume-tailor.md` | Resume bullet from verified runs only |

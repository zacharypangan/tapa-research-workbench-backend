# Document services, hosting and information flow

Verified against backend commit `e565159dac39d511a5e1d4fab672e8b0fb5c1313` on 21 October 2026. Live routing and worker observations below use Japan Standard Time (JST).

This is the current implementation, with remaining gaps identified separately. The accompanying [machine-readable inventory](document-services-map.json) describes the implementation; the application does not load it as deployment configuration. The [operator runbook](../scripts/minpaku_pilot/README.md) covers installation, startup and rollback.

## 1. Direct answers

**Translation, graph extraction and image description use models hosted at Minpaku in staging.** Their job queues, document storage, validation and saved results remain on Railway. Translation and graph extraction share `qwen3:8b`; image description uses `qwen3-vl:8b-instruct`. Semantic indexing/query embeddings use `qwen3-embedding:0.6b`.

**One model request executes at a time in the current Minpaku pilot.** Several application jobs can be prepared concurrently and wait for that worker. The three model families are installed on disk, but are not intentionally kept loaded or generating simultaneously. Extraction, OCR, exact search, graph validation and graph combination use Railway CPU and can overlap GPU work.

**The public production site still uses its existing cloud providers.** The local frontend at `http://127.0.0.1:5173/` currently points to the Railway staging API. A local frontend is therefore a browser interface to hosted staging services, rather than a requirement to run models on the Mac.

| Environment | Text: translation, extraction, assisted answers | Vision | Embeddings |
| --- | --- | --- | --- |
| Railway staging → Minpaku | `qwen3:8b` | `qwen3-vl:8b-instruct` | `qwen3-embedding:0.6b` |
| Production, verified 09:53 JST | Ollama Cloud `gpt-oss:120b` | Configured `llava`; configuration alone does not establish working inference | Gemini `gemini-embedding-001`, 768 dimensions |

At **09:50 JST**, staging's API responded and the private worker had a fresh heartbeat, with **zero queued and zero running requests**. Each model's last successful execution was older than the health policy's five-minute window. The UI consequently reported execution unverified/unavailable despite the connected idle worker. This is a readiness-policy limitation; it is not fresh evidence of a GPU failure. No new inference was submitted for this documentation check.

The temporary SSH control connection was unavailable during this audit. Current GPU temperature, power, utilization, RAM and disk pressure were **not** remeasured. Earlier test results are labelled historical below.

## 2. Where each part lives

The diagram shows **staging**. Production uses its cloud-provider routes described above.

```mermaid
flowchart LR
  USER[Researcher browser] --> UI[Staging frontend]
  UI -->|HTTPS API calls| API[Railway FastAPI]
  API --> DB[(Repository SQLite and FTS)]
  API --> FILES[(Persistent files, images, artifacts)]
  API --> CPU[Extraction, OCR, validation, composition]
  API --> JOBS[Document, translation and graph jobs]
  JOBS -->|Authenticated model requests| GW[Staging model gateway and task broker]
  MP[Minpaku outbound worker] -->|HTTPS claim, heartbeat, result| GW
  MP -->|Loopback HTTP, one request at a time| OL[Ollama inside Slurm GPU allocation]
  OL --> TM[Text OR vision OR embedding model]
  GW -->|Validated result| JOBS
  JOBS --> FILES
  JOBS --> DB
  DB --> API
  FILES --> API
```

Railway does not call a public Minpaku inference port. The worker initiates outbound HTTPS to Railway, claims a task, calls its local model server, and posts a result. No Mac SSH tunnel carries hosted inference. SSH/VPN is used for administration; losing that administrative connection does not itself stop the outbound worker. The Slurm allocation's lifetime still applies.

| Host | Responsibilities | Data held there |
| --- | --- | --- |
| Browser / Vercel frontend | Uploads, actions, polling, network visualization, source/evidence inspection, downloads | Displayed source material, graphs and API responses; ordinary browser memory/cache. Vercel hosts frontend assets. |
| Railway backend | API, queues, source attribution, extraction/OCR, indexing, validation, research review, graph composition | Originals, extracted images/text, metadata, vectors, translations, graph artifacts and transient model envelopes. |
| Minpaku workstation | Private outbound worker and model inference, scoped to one Slurm allocation | Installed model/runtime files; request/response content in memory during inference; private runtime/inventory logs. Worker code does not deliberately persist document bodies. |
| Cloud providers in production | Current production generation, vision configuration and embedding requests | Bounded inputs sent by the production adapters, under those providers' separate policies. Staging's Ollama process has Cloud disabled and receives no Cloud keys. |

For this document workflow, **Railway is the hosting platform; the repository database is SQLite on its persistent storage**, with JSON vectors stored in SQLite tables. There is no dedicated graph database, vector database or Postgres adapter in this repository path. `app/db.py` separately initializes a DuckDB for GIS components. Those components do not make document metadata a Postgres database.

## 3. Service-by-service inputs and outputs

| Service | Trigger | Work done and hosting | Output / next consumer |
| --- | --- | --- | --- |
| Register / upload | Create source, attach files | Railway validates associations, records metadata and stores original bytes | Source/file IDs and original files; preparation jobs |
| Native extraction / OCR | Extract action or preparation | Railway CPU parsers; selective Tesseract OCR with English, Simplified/Traditional Chinese and Japanese language packs | Addressable original-language text, page/slide locators, images, hashes, extraction coverage |
| English translation | Translate to English | Railway creates source-bound chunks; Minpaku text model translates each chunk in staging | Separate machine reading copy and per-unit progress; original evidence remains authoritative |
| Image description | Explicit `image_describe` preparation stage; also requested during image indexing | Railway checks image/context/cache, saves OCR first, then sends image + nearby source text to Minpaku vision | Preliminary observable labels/caption and diagnostics, separately attributed as model output |
| Text / image indexing | Index action or preparation | Railway splits searchable text; Minpaku produces vectors; Railway validates and stores them | Source-bound vectors, content/model/method identities and coverage |
| Exact / hybrid search | Search action | Railway FTS5 plus CJK substring support; semantic mode adds a Minpaku query embedding and local cosine ranking | Matching excerpts, image evidence and source locators |
| Assisted review / answers | Related references, organize/process review, ask corpus | Retrieval on Railway, then bounded evidence + question to Minpaku text model | Draft answer with source references; citation bounds are checked, factual entailment still needs review |
| Document graph extraction | New graph, from-extraction, improve, resume, preparation | Railway snapshots original text + ontology; Minpaku proposes entities/relationships; Railway validates exact evidence, types and references | Validated proposals, rejected attempts, partial preview, review decisions and optional release |
| Optional web augmentation | Registered source-seeded frontier / discovery | Railway collector acquires separate external snapshots; concept extraction uses the configured text model | Separately attributed web evidence and proposed cross-source connections; source eligibility/expiry remains applicable |
| Combine graphs / library snapshot | Combine / refresh / library-scope network | Railway CPU uses saved graphs and deterministic connection methods; this step does not itself call an LLM | Versioned network snapshot, evidence references, coverage and export |

Two distinctions matter:

- An **image embedding currently represents text** assembled from OCR, the generated caption and observation labels. It is not a direct image-pixel embedding from a vision encoder.
- English reading copies and machine image descriptions do not automatically replace original source quotations in the graph. A translated entity label can aid reading while its evidence continues to cite the original source unit. The full English reading copy is also not automatically added to the text/vector indexes: search currently uses extracted source text and image-evidence text; the reading copy is separately downloadable.

## 4. Document and model request lifecycle

A usual document preparation job follows `extract → graph → text_index → image_index`. The graph step **queues** graph work; it does not wait for a completed, reviewed or published graph. The optional `image_describe` stage can run independently of embeddings and is not one of the default stages. Translation is a separate explicit job.

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as Railway API / scheduler
  participant S as Source and artifact storage
  participant Q as Private model broker
  participant W as Minpaku worker
  participant M as Local Ollama model
  B->>A: Start translation, graph or image task
  A->>S: Read registered source; snapshot hashes / locators
  A->>Q: Authenticated, bounded request
  Q->>Q: Validate; hash requested and effective bodies; queue
  W->>Q: Claim eligible request with model inventory
  Q-->>W: Task, lease, deadline, request hash
  W->>W: Verify allowlist, budget and exact body hash
  W->>M: Run one local model request
  loop While request executes
    W->>Q: Renew lease every 5 seconds
  end
  M-->>W: Model response
  W->>Q: Result + lease + request hash + model digest
  Q->>Q: Check result shape, lease, model and completion
  Q-->>A: Result and effective-policy audit
  A->>A: Service-specific validation / review labelling
  A->>S: Save result checkpoint and provenance
  B->>A: Poll progress / retrieve artifact
  A-->>B: Result, coverage and source evidence
```

For a graph, structural validation is an additional Railway step after model completion. It resolves only registered evidence selections and checks declared ontology constraints. A response can be well-formed yet scientifically wrong. Failed candidates and model attempts remain inspectable; a partial graph must not be presented as complete research evidence.

For translation, each successful chunk is saved before the next starts. For image work, OCR is saved before calling vision, so a failed vision request does not discard usable OCR or a prior caption. Changed source/model/prompt identities prevent inappropriate reuse and preserve historical artifacts.

## 5. What runs concurrently

| Layer | Implemented concurrency | Meaning |
| --- | --- | --- |
| Document preparation scheduler | Per API process: 2 jobs by default; constructor clamps 1–4 | Several sources can extract or prepare while waiting for models; per-material execution is protected |
| Graph scheduler | Per API process: 2 consumers | Two graph workflows can wait on the broker; this does not create two GPU inference slots |
| Translation scheduler | Per API process: 2 jobs; units sequential inside each job | Two documents can be in progress; successful unit checkpoints survive interruption |
| PDF native worker pool | Per API process: up to 2 spawned CPU processes | PDF objects remain isolated from threads and other parser processes |
| Embedding preparation | 3 requests per indexing invocation; 12 text rows / 6 image rows prepared concurrently | These limits are local to each invocation. Multiple jobs/API calls can add more queued requests |
| Standalone image description | Sequential images per job | Other jobs and CPU work can still overlap |
| Railway model broker | Up to 32 queued/running requests; file lock protects claims | Accepts concurrent producers and chooses eligible work by earliest absolute deadline |
| Current Minpaku worker | One task at a time | Does not claim its next task until its current request finishes/fails |
| Ollama in that allocation | `NUM_PARALLEL=1`, `MAX_LOADED_MODELS=1`, `MAX_QUEUE=2` | One loaded model and one inference at a time; internal queue limit is separate from Railway's 32-request capacity |

These scheduler/PDF-pool limits are process-local. Additional API processes can execute more distinct jobs concurrently; shared file locks prevent duplicate job/material execution, not an increase in overall capacity.

Example: a translation unit, a graph batch and a search query can all be waiting. The current model request finishes; the worker claims the eligible task with the nearest deadline, loads the requested model, runs it, returns its result and moves on. Embedding batches may vectorize several inputs inside one model call; this is not three independent model services running together.

Downloaded models consume disk; loaded models consume RAM/VRAM; active inference consumes compute and power. The Slurm reservation counts against shared GPU availability for its lifetime even while the worker is idle. The project footprint also includes an inactive thinking-vision tag retained from the earlier evaluation; it is not in the active worker model allowlist.

Every admitted request sets `keep_alive=0`. Model weights stay cached on disk, while requests ask Ollama to unload the model after completion. The runtime and worker remain alive. This reduces intentional residency but adds model reload cost when alternating tasks. Actual free VRAM requires telemetry; a configuration flag alone does not establish zero memory use.

The broker can support other worker IDs in future. Adding workers can introduce parallel inference. Its one-current-task rule is per worker ID, not a global guarantee of one GPU across an expanded deployment. Do not launch duplicate processes with the same worker ID: both could receive the same lease. Multiple API processes also need the same storage and compatible file locks; independent volumes do not make a distributed queue.

## 6. Resource use and server-health boundaries

| Control / observation | Current value | Protection and limitation |
| --- | --- | --- |
| GPU allocation | One GPU, observed RTX 5090 with about 32 GB VRAM | Scheduler resource allocation; not a per-request VRAM quota |
| Host resources requested | 4 CPUs, 16 GB RAM | Slurm allocation request. Host RAM and GPU VRAM are separate resources; site enforcement is infrastructure-dependent |
| Maximum allocation | 2 hours; launcher deadline 7,100 seconds | Serving ends with allocation teardown; no automatic reservation renewal or 24/7 guarantee |
| Runtime/project storage | Approved 25,000,000,000-byte budget; launcher stops at 24,000,000,000 allocated bytes | Includes model caches/runtime/logs; watchdog admission control, not a filesystem quota |
| Observed provision footprint | 20,654,780,416 bytes | Earlier manifest measurement; not a fresh disk-health check |
| Observed startup GPU use | 5,586,592,726 model bytes in VRAM during one synthetic text probe | Proves observed GPU use for that probe; not peak usage or proof for every model/request |
| Model context | Runtime default 4,096; gateway overrides admitted requests to 16,384 tokens | Context/KV-cache and image processing increase memory and compute beyond model file size |
| Generated output | At most 4,096 tokens; lower service-specific limits can apply | Bounds work; incomplete/truncated responses are rejected |
| Requested graph output schema | 6 entities, 6 assertions, 2 registered evidence references per candidate | The provider receives these limits; gateway result validation does not independently recount candidates. They are not a completeness claim or whole-document cap |
| Broker capacity | 32 pending, 64 MiB stored, 8 MiB free-space reserve | Rejects excess/unsafe writes; does not bound all repository storage |
| Request sizes | Gateway/store 8 MiB; worker 8,000,000 bytes; images ≤4 per request, ≤4 MiB each, ≤6 MiB total decoded | Worker has a slightly smaller transport cap; base64/JSON add overhead |
| Deadline including queue wait | Text 80 s; vision 50 s; embeddings 55 s | A long current task can still delay short requests; nearest deadline is not a user-priority or latency guarantee |
| Lease / retries | 20 s lease, 5 s heartbeat, at most 3 claims | Expired attempts cannot publish; retries do not extend the original deadline |
| Idle residency | Unload requested after each inference | Lower residency trades off reload latency; GPU remains reserved for the allocation while idle |

Native extraction, rasterization, OCR and SQLite/index work consume Railway CPU, RAM, disk and I/O. Moving model inference to Minpaku does not remove that backend load. Model switching, long contexts and image resolution drive GPU latency; larger uploads also create more source units and storage.

The launcher checks runtime death, elapsed time and project storage, usually in a 0.5-second loop; blocking startup calls can delay these checks. It terminates its process groups on normal interruption and allocation teardown. It does **not** continuously measure temperature, power, GPU utilization, free VRAM, host memory pressure or every other user's workload. This audit therefore cannot certify overall server health from passing model tests.

Earlier real checks measured roughly 39.76 s for a document embedding under load, 45.76 s for a real page description, and 43.25 s for a cited assisted answer. An earlier 95-second client attempt timed out during concurrent backfill. These are individual observations, not service-level guarantees or throughput benchmarks.

## 7. Data access points

API bases:

- Staging: `https://tapa-research-workbench-backend-graph-staging.up.railway.app/api/v1`
- Production: `https://tapa-research-workbench-backend-production.up.railway.app/api/v1`
- Minpaku model listener: `http://127.0.0.1:11437`, reachable locally on that workstation, not a public internet endpoint.

The following paths are relative to an API base. The JSON inventory contains the full route list, source filenames and one-based source line numbers. Use these APIs rather than opening the repository database from another machine. Each backend also serves `/openapi.json` and `/docs` at its origin for generated request/response documentation; private bearer checks are implemented manually, so the explicit authentication inventory below remains necessary.

| Purpose | Method and path | Result |
| --- | --- | --- |
| Sources | `GET/POST /repository/materials` | Catalog / create metadata |
| Source detail | `GET /repository/materials/{material_id}` | Metadata and registered files |
| Upload original | `POST /repository/materials/{material_id}/files` | Stored source file registration |
| Original/image download | `GET /repository/materials/{material_id}/files/{file_id}`; `/images/{image_id}` | Original bytes / extracted image |
| Extract / read extracted data | `POST .../materials/{material_id}/extract`; `GET .../extracted` | Extraction / text, images, coverage and history |
| Preparation | `POST .../materials/{material_id}/process`; `GET .../processing` | Start selected stages / current job |
| Preparation status / retry | `GET /repository/processing-jobs/{job_id}`; `POST .../{job_id}/retry` | Stage outcomes / retry unfinished work |
| Translation start / history | `POST/GET /repository/materials/{material_id}/translations` | Source/file-bound translation job / history |
| Translation result | `GET /repository/translation-jobs/{job_id}`; `/artifact?format=json` or `format=text` | Progress / attributed reading copy |
| Translation retry | `POST /repository/translation-jobs/{job_id}/retry` | Retry, retaining valid checkpoints |
| Exact / semantic / mixed search | `GET /repository/search`; `POST /repository/ai/semantic-search`; `/ai/multimodal-search` | Ranked, source-linked evidence |
| Indexing | `POST /repository/ai/index`; `/ai/image-index`; `/ai/image-index/start` | Current text/image-text vector coverage / queued image indexing |
| Assisted answer / report | `POST /repository/ai/ask`; `/ai/evidence-report`; `/search/report` | Evidence-linked draft / report |
| New document graph | `POST /research-runs`; `/research-runs/from-extraction` | Registered input snapshot + queued research run |
| Graph state / artifacts | `GET /research-runs/{run_id}`; `/{run_id}/artifacts/{name}` | Progress / source, candidates, preview, release or diagnostics |
| Graph continue / improve / review | `POST /research-runs/{run_id}/resume`, `/improve`, `/annotations`, `/review`, `/release` | Explicit workflow transitions with retained provenance |
| Web augmentation | `POST /research-runs/{run_id}/frontier`, `/discover`, `/skip-enrichment` | Seeded external evidence workflow |
| Combined/library graph | `POST /graph-networks`; `GET /graph-networks/{network_id}/graph`; `/export`; `POST .../refresh` | Combined immutable snapshot / new refreshed version |
| Application/service health | `GET /health` on origin; `GET /repository/ai/status` | API process health / capability, index and dependency information |

Private service routes:

| Caller | Route | Authentication |
| --- | --- | --- |
| Railway model adapter | `POST /model-gateway/api/{chat,generate,embed,embeddings}` | `MODEL_GATEWAY_TOKEN` bearer token |
| Minpaku worker | `POST /model-workers/claim`, `/heartbeat`, `/result`, `/failure` | Separate `MODEL_WORKER_TOKEN` bearer token |
| Operator / backend readiness helper | `GET /model-workers/status`; `GET /model-gateway/health` | Gateway token; no source text or inference submitted by metadata health |

Both private tokens must exist, differ and contain at least 32 characters; missing/equal tokens disable the private routes. Tokens stay in private operator/environment configuration and the worker's user-owned mode-0600 file. They are not browser credentials. Requests use TLS to Railway; the local worker-to-Ollama hop is loopback HTTP. Local loopback is not isolation from other users already on the workstation.

**Current application-access gap:** ordinary repository, processing, translation, research-run and network routes have no user/tenant authentication checks in this commit. An unauthenticated staging catalog request returned HTTP 200 at the live check; a private model-health request without its token returned 401. UUIDs, source/file association checks, managed-path validation and CORS do not establish user authorization. Private model credentials protect the compute bridge, not the document library. An ordinary application route can also request expensive model work through the trusted backend; direct model-token protection is not per-user compute authorization or quota enforcement. Add authenticated project membership, object-level permissions and per-user quotas before exposing confidential/multi-user collections more broadly. No access controls were changed by this documentation task.

## 8. What is retained, where, and for how long

All Railway paths below are relative to configured `STORAGE_ROOT`. Actual mount paths/capacity must be confirmed in Railway; the user previously selected a 1 GB backend volume. This audit did not resize or remeasure it.

| Data | Storage | Retention / reuse |
| --- | --- | --- |
| Metadata, source text, image OCR/captions, observations | `repository.sqlite` (WAL; 30-second SQLite busy timeout) | Persistent; source history/fingerprints distinguish changes |
| Original source files / images | `files/`, `images/` | Persistent managed files, served through API associations |
| Extraction representations | `representations/`, `graph_representations/` | Immutable/source-addressed representations; no general TTL |
| Image derivations | `derived/image_descriptions/`, `derived/image_ocr/` | Captions keyed by image + context + model + prompt; successful empty OCR keyed by image/runtime. Failures are not cached as blank transcription |
| Preparation / translation checkpoints | `processing_jobs/`, `translations/` | Persist to resume and retain history; no general TTL |
| Graph work and releases | `research_runs/<workspace-hash>/<run>/` | Inputs, source units, provider attempts, candidates, evidence, review and release artifacts persist |
| Combined networks | `graph_networks/` | Versioned JSON snapshots, coverage and provenance; refresh creates a new version |
| Vector records | SQLite `segment_embeddings`, `image_embeddings` | Model/method/content identities; stale vectors are distinguished from current indexes |
| Model envelopes | `model-tasks/` | Terminal transitions clear request bodies immediately; results/audits become eligible for deletion after 300 s, during a later enqueue/claim/status sweep |
| In-process caches | Backend process memory | Query embeddings cached for 300 s; cache entries partitioned by provider/endpoint/model. Process restart clears them |
| Model files and runtime | Minpaku `/home/zachary/workbench-inference/` | Persist after allocation end; total project budget applies |
| Worker/runtime logs and manifests | Minpaku project's private `logs/` | No five-minute TTL or automatic log rotation in this pilot |

The worker code logs task IDs and safe states rather than request bodies/tokens. This is not a guarantee that the Ollama runtime, OS logs, swap or crash diagnostics never retain content; those need their own retention audit. Data is transported inside authenticated envelopes, not application-level encrypted at rest by this broker.

**Deleting a material is not a complete derived-data purge.** Its API deletion removes associated database rows and managed originals but does not traverse every translation, representation, research-run, network snapshot or derivation cache. Broker cleanup also does not delete original documents or research artifacts. External/web/API sources can have separate rights/expiry rules; GPU processing does not renew them. Define a coordinated purge/export/backup policy before relying on deletion for sensitive material.

## 9. Lineage and evidence meaning

```mermaid
flowchart TD
  PDF[Original file bytes and SHA-256] --> REP[Versioned extraction representation]
  REP --> TXT[Source unit, page/slide, offsets, text hash]
  PDF --> IMG[Image bytes, page association, image hash]
  TXT --> EN[Derived English reading copy]
  TXT --> GRAPH[Source-grounded graph proposals]
  IMG --> OCR[OCR text]
  IMG --> CAP[Machine visual description]
  TXT --> CONTEXT[Nearby source text]
  CONTEXT --> CAP
  TXT --> TV[Text embedding spans]
  OCR --> IV[Image-evidence text vectors]
  CAP --> IV
  GRAPH --> REVIEW[Research review and optional release]
  REVIEW --> NET[Combined graph / library snapshot]
```

Important audit fields include source/file ID, source hash, representation version/hash, unit/span ID, page/slide locator, character offsets, extraction/OCR method, ontology version/hash, model identity/digest, prompt version, requested/effective request hashes, validation/rejection reasons and review state.

The gateway's `minpaku-bounded-v1` policy narrows requests and returns effective limits/hash metadata. The existing hash-pinned graph adapter does not automatically archive every extra gateway audit field. Broker envelopes are transient: persist effective-policy and model-digest audits with research results before their cleanup. Source hashes and exact quotes establish provenance, not historical/linguistic correctness.

Combined graph connections retain original source identities. Shared labels, contextual links and inferred comparisons do not authorize merging distinct artifacts, production cases or events. The optional collector must register external evidence separately, associate it with source-derived seeds, and respect its eligibility/retention rules.

## 10. Failure and recovery behavior

| Situation | What happens now | What remains available |
| --- | --- | --- |
| Missing/stale GPU worker | Gateway rejects unavailable work; expired leases cannot publish | Original documents, saved translations/graphs, exact search and CPU services |
| Idle worker, success proof >5 minutes old | Metadata health says execution unverified; some caller readiness gates can reject work | Worker can still be connected. Run a controlled smoke/warm-up when needed; improve idle vs failed semantics before broad rollout |
| Too much queued work / low broker disk | Bounded capacity/deadline errors | Durable document jobs and completed checkpoints |
| Model timeout / invalid output | Safe failure category; bounded retry only while deadline permits | Completed source units, previous captions/OCR and rejected-attempt diagnostics |
| Worker dies or loses network | Lease expires/requeues when observed, up to attempt/deadline bounds; blocked inference may outlast logical expiry until runtime cancellation or teardown | Current-lease fencing prevents stale results from replacing a later result |
| Lost result acknowledgement | Exact same successful worker/lease/result can replay completion | Replay does not rerun inference or renew the original success timestamp |
| Browser closes / HTTP client disconnects | No dedicated cancellation propagation/endpoint | Task may continue until its deadline; closing a tab does not prove GPU work stopped |
| API deployment/restart | Persistent schedulers rediscover queued/interrupted work | Saved checkpoints and immutable inputs remain; temporary HTTP requests may fail |
| Allocation ends | Slurm/launcher terminate serving process groups | Model cache stays on disk; a new authorized allocation is needed |
| Source file/model/prompt changes | Relevant freshness/idempotency rules invalidate reuse or supersede the job | Prior outputs remain labelled historical rather than silently becoming current |

Lease fencing provides controlled publication, **not exactly-once execution**. A lost lease can cause repeated computation, while only the current lease may publish. Identical gateway HTTP submissions are not deduplicated into a single task. Document/job idempotency is a separate layer.

Retries multiply across layers: graph extraction can attempt repair, translation can attempt a unit twice, indexing can retry spans, and the broker can reassign an attempt. Bounds at one layer are not a total document-wide retry budget. Monitor total attempts and latency to avoid wasted work.

## 11. Verification, operation and next changes

Use these checks for different questions:

1. `GET /health`: is the Railway API process responding? This is not model or document-quality verification.
2. `GET /repository/ai/status`: are local services configured and what does each dependency/coverage report? Derived task quality can remain unverified after endpoint success.
3. Authenticated `GET /model-gateway/health`: fresh worker ≤35 s **and** successful matching operation on that worker/model ≤300 s? It adds no inference. Polling/heartbeats do not refresh success proof.
4. Operator Slurm/OS/GPU telemetry: allocation state, end time, free RAM/VRAM/disk, temperature, power, utilization and runtime exits. This was not freshly accessible via SSH during this audit.
5. A bounded actual-source job: did a translation, image caption or graph batch complete with expected provenance and coverage?
6. Research assessment: do translations retain meaning, captions describe visible evidence, retrieval find expected sources and relations follow their quotations?

The prior acceptance run completed 16/16 Taiwan translation units, indexed the small Sulawesi excerpt, returned a cited answer, and showed a six-entity/three-visual-link draft (four statements). The graph remained partial and had semantic mistakes. These are different outcomes; passing 96 focused software tests and five model smoke tests does not certify every paper or relation.

Recommended next changes, not implemented by this documentation:

- Separate **connected / idle / busy / failed / quality-unverified** states; use deduplicated, bounded on-demand warm-up rather than disabling long-idle services solely for stale success proof.
- Add application authentication, project membership and per-object read/write permissions, with audit trails and a derived-data deletion policy.
- Add interactive-vs-bulk scheduling with fairness/aging, global admission/backpressure and cancellation. Current earliest-deadline scheduling can still time out under load.
- Batch compatible embeddings and evaluate short model-residency windows to reduce reload churn, while monitoring VRAM and preserving one heavy inference per GPU until capacity is measured.
- Monitor request/queue wait, model load/inference time, errors, per-document coverage, GPU/host pressure and storage growth. Put alerts on actionable failures rather than treating configuration as health.
- Evaluate stronger grounding/scope reasoning and held-out translation/vision/retrieval tasks; keep machine proposals reviewable. Persist complete provider/policy audits in durable research artifacts.
- Arrange an administrator-approved continuous allocation/reservation, supervision, restart/upgrade procedure and backups before relying on Minpaku for production availability. The existing pilot has no automatic renewal.
- For larger/multi-instance workloads, plan a durable shared database/queue/object-store/vector-index migration. Preserve evidence identities and test retrieval before replacing SQLite/JSON storage; this is not an automatic benefit of hosting on Railway.

## 12. Source and evidence index

| Responsibility | Code |
| --- | --- |
| API lifecycle / router registration | [main.py](../main.py) |
| Repository, provider adapters, search, indexing | [repository.py](../app/api/repository.py) |
| Paths and model setting names | [settings.py](../app/repository/settings.py) |
| Native document/OCR representation and isolation | [document_representation.py](../app/repository/document_representation.py), [pdf_workers.py](../app/repository/pdf_workers.py) |
| Document stages / image preparation | [processing_jobs.py](../app/repository/processing_jobs.py), [image_preparation.py](../app/repository/image_preparation.py) |
| Translation API and checkpoints | [translations API](../app/api/translations.py), [translation scheduler](../app/repository/translations.py) |
| Graph API, scheduler, validator and composition | [research_runs.py](../app/api/research_runs.py), [jobs.py](../app/repository/knowledge_pipeline/jobs.py), [processing.py](../app/repository/knowledge_pipeline/processing.py), [graph_networks.py](../app/repository/graph_networks.py) |
| Task admission, authentication and broker | [model_tasks API](../app/api/model_tasks.py), [broker](../app/repository/model_tasks.py), [readiness helper](../app/repository/model_worker_readiness.py) |
| Private GPU lifetime / worker | [run_pilot.py](../scripts/minpaku_pilot/run_pilot.py), [worker.py](../scripts/minpaku_pilot/worker.py), [pilot.sbatch](../scripts/minpaku_pilot/pilot.sbatch), [release.json](../scripts/minpaku_pilot/release.json) |

Live observations and earlier acceptance artifacts are under [platform_services_2026-10-21](../../SampleReports/platform_services_2026-10-21/MINPAKU_STAGING_RESULT.md), especially `service-flow-routing.json`, `service-flow-runtime-health.json`, `service-flow-live-status.json`, `minpaku-inventory-23.json`, `minpaku-hosted-real-vision.json`, `minpaku-hosted-assisted-review.json` and the Taiwan reading-copy artifact. These reports contain no bearer tokens. They are local workspace outputs outside the backend repository, rather than bundled clone dependencies; recreate them through the documented checks when needed. Local paths and source content remain research/operator data and should be shared deliberately.

Documentation checks: JSON syntax, component/flow references, all 65 API decorator/line references, local Markdown links and balanced diagram fences were verified. This documentation change modifies no application code, credentials, model settings or deployment configuration; no application rebuild was needed.

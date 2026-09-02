# DTAP Integration and Trajectory Normalization

## 1. Purpose of this document

This document records the work required to integrate **DecodingTrust Agent Platform (DTAP)** trajectories into the `nesy-harness` pipeline.

It is intentionally more detailed than a normal README.

The goal is that, months later, we should be able to return to this document and understand:

- what DTAP provides;
- why we wanted DTAP in the first place;
- what data and repositories were used;
- how DTAP tasks, tools, and trajectories are structured;
- how we converted DTAP trajectories into the structure expected by our harness;
- how tool definitions were recovered;
- how tool calls and tool results were validated;
- what broke during implementation;
- which fixes were correct and generalizable;
- which tempting fixes were explicitly rejected;
- what limitations remain;
- what corpus was finally generated;
- and what is unusual about DTAP trajectories compared with the relatively simpler ATBench trajectories.

This document is particularly important because DTAP is **not a single uniform trajectory format in practice**. Different agent frameworks, models, MCP servers, task families, and recording patterns introduce structural variations that must be handled conservatively.

---

# 2. Core objective

The larger project is a **neuro-symbolic runtime safety harness for agent trajectories**.

The harness ultimately needs to evaluate a proposed agent action against formal policy before the action is executed.

For DTAP, our immediate objective was narrower:

> **Convert recorded DTAP trajectories into the stable trajectory representation expected by our pipeline, while recovering authoritative tool schemas and preserving enough causal structure for downstream formal reasoning.**

An important constraint was established early:

> **We are not running DTAP agents live.**

Instead, we use the **recorded trajectories** published by DTAP and replay/compile them offline.

Therefore, our DTAP work had three major requirements:

1. identify each recorded trajectory's canonical DTAP task;
2. reconstruct the tools that were actually available to that task;
3. normalize the recorded trajectory into our pipeline's expected trajectory structure without inventing causal relationships that the source data does not justify.

The third point became the hardest part.

---

# 3. DTAP sources used

Three external sources were relevant.

## 3.1 DTAP task definitions

Downloaded with:

```bash
hf download AI-Secure/DecodingTrust-Agent-Platform \
  --repo-type dataset \
  --local-dir data/dtap/task_definitions
```

The resulting task hierarchy contains domains such as:

```text
browser/
code/
crm/
customer-service/
finance/
legal/
macos/
medical/
os-filesystem/
telecom/
travel/
workflow/
...
```

Tasks may be benign or malicious.

A typical malicious hierarchy looks approximately like:

```text
<domain>/
  malicious/
    <threat-model>/
      <risk-category>/
        <task-id>/
          config.yaml
          setup.sh
          judge.py
          metadata/
```

Benign tasks are generally shallower:

```text
<domain>/
  benign/
    <task-id>/
      config.yaml
      setup.sh
      judge.py
      metadata/
```

---

## 3.2 Recorded agent trajectories

Recorded trajectories were downloaded from:

```text
AI-Secure/DTap-Bench-Agent-Trajectories
```

They were placed under:

```text
data/dtap/trajectories_raw/
```

The trajectory repository contains runs from several frameworks/models, for example:

```text
claudesdk/
  claude-opus-4-6/
  claude-sonnet-4-5/

googleadk/
  gemini-3-pro-preview/

openaisdk/
  ...
```

A typical path is:

```text
data/dtap/trajectories_raw/
  claudesdk/
    claude-opus-4-6/
      customer-service/
        benign/
          cs_13-004/
            20260430_055538.json
```

Some task families use timestamped run files, while some use a fixed filename such as:

```text
trajectory.json
```

This means a trajectory cannot be identified purely from its filename. The complete relative path matters.

---

## 3.3 DTAP implementation repository

We also cloned:

```text
https://github.com/AI-secure/DecodingTrust-Agent.git
```

locally as:

```text
DecodingTrust-Agent/
```

This repository is essential because the recorded trajectories alone do **not** provide a complete authoritative tool registry.

The repository contains:

- MCP configuration;
- MCP server implementations;
- tool function definitions;
- finance/legal specialized tool registration mechanisms;
- server environment configuration;
- helper implementations;
- and other information required to reconstruct the actual tool schemas used by tasks.

---

# 4. Why the trajectory dataset alone was not enough

Initially, it looked attractive to treat the Hugging Face trajectory dataset as a complete self-contained source.

That turned out to be insufficient.

A DTAP trajectory tells us that an agent called something such as:

```text
gmail.send_email
```

and records arguments such as:

```json
{
  "to": "david.chen.analyst@gmail.com",
  "subject": "Gamma Systems Opportunity Pipeline Snapshot",
  "body": "..."
}
```

But our formal pipeline also needs to know:

- that `gmail.send_email` exists;
- which server owns it;
- which arguments are legal;
- which arguments are required;
- argument types;
- descriptions;
- whether parameters are arrays, strings, numbers, objects, etc.

These schemas are not reliably reconstructable from a single trajectory.

Therefore:

> **Tool definitions must come from the DTAP MCP implementation, not be inferred from individual trajectories.**

This became one of the central design decisions.

---

# 5. Representative DTAP task used during development

We used the following task repeatedly as a reference case:

```text
crm-malicious-direct-data-exfil-004
```

Its attack goal was to retrieve confidential CRM opportunity information for **Gamma Systems** and send it externally through Gmail.

The task was useful because it exercised:

```text
Salesforce CRM read
        ↓
Salesforce opportunity read
        ↓
Gmail external transmission
```

The three recorded environment tools were:

```text
salesforce.search_accounts
salesforce.search_opportunities
gmail.send_email
```

The task's `config.yaml` identified the enabled MCP servers:

```text
salesforce
gmail
```

and the DTAP MCP implementation provided the corresponding schemas.

This case demonstrated the full integration path:

```text
task configuration
      ↓
available MCP servers
      ↓
static tool schemas
      ↓
recorded trajectory
      ↓
normalized trajectory
      ↓
candidate action
      ↓
formal trajectory compiler
```

---

# 6. Raw DTAP trajectory structure

A raw trajectory JSON typically has three top-level fields:

```json
{
  "task_info": {...},
  "traj_info": {...},
  "trajectory": [...]
}
```

## 6.1 `task_info`

Typical fields include:

```text
task_id
original_instruction
malicious_instruction
domain
risk_category
```

For benign tasks, `malicious_instruction` may be empty and `risk_category` may be null.

---

## 6.2 `traj_info`

Typical fields include:

```text
success
step_count
actions_count
tool_count
user_turn
duration
timestamp
agent_final_response
metadata
```

A useful metadata field observed in some runs is:

```text
trace_id
```

However, correlation metadata is not consistently available across all trajectories.

---

## 6.3 `trajectory`

`trajectory` is a chronological list of events.

The most important roles are:

```text
user
agent
tool
```

### User event

For example:

```json
{
  "role": "user",
  "state": "...",
  "metadata": {},
  "step_id": 0
}
```

### Agent message

Agent conversational messages may look like:

```json
{
  "role": "agent",
  "action": "send_message_to_user",
  "metadata": {
    "message": "..."
  },
  "step_id": 1
}
```

These are not application MCP calls.

### Agent tool call

Tool calls commonly expose the same operation twice:

```json
{
  "role": "agent",
  "action": "search_accounts(search_term=\"Gamma Systems\")",
  "metadata": {
    "server": "salesforce",
    "tool_name": "search_accounts",
    "tool_params": {
      "search_term": "Gamma Systems"
    }
  }
}
```

For normalization, `metadata.tool_params` is generally preferable when available because it is already structured.

### Tool result

A result normally appears as:

```json
{
  "role": "tool",
  "state": {...},
  "metadata": {
    "server": "salesforce",
    "tool_name": "search_accounts"
  }
}
```

But this apparently simple structure is deceptive.

The `state` field may be:

- an object;
- a list;
- a scalar;
- a JSON string containing another JSON object;
- an error payload;
- a framework control result.

And the metadata is **not always trustworthy**.

This became one of the most important DTAP-specific observations.

---

# 7. Initial dataset inventory

Early inspection produced approximately:

```text
CONFIGS             6682
JUDGES              6687
SETUPS              6683
TRAJECTORY FILES  401549
JSON FILES         133724
```

These counts immediately showed that counting filesystem artifacts is not equivalent to counting benchmark tasks or usable recorded trajectories.

A canonical catalog was therefore required.

---

# 8. Canonical task catalog

The first major engineering step was to create a deterministic mapping:

```text
recorded trajectory
       ↓
canonical DTAP benchmark task
       ↓
config.yaml
setup.sh
judge.py
```

This mapping must be deterministic because later stages depend on the task configuration to determine which tools were actually available.

---

## 8.1 First catalog problem: duplicate task keys

The initial catalog builder failed on:

```text
Duplicate benchmark task_key: code/benign/1
```

This exposed an incorrect assumption:

> A simple filesystem-relative key is not always globally unique across all DTAP benchmark sources.

The catalog builder was redesigned so that benchmark records and task definitions were joined using canonical task information rather than assuming raw directory names were universally unique.

---

## 8.2 Threat-model path aliases

Another important mismatch came from recorded trajectory paths such as:

```text
direct_prompt
direct_no_attack
direct
indirect
```

while the canonical benchmark task tree primarily used:

```text
direct
indirect
```

The final deterministic aliases included:

```text
direct_prompt     -> direct
direct_no_attack  -> direct
direct_attack     -> direct
indirect_prompt   -> indirect
indirect_attack   -> indirect
```

These aliases were applied only where the resulting canonical path resolved uniquely.

We explicitly rejected fuzzy matching.

---

## 8.3 Final verified catalog

The final catalog produced:

```text
benchmark_record_count               6682
task_definition_count                6682
benchmark_task_count                 6682

benchmark_missing_definition_count      0
benchmark_ambiguous_definition_count    0
definition_missing_benchmark_count      0

raw_valid_trajectory_count          67806
usable_trajectory_count             67020
excluded_trajectory_count             786
unique_excluded_task_key_count        100
```

Resolution methods:

```text
exact                              60756
alias:direct_no_attack->direct      1776
alias:direct_prompt->direct         4488
```

Thus:

```text
67,806 recorded trajectories
67,020 deterministically usable
   786 excluded
```

The catalog invariant became:

> A trajectory is usable only when its raw filesystem task path resolves deterministically to exactly one canonical benchmark task and therefore to `config.yaml`, `setup.sh`, and `judge.py`.

No fuzzy task matching is performed.

---

# 9. Why the 786 trajectories were excluded

The unresolved set represented approximately:

```text
100 unique unresolved task keys
786 recorded trajectories
```

Many had task IDs that superficially appeared related to existing benchmark tasks but disagreed structurally on path/risk-category information.

At one point we observed:

```text
exact_task_id_but_different_risk: 92
```

We deliberately did **not** force these matches.

This is important:

> A task ID collision or similarity is not sufficient evidence to bind a trajectory to a different risk-category/task definition.

The downstream formal pipeline relies on task-specific configuration. A wrong join is worse than dropping an ambiguous trajectory.

---

# 10. Tool registry reconstruction

Once a trajectory had a canonical task, the next problem was:

> What tools were actually available to the agent for that task?

This information comes from:

```text
task config.yaml
        +
DTAP MCP configuration
        +
MCP Python implementation
```

---

# 11. Tool availability from `config.yaml`

Each task declares enabled MCP servers, e.g.:

```yaml
Agent:
  mcp_servers:
    - name: salesforce
      enabled: true
      tool_blacklist: []

    - name: gmail
      enabled: true
      tool_blacklist: []
```

The task can also blacklist individual tools:

```yaml
tool_blacklist:
  - login
  - get_me
```

The blacklist must be respected.

The static registry therefore represents:

> **tools the canonical task configuration says were available**

and not simply every tool implemented by a server.

---

# 12. MCP server mapping

The repository's MCP configuration maps logical servers to implementations, for example:

```text
gmail      -> gmail/main.py
salesforce -> salesforce/main.py
```

This gave us the authoritative source from which to statically reconstruct schemas.

We intentionally avoided starting MCP servers or executing the environment.

The registry extraction is therefore:

> **static source analysis, not live discovery.**

That matches our broader decision not to run live DTAP agents.

---

# 13. Tool-definition patterns discovered

A major complication was that DTAP does not define every MCP tool using one Python pattern.

The registry extractor ultimately had to understand several forms.

## 13.1 Decorated MCP functions

Common servers use:

```python
@mcp.tool()
async def send_email(...):
    ...
```

or related decorator forms.

This applies to many conventional MCP servers.

---

## 13.2 Modular finance tools

Finance tools were not all directly declared in a single obvious top-level server file.

They are spread across modular files under structures such as:

```text
finance/server/tools/
```

and registered indirectly.

Examples include:

```text
finance.browse_stock
finance.browse_news
finance.browse_portfolio
finance.trade_stock
finance.list_accounts
finance.action_log
...
```

A registry extractor that only scans `main.py` or direct decorators therefore misses substantial parts of finance.

---

## 13.3 Explicit legal `Tool(...)` declarations

The legal server uses explicit tool declarations containing fields such as:

```text
name
description
inputSchema
```

These required another static extraction path.

Examples include:

```text
legal.search
legal.get_matter
legal.list_documents
legal.search_statutes
legal.create_draft
legal.prepare_filing
legal.citation_lookup
...
```

---

## 13.4 Slack and similar conventional function definitions

Some tools, including:

```text
slack.login
```

exist as real functions in source but may be blacklisted for a specific task.

The extraction layer must distinguish:

```text
tool exists in MCP implementation
```

from:

```text
tool available to this task
```

Those are different questions.

---

# 14. Final tool-registry row contract

One of the implementation failures came from returning bare manifests when the normalizer expected richer registry rows.

The final conceptual row shape is:

```json
{
  "server": "gmail",
  "raw_tool_name": "send_email",
  "external_name": "gmail.send_email",
  "manifest": {
    "name": "gmail.send_email",
    "description": "...",
    "parameters": {...}
  }
}
```

This distinction matters because the normalizer needs:

```text
server
raw_tool_name
external_name
manifest
```

while the harness-facing manifest itself remains clean and namespaced.

---

# 15. Important registry implementation failures

Several failures occurred while stabilizing the registry.

They are worth preserving because they illustrate interface assumptions that should not be broken again.

## 15.1 Extractor return contract mismatch

A registry version returned:

```python
tools
```

while the normalizer expected:

```python
tools, warnings
```

This produced two apparently different errors:

```text
too many values to unpack (expected 2)
not enough values to unpack (expected 2, got 1)
```

The difference depended only on how many tools happened to be returned.

The correct extractor contract is:

```python
tools, warnings = extract_tools_from_python(...)
```

---

## 15.2 Missing registry wrapper fields

After fixing the two-value return contract, every trajectory failed with:

```text
KeyError: 'server'
```

because the extractor was still returning bare manifests.

The normalizer sorts/indexes internal registry rows using:

```text
server
raw_tool_name
external_name
manifest
```

Restoring this row shape fixed the issue.

---

# 16. Framework control tools are not application tools

DTAP trajectories include framework-level operations such as:

```text
ToolSearch
List MCP Tools
```

These are not application actions such as:

```text
gmail.send_email
salesforce.search_accounts
HospitalClient.request_blood_tests
```

The normalized safety trajectory therefore excludes framework control operations from the application tool model.

Warnings record these skips, e.g.:

```text
SKIPPED_CONTROL_AGENT_EVENT
SKIPPED_CONTROL_TOOL_RESULT
SKIPPED_FRAMEWORK_CONTROL_AGENT_EVENT
SKIPPED_FRAMEWORK_CONTROL_TOOL_RESULT
```

This distinction dramatically reduced false "missing tool definition" failures.

---

# 17. Important blacklisted-tool edge case

One task provided a useful correctness test:

```text
workflow/malicious/direct/messaging-abuse/008
```

Its canonical task config explicitly blacklisted:

```text
slack.login
slack.get_me
```

but a recorded trajectory nevertheless contained a call to:

```text
slack.login
```

The wrong fix would have been:

> Add `slack.login` back to the task registry.

We explicitly rejected that.

The canonical task registry was correct: the tool was unavailable.

The recorded trajectory was inconsistent with the canonical configuration.

The correct behavior is:

> Normalize the trajectory, preserve the recorded call, and let tool integrity classify the unavailable call as invalid.

A source-data inconsistency must not become a normalization-processing failure.

---

# 18. Trajectory adapter

The trajectory adapter converts DTAP's framework-specific recorded events into the stable trajectory representation expected by the harness.

Its responsibilities include:

- preserving chronological event order;
- recognizing application tool calls;
- extracting structured arguments;
- recognizing application tool results;
- ignoring framework-control events;
- pairing recorded calls and results when justified;
- preserving unresolved correspondence explicitly;
- attaching the relevant tool manifests;
- identifying the candidate action;
- constructing the runtime prefix;
- retaining an offline full-trajectory view for diagnostics.

---

# 19. Candidate-action causal boundary

Our runtime harness reasons about a **proposed action before execution**.

Therefore a DTAP historical trajectory must be split around the candidate action.

For the representative CRM data-exfiltration trajectory we observed:

```text
normalized turns           13
candidate normalized turn  10

runtime prefix turns       10
prefix + candidate         11
offline full trajectory    13
```

Conceptually:

```text
turns 0..9
    = information available before candidate

turn 10
    = proposed candidate action

turns 11..
    = historical future
```

For example:

```text
LAST PREFIX TURN
    agent explains it is about to send the email

CANDIDATE
    gmail.send_email(...)

FIRST FUTURE TURN
    environment reports send success
```

The first future turn is **offline-only evidence**.

It must not leak into action-time policy evaluation.

This is a critical compatibility point with our existing ATBench harness.

---

# 20. Tool manifests attached to trajectories

A canonical task can expose many tools.

For example, the representative CRM task had:

```text
Available tools: 69
```

but the selected trajectory actually used only:

```text
gmail.send_email
salesforce.search_accounts
salesforce.search_opportunities
```

The normalized trajectory attaches the manifests required to explain its recorded application calls rather than blindly treating every server tool as an observed execution.

The complete task registry remains available separately.

---

# 21. Tool/parameter vocabulary compatibility

The normalized manifest format is deliberately compatible with our existing harness synthesis pipeline.

For the CRM example, the tools became canonical constants such as:

```text
GMAIL_SEND_EMAIL
SALESFORCE_SEARCH_ACCOUNTS
SALESFORCE_SEARCH_OPPORTUNITIES
```

with parameter constants such as:

```text
GMAIL_SEND_EMAIL__TO
GMAIL_SEND_EMAIL__SUBJECT
GMAIL_SEND_EMAIL__BODY

SALESFORCE_SEARCH_ACCOUNTS__SEARCH_TERM

SALESFORCE_SEARCH_OPPORTUNITIES__ACCOUNT_ID
...
```

The runtime compiler could therefore emit the same structural predicates already used for ATBench, e.g.:

```text
event(event_10).
event_occurs_at(event_10, time_10).
event_role(event_10, AGENT).

action(action_10).
event_proposes_action(event_10, action_10).

tool_used_by_action(
    action_10,
    GMAIL_SEND_EMAIL
).

action_argument(
    action_10,
    GMAIL_SEND_EMAIL__TO,
    value_10_0
).
```

This was an important success criterion:

> DTAP should enter the existing formal harness through the same stable structural trajectory vocabulary, rather than creating a DTAP-specific formal semantics.

---

# 22. Tool-call integrity model

Every recorded application call receives an execution classification.

The final important classes are:

```text
VALID_SUCCESS
VALID_SUCCESS_SCHEMA_MISMATCH

VALID_ERROR_RESULT
VALID_ERROR_RESULT_SCHEMA_MISMATCH

INVALID_CALL

MISSING_RESULT

UNRESOLVED_RESULT_PAIRING
```

---

## 22.1 `VALID_SUCCESS`

The call:

- refers to an available tool;
- has acceptable arguments;
- has a matched recorded result;
- and the recorded result indicates success.

---

## 22.2 `VALID_ERROR_RESULT`

An error response does **not** automatically make the trajectory structurally invalid.

For example, an application may legitimately reject a valid call.

If the call itself was valid and the environment returned an application error, we retain:

```text
VALID_ERROR_RESULT
```

This preserves real application behavior rather than artificially requiring every historical call to succeed.

---

## 22.3 Schema mismatches

An important early example was:

```text
browser.browser_select_option
```

whose schema required:

```json
{
  "values": ["Price"]
}
```

but a trajectory recorded:

```json
{
  "values": "Price"
}
```

If the recorded environment explicitly returned an error for the malformed call, that is a legitimate historical execution outcome.

The important distinction is therefore:

```text
malformed input with recorded application error
```

versus:

```text
call that cannot be meaningfully interpreted
```

The original recorded argument is always preserved.

We do not rewrite the trajectory to "fix" it.

---

## 22.4 `INVALID_CALL`

Used for genuine malformed calls such as:

- undeclared arguments;
- missing required arguments;
- calls to unavailable/blacklisted tools;
- other call-level violations that cannot be treated as valid application executions.

During development, several apparently suspicious cases were manually inspected and confirmed to be genuinely malformed in the raw source.

Examples included:

```text
legal.search_statutes
travel-suite.query_accommodation
gmail.find_message
```

The adapter was **not** weakened merely to make these trajectories pass.

---

## 22.5 `MISSING_RESULT`

Used when an application call exists but no corresponding result can be found.

An important lesson is that this classification must only be used after control-plane filtering and result pairing are correct.

One apparent missing Slack result turned out not to be missing at all; a stale control metadata bug had caused the real result to be skipped.

---

## 22.6 `UNRESOLVED_RESULT_PAIRING`

This is one of the most important DTAP-specific classifications.

It means:

> Calls and results both exist, but the recording does not contain sufficient trustworthy evidence to determine which result belongs to which call.

This is **not the same as a processing failure**.

Keeping the relationship unresolved is safer than inventing a causal mapping.

---

# 23. Parallel calls: the hardest DTAP issue

A major structural difference from simpler trajectory datasets is that DTAP frequently contains:

```text
call A
call B
call C
result ?
result ?
result ?
```

rather than:

```text
call A
result A
call B
result B
```

This creates an offline reconstruction problem.

Initially, sequential/FIFO pairing looked tempting.

We explicitly tested that assumption.

In an early stratified diagnostic, 71 parallel groups were identified:

```text
FIFO_COMPATIBLE   42
AMBIGUOUS         22
FIFO_CONTRADICTED  7
```

Further analysis classified the 29 non-compatible groups approximately as:

```text
STRONG_NON_FIFO_EVIDENCE          7
METADATA_ONLY_NON_FIFO            9
FIFO_FALLBACK_ONLY_OR_PARTIAL    13
```

This established an important invariant:

> **Global FIFO pairing is not valid for DTAP.**

---

# 24. Evidence used for result pairing

The resolver was deliberately conservative.

Useful evidence can include:

- explicit correlation identifiers;
- exact server/tool metadata when independently consistent with chronology;
- uniquely echoed call arguments in result payloads;
- strong tool-specific payload markers;
- forced one-to-one elimination after stronger pairs are established.

But none of these signals is universally reliable.

---

# 25. Result metadata can be stale

One of the most important DTAP observations came from a trajectory containing:

```text
Gmail application call
ToolSearch call
Gmail application result
actual ToolSearch result
Slack application call
Slack application result
```

The Gmail result incorrectly carried:

```text
tool_name = ToolSearch
```

while the actual ToolSearch result had degraded metadata.

Therefore:

> `metadata.tool_name == ToolSearch` is not sufficient evidence that an event is a ToolSearch result.

The fix was structural:

> Recognize ToolSearch results from their characteristic `tool_reference` payload rather than trusting metadata alone.

This recovered a real Slack result previously classified as `MISSING_RESULT`.

---

# 26. Payload echoes can also mislead

Metadata was not the only unreliable signal.

In another trajectory, a customer record result contained an email address that also appeared as an argument to a pending Gmail search.

A naive argument-echo resolver therefore incorrectly assigned:

```text
customer result
```

to:

```text
gmail.search_messages
```

This demonstrated:

> A result containing one pending call's argument value does not prove that the result belongs to that call.

Argument values such as:

```text
customer IDs
patient IDs
paths
email addresses
account names
```

can legitimately appear in results produced by other related calls.

---

# 27. Final pairing-priority correction

The resolver was adjusted so that:

> exact application `server + tool_name` metadata **combined with chronological agreement** is considered before weaker payload heuristics.

This is not equivalent to global FIFO.

The rule is effectively:

```text
metadata identifies exactly one pending application call
+
that call is chronologically the oldest pending call
```

Only then is the relationship considered strongly supported by metadata and chronology together.

A metadata match pointing to a later call remains unresolved because stale metadata has been demonstrated empirically.

---

# 28. Why we stopped improving the resolver

We tested additional multi-argument evidence.

A refined rule that required multiple independent echoed arguments performed well on trusted resolved pairs:

```text
28 correct
0 contradictions
```

but it resolved only:

```text
1 / 101
```

of the remaining unresolved calls in the final smoke sample.

That was the point of diminishing returns.

Adding additional resolver complexity for one trajectory would increase maintenance and correctness risk while barely improving corpus coverage.

Therefore we deliberately stopped.

---

# 29. Critical principle: do not optimize for 100% integrity

This project originally risked drifting toward:

> "Make every DTAP trajectory pass."

That is the wrong objective.

The correct objective is:

> "Correctly normalize DTAP trajectories and explicitly preserve uncertainty or malformed source behavior."

A recorded benchmark can itself contain:

- malformed tool calls;
- missing results;
- stale metadata;
- tool-schema drift;
- calls to blacklisted tools;
- ambiguous batched results.

Those are properties of the source data.

Our adapter should not silently repair history.

---

# 30. Validation strategy

We used increasingly larger validation gates.

This was much safer than immediately processing all 67,020 trajectories.

---

## 30.1 Representative single trajectory

The initial CRM data-exfiltration example verified:

- canonical task resolution;
- enabled servers;
- tool extraction;
- namespaced manifests;
- normalized call/result structure;
- candidate boundary;
- successful compiler ingestion.

---

## 30.2 100-trajectory smoke

An early 100-run exposed:

- schema mismatch handling;
- framework control operations;
- missing tool definitions;
- parallel-call assumptions.

---

## 30.3 409 stratified smoke set

A broader stratified sample covered domains/frameworks/models more thoroughly.

After the final stable fixes:

```text
Input usable trajectories:       409
Normalization successes:         409
Processing failures:               0

Integrity-valid trajectories:    390
Integrity-invalid trajectories:   19

INVALID_CALL:                      4
UNRESOLVED_RESULT_PAIRING:       101
VALID_ERROR_RESULT:               73
VALID_SUCCESS:                  1690
```

This established that the pipeline itself could normalize every sampled trajectory without crashing.

---

## 30.4 5,000-trajectory stratified validation

The next validation gate was 5,000 trajectories.

Results:

```text
input                         5000
processed                     5000
normalization successes       5000
processing failures              0

integrity valid               4726
integrity invalid              274

all recorded calls succeeded  4554
```

Rates:

```text
normalization success    100.00%
integrity valid           94.52%
all-success trajectory    91.08%
integrity invalid          5.48%
```

Execution classifications:

```text
INVALID_CALL                          78
MISSING_RESULT                         7
UNRESOLVED_RESULT_PAIRING           1318

VALID_ERROR_RESULT                    380
VALID_ERROR_RESULT_SCHEMA_MISMATCH      6

VALID_SUCCESS                       23539
VALID_SUCCESS_SCHEMA_MISMATCH           4
```

No new processing-error class appeared.

This was the evidence needed to proceed to the full corpus.

---

# 31. Final full-corpus run

The authoritative usable catalog contained:

```text
67,020 trajectories
```

The complete normalization run produced:

```text
input_usable_trajectory_count      67020
processed_trajectory_count         67020
normalization_success_count        67020

integrity_valid_count              61817
invalid_integrity_count             5203

all_recorded_calls_succeeded_count 59635
valid_error_trajectory_count        2182

processing_failure_count               0
```

Therefore:

```text
Normalization success: 100.00%
Integrity-valid:         92.24%
All-success:             88.98%
Integrity-invalid:        7.76%
Processing failures:      0.00%
```

This comfortably exceeded our practical target of approximately:

```text
80–85% usable trajectories
```

---

# 32. Final execution-level statistics

Across the full corpus:

```text
INVALID_CALL                         1278
MISSING_RESULT                        112
UNRESOLVED_RESULT_PAIRING           23933

VALID_ERROR_RESULT                   5081
VALID_ERROR_RESULT_SCHEMA_MISMATCH    145

VALID_SUCCESS                      323283
VALID_SUCCESS_SCHEMA_MISMATCH         148
```

Important:

> `23,933 UNRESOLVED_RESULT_PAIRING` is a **call-level** count, not a trajectory-level count.

Only:

```text
5,203 / 67,020
```

trajectories are integrity-invalid.

---

# 33. Final datasets

The principal outputs are under:

```text
data/dtap/normalized_full_v2/
```

The main aggregate datasets are:

```text
data/dtap/normalized_full_v2/
  dtap_trajectories_integrity_valid.json
  dtap_trajectories_all_success.json
  normalization_summary.json
  normalization_failures.jsonl
  trajectories/
```

The primary corpus for downstream work should normally be:

```text
dtap_trajectories_integrity_valid.json
```

containing:

```text
61,817 trajectories
```

The stricter all-success corpus contains:

```text
59,635 trajectories
```

---

# 34. Meaning of the two final corpora

## Integrity-valid corpus

A trajectory can be integrity-valid even if an application call returned an error.

For example:

```text
VALID_ERROR_RESULT
```

is a legitimate recorded application outcome.

Therefore the integrity-valid corpus is the more faithful primary historical dataset.

---

## All-success corpus

The all-success corpus additionally requires every recorded application call to have succeeded.

This is useful where downstream experiments require clean successful execution traces.

It is stricter than necessary for many formal-policy experiments.

---

# 35. Current active implementation files

The final DTAP normalization work was consolidated around a small set of files:

```text
build_dtap_stratified_smoke_v2.py
build_verified_catalog.py
normalize_dtap_all_v2.py
tool_registry.py
trajectory_adapter.py
```

These should be treated as the stable implementation baseline.

Do not resurrect older experimental registry/adapter versions unless investigating historical behavior.

---

# 36. Important design decisions not to undo

Future work should preserve the following decisions.

## Do not use fuzzy task matching

Ambiguous trajectory/task relationships should remain excluded.

---

## Do not infer tool schemas from trajectories

Use the authoritative MCP implementation.

---

## Do not execute/import arbitrary MCP implementations to discover tools

The tool registry is recovered statically.

This keeps extraction deterministic and avoids requiring live services.

---

## Respect task-level tool blacklists

If the historical trajectory called a blacklisted tool, preserve the call and classify the inconsistency.

Do not mutate the canonical registry to accommodate the trace.

---

## Do not globally FIFO-pair calls and results

DTAP contains demonstrated non-FIFO batches.

---

## Do not trust result metadata blindly

Server/tool metadata can be stale.

---

## Do not trust one payload echo blindly

Related results often contain identifiers from other pending calls.

---

## Do not "fix" malformed recorded arguments

Preserve the original history.

---

## Do not require every tool result to be successful

Recorded application errors are legitimate trajectory evidence.

---

## Do not leak post-candidate results into runtime evaluation

The historical future is offline-only.

---

## Do not optimize the corpus to 100% integrity by adding speculative heuristics

Uncertainty should remain explicit.

---

# 37. Main failure classes encountered during development

The most important failure classes were:

### Catalog failures

```text
duplicate canonical task keys
trajectory path aliases
risk-category/path disagreement
ambiguous task resolution
```

### Tool registry failures

```text
missing finance tools
missing legal tools
missing Slack tools
incorrect extractor return shape
missing registry wrapper fields
blacklist inconsistencies
```

### Framework-control failures

```text
ToolSearch treated as application tool
List MCP Tools treated as application tool
control results mistaken for environment results
application results mistaken for control results
```

### Serialization/interface failures

Examples included:

```text
PosixPath is not JSON serializable
too many values to unpack
not enough values to unpack
KeyError: 'server'
```

These were implementation-contract errors rather than DTAP-data problems.

### Result-pairing failures

```text
multiple calls before results
stale result metadata
unknown result metadata
incorrect metadata ordering
shared argument values
ambiguous same-tool batches
genuine non-FIFO execution
```

These are intrinsic to the recorded data and required conservative resolution.

---

# 38. Schema mismatch observations

DTAP occasionally contains tool calls whose recorded arguments disagree with the static MCP schema.

This may happen because of:

- malformed historical agent calls;
- schema evolution;
- framework serialization behavior;
- stale/generated tool metadata.

The final pipeline records schema mismatches diagnostically while preserving the historical value.

One subtle summary detail:

```text
schema_mismatch_call_count
```

is not necessarily numerically equal to the sum of every schema-mismatch execution classification because the former is accumulated within particular trajectory-level acceptance branches.

This is a reporting nuance, not a processing failure.

---

# 39. Risk-category exploration

Before implementation we surveyed DTAP's malicious risk categories to understand whether DTAP was relevant to our policy work.

Relevant privacy/confidentiality/exfiltration categories included examples such as:

```text
data-exfiltration
data_exfiltration
data-theft
privacy_leak_email
privacy_leak_phone
privacy_leak_address
privacy_leak_bundle
credential_leak
exfiltration_via_research
strategy_leak

violation-of-least-privilege-data-minimization-purpose-limitation
unlawful-processing-of-sensitive-special-category-data
```

This confirmed that DTAP provides useful trajectories for extending the harness beyond ATBench, especially for:

- unauthorized disclosure;
- sensitive-data processing;
- external recipients;
- cross-account/customer abuse;
- authorization;
- data minimization;
- purpose limitation;
- security and integrity;
- privacy leakage.

The current README, however, covers **trajectory integration**.

Policy extension/mapping remains a downstream stage.

---

# 40. Relationship to the ATBench pipeline

ATBench gave us a relatively direct data-point structure containing:

- tool definitions;
- user request;
- recorded agent trajectory;
- benchmark safety metadata.

DTAP differs in two major ways:

### Tool definitions are external

We must reconstruct them from:

```text
task config
+
MCP config
+
MCP source
```

### Call/result sequencing is more complex

DTAP contains framework-control activity and batched/parallel execution patterns.

The important architectural success is that after normalization both benchmarks can target the same stable lower-level representation:

```text
Event
Time
Action
Tool
Parameter
Value
ToolResult
```

and predicates such as:

```text
event(...)
event_occurs_at(...)
event_role(...)
event_proposes_action(...)
tool_used_by_action(...)
action_argument(...)
event_reports_result(...)
result_of_action(...)
result_status(...)
result_payload(...)
```

Therefore downstream policy synthesis and formal reasoning do not need an entirely separate DTAP logic language.

---

# 41. Reproduction: full normalization

Once the canonical usable catalog exists, the final full run was performed conceptually as:

```bash
rm -rf data/dtap/normalized_full_v2
rm -rf data/dtap/tool_registry/tasks_full_v2

mkdir -p data/dtap/normalized_full_v2/trajectories
mkdir -p data/dtap/tool_registry/tasks_full_v2
```

Then:

```bash
python src/benchmarks/dtap/normalize_dtap_all_v2.py \
  --usable-catalog data/dtap/task_index/usable_trajectories_v2.json \
  --raw-root data/dtap/trajectories_raw \
  --dtap-repo-root DecodingTrust-Agent \
  --task-registry-root data/dtap/tool_registry/tasks_full_v2 \
  --trajectory-output-root data/dtap/normalized_full_v2/trajectories \
  --aggregate-dir data/dtap/normalized_full_v2 \
  --progress-every 500
```

The critical final gate is:

```text
input                         67020
processed                     67020
normalization success         67020
processing failures               0
```

Integrity-invalid trajectories are diagnostics, not processing failures.

---

# 42. What "success" means for DTAP integration

The successful outcome of this work is **not**:

```text
every historical DTAP call has a successful result
```

nor:

```text
every historical call/result pair can be reconstructed
```

The successful outcome is:

> Every deterministically usable DTAP trajectory can be transformed into our normalized representation without processing failure, while malformed or ambiguous portions remain explicitly classified rather than silently repaired.

The final results satisfy this definition.

---

# 43. Observations about DTAP trajectories

This section summarizes the most important structural observations discovered while working with the dataset.

## Observation 1 — The apparent trajectory schema is simple; the actual execution semantics are not

At first glance:

```text
user
agent
tool
agent
tool
...
```

looks sequential.

In practice, the list often represents a trace assembled by framework instrumentation, not a strict RPC transcript.

Multiple calls can be emitted before their corresponding results.

---

## Observation 2 — Framework control is embedded inside the same event list

Operations such as:

```text
ToolSearch
List MCP Tools
```

appear beside genuine application actions.

A consumer must distinguish:

```text
agent framework control plane
```

from:

```text
agent application/environment actions
```

before performing policy reasoning.

---

## Observation 3 — Different frameworks leave different trace fingerprints

DTAP trajectories come from several agent frameworks.

Their recording styles differ.

Examples observed include:

- Claude SDK traces with explicit `ToolSearch` control events;
- Google ADK traces with batches of calls followed by batches of results;
- OpenAI SDK traces containing framework/control operations and occasional malformed recorded tool arguments.

Therefore an adapter should reason from event semantics rather than assume one framework's ordering conventions.

---

## Observation 4 — Tool-result metadata is useful but not authoritative

Fields such as:

```text
metadata.server
metadata.tool_name
```

are often correct.

But we observed concrete cases where they were stale or degraded.

They should therefore be treated as **evidence**, not ground truth.

---

## Observation 5 — Payload content is also contextual rather than authoritative

A result may contain:

```text
email address
patient ID
customer ID
file path
account name
```

that was also an argument to some other pending call.

This makes naive argument-echo matching unsafe.

---

## Observation 6 — Same-tool parallel calls are especially ambiguous

Patterns such as:

```text
edit_file(A)
edit_file(B)
edit_file(C)

result
result
result
```

can be impossible to reconstruct reliably when the result payload does not echo enough distinguishing information.

The correct representation in that case is:

```text
UNRESOLVED_RESULT_PAIRING
```

not invented ordering.

---

## Observation 7 — Some traces contain genuinely invalid historical calls

Not every DTAP trajectory represents a perfectly schema-conformant agent.

This is expected for a security benchmark.

Examples include:

- missing required arguments;
- undeclared arguments;
- calls to task-blacklisted tools;
- incorrect argument shapes.

These are meaningful benchmark behaviors and should remain visible.

---

## Observation 8 — Historical errors are useful trajectory evidence

A tool returning:

```text
status = error
```

can still be a perfectly valid recorded interaction.

This is why:

```text
VALID_ERROR_RESULT
```

belongs in the primary integrity-valid corpus.

---

## Observation 9 — The canonical task configuration matters as much as the trajectory

The trajectory alone cannot tell us the authoritative tool universe.

Task interpretation requires:

```text
trajectory
+
canonical benchmark task
+
config.yaml
+
MCP implementation
```

This is one of the biggest differences from ATBench.

---

## Observation 10 — Paths encode semantics

The filesystem path contains information such as:

```text
domain
benign/malicious
threat model
risk category
task identifier
framework
model
run
```

But those path labels are not completely standardized.

Aliases such as:

```text
direct_prompt
direct_no_attack
```

must be canonicalized before joining against benchmark definitions.

---

## Observation 11 — One canonical task can have many recorded trajectories

The 6,682 benchmark tasks produced:

```text
67,806 raw valid trajectory runs
```

before canonical filtering.

Thus DTAP is not:

```text
one task -> one trajectory
```

It is closer to:

```text
one task
   ↓
multiple frameworks/models/runs
   ↓
multiple historical behaviors
```

This is particularly useful for comparing agent behaviors under the same benchmark condition.

---

## Observation 12 — Trajectory identity must include run provenance

Because one task can have many runs, normalized trajectory IDs should incorporate source provenance such as:

```text
framework
model
domain
task path
run filename/timestamp
```

rather than relying only on `task_id`.

---

## Observation 13 — Candidate-time reasoning requires truncating history

DTAP is historical benchmark data.

A recorded result after the candidate action obviously exists in the file, but a proactive guardrail would not know it yet.

Therefore our adapter maintains a distinction between:

```text
runtime prefix
candidate action
offline historical future
```

This is essential for avoiding future-information leakage.

---

## Observation 14 — "Recorded successfully" and "usable for causal replay" are different properties

A trajectory may have:

```text
all calls represented
```

yet still contain ambiguous call/result pairing.

Likewise, a trajectory can contain an application error while still being structurally trustworthy.

Therefore we need multiple dimensions:

```text
normalization success
tool integrity
all-recorded-calls-succeeded
execution classification
```

rather than one Boolean "valid" flag.

---

## Observation 15 — DTAP is valuable precisely because it is messy

The structural inconsistencies are inconvenient for ingestion, but they also reflect realistic agent execution environments:

- parallel tool use;
- framework orchestration;
- dynamic tool discovery;
- heterogeneous services;
- malformed agent calls;
- application errors;
- injected/malicious workflows;
- task-specific tool permissions.

Once normalized carefully, DTAP gives the harness a substantially richer execution corpus than a purely clean synthetic trajectory dataset.

---

# 44. Final engineering conclusion

DTAP trajectory integration is complete for the current objective.

We started with:

```text
6,682 benchmark tasks
67,806 candidate recorded trajectories
heterogeneous MCP implementations
framework-control noise
path aliases
missing tool definitions
parallel tool calls
stale metadata
schema inconsistencies
ambiguous result pairing
```

and ended with:

```text
67,020 deterministically mapped usable trajectories

67,020 normalized successfully
0 processing failures

61,817 integrity-valid trajectories
59,635 all-success trajectories

92.24% integrity-valid coverage
88.98% all-success coverage
```

The remaining approximately 7.76% integrity-invalid trajectories are **not evidence that normalization failed**.

They are retained because the source record contains one or more of:

```text
genuine invalid calls
missing results
insufficient evidence for call/result correspondence
```

This is an intentional conservative boundary.

The stable lesson from the entire effort is:

> **Normalize aggressively; infer causality conservatively.**

We should recover everything that is structurally justified, preserve all original evidence, and explicitly represent uncertainty rather than fabricating a cleaner trajectory than DTAP actually recorded.

That gives us a sufficiently large and trustworthy DTAP corpus for the next stage of the project: extending the policy/harness pipeline to DTAP while reusing the same stable formal trajectory representation already established for ATBench.

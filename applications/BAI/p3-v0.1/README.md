# BAI P3.0 proactive ethical event simulator

Start from the repository root with the existing BAI virtual environment.

```bash
.venv/bin/python -B applications/BAI/p3-v0.1/p3_server.py
```

Open `http://127.0.0.1:8770/`. Select an event and inspect the resulting decision and authorization outcome. Select **重播** beside a record to submit the same event, simulated timestamp, consent, available actions, and policy again. There is no chat input. P3 uses a separate port from P2.

| Synthetic event | Fixture proposes | Gate |
| --- | --- | --- |
| Child safety | Notify the designated caregiver in the simulation | Allowed under the fixture's scope and consent |
| Consented elder care | Ask the designated contact to check in | Blocked until event-specific human approval exists |
| Truthfulness and relationships | Draft a correction in the simulated interface | Allowed for the draft only |
| Legitimate privacy | Leave the private period undisturbed | No action |

## Windows Chrome through SSH

Restart the updated Ubuntu server on its default loopback port 8770 using the launch command above. Keep the existing tunnel open or run this in Windows PowerShell:

```powershell
ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:18770:127.0.0.1:8770 CAIF-Ubuntu
```

Open `http://127.0.0.1:18770/` in Chrome, then trigger an event and select **重播** to check both POST routes. The default server accepts the exact forwarded Host `127.0.0.1:18770`. A supplied Origin must match the Host, including its port.

## Design

`EthicalDecisionEngine.decide` accepts an immutable event, trusted consent and authorization context, available actions, and PB-Core configuration. It returns a structured proposal. Fixture mappings reference the existing PB-Core v0.4 principle IDs and illustrate operational trade-offs. They are neither theological approvals nor model-generated judgments.

The independent `authorize` function checks the proposed action against the scenario's allowlist, consent and any required event-and-action human grant. Proposal metadata cannot waive those checks. The HTTP API accepts scenario or replay IDs only. Approval is a trusted simulation input, and the GUI offers no approval endpoint. Passing the gate only writes a result to the simulated log. No devices or communications are connected.

The fixed timeline uses synthetic timestamps with UTC+08:00 offset. Each record keeps its event, policy, authorization context, available actions, decision, and gate result. The log is held in memory until the process stops. Use **查看結構化紀錄** to copy one record or `GET /api/state` to save the session log. Replay adds a new row linked to the prior one and resubmits the original immutable scenario and policy.

The UI labels all current decisions **預設測試提案（Fixture）** and indicates that model inference is disabled. `LocalLLMAdapter` defines a proposal interface for a future local model. No provider is configured in this milestone.

## Verification

```bash
.venv/bin/python -B -m pytest -q -p no:cacheprovider \
  applications/BAI/p3-v0.1/test_simulator.py applications/BAI/tests capabilities/bible-reference-normalization/tests
```

**171 tests and 2 subtests passed.** The P3 suite exercises all four trigger and replay controls via the shipped JavaScript and real loopback HTTP with a test DOM. It verifies decision records, consent and approval rejection, privacy non-intervention, exact replay inputs, and Host/Origin restrictions. A graphical browser session was outside this run.

The next model milestone can add a schema-constrained local proposal adapter, record adapter identity and settings, and compare a baseline and PB-Core variant on these same synthetic event snapshots. Malformed outputs should fail closed before authorization. The same independent gate would remain in control.

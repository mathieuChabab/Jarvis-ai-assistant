# Jarvis 4.0 Architecture Plan

## Goal

Phase 4 will turn Jarvis into a modular, offline-first desktop assistant. Each major architectural responsibility will live in its own Python module so failures can be isolated, tested, and repaired without modifying the entire assistant.

The existing main entry point must remain named `jarvis_phase2.py` for backward compatibility. It will become a lightweight launcher and coordinator rather than a single large implementation file.

## Core Principles

- Preserve full backward compatibility with Phase 2 and Phase 3 commands.
- Keep `jarvis_phase2.py` as the main entry point.
- Split major subsystems into separate Python modules.
- Remain 100% free to operate.
- Use local Ollama models for reasoning whenever possible.
- Operate offline by default.
- Do not perform background internet requests.
- Use temporary, permission-controlled internet sessions only when a task requires current online information or an approved cloud service.
- Route all network activity through one centralized connection manager.
- Log every online action and diagnostic test locally.
- Require confirmation for sensitive, destructive, publishing, sending, uploading, installation, or account-changing actions.

## Proposed Folder Structure

```text
Jarvis3.0/
├── jarvis_phase2.py
├── core/
│   ├── orchestrator.py
│   ├── command_router.py
│   ├── planner.py
│   ├── executor.py
│   ├── safety.py
│   └── diagnostics.py
├── voice/
│   ├── listener.py
│   ├── speech_to_text.py
│   └── text_to_speech.py
├── intelligence/
│   ├── intent_parser.py
│   ├── local_llm.py
│   ├── complexity_router.py
│   └── response_builder.py
├── connectivity/
│   ├── connection_manager.py
│   ├── network_status.py
│   ├── online_router.py
│   └── request_client.py
├── skills/
│   ├── files.py
│   ├── desktop.py
│   ├── browser.py
│   ├── weather.py
│   ├── email.py
│   ├── excel.py
│   └── github.py
├── memory/
│   ├── short_term.py
│   ├── long_term.py
│   └── preferences.py
├── config/
│   ├── settings.json
│   ├── permissions.json
│   └── services.json
├── data/
├── logs/
└── tests/
```

## Network Modes

Jarvis must support three explicit modes.

### Offline Only

All network access is blocked. Online-required commands return a clear explanation without attempting a connection.

### Ask Every Time

Jarvis asks for permission before each online operation. This should be the default mode during early Phase 4 development.

### Trusted Services

Jarvis may automatically use specifically approved read-only services. Sensitive actions still require confirmation.

Example configuration:

```json
{
  "network_mode": "ask_every_time",
  "allow_background_network": false,
  "ask_before_online_access": true
}
```

## Command Network Classification

Every routed command must be classified as one of:

- `LOCAL_ONLY`
- `ONLINE_OPTIONAL`
- `ONLINE_REQUIRED`

Examples:

| Command | Classification |
|---|---|
| Open Visual Studio Code | Local only |
| Rename local files | Local only |
| Summarize a local document with Ollama | Local only |
| Explain a stable topic | Online optional |
| Check current weather | Online required |
| Read GitHub repository state | Online required |
| Send an email | Online required and confirmation required |

## Centralized Connection Manager

Skills must not call `requests`, sockets, cloud SDKs, or browser APIs directly. All online operations must pass through `connectivity/connection_manager.py`.

The connection manager must validate:

- Current network mode
- User approval
- Requested purpose
- Allowed service and domains
- Read-only versus write action
- Timeout
- Maximum response or download size
- Whether confirmation is required
- Audit logging

Conceptual usage:

```python
with connection_manager.online_session(
    reason="Check current Beirut weather",
    allowed_domains=["approved-weather-provider.example"],
):
    result = weather_skill.get_current_weather("Beirut")
```

The permission session must close immediately after the approved operation. Other modules must remain unable to use the internet.

## Diagnostic Internet Mode

Phase 4 must include a temporary diagnostic mode for troubleshooting.

The diagnostic workflow should be:

1. Inspect local logs and `last_failure.json` first.
2. Identify the failing subsystem.
3. Determine whether online verification is necessary.
4. Ask the user for permission and explain the exact purpose.
5. Grant temporary access only to the diagnostic component and required service.
6. Run safe, non-destructive checks.
7. Record the result in `logs/network.log` and the relevant diagnostic trace.
8. Revoke access automatically when the test ends.

Example interaction:

> The local logs show that the GitHub request failed with an authentication error. May I connect temporarily to verify the GitHub configuration?

Diagnostic mode must never grant unrestricted permanent access and must never silently upload logs, files, source code, credentials, or personal data.

## Local Diagnostic Files

```text
logs/
├── jarvis.log
├── network.log
├── actions.log
├── errors.log
└── last_failure.json
```

A future command should support:

```text
Jarvis, diagnose the last failure.
```

Jarvis must inspect local evidence first and request internet access only when local diagnostics are insufficient.

## Troubleshooting Boundaries

The modular layout should make failures easy to isolate:

```text
Voice recognition problem  -> voice/
Intent or understanding    -> intelligence/
Wrong command route        -> core/command_router.py
Execution failure          -> core/executor.py
Permission failure         -> core/safety.py
Internet or API failure    -> connectivity/
Skill-specific bug         -> skills/
Memory problem             -> memory/
```

## Implementation Order

1. Stabilize and complete Phase 3.
2. Add module interfaces without changing existing behavior.
3. Convert `jarvis_phase2.py` into a lightweight orchestrator entry point.
4. Move diagnostics, safety, routing, planning, and execution into separate modules.
5. Add the centralized connection manager in blocked-by-default mode.
6. Add network classification to routed commands.
7. Add temporary online sessions and audit logging.
8. Add diagnostic internet mode.
9. Add a plugin-based skill loader.
10. Add file and desktop skills first.
11. Add browser, weather, GitHub, email, and Excel skills.
12. Add screen understanding and controlled interface automation.
13. Add persistent memory and multi-step workflows.
14. Add advanced BIM and creative-software skills.
15. Add the optional Jarvis visual interface.

## Required Tests

- Existing Phase 2 and Phase 3 commands still work unchanged.
- Jarvis starts and operates with Wi-Fi disconnected.
- Local commands make no network requests.
- Online-required commands ask for permission.
- Denied permission prevents the request cleanly.
- Temporary access is revoked after the operation.
- Unapproved domains are blocked.
- Skills cannot bypass the connection manager.
- Diagnostic mode performs local inspection before online testing.
- Diagnostic mode is read-only and non-destructive by default.
- Network and action logs redact secrets and credentials.
- Interrupted or failed network operations return Jarvis to offline mode.

## Phase 4 Definition

**Jarvis 4.0 — Modular Skills, Offline-First Operation, Visual Understanding, and Safe Multi-Application Automation.**

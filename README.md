# agent-tool

Universal agent definition compiler. Convert abstract `agent.yaml` definitions
into platform-specific formats, manage reusable skills, and drive compound
engineering improvements.

**No npm required.** Pure Python 3.8+, zero mandatory dependencies.

---

## Quick Start

```bash
# Windows
python agent_tool.py init --name my-agent
python agent_tool.py validate my-agent
python agent_tool.py export --format nanoclaw my-agent

# macOS / Linux
python3 agent_tool.py init --name my-agent
```

Optional (recommended): `pip install pyyaml` for YAML support.
Without it, write your definition as `agent.json` instead.

---

## Commands

### `init` — Create a new agent scaffold

```
python agent_tool.py init --name <name> [--template minimal|standard] [dir]
```

Creates:
- `agent.yaml` — manifest (model, capabilities, tags)
- `SOUL.md` — identity and personality
- `RULES.md` — behavioral constraints (standard only)
- `failures.md` — compound engineering log (standard only)
- `skills/`, `tools/`, `memory/`, `knowledge/` directories

```bash
python agent_tool.py init --name my-agent
python agent_tool.py init --name minimal-agent --template minimal ./agents
```

---

### `validate` — Check agent.yaml

```
python agent_tool.py validate [dir]
```

Checks required fields, naming conventions, and compliance rules.

```bash
python agent_tool.py validate ./my-agent
# ✓  my-agent v0.1.0 is valid
```

---

### `export` — Convert to platform-specific format

```
python agent_tool.py export --format FORMAT [dir] [--out FILE]
```

| Format | Output |
|--------|--------|
| `system-prompt` | Generic concatenated system prompt (markdown) |
| `claude-code` | `CLAUDE.md` for Claude Code / Cursor |
| `nanoclaw` | NanoClaw `CLAUDE.md` (WhatsApp/Telegram conventions) |
| `openai` | OpenAI Agents SDK Python file |

```bash
# Print to stdout
python agent_tool.py export --format nanoclaw ./my-agent

# Write directly to file
python agent_tool.py export --format nanoclaw ./my-agent --out CLAUDE.md

# Redirect (Unix/Mac)
python3 agent_tool.py export --format claude-code ./my-agent > CLAUDE.md
```

---

### `info` — Display agent summary

```
python agent_tool.py info [dir]
```

Shows name, version, model, capabilities, skills, tools, and compliance tier.

---

### `improve` — Compound engineering

```
python agent_tool.py improve [dir] [--failures PATH]
```

Reads `failures.md`, analyses each OPEN item, and writes `IMPROVEMENTS.md`
with concrete fix suggestions.

```bash
python agent_tool.py improve ./my-agent
# Written: my-agent/IMPROVEMENTS.md  (3 issue(s) analysed)
```

Pair with a scheduled AI agent for nightly automation:

```bash
# NanoClaw — schedule at 2 AM daily
# Prompt: Read failures.md, implement fixes, mark items RESOLVED
```

---

### `skills` — Manage bundled skills

```
python agent_tool.py skills [--list | --inspect NAME | --install NAME] [dir]
```

Bundled skills:

| Skill | Description |
|-------|-------------|
| `ap-execute` | Execute another agent on the current platform |
| `compound-engineering` | Log failures and drive nightly improvements |

```bash
python agent_tool.py skills --list
python agent_tool.py skills --inspect ap-execute
python agent_tool.py skills --install ap-execute ./my-agent
python agent_tool.py skills --install compound-engineering ./my-agent
```

---

## Agent Definition Format

Minimum required (`agent.yaml`):

```yaml
spec_version: "0.1.0"
name: my-agent          # kebab-case
version: 0.1.0          # semver
description: What this agent does
```

Full example:

```yaml
spec_version: "0.1.0"
name: my-agent
version: 1.0.0
description: A helpful assistant agent

model:
  preferred: claude-3-5-sonnet-20241022
  fallback:
    - gpt-4o
  constraints:
    temperature: 0.7
    max_tokens: 4096

capabilities:
  - Answer questions and have conversations
  - Search the web and fetch content from URLs
  - Run bash commands

tags:
  - assistant

metadata:
  platform: nanoclaw

# Optional compliance section
compliance:
  risk_tier: standard   # low | standard | high | critical
  frameworks:
    - gdpr
```

---

## File Structure

An agent definition directory:

```
my-agent/
├── agent.yaml          # Manifest (required)
├── SOUL.md             # Identity and personality (required)
├── RULES.md            # Behavioral constraints (optional)
├── DUTIES.md           # Segregation of duties (optional)
├── PROMPT.md           # Additional prompt text (optional)
├── failures.md         # Compound engineering log (optional)
├── skills/
│   └── ap-execute/
│       └── SKILL.md
├── tools/
│   └── my-tool.yaml
├── memory/
└── knowledge/
```

---

## Windows Usage

This tool is designed for Windows environments with restricted npm access.

Requirements:
- Python 3.8 or later (available from python.org or Microsoft Store)
- `pip install pyyaml` (optional, recommended)

No Node.js, no npm, no compilation step.

```bat
REM Install Python if needed, then:
pip install pyyaml

REM Initialize and export an agent
python agent_tool.py init --name my-agent
python agent_tool.py export --format nanoclaw my-agent --out CLAUDE.md
```

---

## Repository Layout

```
agent-tool/
├── agent_tool.py       # Single-file CLI — everything is here
├── README.md
└── examples/
    └── hello-agent/    # Minimal example agent definition
        ├── agent.yaml
        └── SOUL.md
```

Agent *definitions* (the actual agents) live in a separate repository.
See the `agent-definitions` repo for examples.

---

## Compound Engineering Integration

The tool supports a self-improving agent loop:

1. When an agent fails, it logs to `failures.md`
2. At 2 AM, a scheduled agent reads `failures.md` and implements fixes
3. Fixed items are marked RESOLVED
4. `python agent_tool.py improve` generates static suggestions without AI

This is implemented via the `compound-engineering` bundled skill.

---

## License

MIT

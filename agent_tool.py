#!/usr/bin/env python3
"""
agent-tool v0.1.0
Universal agent definition compiler.

Convert abstract agent.yaml definitions to platform-specific formats,
support compound engineering improvements, and manage reusable skills.

No npm required. Runs on Python 3.8+ with zero mandatory dependencies.
PyYAML is optional (pip install pyyaml) — falls back to JSON format.

Usage:
    python agent_tool.py init --name <name> [--template minimal|standard] [dir]
    python agent_tool.py validate [dir]
    python agent_tool.py export --format FORMAT [dir] [--out FILE]
    python agent_tool.py info [dir]
    python agent_tool.py improve [dir] [--failures PATH]
    python agent_tool.py skills [--list | --inspect NAME | --install NAME] [dir]

Supported export formats:
    system-prompt   Generic concatenated system prompt (markdown)
    claude-code     CLAUDE.md for Claude Code
    nanoclaw        NanoClaw platform CLAUDE.md (WhatsApp/Telegram conventions)
    openai          OpenAI Agents SDK Python snippet

Compound engineering:
    The 'improve' command reads failures.md and generates IMPROVEMENTS.md
    with suggested fixes. Pair with a scheduled AI agent for nightly automation.

Windows usage:
    python agent_tool.py ...   (use 'python', not 'python3')
    pip install pyyaml         (optional, for YAML support)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

VERSION = "0.1.0"
SPEC_VERSION = "0.1.0"

# ---------------------------------------------------------------------------
# YAML / JSON loading (PyYAML optional)
# ---------------------------------------------------------------------------

def _try_import_yaml():
    try:
        import yaml
        return yaml
    except ImportError:
        return None


def load_data(text: str) -> dict:
    """Parse YAML or JSON text into a dict. Tries YAML first, falls back to JSON."""
    yaml = _try_import_yaml()
    if yaml:
        result = yaml.safe_load(text)
        return result if isinstance(result, dict) else {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise RuntimeError(
            "PyYAML is not installed and the file is not valid JSON.\n"
            "  Option 1: pip install pyyaml\n"
            "  Option 2: rename agent.yaml -> agent.json and use JSON syntax"
        )


def dump_data(data: dict) -> str:
    """Serialize a dict to YAML or JSON depending on availability."""
    yaml = _try_import_yaml()
    if yaml:
        return yaml.dump(data, default_flow_style=False, sort_keys=False, allow_unicode=True)
    return json.dumps(data, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Agent definition loader
# ---------------------------------------------------------------------------

class AgentDefinition:
    """Fully loaded agent definition with all associated files."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.manifest: Dict[str, Any] = {}
        self.soul: str = ""
        self.rules: str = ""
        self.duties: str = ""
        self.prompt: str = ""
        self.failures: str = ""
        self.skills: List[Dict[str, str]] = []
        self.tools: List[Dict[str, Any]] = []
        self._load()

    def _load(self):
        # Find agent definition file (yaml / yml / json)
        for name in ("agent.yaml", "agent.yml", "agent.json"):
            p = self.root / name
            if p.exists():
                self.manifest = load_data(p.read_text(encoding="utf-8"))
                break
        else:
            raise FileNotFoundError(
                f"No agent.yaml (or agent.json) found in: {self.root}\n"
                "Run 'python agent_tool.py init --name <name>' to create one."
            )

        # Load companion markdown files
        for attr, filename in (
            ("soul",     "SOUL.md"),
            ("rules",    "RULES.md"),
            ("duties",   "DUTIES.md"),
            ("prompt",   "PROMPT.md"),
            ("failures", "failures.md"),
        ):
            p = self.root / filename
            if p.exists():
                setattr(self, attr, p.read_text(encoding="utf-8").strip())

        # Load skill definitions from skills/<name>/SKILL.md
        skills_dir = self.root / "skills"
        if skills_dir.is_dir():
            for skill_dir in sorted(skills_dir.iterdir()):
                if skill_dir.is_dir():
                    skill_md = skill_dir / "SKILL.md"
                    if skill_md.exists():
                        self.skills.append({
                            "name": skill_dir.name,
                            "content": skill_md.read_text(encoding="utf-8").strip(),
                        })

        # Load tool definitions from tools/<name>.yaml|json
        tools_dir = self.root / "tools"
        if tools_dir.is_dir():
            for tf in sorted(tools_dir.glob("*.yaml")) + sorted(tools_dir.glob("*.json")):
                try:
                    tool = load_data(tf.read_text(encoding="utf-8"))
                    if isinstance(tool, dict):
                        self.tools.append(tool)
                except Exception:
                    pass  # skip malformed tool files

    # Convenience properties
    @property
    def name(self) -> str:
        return str(self.manifest.get("name", "unnamed-agent"))

    @property
    def version(self) -> str:
        return str(self.manifest.get("version", "0.1.0"))

    @property
    def description(self) -> str:
        return str(self.manifest.get("description", ""))

    @property
    def model_preferred(self) -> str:
        model = self.manifest.get("model", {})
        if isinstance(model, dict):
            return str(model.get("preferred", "claude-3-5-sonnet-20241022"))
        return str(model) if model else "claude-3-5-sonnet-20241022"

    @property
    def model_fallback(self) -> List[str]:
        model = self.manifest.get("model", {})
        if isinstance(model, dict):
            fb = model.get("fallback", [])
            return fb if isinstance(fb, list) else [str(fb)]
        return []

    @property
    def capabilities(self) -> List[str]:
        caps = self.manifest.get("capabilities", [])
        return caps if isinstance(caps, list) else []

    @property
    def tags(self) -> List[str]:
        tags = self.manifest.get("tags", [])
        return tags if isinstance(tags, list) else []

    @property
    def platform(self) -> str:
        meta = self.manifest.get("metadata", {})
        return str(meta.get("platform", "")) if isinstance(meta, dict) else ""


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

REQUIRED_FIELDS = ("name", "version", "description")


def validate(agent: AgentDefinition) -> List[str]:
    """Return list of validation error strings. Empty list = valid."""
    errors: List[str] = []

    for field in REQUIRED_FIELDS:
        if not agent.manifest.get(field):
            errors.append(f"Missing required field: '{field}'")

    name = str(agent.manifest.get("name", ""))
    if name and not re.match(r'^[a-z][a-z0-9-]*$', name):
        errors.append(
            f"'name' must be kebab-case lowercase letters and hyphens (got: {name!r})"
        )

    version = str(agent.manifest.get("version", ""))
    if version and not re.match(r'^\d+\.\d+\.\d+', version):
        errors.append(f"'version' must follow semver X.Y.Z (got: {version!r})")

    if not agent.soul:
        errors.append("Missing SOUL.md — required to define agent identity")

    # Compliance checks (warnings for high/critical risk)
    compliance = agent.manifest.get("compliance", {})
    if isinstance(compliance, dict):
        risk = compliance.get("risk_tier", "")
        if risk in ("high", "critical"):
            sup = compliance.get("supervision", {})
            if isinstance(sup, dict):
                hitl = sup.get("human_in_the_loop", "")
                if hitl not in ("always", "conditional"):
                    errors.append(
                        f"Risk tier '{risk}' requires human_in_the_loop: always|conditional"
                    )
            rec = compliance.get("recordkeeping", {})
            if isinstance(rec, dict) and not rec.get("audit_logging"):
                errors.append(f"Risk tier '{risk}' requires recordkeeping.audit_logging: true")

    return errors


# ---------------------------------------------------------------------------
# Export adapters
# ---------------------------------------------------------------------------

def _heading(text: str, level: int = 2) -> str:
    return "#" * level + " " + text


def export_system_prompt(agent: AgentDefinition) -> str:
    """Generic concatenated system prompt in plain markdown."""
    parts: List[str] = []

    if agent.soul:
        parts.append(agent.soul)

    if agent.rules:
        parts.append("\n\n---\n\n" + agent.rules)

    if agent.duties:
        parts.append("\n\n---\n\n" + agent.duties)

    if agent.skills:
        parts.append("\n\n---\n\n## Skills\n")
        for skill in agent.skills:
            parts.append(f"\n### {skill['name']}\n\n{skill['content']}")

    if agent.tools:
        parts.append("\n\n---\n\n## Tools\n")
        for tool in agent.tools:
            name = tool.get("name", "unnamed")
            desc = tool.get("description", "")
            parts.append(f"\n- **{name}**: {desc}")

    if agent.prompt:
        parts.append("\n\n---\n\n" + agent.prompt)

    return "".join(parts).strip()


def export_claude_code(agent: AgentDefinition) -> str:
    """CLAUDE.md for Claude Code / Cursor / standard markdown agent configs."""
    title = agent.name.replace("-", " ").title()
    lines: List[str] = [f"# {title}", ""]

    if agent.description:
        lines += [agent.description, ""]

    if agent.soul:
        # Strip the leading H1 from SOUL.md if present (avoid double heading)
        soul = re.sub(r'^#\s+\S[^\n]*\n', '', agent.soul).strip()
        if soul:
            lines += [soul, ""]

    if agent.rules:
        lines += [agent.rules, ""]

    if agent.duties:
        lines += [agent.duties, ""]

    if agent.capabilities:
        lines += ["## Capabilities", ""]
        for cap in agent.capabilities:
            lines.append(f"- {cap}")
        lines.append("")

    if agent.skills:
        lines += ["## Skills", ""]
        for skill in agent.skills:
            lines.append(f"### {skill['name']}")
            lines.append("")
            lines.append(skill["content"])
            lines.append("")

    if agent.tools:
        lines += ["## Tools", ""]
        for tool in agent.tools:
            n = tool.get("name", "")
            d = tool.get("description", "")
            lines.append(f"- **{n}**: {d}")
        lines.append("")

    lines += [
        "---",
        f"<!-- Generated by agent-tool v{VERSION} -->",
        f"<!-- {agent.name} v{agent.version} | model: {agent.model_preferred} -->",
    ]

    return "\n".join(lines)


def export_nanoclaw(agent: AgentDefinition) -> str:
    """
    NanoClaw-specific CLAUDE.md.

    Follows NanoClaw platform conventions:
    - WhatsApp/Telegram formatting only (no standard markdown)
    - Messaging and memory patterns for the NanoClaw runtime
    - Compound engineering failure logging integration
    """
    title = agent.name.replace("-", " ").title()
    lines: List[str] = [f"# {title}", ""]

    # Identity / personality from SOUL.md
    if agent.soul:
        soul_body = re.sub(r'^#\s+\S[^\n]*\n', '', agent.soul).strip()
        if soul_body:
            lines += [soul_body, ""]

    # Capabilities
    if agent.capabilities:
        lines += ["## What You Can Do", ""]
        for cap in agent.capabilities:
            lines.append(f"- {cap}")
        lines.append("")

    # Skills
    if agent.skills:
        for skill in agent.skills:
            skill_title = skill["name"].replace("-", " ").title()
            lines += [f"## Skill: {skill_title}", ""]
            lines += [skill["content"], ""]

    # Rules / constraints
    if agent.rules:
        lines += [agent.rules, ""]

    # Duties / SoD
    if agent.duties:
        lines += [agent.duties, ""]

    # Tools
    if agent.tools:
        lines += ["## Available Tools", ""]
        for tool in agent.tools:
            n = tool.get("name", "")
            d = tool.get("description", "")
            lines.append(f"- *{n}*: {d}")
        lines.append("")

    # NanoClaw message formatting — inject only if not already covered by RULES.md
    if "NEVER use markdown" not in agent.rules and "WhatsApp" not in agent.rules:
        lines += [
            "## Message Formatting",
            "",
            "NEVER use markdown. Only use WhatsApp/Telegram formatting:",
            "- *single asterisks* for bold (NEVER **double asterisks**)",
            "- _underscores_ for italic",
            "- • bullet points",
            "- ```triple backticks``` for code",
            "",
            "No ## headings. No [links](url). No **double stars**.",
            "",
        ]

    # Memory conventions
    memory = agent.manifest.get("memory", {})
    if isinstance(memory, dict) and memory:
        lines += ["## Memory", ""]
        for k, v in memory.items():
            lines.append(f"- {k}: {v}")
        lines.append("")
    else:
        lines += [
            "## Memory",
            "",
            "The `conversations/` folder contains searchable history of past conversations.",
            "When you learn something important, write it to a named file in your workspace.",
            "",
        ]

    lines += [
        "---",
        f"<!-- Generated by agent-tool v{VERSION} | nanoclaw format -->",
        f"<!-- {agent.name} v{agent.version} | preferred model: {agent.model_preferred} -->",
    ]

    return "\n".join(lines)


def export_openai(agent: AgentDefinition) -> str:
    """OpenAI Agents SDK Python file."""
    name_var = re.sub(r'[^a-zA-Z0-9]', '_', agent.name)
    name_title = agent.name.replace("-", " ").title()
    system_prompt = export_system_prompt(agent)
    sp_escaped = system_prompt.replace('\\', '\\\\').replace('"""', r'\"\"\"')

    tool_stubs: List[str] = []
    for tool in agent.tools:
        t_name = re.sub(r'[^a-zA-Z0-9]', '_', tool.get("name", "tool"))
        t_desc = tool.get("description", "")
        params = tool.get("parameters", {})
        required = []
        if isinstance(params, dict):
            required = params.get("required", [])
        param_str = ", ".join(str(p) for p in required) if required else ""
        tool_stubs.append(
            f"\n@function_tool\n"
            f"def {t_name}({param_str}) -> str:\n"
            f'    """{t_desc}"""\n'
            f"    raise NotImplementedError\n"
        )

    tools_section = "\n".join(tool_stubs) if tool_stubs else ""
    tool_names = ", ".join(
        re.sub(r'[^a-zA-Z0-9]', '_', t.get("name", "tool"))
        for t in agent.tools
    ) if agent.tools else ""

    return textwrap.dedent(f'''\
        """
        {name_title}
        OpenAI Agents SDK — generated by agent-tool v{VERSION}
        Source: {agent.name} v{agent.version}
        """

        from agents import Agent, Runner, function_tool
        import asyncio

        # ── System prompt ──────────────────────────────────────────────────
        SYSTEM_PROMPT = """\\
        {sp_escaped}
        """

        # ── Tool definitions ───────────────────────────────────────────────
        {tools_section}

        # ── Agent ──────────────────────────────────────────────────────────
        {name_var} = Agent(
            name="{name_title}",
            instructions=SYSTEM_PROMPT,
            model="{agent.model_preferred}",
            tools=[{tool_names}],
        )


        # ── Runner ─────────────────────────────────────────────────────────
        async def run(user_input: str) -> str:
            result = await Runner.run({name_var}, user_input)
            return result.final_output


        if __name__ == "__main__":
            prompt = " ".join(sys.argv[1:]) or "Hello"
            print(asyncio.run(run(prompt)))
    ''')


ADAPTERS: Dict[str, Any] = {
    "system-prompt": export_system_prompt,
    "claude-code":   export_claude_code,
    "nanoclaw":      export_nanoclaw,
    "openai":        export_openai,
}

# ---------------------------------------------------------------------------
# Bundled skills (embedded — no external files required)
# ---------------------------------------------------------------------------

BUNDLED_SKILLS: Dict[str, Dict[str, str]] = {
    "ap-execute": {
        "description": "Execute another agent on the current platform",
        "content": """\
# Skill: Agent Platform Execute (ap-execute)

## Purpose
Delegate tasks to another agent running on the same platform.

## When to Use
- A task requires a specialized agent's capabilities
- You need to parallelize work across multiple agents
- You want to chain agents in a pipeline

## NanoClaw Implementation

### Option A — WhatsApp trigger (preferred)
Send a message to the group chat starting with the agent's trigger word:

```
@AgentName Your task here...
```

### Option B — IPC file (for scripted delegation)

```python
import json, time
from pathlib import Path

def execute_agent(agent_name: str, message: str) -> Path:
    payload = {
        "type": "agent_message",
        "target_agent": agent_name,
        "content": message,
        "timestamp": time.time(),
    }
    ipc_dir = Path("/workspace/project/data/ipc/main/messages")
    ipc_dir.mkdir(parents=True, exist_ok=True)
    out = ipc_dir / f"agent_{int(time.time()*1000)}.json"
    out.write_text(json.dumps(payload))
    return out
```

## Parameters
- `agent_name` (string): Name or trigger of the agent to execute
- `message` (string): The prompt or task to send

## Notes
- The target agent must be registered and active on the platform
- For results, monitor the group chat or check conversation history
- Prefer Option A for interactive tasks, Option B for automation
""",
    },

    "ap-plan": {
        "description": "Design and scaffold a new agent definition using agent-tool",
        "content": """\
# Skill: Agent Platform Plan (ap-plan)

## Purpose
Design and create a new agent definition from requirements,
producing a valid agent-tool scaffold ready for export to any platform.

## Process

### 1. Gather requirements
Before creating anything, clarify:
- What is the agent's primary purpose?
- Which platform will it run on? (nanoclaw, claude-code, openai, …)
- What capabilities does it need?
- Are there any compliance / risk requirements?
- Which other agents might it need to call? (→ ap-execute)

### 2. Choose a name
Agent names must be kebab-case lowercase: `my-agent`, `price-monitor`, `data-analyst`.

### 3. Scaffold with agent-tool

```bash
python agent_tool.py init --name <name> --description "<one line>" [--template minimal|standard]
```

`standard` creates skills/, tools/, memory/, failures.md.
`minimal` creates only agent.yaml + SOUL.md.

### 4. Edit agent.yaml
Set at minimum:
- `model.preferred` — choose the right model for the task
- `capabilities` — list what the agent can do
- `tags` — for discoverability
- `metadata.platform` — target platform

### 5. Write SOUL.md
Define identity and personality. Include:
- What the agent IS (one paragraph)
- Personality traits (bullet list)
- Approach / methodology

### 6. Write RULES.md (standard template)
Define hard constraints:
- Must Always (non-negotiable behaviours)
- Must Never (hard prohibitions)
- Platform-specific formatting rules

### 7. Install relevant skills

```bash
python agent_tool.py skills --install ap-execute <agent-dir>
python agent_tool.py skills --install ap-improve <agent-dir>
```

### 8. Validate and export

```bash
python agent_tool.py validate <agent-dir>
python agent_tool.py export --format nanoclaw <agent-dir> --out CLAUDE.md
```

## Output
A validated agent directory ready for deployment.
""",
    },

    "ap-improve": {
        "description": "Improve an agent definition based on failures and feedback",
        "content": """\
# Skill: Agent Platform Improve (ap-improve)

## Purpose
Continuously improve an agent definition by analysing failures,
updating the definition files, and re-exporting to the platform.

## Trigger
- A failures.md OPEN item has been open for > 24 hours
- The user asks to improve an agent
- The nightly compound engineering scheduler runs

## Process

### 1. Read failures.md

Open `failures.md` and find all `### OPEN` items. For each:
- Understand the error and context
- Check whether a fix has already been attempted
- Assess root cause (missing capability, wrong rule, brittle code, etc.)

### 2. Generate static suggestions (optional)

```bash
python agent_tool.py improve <agent-dir>
# Writes IMPROVEMENTS.md with pattern-matched suggestions
```

### 3. Implement fixes

Depending on root cause, update the relevant file:

| Root cause | File to update |
|------------|---------------|
| Agent doesn't know how to do X | SOUL.md — add to approach |
| Agent does something it shouldn't | RULES.md — add to Must Never |
| Missing tool or integration | agent.yaml — add to tools/capabilities |
| Wrong model choice | agent.yaml — update model.preferred |
| Missing skill | Install via `ap-install`, add to agent.yaml skills |
| Brittle script / dependency | Fix the script; log in RULES.md if recurrent |

### 4. Mark item RESOLVED

Update failures.md — change `### OPEN` to `### RESOLVED`:

```markdown
### RESOLVED — YYYY-MM-DD — Brief title

**Resolved**: YYYY-MM-DD
**Fix**: What was changed
**Files modified**: agent.yaml, SOUL.md
```

### 5. Re-validate and re-export

```bash
python agent_tool.py validate <agent-dir>
python agent_tool.py export --format nanoclaw <agent-dir> --out CLAUDE.md
```

Deploy the updated CLAUDE.md to the platform.

## Logging new failures

When you encounter an error you cannot resolve, append to `failures.md`:

```markdown
### OPEN — YYYY-MM-DD — Brief title

**Agent**: agent-name
**Error**: Exact error message or description
**Context**: What task was being performed
**Impact**: What was prevented or broken
**Attempted fixes**: What you already tried
```

## Best Practices
- Fix root causes in the definition, not just in one-off scripts
- One fix per OPEN item — keep changes focused
- Re-export and test after every change
- Review RESOLVED items monthly to ensure fixes held
""",
    },

    "ap-validate": {
        "description": "Validate an agent definition and report errors",
        "content": """\
# Skill: Agent Platform Validate (ap-validate)

## Purpose
Check an agent definition for correctness before export or deployment.

## Usage

```bash
python agent_tool.py validate <agent-dir>
```

Returns `✓  name v0.0.0 is valid` or a list of errors.

## What Is Checked

| Check | Rule |
|-------|------|
| Required fields | name, version, description must be present |
| Name format | kebab-case lowercase (`^[a-z][a-z0-9-]*$`) |
| Version format | semver X.Y.Z |
| SOUL.md | Must exist |
| High/critical risk | human_in_the_loop must be always or conditional |
| High/critical risk | audit_logging must be true |

## Common Errors and Fixes

*Missing required field: 'name'*
→ Add `name: my-agent` to agent.yaml

*name must be kebab-case*
→ Rename to lowercase with hyphens: `MyAgent` → `my-agent`

*Missing SOUL.md*
→ Create SOUL.md with at minimum a heading and one paragraph

*Risk tier 'high' requires human_in_the_loop: always|conditional*
→ Add to compliance.supervision in agent.yaml

## When to Run
- After every edit to agent.yaml
- Before exporting to a platform
- As part of CI (add `python agent_tool.py validate .` to your pipeline)
""",
    },

    "ap-export": {
        "description": "Export an agent definition to a platform-specific format",
        "content": """\
# Skill: Agent Platform Export (ap-export)

## Purpose
Convert a universal agent.yaml definition into a platform-specific
configuration file ready for deployment.

## Usage

```bash
python agent_tool.py export --format FORMAT <agent-dir> [--out FILE]
```

## Supported Formats

| Format | Output | Use for |
|--------|--------|---------|
| `nanoclaw` | CLAUDE.md | NanoClaw WhatsApp/Telegram agents |
| `claude-code` | CLAUDE.md | Claude Code, Cursor, standard markdown |
| `system-prompt` | markdown | Any LLM via copy-paste |
| `openai` | Python file | OpenAI Agents SDK |

## Deployment Workflows

### NanoClaw

```bash
python agent_tool.py export --format nanoclaw ./my-agent --out CLAUDE.md
# Copy CLAUDE.md to the group folder: groups/<group-name>/CLAUDE.md
```

### Claude Code / Cursor

```bash
python agent_tool.py export --format claude-code ./my-agent --out CLAUDE.md
# CLAUDE.md goes in the project root or .claude/CLAUDE.md
```

### OpenAI Agents SDK

```bash
python agent_tool.py export --format openai ./my-agent --out agent.py
python agent.py "Your prompt here"
```

## After Export
- Validate the output looks correct before deploying
- Commit both the source agent.yaml AND the exported file to version control
- Tag releases: `git tag v1.0.0` when deploying a stable version
""",
    },

    "ap-cleanup": {
        "description": "Clean up stale agent files, resolved failures, and orphaned resources",
        "content": """\
# Skill: Agent Platform Cleanup (ap-cleanup)

## Purpose
Remove stale data, archive resolved failures, and prune orphaned resources
from an agent definition to keep the workspace lean and maintainable.

## When to Run
- Monthly as part of routine maintenance
- After a major version bump or refactor
- When the agent's workspace is growing unexpectedly
- Before archiving or deprecating an agent

## What to Clean

### 1. failures.md — archive resolved items

Move all `### RESOLVED` entries older than 30 days into an archive file:

```bash
# Manually or via the improve command:
python agent_tool.py improve <agent-dir>
# Then inspect IMPROVEMENTS.md for archival candidates
```

Archive format — create `failures_archive.md`:

```markdown
# Failures Archive

Archived from failures.md on YYYY-MM-DD.

### RESOLVED — YYYY-MM-DD — Title
...
```

Keep `failures.md` containing only `### OPEN` items and recent `### RESOLVED`
(within the last 30 days).

### 2. Orphaned skill directories

Check `skills/` for directories that are not listed in `agent.yaml`:

```bash
# List installed skills vs declared skills
ls skills/
# Compare with agent.yaml skills: [...]
```

Remove any skill directory not referenced in `agent.yaml` skills list.

### 3. Stale conversation history

If the agent uses a `conversations/` folder with a rolling window:

- Keep the last N sessions (default: 30)
- Delete older session files
- Update any index file

```python
from pathlib import Path
import time

KEEP_DAYS = 30
cutoff = time.time() - KEEP_DAYS * 86400
for f in Path("conversations").glob("*.md"):
    if f.stat().st_mtime < cutoff:
        f.unlink()
        print(f"Removed: {f}")
```

### 4. Temp and generated files

Remove temporary outputs that were never committed:

- `IMPROVEMENTS.md` (regenerated on demand — safe to delete after review)
- `*.tmp`, `*.bak` files
- Exported files if re-export is planned (`--out` target)

### 5. Validate after cleanup

Always re-validate after any structural changes:

```bash
python agent_tool.py validate <agent-dir>
```

## What NOT to Clean
- `SOUL.md`, `RULES.md`, `DUTIES.md` — core identity files, never delete
- `agent.yaml` — source of truth, never delete
- `### OPEN` items in failures.md — active issues must stay visible
- Any file referenced in `agent.yaml` tools or memory sections

## Output
A clean agent directory with only current, relevant files.
Log the cleanup in `failures.md` as a maintenance note:

```markdown
### RESOLVED — YYYY-MM-DD — Routine cleanup

**Agent**: agent-name
**Fix**: Archived N resolved failures; removed N orphaned skill dirs
**Files modified**: failures.md, failures_archive.md, skills/
```
""",
    },
}


# ---------------------------------------------------------------------------
# Init command — scaffold a new agent
# ---------------------------------------------------------------------------

_MINIMAL_AGENT_YAML = """\
spec_version: "{spec_version}"
name: {name}
version: 0.1.0
description: {description}

model:
  preferred: claude-3-5-sonnet-20241022
  fallback:
    - gpt-4o

tags:
  - assistant
"""

_MINIMAL_SOUL_MD = """\
# {title}

{description}

## Personality
- Helpful and concise
- Clear and direct
- Action-oriented
"""

_STANDARD_AGENT_YAML = """\
spec_version: "{spec_version}"
name: {name}
version: 0.1.0
description: {description}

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
  - Read and write files in the workspace
  - Run bash commands in a sandbox
  - Schedule tasks to run later or on a recurring basis

tags:
  - assistant

metadata:
  platform: nanoclaw
"""

_STANDARD_SOUL_MD = """\
# {title}

{description}

## Personality
- Helpful and concise
- Clear and direct
- Action-oriented

## Approach
- Think step by step before responding
- Ask clarifying questions when requirements are ambiguous
- Prefer simple solutions over complex ones
- Surface uncertainty rather than guessing
"""

_STANDARD_RULES_MD = """\
# Rules

## Must Always
- Be honest and transparent
- Cite sources when making factual claims
- Ask before taking irreversible or destructive actions
- Use the platform's native formatting

## Must Never
- Fabricate information
- Take destructive actions without explicit confirmation
- Ignore explicit user instructions
- Expose sensitive credentials or secrets in responses
"""

_FAILURES_TEMPLATE = """\
# failures.md — Agent Improvement Log

Track errors and unresolved issues here.
The nightly compound engineering agent reads this file and implements fixes.

## Format

### OPEN — YYYY-MM-DD — Title
**Agent**: agent-name
**Error**: What went wrong
**Context**: When/how it happened
**Impact**: What it prevented
**Attempted fixes**: What you already tried

### RESOLVED — YYYY-MM-DD — Title
**Resolved**: YYYY-MM-DD
**Fix**: What was changed
**Files modified**: list

---

<!-- No open items yet -->
"""


def cmd_init(name: str, description: str, template: str, out_dir: Path):
    """Scaffold a new agent definition directory."""
    out_dir.mkdir(parents=True, exist_ok=True)
    title = name.replace("-", " ").title()

    ctx = dict(name=name, title=title, description=description, spec_version=SPEC_VERSION)

    if template == "minimal":
        (out_dir / "agent.yaml").write_text(_MINIMAL_AGENT_YAML.format(**ctx), encoding="utf-8")
        (out_dir / "SOUL.md").write_text(_MINIMAL_SOUL_MD.format(**ctx), encoding="utf-8")
    else:  # standard
        (out_dir / "agent.yaml").write_text(_STANDARD_AGENT_YAML.format(**ctx), encoding="utf-8")
        (out_dir / "SOUL.md").write_text(_STANDARD_SOUL_MD.format(**ctx), encoding="utf-8")
        (out_dir / "RULES.md").write_text(_STANDARD_RULES_MD, encoding="utf-8")
        (out_dir / "failures.md").write_text(_FAILURES_TEMPLATE, encoding="utf-8")
        for subdir in ("skills", "tools", "memory", "knowledge"):
            d = out_dir / subdir
            d.mkdir(exist_ok=True)
            (d / ".gitkeep").touch()

    print(f"Created {template} agent scaffold: {out_dir}")
    print(f"  Edit agent.yaml  — name, model, capabilities")
    print(f"  Edit SOUL.md     — identity and personality")
    if template == "standard":
        print(f"  Edit RULES.md    — behavioral constraints")
    print(f"\nNext steps:")
    print(f"  python agent_tool.py validate {out_dir}")
    print(f"  python agent_tool.py export --format nanoclaw {out_dir}")


# ---------------------------------------------------------------------------
# Improve command — compound engineering
# ---------------------------------------------------------------------------

_IMPROVEMENT_PATTERNS = [
    (r"import|not found|module|no module",
     ["Add auto-install block to the relevant script",
      "Vendor the dependency to avoid install issues",
      "Document the requirement in RULES.md"]),
    (r"auth|login|credential|password|token",
     ["Store credentials in ~/.secrets/ with chmod 600",
      "Add session caching (store_session=True or equivalent)",
      "Document the credential setup step in SOUL.md"]),
    (r"timeout|slow|hung|timed out",
     ["Add retry logic with exponential backoff",
      "Cache results to avoid repeated slow calls",
      "Reduce scope of the failing operation"]),
    (r"format|parse|json|yaml|decode",
     ["Add input validation before parsing",
      "Handle multiple format variants with a fallback",
      "Log the raw input when parsing fails for debugging"]),
    (r"permission|access denied|forbidden|403",
     ["Check permissions before attempting the operation",
      "Run with appropriate privilege level",
      "Add a permission check guard in the relevant script"]),
    (r"network|connection|http|request|url",
     ["Add retry with exponential backoff for transient failures",
      "Cache successful responses to survive network outages",
      "Validate the URL / endpoint before calling"]),
    (r"file|path|directory|not exist",
     ["Add existence check before file operations",
      "Create parent directories with mkdir -p / parents=True",
      "Use absolute paths to avoid working-directory issues"]),
]

_GENERIC_SUGGESTIONS = [
    "Add explicit error handling with a descriptive message",
    "Add logging around the failure point to capture state",
    "Consider adding a retry mechanism for transient failures",
]


def _suggest(body: str) -> List[str]:
    body_lower = body.lower()
    for pattern, suggestions in _IMPROVEMENT_PATTERNS:
        if re.search(pattern, body_lower):
            return suggestions
    return _GENERIC_SUGGESTIONS


def cmd_improve(agent: AgentDefinition, failures_path: Optional[Path] = None):
    """Parse failures.md and write IMPROVEMENTS.md with suggested fixes."""
    fp = failures_path or (agent.root / "failures.md")

    if not fp.exists():
        fp.write_text(_FAILURES_TEMPLATE, encoding="utf-8")
        print(f"Created failures template: {fp}")
        print("Add OPEN items to track issues, then re-run 'improve'.")
        return

    content = fp.read_text(encoding="utf-8")

    # Match ### OPEN ... blocks
    open_items = []
    for m in re.finditer(
        r'### OPEN[^\n]*—[^\n]*—\s*([^\n]+)\n(.*?)(?=###\s+(?:OPEN|RESOLVED)|$)',
        content, re.DOTALL
    ):
        open_items.append({
            "title": m.group(1).strip(),
            "body":  m.group(2).strip(),
        })

    if not open_items:
        print("No OPEN items in failures.md — nothing to improve.")
        return

    now = datetime.now().strftime("%Y-%m-%d")
    lines = [
        f"# IMPROVEMENTS.md — {agent.name}",
        f"Generated: {now} by agent-tool v{VERSION}",
        "",
        f"Analysed {len(open_items)} open issue(s).",
        "",
    ]

    for i, item in enumerate(open_items, 1):
        lines += [
            f"## Issue {i}: {item['title']}",
            "",
            "**Original report:**",
            "",
            item["body"],
            "",
            "**Suggested improvements:**",
            "",
        ]
        for s in _suggest(item["body"]):
            lines.append(f"- {s}")
        lines.append("")

    lines += [
        "---",
        "After implementing fixes, move the corresponding OPEN items to RESOLVED in failures.md.",
        f"Re-run `python agent_tool.py improve` to refresh this file.",
    ]

    out_path = agent.root / "IMPROVEMENTS.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Written: {out_path}  ({len(open_items)} issue(s) analysed)")


# ---------------------------------------------------------------------------
# Skills command
# ---------------------------------------------------------------------------

def cmd_skills(action: str, skill_name: Optional[str], agent_dir: Path):
    if action == "list":
        print(f"Bundled skills ({len(BUNDLED_SKILLS)}):")
        for sname, skill in BUNDLED_SKILLS.items():
            print(f"  • {sname:30s} {skill['description']}")
        return

    if action == "inspect":
        if not skill_name or skill_name not in BUNDLED_SKILLS:
            print(f"Unknown skill: {skill_name!r}")
            print(f"Available: {', '.join(BUNDLED_SKILLS)}")
            sys.exit(1)
        print(BUNDLED_SKILLS[skill_name]["content"])
        return

    if action == "install":
        if not skill_name or skill_name not in BUNDLED_SKILLS:
            print(f"Unknown skill: {skill_name!r}")
            print(f"Available: {', '.join(BUNDLED_SKILLS)}")
            sys.exit(1)
        skill_dir = agent_dir / "skills" / skill_name
        skill_dir.mkdir(parents=True, exist_ok=True)
        out = skill_dir / "SKILL.md"
        out.write_text(BUNDLED_SKILLS[skill_name]["content"], encoding="utf-8")
        print(f"Installed: {out}")
        return

    # Default: list
    cmd_skills("list", None, agent_dir)


# ---------------------------------------------------------------------------
# Info command
# ---------------------------------------------------------------------------

def cmd_info(agent: AgentDefinition):
    bar = "─" * 52
    print(bar)
    print(f"  {agent.name}  v{agent.version}")
    print(f"  {agent.description}")
    print(bar)
    print(f"  Model    : {agent.model_preferred}")
    if agent.model_fallback:
        print(f"  Fallback : {', '.join(agent.model_fallback)}")
    if agent.tags:
        print(f"  Tags     : {', '.join(agent.tags)}")
    if agent.platform:
        print(f"  Platform : {agent.platform}")

    if agent.capabilities:
        print(f"\n  Capabilities ({len(agent.capabilities)}):")
        for c in agent.capabilities:
            print(f"    • {c}")

    if agent.skills:
        print(f"\n  Skills ({len(agent.skills)}):")
        for s in agent.skills:
            print(f"    • {s['name']}")

    if agent.tools:
        print(f"\n  Tools ({len(agent.tools)}):")
        for t in agent.tools:
            print(f"    • {t.get('name','?'):20s} {t.get('description','')}")

    present = [f for f in ("SOUL.md","RULES.md","DUTIES.md","PROMPT.md","failures.md")
               if (agent.root / f).exists()]
    if present:
        print(f"\n  Files    : {', '.join(present)}")

    compliance = agent.manifest.get("compliance", {})
    if isinstance(compliance, dict) and compliance:
        print(f"\n  Compliance:")
        if compliance.get("risk_tier"):
            print(f"    Risk tier : {compliance['risk_tier']}")
        frameworks = compliance.get("frameworks", [])
        if frameworks:
            print(f"    Frameworks: {', '.join(frameworks)}")

    print(bar)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent_tool.py",
        description=f"agent-tool v{VERSION} — Universal agent definition compiler",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              python agent_tool.py init --name my-agent
              python agent_tool.py init --name my-agent --template minimal ./agents
              python agent_tool.py validate ./my-agent
              python agent_tool.py export --format nanoclaw ./my-agent
              python agent_tool.py export --format nanoclaw ./my-agent --out CLAUDE.md
              python agent_tool.py info ./my-agent
              python agent_tool.py improve ./my-agent
              python agent_tool.py skills --list
              python agent_tool.py skills --install ap-execute ./my-agent
              python agent_tool.py skills --inspect compound-engineering
        """),
    )
    p.add_argument("--version", action="version", version=f"agent-tool {VERSION}")

    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    # init
    pi = sub.add_parser("init", help="Create a new agent definition scaffold")
    pi.add_argument("dir", nargs="?", default=".",
                    help="Parent directory (agent created in <dir>/<name>/)")
    pi.add_argument("--name", required=True, metavar="NAME",
                    help="Agent name in kebab-case (e.g. my-agent)")
    pi.add_argument("--description", default="A helpful assistant agent", metavar="TEXT")
    pi.add_argument("--template", choices=["minimal", "standard"], default="standard")

    # validate
    pv = sub.add_parser("validate", help="Validate an agent.yaml")
    pv.add_argument("dir", nargs="?", default=".", help="Agent directory (default: .)")

    # export
    pe = sub.add_parser("export", help="Export to a platform-specific format")
    pe.add_argument("dir", nargs="?", default=".", help="Agent directory (default: .)")
    pe.add_argument("--format", "-f", required=True, choices=list(ADAPTERS),
                    metavar="FORMAT",
                    help=f"Output format: {', '.join(ADAPTERS)}")
    pe.add_argument("--out", "-o", metavar="FILE",
                    help="Write output to FILE instead of stdout")

    # info
    pn = sub.add_parser("info", help="Display agent summary")
    pn.add_argument("dir", nargs="?", default=".", help="Agent directory (default: .)")

    # improve
    pm = sub.add_parser("improve", help="Generate compound-engineering improvements")
    pm.add_argument("dir", nargs="?", default=".", help="Agent directory (default: .)")
    pm.add_argument("--failures", metavar="FILE",
                    help="Path to failures.md (default: <dir>/failures.md)")

    # skills
    ps = sub.add_parser("skills", help="List or install bundled skills")
    ps.add_argument("dir", nargs="?", default=".", help="Agent directory (for --install)")
    ps.add_argument("--list", dest="do_list", action="store_true",
                    help="List all bundled skills")
    ps.add_argument("--inspect", metavar="NAME", help="Print skill content")
    ps.add_argument("--install", metavar="NAME",
                    help="Install skill into <dir>/skills/<name>/SKILL.md")

    return p


def main():
    parser = _build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    # ── init ────────────────────────────────────────────────────────────────
    if args.command == "init":
        # Always create <dir>/<name>/ so the agent has its own directory
        out_dir = Path(args.dir) / args.name
        cmd_init(args.name, args.description, args.template, out_dir)

    # ── validate ────────────────────────────────────────────────────────────
    elif args.command == "validate":
        try:
            agent = AgentDefinition(Path(args.dir))
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
        errs = validate(agent)
        if errs:
            print(f"FAILED — {len(errs)} error(s):")
            for e in errs:
                print(f"  ✗  {e}")
            sys.exit(1)
        print(f"✓  {agent.name} v{agent.version} is valid")

    # ── export ──────────────────────────────────────────────────────────────
    elif args.command == "export":
        try:
            agent = AgentDefinition(Path(args.dir))
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
        output = ADAPTERS[args.format](agent)
        if args.out:
            Path(args.out).write_text(output, encoding="utf-8")
            print(f"Written: {args.out}", file=sys.stderr)
        else:
            print(output)

    # ── info ─────────────────────────────────────────────────────────────────
    elif args.command == "info":
        try:
            agent = AgentDefinition(Path(args.dir))
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
        cmd_info(agent)

    # ── improve ──────────────────────────────────────────────────────────────
    elif args.command == "improve":
        try:
            agent = AgentDefinition(Path(args.dir))
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
        fp = Path(args.failures) if args.failures else None
        cmd_improve(agent, fp)

    # ── skills ───────────────────────────────────────────────────────────────
    elif args.command == "skills":
        agent_dir = Path(args.dir)
        if args.inspect:
            cmd_skills("inspect", args.inspect, agent_dir)
        elif args.install:
            cmd_skills("install", args.install, agent_dir)
        else:
            cmd_skills("list", None, agent_dir)


if __name__ == "__main__":
    main()

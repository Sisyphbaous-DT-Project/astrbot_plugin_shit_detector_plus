# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an **AstrBot plugin** (`astrbot_plugin_shit_detector_plus`) — a chatbot extension that automatically searches GitHub for "interesting" repositories, scores them with a dual-LLM pipeline, and pushes the results to configured group chats. It is written in Python and loaded dynamically by the AstrBot framework.

## Architecture

### Dual-LLM Pipeline

The plugin uses two distinct LLM personas in sequence:

1. **Analyst** (`AICodeAnalyzer.analyst_prompt`): Scores repositories 0-100 on "shit level" (abstractness, meme potential, code weirdness). Only projects scoring >= 50 are saved.
2. **Taster** (`AICodeAnalyzer.taster_prompt`): Generates delivery copy in meme style when pushing to chats. Uses the AstrBot default persona if configured.

### Core Modules

| Module | Purpose |
|--------|---------|
| `core/ai_analyzer.py` | Dual-LLM pipeline (analyst + taster) |
| `core/data_store.py` | JSON-based persistence (`ShitDataStore`) with async lock |
| `core/github_searcher.py` | GitHub project search orchestration |
| `core/network_config.py` | Proxy and timeout configuration for GitHub access |
| `utils/github_client.py` | Async `aiohttp` GitHub API client |
| `utils/repo_downloader.py` | `git clone` wrapper for local analysis |
| `scheduler/search_scheduler.py` | APScheduler-based periodic search |
| `scheduler/delivery_scheduler.py` | APScheduler-based periodic delivery (score-priority) |
| `scheduler/cleanup_scheduler.py` | Deletes downloaded repos older than 3 days |

### Data Flow

```
GitHub API → download repo → analyst scores → save to JSON datastore
                                      ↓
                          delivery scheduler → taster generates copy → push to targets
```

### Plugin Entry Point

`main.py` contains `ShitDetectorPlugin(Star)` which:
- Receives `context` and `config` via `__init__`
- Initializes all subsystems and starts schedulers
- Registers slash commands via `@filter.command` decorators

## Critical Implementation Details

### Configuration Access

**Always use the `config` parameter passed to `__init__`**, not `context.get_config()`. The latter returns the *global* AstrBot config, not the plugin's own config:

```python
# CORRECT
self.config = config if config is not None else {}
self.github_token = self.config.get("github_token", "")

# WRONG — returns global AstrBot config, not plugin config
self.github_token = context.get_config().get("github_token", "")
```

### Data Storage Location

`ShitDataStore` stores its JSON file in AstrBot's data directory (via `context.get_data_dir()`), not the plugin directory. The default filename is `shit_detector_data.json`. Downloaded repos go to `data/shit_detector_repos/`.

### UMO (Unified Message Origin) Format

When constructing message targets, use **3 segments**:

```python
# CORRECT
f"{platform_id}:GroupMessage:{session_id}"

# WRONG (4 segments)
f"{adapter}:GroupMessage:{session_id}"  # used to be wrong
```

The `platform_id` must be resolved from the adapter name by looking up the actual platform instance ID.

### Delivery Target Format

Configured in WebUI as strings like: `adapter:type:id:name`
Example: `aiocqhttp:group:123456:测试群`

Parsed in `main.py:_parse_delivery_targets()` into dicts with keys `adapter`, `type`, `id`, `name`.

### Deduplication

- `_analyzed_projects` (a `set[str]` of `full_name`) is populated at init from the datastore to survive restarts.
- Delivery records track which targets each project has been pushed to, preventing re-delivery to the same target.

## Dependencies

See `requirements.txt`:
- `aiohttp>=3.8.0`
- `apscheduler>=3.10.0`

The AstrBot framework itself is the runtime host and is not listed in `requirements.txt`.

## Development

### No Build/Test/Lint Infrastructure

This project has no `setup.py`, `pyproject.toml`, `pytest`, `ruff`, or `mypy` configuration. It is a pure plugin loaded by AstrBot. To test changes:

1. Install the plugin into an AstrBot instance (place in `AstrBot/data/plugins/`)
2. Restart AstrBot to reload the plugin
3. Use the `/搬史测试` command for end-to-end validation

### Common Debug Commands (in-chat)

| Command | Purpose |
|---------|---------|
| `/搬史 状态` | Check scheduler and datastore status |
| `/搜史 5` | Manually search 5 projects |
| `/史库 统计` | Show datastore statistics |
| `/史评级 <owner/repo>` | Analyze a specific repo |
| `/搬史 现在` | Trigger delivery immediately (reloads config) |

### Config Schema

Plugin settings are defined in `_conf_schema.json`. When adding new config fields, update both:
- `_conf_schema.json` — so the WebUI renders the control
- `main.py:_load_config()` — so the plugin reads the value

### Proxy Handling

GitHub access supports two proxy modes (see `core/network_config.py`):
1. **Explicit proxy**: `github_proxy_url` config field
2. **System proxy**: `github_use_env_proxy` reads `http_proxy`/`https_proxy` env vars

Explicit proxy takes precedence. Both `aiohttp` requests and `git clone` commands respect these settings.

## File Organization

```
main.py                 # Plugin entry + command handlers
core/
  ai_analyzer.py        # Dual-LLM prompts and invocation
  data_store.py         # JSON persistence
  github_searcher.py    # Search orchestration
  network_config.py     # Proxy/timeout config
  constants.py          # ShitLevel thresholds, defaults, limits
scheduler/
  search_scheduler.py   # Periodic GitHub search
  delivery_scheduler.py # Periodic push to targets
  cleanup_scheduler.py  # Repo disk cleanup
utils/
  github_client.py      # Low-level GitHub API client
  repo_downloader.py    # git clone + file extraction
  helpers.py            # Formatting utilities
commands/               # Reserved but currently unused (commands live in main.py)
_conf_schema.json       # WebUI configuration schema
metadata.yaml           # AstrBot plugin manifest
```

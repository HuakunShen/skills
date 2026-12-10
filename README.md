# Skills

Personal collection of agent skills, grouped into installable categories.

```bash
npx skills add https://github.com/HuakunShen/skills
```

The installer shows the categories below and lets you select a whole group (space on the
group row) or individual skills. The repo also works as a Claude Code plugin marketplace:

```bash
/plugin marketplace add HuakunShen/skills
```

## Codex / ChatGPT

The repo also exposes a Codex-compatible catalog at
`.agents/plugins/marketplace.json` (one plugin per category, portable
`plugin.json` + `skills/` layout; each skill entry is a symlink to the real
`skills/<category>/<skill>` directory, so there is a single source of truth).
Install the whole repo as a marketplace, then enable the plugins you want:

```bash
codex plugin marketplace add HuakunShen/skills
```

Install with a full clone, not a `--sparse .agents/plugins` checkout — the
`skills/` entries are symlinks into the repo-root `skills/` tree and go
dangling under a partial checkout.

## Categories

### Agent Engineering — `skills/agent-engineering`

Build, extend, port, and test coding-agent plugins.

- `injecting-agent-behavior`: add commands, skills, agents, rules, instructions, MCPs, and context injection.
- `building-agent-orchestration`: design background agents, delegation, and team coordination.
- `dev-loop`: one-sentence-to-delivery pipeline (intake, research, requirements, baseline, design, review, decisions, parallel slices, verify, merge, report, close-out); requirements and one-file-per-decision records, a docs store that works in a repo, git, a synced drive or a bucket, ask-without-stopping questions, devlogs and final reports, layered config with agent memory on top.
- `writing-opencode-plugins`: write and review OpenCode plugins and custom tools.
- `porting-agent-plugins-across-harnesses`: split portable core and adapters for OpenCode, Claude Code, Codex, and similar tools.
- `testing-agent-plugins`: test plugins, skills, commands, hooks, and orchestration systems.

### App Development — `skills/app-development`

Building applications, across mobile, terminal, web, and peer-to-peer.

- `harmonyos-app-patterns`: HarmonyOS NEXT / ArkTS + ArkUI patterns from a shipping production app.
- `ratatui-dev`: good-looking Rust terminal UIs with ratatui and crossterm.
- `shadcn-svelte-monorepo`: shadcn-svelte in a pnpm/SvelteKit monorepo with a shared UI package.
- `iroh-development`: peer-to-peer apps with iroh (QUIC, NAT traversal, blobs, gossip, docs).
- `coding-style`: personal coding standards — modularity, type safety, library/app splits, monorepo structure, and the TS/Rust/Go language-choice matrix, distilled from his real repositories.

- `native-desktop-styling`: adapt shared desktop UIs to macOS, WinUI and GNOME/KDE with component-level styling, responsive geometry checks, and native host verification.
- `webview-native-look`: make an embedded WKWebView UI feel native on macOS (real vibrancy / Liquid Glass behind a transparent web view, system accent, OS-generation attributes, zoom, host bridge), with a runnable AppKit demo and measured findings.
- `multi-surface-app`: one core (any stack — Svelte/React, single-JS / dual JS+Rust / Rust+napi) shipping as npx CLI + browser web + TUI + Tauri desktop + VS Code extension + DSH plugin + Kunkun plugin; stack decision tree + contract-first monorepo + convert guide.

### Cloudflare — `skills/cloudflare`

The Cloudflare edge stack.

- `cloudflare-monorepo`: multi-Worker monorepo patterns (pnpm + turbo + service-binding RPC).
- `cloudflare-ai-search-manual-sync`: manage an AI Search instance via the items API.
- `cloudflare-fumadocs-rag-agent`: add a RAG chat agent to a Fumadocs site.

### Documentation — `skills/documentation`

Capture and publish what a repo knows.

- `journal`: document recent changes and decisions in a dated journal.
- `sync-wiki`: update `.repowiki` docs from recent changes.
- `building-codebase-curriculum`: turn a codebase that already works into runnable, step-by-step lessons.
- `deepwiki-badge`: generate and insert DeepWiki badges.

### Tooling — `skills/tooling`

Standalone developer utilities.

- `strip-ai-coauthors`: remove AI/agent co-author trailers from git commit history safely.
- `ai-web-computer-use`: use Computer Use alone to operate logged-in ChatGPT, Gemini, and NotebookLM sessions, including generation and visible downloads.
- `external-mobile-sdks`: resolve this Mac's Android/HarmonyOS SDKs and emulators through the Portable2TB external-disk symlink layer.
### Product Research — `skills/product-research`

Evidence-based market and product discovery from real users, competitors and public communities.

- `mining-product-demand`: mine unmet needs across GitHub Issues, Reddit, forums and reviews; use available search/API/browser/crawler adapters, verify evidence and competitor status, reconcile the roadmap, and run recurring demand monitoring with persistent reports.

### Video Production — `skills/video-production`

Create narrated videos and animated explainers, and distill creator styles.

- `slidev-narrated-video`: turn a Slidev deck into an audio-synchronized MP4.
- `animated-concept-explainer`: create motion-graphic explainers with animated UI and visual metaphors.
- `youtube-style-distiller`: distill any YouTuber's style from transcripts and video into an evidence-backed style report and a persona prompt with a blind eval loop.

Personal machine workflows, Kunkun integration, session-log analytics, and channel-to-podcast automation are maintained in the private [private-skills](https://github.com/HuakunShen/private-skills) repository.

## Layout

Categories come from `.claude-plugin/marketplace.json` — each entry there is one group in
the installer. To add a skill, drop it in `skills/<category>/<skill-name>/SKILL.md` and add
its path to the matching plugin's `skills` array.

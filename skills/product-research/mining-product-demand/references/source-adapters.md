# Source adapters and search patterns

## Capability discovery

At the start, identify which search, fetch, browser, API, crawler and persistence capabilities actually exist in the current host. Build a per-source route and record success, blocked, partial, rate-limited or unavailable. Never install an adapter or use a new paid service without authorization. An adapter is an optional tool integration, not a required API credential.

| Route | Suitable uses | Examples (only if configured) |
|---|---|---|
| General search | Discover sources, exact phrases, competitors, negative evidence | Native web search, Google/Bing/Brave, SearXNG, Exa, Tavily, Serper |
| Platform search / official API | Canonical records, pagination, timestamps, structured issue states | GitHub API/MCP/gh, HN Algolia, Reddit authorized API, Discourse search/API |
| Fetch/extraction | Read a public permalink and relevant comments | Host fetch, HTTP, Firecrawl, Crawl4AI, permitted crawler |
| Browser | Dynamic pages, search forms, pagination, unindexed public forums | Host browser, agent-browser, Playwright, Chrome DevTools MCP, Computer Use |
| Feeds/events | Incremental monitoring where supported | RSS, Atom, release feeds, approved webhooks |
| Local inputs | Existing user research, tickets, exports, competitor inventories | Authorized files or connectors |

Search snippets produce a candidate queue, not verified evidence. Fetch canonical records directly and read enough context to distinguish a concrete experience from speculation. Use a second route if the first has incomplete coverage. Follow site policies and authorized access boundaries. Do not send confidential product details or raw customer records to third-party search/scraping services without permission. Browser state is not permission to export cookies or access private communities.

### Provider-agnostic exchange contract

For a search request record source, query, optional filters/window, requested limit and cursor. A result contains original URL, platform ID if available, title, dates if present, source type, and next cursor or explicit exhaustion. An extractor returns content provenance, verification state, actual inspected extent (post/comments/pages), and errors. A missing timestamp or engagement value is null, never guessed. Enforce the run's limits and backoff. Track the actual provider and collection method; do not claim a specific provider was used if the host used another.

## Source selection

Choose the communities where the segment naturally seeks help. Defaults are suggestions, not a fixed list.

- Developers and open-source: GitHub Issues, Discussions and releases; Hacker News, Stack Overflow, Reddit role-specific communities, vendor forums; issue trackers on GitLab or Codeberg when relevant.
- Consumers/prosumers: relevant subreddits, app-store reviews, YouTube comments, product forums, independent reviews, Product Hunt discussions.
- Businesses: G2, Capterra, TrustRadius, practitioner forums, authorized support tickets, migration discussions and pricing pages. Vendor case studies are competitor/marketing evidence, not independent demand.
- Regional/specialized: V2EX, 少数派, 酷安, 知乎, technical forums and other region/language-specific sources. Search in local language. X and public social posts can surface emerging demand; engagement is not payment or representative adoption.

Discover new communities from where users mention alternatives and post workarounds. Keep a rotating exploration queue. Avoid endlessly repeating only familiar keywords.

## Query design

For each segment use multiple families, with product/category terms and synonyms, then problem-first searches without a proposed feature:
- "alternative to", "switching from", "why is there no", "looking for", "I wish", "feature request", "workaround", "how do you", "can't", "too expensive", "willing to pay", "bounty", "built my own".
- Search satisfied alternatives too: "solved", "works well", "released", "fixed", "not needed", "free alternative", "no longer use".
- Examples: `site:reddit.com/r/selfhosted "sync" "S3"`; `site:github.com/OWNER/REPO/issues "feature request" "offline"`; `repo:OWNER/REPO is:issue "on demand"`. Adapt syntax to the actual engine. GitHub's native search supports different qualifiers from general web search.
- Use recent updates plus an older backlog sweep. Revisit old high-signal requests and check latest comments/releases. For closed issues inspect state reason, duplicate target, linked merged PR, release evidence, and whether the requested platform/scope was actually delivered. If inaccessible, label unknown.
- Search for rival solutions and paid products, including substitutes built from scripts. Separate vendor feature claims from observed use; cite current documentation for available capabilities and pricing.

## Bounded collection and failure

Select sources and sample strategy before reading; document search bias and limitations. Stop at budget, explicit end of pagination or diminishing returns. In watch mode use a configurable overlap and revisit known high-priority threads even if no new posts appear. Handle throttling with bounded retries and provider backoff; don't retry indefinitely or evade restrictions. Continue other sources when a source is down, and report the failed lane with the next eligible retry. An unavailable source is not a zero-demand signal.

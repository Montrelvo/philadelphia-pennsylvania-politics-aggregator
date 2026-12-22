# Philadelphia & Pennsylvania Politics — News Aggregator

One river of the latest political coverage for Philadelphia and Pennsylvania, built from the public RSS feeds of the newsrooms and official sources that cover it: Pennsylvania Capital-Star, WITF, PoliticsPA, PennLive Politics, WHYY News, Billy Penn, and Philadelphia City Council (official).

Live site: https://montrelvo.github.io/philadelphia-pennsylvania-politics-aggregator/

`build.py` (standard library only) fetches the feeds once and regenerates the whole site: `index.html` (all sources), one page per layer (official-press-releases, statehouse, city-hall, elections, money-and-oversight), and `needles.html` — the stories where power is exercised over public money or public decisions, surfaced for the justification test. A scheduled job rebuilds and republishes every three hours. Headlines link to the publisher; nothing is copied or paywalled around. The layer shells also exist separately on the repo branches layer/official-press-releases, layer/statehouse, layer/city-hall, layer/elections, layer/money-and-oversight, as first built.

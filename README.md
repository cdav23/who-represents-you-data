# who-represents-you-data

Daily data feed for the GDN app **Who Represents You**: one JSON file per state (plus DC) on the `feed` branch,
`feed/<ST>.json`, with the state's U.S. senators and representatives, governor, lieutenant governor, attorney
general, secretary of state, every state legislative district's members, and the next elections.

Sources (no API keys): [congress-legislators](https://github.com/unitedstates/congress-legislators),
[OpenStates](https://openstates.org/) bulk CSVs, and Wikipedia's current-officeholder tables.
Election dates: November generals are computed; primaries, odd-year states and specials are hand-kept in
`model/elections.json`.

Rebuilt every morning (Eastern) by `.github/workflows/build.yml`. If a source is down, the previous day's data for
that source is kept.

# MatchPulse | Match network diagnostics

**Did the packet disappear, or did it just arrive late?** This standalone lab sends synthetic player telemetry over UDP and queries the results over HTTP. Run locally with Python 3.11+ and no third-party packages.

```bash
git clone https://github.com/anhads3ngh/MatchPulse-Game-QA.git
cd MatchPulse-Game-QA/netcode
python3 replay.py
python3 -m unittest -v
```

### Read the replay

The demo starts temporary servers on loopback and prints one snapshot per send. These are synthetic round-trip times supplied by the client. The service does not measure the host network.

| Sequence | RTT (ms) | Open gaps | Duplicates | Late | p95 (ms) |
|---:|---:|---:|---:|---:|---:|
|0|18|0|0|0|18|
|2|42|1|0|0|42|
|2|900|1|1|0|42|
|1|25|0|1|1|42|
|4|31|1|1|1|42|

Sequence 1 arrives after 2, clearing the first gap. Sequence 3 is still missing when the replay ends. Confirming a loss would require a deadline or an end-of-session count. The demo pauses between sends for readability. UDP delivery and timing can vary.

### Run a persistent session

Run `python3 service.py`. From another terminal, try this in Bash.

```bash
printf 'duo,0,24' > /dev/udp/127.0.0.1/9701
curl http://127.0.0.1:9702/sessions/duo
curl http://127.0.0.1:9702/health
```

Send one ASCII record per datagram. Use a fresh session ID (1–48 letters, digits, underscores or hyphens), zero-based sequence (up to seven digits) and integer RTT in milliseconds (up to five digits). Malformed records increment the global invalid counter. Unknown sessions return HTTP 404.

### Design decisions

- A SQLite primary key on (session, sequence) preserves the first sample across retries and restarts. Each duplicate increments a counter. A conflicting retry cannot skew latency, though this also means it cannot correct a bad original sample.
- For a nonempty session, open gaps equal the highest sequence plus one minus the number of unique packets. This avoids allocating an array spanning a large sequence jump. A packet is late when its first arrival falls below the previous high-water mark.
- Reports sort unique samples for exact nearest-rank p95. Reads use O(n) memory and O(n log n) sorting time per session. A single lock serializes database access. Per-packet commits and full-history reports limit throughput.
- This local QA tool has no authentication, retention policy or sequence wraparound handling. For a sustained workload, benchmark batched writes, partition by session and compare a rolling histogram against the exact percentile.

The tests cover malformed data, retries, isolation, restart persistence, gap repair, 2,000 shuffled in-process records and a real loopback UDP-to-HTTP request.

# Local directory benchmark

Run `python -m tests.benchmark` from the repository root with the development dependencies installed. The script migrates a temporary SQLite database, seeds 10,000 employees plus services, warms each route and times 30 requests per route using Flask’s test client.

These sample results were recorded during v0.1 development on macOS arm64, Python 3.14.6 and SQLite 3.50.4. They exclude network latency and browser rendering. Dataset changes and hardware affect the timings.

| Request | Median | p95 | SQL statements |
|---|---:|---:|---:|
| Home | 5 ms | 6 ms | 3 |
| Name search for رضایی | 151 ms | 229 ms | 6 |
| Extension search for ۲۱۰۱ | 145 ms | 162 ms | 6 |

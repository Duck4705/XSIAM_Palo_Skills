# Restricted XQL

One `dataset = name` followed by `filter`, `fields`, `sort` or `limit` stages. Filter supports verified fields, scalar comparisons and `and`/`or`, without functions, parentheses, subqueries or comments. Strings use JSON-compatible double quotes. Quoted pipe characters are string content.

Examples use placeholders, not tenant schema:

```text
dataset = verified_dataset | filter verified_field = "203.0.113.10" | limit 10
```

Get schema first. Core requires locally imported metadata with source, verified_at, fields and time_field. check_xql is a local policy check, not the Cortex syntax checker. All searches carry absolute bounded timeframe on the API request. Unsupported XQL expressions must not be approximated silently.

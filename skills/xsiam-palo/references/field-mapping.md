# Field mapping

Keep raw fields separate from XDM fields and vendor-specific telemetry. Never assume Elastic ECS fields exist. IOC mappings reference only fields present in imported metadata, with provenance and time field.

Preserve `_time` or the verified tenant timestamp plus event ID/source/query ID if supplied. Do not synthesize source/destination direction, allowed/blocked, process execution or identity results when fields are missing.

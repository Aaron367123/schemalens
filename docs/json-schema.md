# JSON output (schema_version 1.0)

`schemalens <command> <source> --format json` writes one JSON object. Fields
are only ever *added* within a major `schema_version`; renaming or removing a
field bumps it. `profile` and `report` include per-column profiles; `infer`
and `quality` omit `tables[].columns` to stay small.

```text
{
  "schema_version": "1.0",
  "tool":    {"name": "schemalens", "version": "0.1.0"},
  "source":  {"name": str, "kind": "sqlite" | "csv", "declared_constraints_used": bool},
  "options": {"max_rows": int, "distinct_cap": int, "containment": float, "accept": float,
              "suggest": float, "ignore_declared": bool, "composite_max_columns": int, "composite_pool": int},
  "summary": {"tables": int, "columns": int, "rows": int, "primary_keys": int, "relationships": int,
              "suggestions": int, "findings": int,
              "findings_by_severity": {"high": int, "medium": int, "low": int, "info": int},
              "sampled_tables": [str]},
  "tables": [{
      "name": str, "rows": int, "rows_profiled": int, "sampled": bool,
      "primary_key": Key | null,
      "candidate_keys": [Key],
      "columns": [Column]              // profile/report only
  }],
  "relationships": [Relationship],    // asserted (confidence >= accept) or declared
  "suggestions":   [Relationship],    // suggest <= confidence < accept, never asserted
  "findings":      [Finding],
  "timings_seconds": {"profile": float, "keys": float, "relationships": float, "quality": float, "total": float}
}

Key = {"columns": [str], "score": float, "exact": bool, "declared": bool,
       "reasons": [str], "duplicate_values": int, "null_rows": int}
       // exact=false: the data violates the key (duplicates/NULLs); reported, not hidden

Column = {"name": str, "position": int, "declared_type": str | null,
          "inferred_type": "int"|"float"|"bool"|"date"|"datetime"|"uuid"|"email"|"text"|"blob"|"empty",
          "type_share": float,            // share of present values that fit inferred_type
          "type_counts": {type: int},
          "rows": int, "nulls": int, "null_rate": float,
          "blanks": int,                  // '' or whitespace-only strings
          "null_tokens": int,             // 'NULL', 'N/A', 'none', ... typed as text
          "distinct": int, "distinct_capped": bool, "uniqueness": float,
          "min": any, "max": any, "mean": float | null, "stdev": float | null,
          "length_min": int | null, "length_max": int | null,
          "top_values": [[value, count]], "patterns": [[shape, share]],
          "date_formats": {label: count}, "whitespace_padded": int, "boolean_like": bool}

Relationship = {"child_table": str, "child_columns": [str], "parent_table": str, "parent_columns": [str],
                "confidence": float, "origin": "inferred" | "declared",
                "containment": float,       // share of the child's distinct values found in the parent
                "row_containment": float,   // share of the child's non-null rows found in the parent
                "child_distinct": int, "parent_distinct": int,
                "orphan_rows": int, "orphan_values": [str],
                "name_score": float, "cardinality": "many-to-one" | "one-to-one",
                "child_nullable": bool, "evidence": [str]}

Finding = {"id": "<kind>:<table>.<columns>", "kind": str, "severity": "high"|"medium"|"low"|"info",
           "table": str, "columns": [str], "count": int, "message": str, "samples": [str]}
           // kind is one of: orphaned_rows, duplicate_key, null_in_key, mixed_types,
           //   inconsistent_date_format, whitespace, case_variants, empty_vs_null
```

import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.app.config import settings
from backend.app.services.llm import complete

MAX_RESULT_ROWS = 500
MAX_PROMPT_RESULT_ROWS = 50
MAX_CATEGORICAL_VALUES = 25

# Strict allowlist for matter identifiers interpolated into TEMP VIEW DDL
_MATTER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

# Declarative registry of exposed SQL views, their backing tables, safe enum columns,
# and semantic annotations layered on top of live PRAGMA table_info introspection.
VIEW_SPECS: Dict[str, Dict[str, Any]] = {
    "contracts_view": {
        "base_table": "contracts_register",
        "description": "Corporate contracts register",
        "categorical_columns": (
            "contract_type",
            "business_unit",
            "status",
            "risk_tier",
            "governing_law",
        ),
        "column_notes": {
            "contract_value_inr_lakh": "Monetary value in INR Lakh (1 Crore = 100 Lakh)",
            "start_date": "ISO format YYYY-MM-DD",
            "expiry_date": "ISO format YYYY-MM-DD",
            "auto_renew": "1 = auto-renew enabled, 0 = disabled",
            "matter_id": "Associated matter ID or 'NONE'",
        },
    },
    "litigation_view": {
        "base_table": "litigation_cases",
        "description": "Litigation and arbitration cases register",
        "categorical_columns": (
            "forum",
            "case_type",
            "our_role",
            "status",
            "exposure_category",
        ),
        "column_notes": {
            "claim_amount_inr_lakh": "Monetary claim/exposure in INR Lakh (1 Crore = 100 Lakh)",
            "filing_date": "ISO format YYYY-MM-DD",
            "next_hearing_date": "ISO format YYYY-MM-DD (nullable)",
            "matter_id": "Associated matter ID or 'NONE'",
        },
    },
}

ROLE_ALLOWED_VIEWS: Dict[str, Tuple[str, ...]] = {
    "general_counsel": ("contracts_view", "litigation_view"),
    "corporate_counsel": ("contracts_view",),
}

_FORBIDDEN_SQL_TOKENS = frozenset(
    {
        "alter",
        "attach",
        "create",
        "delete",
        "detach",
        "drop",
        "explain",
        "grant",
        "insert",
        "pragma",
        "reindex",
        "replace",
        "revoke",
        "truncate",
        "update",
        "vacuum",
    }
)


def _open_readonly_connection() -> sqlite3.Connection:
    """Opens the SQLite database in read-only URI mode."""
    db_path = os.path.abspath(settings.DATABASE_PATH)
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _build_matter_condition(allowed_matters: Sequence[str]) -> str:
    """Builds a validated SQL WHERE predicate enforcing the matter-level ethical wall."""
    if "*" in allowed_matters:
        return "1=1"
    if not allowed_matters:
        return "matter_id = 'NONE'"

    validated: List[str] = []
    for matter in allowed_matters:
        if not isinstance(matter, str) or not _MATTER_ID_PATTERN.match(matter):
            raise ValueError(f"Invalid matter identifier: {matter!r}")
        validated.append(f"'{matter}'")

    return f"(matter_id = 'NONE' OR matter_id IN ({', '.join(validated)}))"


def _create_scoped_views(
    cursor: sqlite3.Cursor,
    allowed_views: Sequence[str],
    allowed_matters: Sequence[str],
) -> None:
    """Creates matter-scoped TEMP VIEWs strictly for the authorized views."""
    matter_condition = _build_matter_condition(allowed_matters)
    for view_name in allowed_views:
        if view_name not in VIEW_SPECS:
            raise ValueError(f"Unknown view requested: {view_name!r}")
        base_table = VIEW_SPECS[view_name]["base_table"]
        cursor.execute(f"DROP VIEW IF EXISTS temp.{view_name}")
        cursor.execute(
            f"CREATE TEMP VIEW {view_name} AS "
            f"SELECT * FROM main.{base_table} WHERE {matter_condition}"
        )


def _strip_sql_comments(sql: str) -> str:
    """Removes -- line comments and /* ... */ block comments prior to validation."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\n]*", " ", no_block)
    return no_line.strip()


def _extract_sql(raw_output: str) -> str:
    """Extracts a clean SQL statement from LLM output, preserving multi-line queries."""
    text = raw_output.strip()
    fence_match = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()
    else:
        text = re.sub(r"```(?:sql)?", "", text, flags=re.IGNORECASE).strip()

    # Strip leading 'SQL:' or 'SQL Query:' prefixes if the model adds one
    text = re.sub(r"^(?:sql(?:\s+query)?\s*:\s*)", "", text, flags=re.IGNORECASE).strip()
    return text.rstrip(";").strip()


def _validate_readonly_select(query: str) -> str:
    """Validates that the query is a single read-only SELECT (or CTE SELECT) statement."""
    cleaned = _strip_sql_comments(query).rstrip(";").strip()
    if not cleaned:
        raise ValueError("Security Violation: Empty SQL query.")

    if ";" in cleaned:
        raise ValueError("Security Violation: Multiple SQL statements are not permitted.")

    lowered = cleaned.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise ValueError("Security Violation: Only SELECT queries are permitted.")

    tokens = set(re.findall(r"\b[a-z_]+\b", lowered))
    forbidden_found = tokens & _FORBIDDEN_SQL_TOKENS
    if forbidden_found:
        first = sorted(forbidden_found)[0].upper()
        raise ValueError(f"Security Violation: '{first}' is strictly forbidden.")

    return cleaned


def _install_sqlite_authorizer(
    conn: sqlite3.Connection,
    allowed_views: Sequence[str],
    allow_unfiltered_count: bool = False,
) -> None:
    """
    Engine-level sandbox via sqlite3.Connection.set_authorizer.
    Permits ONLY SELECT, SQL functions, and READs through the authorized TEMP VIEWs.
    Direct reads of base tables, unauthorized views, sqlite_master, PRAGMA, ATTACH,
    writes, and recursive CTEs are denied by SQLite itself.
    """
    allowed_view_set = set(allowed_views)
    allowed_base_by_view = {
        view: VIEW_SPECS[view]["base_table"] for view in allowed_view_set
    }
    allowed_base_tables = set(allowed_base_by_view.values())

    def _authorizer(
        action: int,
        arg1: Optional[str],
        arg2: Optional[str],
        dbname: Optional[str],
        source: Optional[str],
    ) -> int:
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if arg1 in allowed_view_set:
                return sqlite3.SQLITE_OK
            if source in allowed_view_set and arg1 == allowed_base_by_view[source]:
                return sqlite3.SQLITE_OK
            # SQLite optimizes `SELECT COUNT(*) FROM <view>` when WHERE is `1=1` into
            # a table-count scan (arg2 == "", source == None) on the backing table.
            if (
                allow_unfiltered_count
                and source is None
                and arg2 == ""
                and arg1 in allowed_base_tables
            ):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_DENY

    conn.set_authorizer(_authorizer)


def get_scoped_schema_prompt(role: str, allowed_matters: Sequence[str]) -> str:
    """
    Introspects the live SQLite schema via PRAGMA table_info and samples allowed
    low-cardinality categorical values through matter-scoped TEMP VIEWs so that:
      1. Column names, types, and categorical values stay in sync with the database.
      2. Zero values from walled-off matters or unauthorized tables leak into the prompt.
    """
    allowed_views = ROLE_ALLOWED_VIEWS.get(role, ())
    if not allowed_views:
        return ""

    conn = _open_readonly_connection()
    try:
        cursor = conn.cursor()
        _create_scoped_views(cursor, allowed_views, allowed_matters)
        cursor.execute("PRAGMA query_only = ON")

        sections: List[str] = []
        for view_name in allowed_views:
            spec = VIEW_SPECS[view_name]
            base_table = spec["base_table"]
            categorical_cols = set(spec["categorical_columns"])
            col_notes = spec["column_notes"]

            cursor.execute(f"PRAGMA table_info({base_table})")
            columns_info = cursor.fetchall()

            lines = [f"View `{view_name}` ({spec['description']}):"]
            for col in columns_info:
                col_name = col["name"]
                col_type = col["type"] or "TEXT"
                is_pk = bool(col["pk"])

                meta_parts = [col_type]
                if is_pk:
                    meta_parts.append("Primary Key")
                if col_name in col_notes:
                    meta_parts.append(col_notes[col_name])

                if col_name in categorical_cols:
                    cursor.execute(
                        f"SELECT DISTINCT {col_name} FROM temp.{view_name} "
                        f"WHERE {col_name} IS NOT NULL ORDER BY {col_name} LIMIT ?",
                        (MAX_CATEGORICAL_VALUES,),
                    )
                    distinct_vals = [row[0] for row in cursor.fetchall()]
                    if distinct_vals:
                        formatted_vals = ", ".join(repr(v) for v in distinct_vals)
                        meta_parts.append(f"exact values: [{formatted_vals}]")

                lines.append(f"  - {col_name} ({'; '.join(meta_parts)})")

            sections.append("\n".join(lines))

        return "\n\n".join(sections)
    finally:
        conn.close()


def execute_scoped_sql(
    query: str,
    allowed_matters: List[str],
    allowed_views: Optional[Sequence[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Executes a read-only SELECT query against ethically matter-scoped TEMP VIEWs
    enforced by both SQL validation and SQLite's native authorizer sandbox.

    If allowed_matters contains '*', all rows in authorized views are visible.
    Otherwise, only rows where matter_id == 'NONE' OR matter_id IN (allowed_matters)
    are visible.
    """
    clean_query = _validate_readonly_select(query)
    views_to_expose = (
        tuple(allowed_views)
        if allowed_views is not None
        else tuple(VIEW_SPECS.keys())
    )

    conn = _open_readonly_connection()
    try:
        cursor = conn.cursor()
        _create_scoped_views(cursor, views_to_expose, allowed_matters)

        # Lock the connection read-only and enforce view-only access at the C-engine layer
        cursor.execute("PRAGMA query_only = ON")
        _install_sqlite_authorizer(
            conn,
            views_to_expose,
            allow_unfiltered_count=("*" in allowed_matters),
        )

        # Remap ONLY authorized base table references to their scoped TEMP VIEWs.
        # References to unauthorized base tables remain unmapped and are blocked by the authorizer.
        rewritten_query = clean_query
        for view_name in views_to_expose:
            base_table = VIEW_SPECS[view_name]["base_table"]
            rewritten_query = re.sub(
                rf"\b{re.escape(base_table)}\b",
                view_name,
                rewritten_query,
                flags=re.IGNORECASE,
            )

        cursor.execute(rewritten_query)
        rows = cursor.fetchmany(MAX_RESULT_ROWS)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        results = [dict(row) for row in rows]
        return results, columns
    finally:
        conn.close()


def _generate_sql(question: str, available_schema: str, previous_error: Optional[str] = None) -> str:
    error_guidance = ""
    if previous_error:
        error_guidance = (
            f"\nPrevious SQL attempt failed with SQLite error: {previous_error}\n"
            "Fix the SQL query so it executes cleanly against the exact schema and values above.\n"
        )

    prompt_sql = f"""
You are an expert SQLite engineer. Generate a single SQLite SELECT query to answer the question using ONLY the provided schema and exact categorical values.

Important rules:
1. Only generate a read-only SELECT query (CTEs with WITH are allowed). Never use DROP, DELETE, INSERT, UPDATE, ALTER, PRAGMA, or ATTACH.
2. Views available:
{available_schema}
3. If the user asks about litigation cases, court hearings, or claims, and `litigation_view` is NOT in the views above, output exactly: ROLE_RESTRICTED
4. Use the EXACT categorical values listed in `exact values: [...]` for WHERE filters (for example, 'MSA' instead of 'Master Services Agreement', 'Open' instead of 'Pending').
5. Monetary units are in INR Lakh (1 Crore = 100 Lakh). Convert appropriately if the user asks in Crores.
6. Return ONLY the raw SQL query with no markdown code fences or explanation.
{error_guidance}
User Question: {question}
SQL Query:
"""
    raw_sql = complete(
        prompt_sql,
        system_prompt="You generate strictly raw SQLite SELECT queries without any formatting or explanation.",
    )
    return _extract_sql(raw_sql)


def sql_rag_chain(question: str, role: str, allowed_matters: List[str]) -> Dict[str, Any]:
    """
    Executes the Text-to-SQL RAG pipeline with role-based table restrictions
    and matter-level ethical wall enforcement.
    """
    allowed_views = ROLE_ALLOWED_VIEWS.get(role)
    if not allowed_views:
        return {
            "answer": "SQL RAG is restricted for this role.",
            "sql_query": "",
            "results": [],
            "access_status": "role_restricted",
        }

    # Step 1: Introspect live schema & matter-scoped categorical values
    available_schema = get_scoped_schema_prompt(role, allowed_matters)

    # Step 2: Translate natural language to SQL (with one self-correction retry on OperationalError)
    clean_sql = _generate_sql(question, available_schema)

    if "ROLE_RESTRICTED" in clean_sql.upper():
        return {
            "answer": "As Corporate Counsel, you have access to contracts data only. Litigation data is restricted to General Counsel.",
            "sql_query": "",
            "results": [],
            "access_status": "role_restricted",
        }

    # Step 3: Execute SQL against sandboxed, role- and matter-scoped views
    try:
        results, _ = execute_scoped_sql(clean_sql, allowed_matters, allowed_views=allowed_views)
    except sqlite3.OperationalError as first_err:
        # One self-correction retry if SQLite rejects syntax/column usage
        retry_sql = _generate_sql(question, available_schema, previous_error=str(first_err))
        if "ROLE_RESTRICTED" in retry_sql.upper():
            return {
                "answer": "As Corporate Counsel, you have access to contracts data only. Litigation data is restricted to General Counsel.",
                "sql_query": "",
                "results": [],
                "access_status": "role_restricted",
            }
        try:
            results, _ = execute_scoped_sql(retry_sql, allowed_matters, allowed_views=allowed_views)
            clean_sql = retry_sql
        except sqlite3.DatabaseError as db_err:
            if "not authorized" in str(db_err).lower() or "prohibited" in str(db_err).lower():
                return {
                    "answer": "As Corporate Counsel, you have access to contracts data only. Litigation data is restricted to General Counsel.",
                    "sql_query": "",
                    "results": [],
                    "access_status": "role_restricted",
                }
            return {
                "answer": f"Error executing query: {db_err}",
                "sql_query": retry_sql,
                "results": [],
                "access_status": "error",
            }
        except Exception as err:
            return {
                "answer": f"Error executing query: {err}",
                "sql_query": retry_sql,
                "results": [],
                "access_status": "error",
            }
    except sqlite3.DatabaseError as db_err:
        if "not authorized" in str(db_err).lower() or "prohibited" in str(db_err).lower():
            return {
                "answer": "As Corporate Counsel, you have access to contracts data only. Litigation data is restricted to General Counsel.",
                "sql_query": "",
                "results": [],
                "access_status": "role_restricted",
            }
        return {
            "answer": f"Error executing query: {db_err}",
            "sql_query": clean_sql,
            "results": [],
            "access_status": "error",
        }
    except Exception as err:
        return {
            "answer": f"Error executing query: {err}",
            "sql_query": clean_sql,
            "results": [],
            "access_status": "error",
        }

    # Step 4: Summarize results into a concise legal-department answer
    truncated_note = (
        f" (showing first {MAX_PROMPT_RESULT_ROWS} of {len(results)} rows)"
        if len(results) > MAX_PROMPT_RESULT_ROWS
        else ""
    )
    prompt_answer = f"""
You are CounselBot, the in-house legal AI for Veridian Legal Hub.
Answer the user's question clearly and accurately based on the executed SQL query and results below.
Note: Monetary values are in INR Lakh (1 Crore = 100 Lakh).

User Question: {question}
Executed SQL: {clean_sql}
SQL Results{truncated_note}: {json.dumps(results[:MAX_PROMPT_RESULT_ROWS])}

Give a direct, concise and professional legal-department answer:
"""
    answer = complete(prompt_answer)

    return {
        "answer": answer,
        "sql_query": clean_sql,
        "results": results,
        "access_status": "ok",
    }

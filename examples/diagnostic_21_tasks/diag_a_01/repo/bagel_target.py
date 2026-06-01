def compile_select(sql_parts, columns):
    """Compile SELECT clause assuming exactly 2 columns."""
    # BUG: Assumes rank-2 input (exactly 2 columns)
    col_a, col_b = columns
    return f"SELECT {col_a}, {col_b} FROM {sql_parts['table']}"

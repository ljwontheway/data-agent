"""Data masking rules for sensitive fields."""

import re
from typing import Any


MASKING_RULES = {
    "phone": lambda v: re.sub(r"(\d{3})\d{4}(\d{4})", r"\1****\2", str(v)) if v else v,
    "id_card": lambda v: re.sub(r"(\d{6})\d{8}(\d{4})", r"\1********\2", str(v)) if v else v,
    "email": lambda v: re.sub(r"(.).*(@.*)", r"\1***\2", str(v)) if v else v,
    "bank_card": lambda v: re.sub(r"(\d{4})\d+(\d{4})", r"\1****\2", str(v)) if v else v,
}


def mask_value(value: Any, mask_type: str) -> Any:
    rule = MASKING_RULES.get(mask_type)
    if rule and value:
        return rule(value)
    return value


def mask_data_rows(
    data: list[dict],
    sensitive_columns: dict[str, str],
) -> list[dict]:
    """Apply masking to specified columns in data rows.

    Args:
        data: list of row dicts
        sensitive_columns: {column_name: mask_type}
    """
    if not sensitive_columns:
        return data

    masked = []
    for row in data:
        new_row = dict(row)
        for col, mask_type in sensitive_columns.items():
            if col in new_row:
                new_row[col] = mask_value(new_row[col], mask_type)
        masked.append(new_row)
    return masked

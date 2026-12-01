"""Guards so internal cost fields cannot leave through a client-facing payload."""

FORBIDDEN_KEYS = {
    "cost",
    "markup",
    "margin",
    "profit",
    "labor_rate",
    "labor_hr",
    "labor_hr_unit",
    "material_unit",
    "price_source",
    "sub_unit",
    "overhead",
    "net_profit",
    "passthru",
    "direct",
    "hard",
    "self_cost",
    "cost_per_sf",
    "material",
    "labor",
    "subcontract",
    "remodel_book",
    "house_book",
    "password_hash",
}


def find_forbidden_keys(obj, path="$"):
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in FORBIDDEN_KEYS:
                found.append(f"{path}.{key}")
            found.extend(find_forbidden_keys(value, f"{path}.{key}"))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            found.extend(find_forbidden_keys(value, f"{path}[{i}]"))
    return found

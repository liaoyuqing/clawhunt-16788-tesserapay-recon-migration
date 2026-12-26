import json

from .errors import CliError


def load_config(path):
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except OSError as exc:
        raise CliError("E_CONFIG", "cannot read config: %s" % exc, 2)
    except ValueError as exc:
        raise CliError("E_CONFIG", "invalid config JSON: %s" % exc, 2)
    if not isinstance(cfg, dict) or cfg.get("version") != "3.0":
        raise CliError("E_CONFIG", "config version must be 3.0", 2)
    channels = cfg.get("channels")
    currencies = cfg.get("currencies")
    if not isinstance(channels, list) or not channels:
        raise CliError("E_CONFIG", "channels must be a non-empty list", 2)
    if not isinstance(currencies, list) or not currencies:
        raise CliError("E_CONFIG", "currencies must be a non-empty list", 2)
    exponents = {}
    for item in currencies:
        if not isinstance(item, dict) or not isinstance(item.get("code"), str):
            raise CliError("E_CONFIG", "currency entries need code and minorExponent", 2)
        exp = item.get("minorExponent")
        if not isinstance(exp, int) or exp < 0 or exp > 4:
            raise CliError("E_CONFIG", "invalid minorExponent for %s" % item.get("code"), 2)
        exponents[item["code"]] = exp
    cfg["_exponents"] = exponents
    cfg["_channel_set"] = set(channels)
    cfg["_cutoffs"] = cfg.get("cutoff", {})
    return cfg

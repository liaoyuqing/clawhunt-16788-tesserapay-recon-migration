import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

import psycopg2

from . import __version__
from . import backfill as backfill_mod
from . import cases as cases_mod
from . import cutover as cutover_mod
from . import inbox as inbox_mod
from . import journal as journal_mod
from . import matcher as matcher_mod
from . import outbox as outbox_mod
from . import queries
from . import shadow as shadow_mod
from .config import load_config
from .errors import CliError
from .store import connect, table_exists


def _repo_root():
    return Path(__file__).resolve().parents[2]


def _config_path(args):
    return Path(args.config or os.environ.get("TESSERA_CONFIG") or (_repo_root() / "environment" / "config" / "recon.json"))


def _date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        raise CliError("E_DATE", "invalid date %r (expected YYYY-MM-DD)" % (text,), 2)


def _connect(args):
    return connect(args.dsn or os.environ.get("TESSERA_PG_DSN"))


def _cfg(args):
    return load_config(str(_config_path(args)))


def cmd_init_db(args):
    cfg = _cfg(args)
    schema = Path(args.schema or os.environ.get("TESSERA_SCHEMA") or (_repo_root() / "environment" / "schemas" / "v3.sql"))
    if not schema.exists():
        raise CliError("E_SCHEMA", "schema file not found: %s" % schema, 2)
    conn = _connect(args)
    try:
        conn.autocommit = True
        if table_exists(conn, "recon_config"):
            if not args.force:
                raise CliError("E_DB_EXISTS", "recon_config already exists; refusing to re-initialise", 4)
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA public CASCADE")
                cur.execute("CREATE SCHEMA public")
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(schema.read_text(encoding="utf-8"))
        with conn.cursor() as cur:
            cur.execute("INSERT INTO recon_config (key, value) VALUES ('config', %s::jsonb) ON CONFLICT (key) "
                        "DO UPDATE SET value=EXCLUDED.value, loaded_at=now()",
                        (json.dumps({k: v for k, v in cfg.items() if not k.startswith("_")}),))
        return {"kind": "INIT", "schema": str(schema), "channels": cfg["channels"],
                "currencies": list(cfg["_exponents"])}
    finally:
        conn.close()


def cmd_ingest(args):
    cfg = _cfg(args)
    conn = _connect(args)
    try:
        result = inbox_mod.ingest_path(conn, cfg, args.file)
        return result
    finally:
        conn.close()


def cmd_match(args):
    cfg = _cfg(args)
    conn = _connect(args)
    try:
        result = matcher_mod.run_match(conn, cfg, _date(args.date), args.channel)
        conn.commit()
        return {"kind": "MATCH", "businessDate": args.date, **result}
    finally:
        conn.close()


def cmd_case(args):
    cfg = _cfg(args)
    conn = _connect(args)
    try:
        if args.case_command == "show":
            return {"kind": "CASE", "case": cases_mod.show(conn, args.id)}
        if args.case_command == "list":
            return {"kind": "CASES", "cases": cases_mod.list_cases(conn, args.status, args.channel)}
        if args.case_command == "approve":
            return {"kind": "CASE", "case": cases_mod.approve(conn, args.id, args.actor, args.version,
                                                               args.adjustment_minor, args.reason, cfg)}
        if args.case_command == "close":
            return {"kind": "CASE", "case": cases_mod.close(conn, args.id, args.actor, args.version)}
        if args.case_command == "reopen":
            return {"kind": "CASE", "case": cases_mod.reopen(conn, args.id, args.actor, args.version, args.reason)}
    finally:
        conn.close()


def cmd_journal(args):
    conn = _connect(args)
    try:
        if args.journal_command == "post":
            result = journal_mod.post(conn, args.case_id, args.key, args.actor, _cfg(args))
            return result
        return queries.journal(conn)
    finally:
        conn.close()


def cmd_outbox(args):
    conn = _connect(args)
    try:
        if args.outbox_command == "dispatch":
            return outbox_mod.dispatch(conn, _cfg(args), args.limit, args.mysql_url)
        return queries.outbox(conn)
    finally:
        conn.close()


def cmd_backfill(args):
    cfg = _cfg(args)
    conn = _connect(args)
    try:
        if args.backfill_command == "list":
            return queries.backfill(conn)
        return backfill_mod.run(conn, cfg, _date(args.start), _date(args.end), args.mysql_url, args.resume)
    finally:
        conn.close()


def cmd_shadow(args):
    cfg = _cfg(args)
    conn = _connect(args)
    try:
        if args.shadow_command == "run":
            return shadow_mod.run(conn, cfg, _date(args.start), _date(args.end), args.mysql_url)
        if args.shadow_command == "status":
            out = []
            for ch in cfg["channels"]:
                with conn.cursor() as cur:
                    cur.execute("SELECT max(business_date) FROM shadow_days WHERE channel=%s", (ch,))
                    last = cur.fetchone()[0]
                out.append({"channel": ch, "lastDate": last.isoformat() if last else None,
                            "cleanStreak": shadow_mod.clean_streak(conn, cfg, ch, last) if last else 0})
            return {"kind": "SHADOW_STATUS", "required": int(cfg["shadow"]["minConsecutiveCleanDays"]),
                    "channels": out}
        return queries.shadow(conn, args.limit)
    finally:
        conn.close()


def cmd_cutover(args):
    cfg = _cfg(args)
    conn = _connect(args)
    try:
        if args.cutover_command == "stage":
            return cutover_mod.stage(conn, args.channel, _date(args.date))
        if args.cutover_command == "live":
            return cutover_mod.live(conn, cfg, args.channel, _date(args.date))
        if args.cutover_command == "rollback":
            return cutover_mod.rollback(conn, cfg, args.channel, args.reason,
                                        _date(args.date) if args.date else None, args.mysql_url)
        if args.cutover_command == "status":
            return cutover_mod.status(conn, cfg["channels"])
    finally:
        conn.close()


def cmd_recon(args):
    conn = _connect(args)
    try:
        return queries.recon(conn, _date(args.date))
    finally:
        conn.close()


def cmd_summary(args):
    conn = _connect(args)
    try:
        return queries.summary(conn)
    finally:
        conn.close()


def cmd_backfill_list(args):
    conn = _connect(args)
    try:
        return queries.backfill(conn)
    finally:
        conn.close()


def build_parser():
    p = argparse.ArgumentParser(prog="tesserarecon", description="TesseraPay reconciliation v3")
    p.add_argument("--config")
    p.add_argument("--dsn")
    p.add_argument("--mysql-url")
    p.add_argument("--pretty", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init-db")
    s.add_argument("--schema")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_init_db)

    s = sub.add_parser("ingest")
    s.add_argument("--file", required=True)
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("match")
    s.add_argument("--date", required=True)
    s.add_argument("--channel")
    s.set_defaults(func=cmd_match)

    s = sub.add_parser("case")
    csub = s.add_subparsers(dest="case_command", required=True)
    q = csub.add_parser("show"); q.add_argument("--id", type=int, required=True)
    q = csub.add_parser("list"); q.add_argument("--status"); q.add_argument("--channel")
    q = csub.add_parser("approve")
    q.add_argument("--id", type=int, required=True); q.add_argument("--actor", required=True)
    q.add_argument("--version", type=int, default=1); q.add_argument("--adjustment-minor", type=int, required=True)
    q.add_argument("--reason", default="reviewer approved")
    q = csub.add_parser("close")
    q.add_argument("--id", type=int, required=True); q.add_argument("--actor", required=True)
    q.add_argument("--version", type=int, default=2)
    q = csub.add_parser("reopen")
    q.add_argument("--id", type=int, required=True); q.add_argument("--actor", required=True)
    q.add_argument("--version", type=int, default=3); q.add_argument("--reason", default="reopened")
    s.set_defaults(func=cmd_case)

    s = sub.add_parser("journal")
    jsub = s.add_subparsers(dest="journal_command", required=True)
    q = jsub.add_parser("post")
    q.add_argument("--case-id", type=int, required=True); q.add_argument("--key", required=True)
    q.add_argument("--actor", default="checker")
    jsub.add_parser("list")
    s.set_defaults(func=cmd_journal)

    s = sub.add_parser("outbox")
    osub = s.add_subparsers(dest="outbox_command", required=True)
    q = osub.add_parser("dispatch"); q.add_argument("--limit", type=int, default=100)
    q.add_argument("--mysql-url", default=argparse.SUPPRESS)
    osub.add_parser("list")
    s.set_defaults(func=cmd_outbox)

    s = sub.add_parser("backfill")
    bsub = s.add_subparsers(dest="backfill_command", required=True)
    q = bsub.add_parser("run")
    q.add_argument("--from", dest="start", required=True); q.add_argument("--to", dest="end", required=True)
    q.add_argument("--resume", action="store_true")
    q.add_argument("--mysql-url", default=argparse.SUPPRESS)
    bsub.add_parser("list")
    s.set_defaults(func=cmd_backfill)

    s = sub.add_parser("shadow")
    ssub = s.add_subparsers(dest="shadow_command", required=True)
    q = ssub.add_parser("run"); q.add_argument("--from", dest="start", required=True); q.add_argument("--to", dest="end", required=True)
    ssub.add_parser("status")
    q = ssub.add_parser("list"); q.add_argument("--limit", type=int, default=100)
    s.set_defaults(func=cmd_shadow)

    s = sub.add_parser("cutover")
    c2 = s.add_subparsers(dest="cutover_command", required=True)
    q = c2.add_parser("stage"); q.add_argument("--channel", required=True); q.add_argument("--date", required=True)
    q = c2.add_parser("live"); q.add_argument("--channel", required=True); q.add_argument("--date", required=True)
    q = c2.add_parser("rollback"); q.add_argument("--channel", required=True); q.add_argument("--reason", required=True)
    q.add_argument("--date")
    q.add_argument("--mysql-url", default=argparse.SUPPRESS)
    c2.add_parser("status")
    s.set_defaults(func=cmd_cutover)

    s = sub.add_parser("recon"); s.add_argument("--date", required=True); s.set_defaults(func=cmd_recon)
    s = sub.add_parser("summary"); s.set_defaults(func=cmd_summary)
    s = sub.add_parser("backfill-list"); s.set_defaults(func=cmd_backfill_list)
    s = sub.add_parser("version"); s.set_defaults(func=lambda a: {"kind": "VERSION", "version": __version__})
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
        code = 0
    except CliError as exc:
        result = {"error": exc.as_dict()}
        code = exc.exit_code
    except psycopg2.OperationalError as exc:
        result = {"error": {"code": "E_DB", "message": "database unavailable: %s" % str(exc).strip()}}
        code = 5
    except Exception as exc:
        if os.environ.get("TESSERA_DEBUG"):
            raise
        result = {"error": {"code": "E_INTERNAL", "message": "%s: %s" % (type(exc).__name__, exc)}}
        code = 1
    sys.stdout.write(json.dumps(result, sort_keys=True, indent=2 if args.pretty else None, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return code

"""Commands whose effect cannot be undone (`ck guard bash`): databases, migrations, cloud data, volumes, disks and work
that git does not have. The decision follows `safety.guards.bash` (`ask` by default), like the other risky commands.

A repository is no special case: folders that git ignores (build output, dependencies) and committed files may be
deleted, because they can be rebuilt or restored; the guard asks only when a bulk delete would lose uncommitted work."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

# Every pattern for `rm` starts a search at each `rm`, also at the one in an option, and `-rm` cannot be skipped: in a
# Makefile it runs rm. So the patterns search a long list of options with only the first and the last of the same ones:
# they ask whether an option is there, or whether it stands before another one or at the end.
RM_OPTIONS = re.compile(r"\brm(?:[ \t]+-[\w-]+(?=[ \t])){20,}", re.I)

# Looked up in the command without the content of quotes, so words in a commit message or a search do not count.
COMMANDS = [
    (r"\b(dropdb|dropuser)\b|\bmysqladmin\b[^;&|]*\bdrop\b|\bredis-cli\b[^;&|]*\bflush(all|db)\b",
     "deleting a database or all its data"),
    (r"\bprisma\s+(migrate\s+reset|db\s+push\b[^;&|]*--(force-reset|accept-data-loss))|"
     r"\bmanage\.py\s+(flush|reset_db|sqlflush|migrate\s+\w+\s+zero)\b|"
     r"\b(rails|rake)\s+db:(drop|reset|purge|truncate_all|schema:load|migrate:reset)|"
     r"\bartisan\s+(migrate:(fresh|refresh|reset)|db:wipe)|\bsequelize(-cli)?\s+db:(drop|migrate:undo:all)|"
     r"\btypeorm\b[^;&|]*\bschema:drop\b|\bknex\s+migrate:rollback\b[^;&|]*--all|\balembic\b[^;&|]*\bdowngrade\s+base\b|"
     r"\bflyway\b[^;&|]*\sclean\b|flywayClean|\bliquibase\b[^;&|]*\bdrop-?all\b|\bdotnet\s+ef\s+database\s+drop\b|"
     r"\bdoctrine:(database|schema):drop\b|\bsupabase\s+db\s+reset\b|\bmix\s+ecto\.(drop|reset)\b|"
     r"\bdiesel\s+database\s+(reset|drop)\b", "a migration tool that deletes the data"),
    (r"\baws\s+s3\s+(rm\b[^;&|]*--recursive|rb\b|sync\b[^;&|]*--delete)|"
     r"\baws\s+[^;&|]*\s(delete|terminate|purge|deregister|schedule-key-deletion)(-[\w-]+)?(\s|$)|"
     r"\b(gcloud|az|doctl|linode-cli|flyctl|fly|heroku|vercel|netlify|wrangler|oci|scw|hcloud)\s[^;&|]*"
     r"(^|\s|:)(delete|destroy|purge|reset|remove)(\s|$)|\bgsutil\b[^;&|]*\s(rm|rb)\b|\bgcloud\s+storage\s+rm\b|"
     r"\bbq\s[^;&|]*\brm\b|\bgh\s+(repo|release|secret|variable)\s+delete\b", "deleting cloud resources or data"),
    (r"\b(pulumi|cdk|tofu|terragrunt|vagrant)\s[^;&|]*\bdestroy\b|\b(serverless|sls)\s+remove\b|\bkubectl\s+drain\b",
     "destroying infrastructure"),
    (r"\b(docker|podman)\s+(volume\s+(rm|remove|prune)|system\s+prune)\b|"
     r"\b(docker|podman)([\s-]compose)\b[^;&|]*\sdown\b[^;&|]*\s(-v|--volumes)\b", "deleting container volumes or data"),
    (r"\bgit\s+(checkout|restore)\s+(?![^;&|]*--staged)(?:-\S+\s+)*(?:--\s+)?(\.|:/|\*)(\s|$|[;&|)])|"
     r"\bgit\s+(checkout\s+(-f|--force)|switch\s+(-f|--force|--discard-changes))\b|\bgit\s+stash\s+(clear|drop)\b|"
     r"\bgit\s+worktree\s+remove\b[^;&|]*\s(-f|--force)\b", "discarding work that is not committed"),
    (r"\bgit\s+(filter-branch|filter-repo)\b|\bgit\s+reflog\s+(expire|delete)\b|\bgit\s+gc\b[^;&|]*--prune=(now|all)|"
     r"\bgit\s+update-ref\s+-d\b", "rewriting or deleting git history"),
    (r"\bxargs\b[^;&|]*\s(rm|shred|unlink)\b|\bparallel\b[^;&|]*\srm\b", "deleting a list of files (xargs rm)"),
    (r"\brm\s+(?=(?:-[\w-]+\s+)*-(?:-recursive|\w*[rR]\w*)\s)(?:-[\w-]+\s+)*[\"']?\$\{?\w+\}?[\"']?/\*?(\s|$|[;&|])",
     "rm -r on a variable: with an empty value it deletes from the root directory"),
    (r"(^|[;&|(]\s*)(shutdown|reboot|halt|poweroff|Stop-Computer|Restart-Computer)\b", "shutting down the machine"),
    (r"\b(wipefs|sgdisk|fdisk|parted|Format-Volume|Clear-Disk)\b(?!\s+-l\b)|\bdiskutil\s+(erase|partition)\w*|"
     r"\b(zpool|zfs)\s+destroy\b|\b(lvremove|vgremove)\b", "operations on disks and partitions"),
]
_COMMANDS = [(re.compile(p, re.I), r) for p, r in COMMANDS]

# Programs that run SQL or database commands given in quotes, a heredoc, a pipe or a file.
CLIENT = re.compile(r"\b(psql|pgcli|mysql|mariadb|mycli|sqlite3|litecli|sqlcmd|sqlplus|osql|cockroach|clickhouse(-client)?|"
                    r"duckdb|snowsql|snow|bq|cqlsh|usql|mongosh?|redis-cli|trino|presto|hive|beeline|databricks)\b|"
                    r"\b(python[\d.]*|py|node|ruby|perl|php|deno|bun)\b[^;&|]*\s-{1,2}(c|e|r|eval|command)\b|"
                    r"\b(rails|manage\.py|artisan)\s+(runner|shell|dbshell|db|tinker)\b", re.I)
SQL = re.compile(
    r"\bDROP\s+(DATABASE|SCHEMA|TABLE|TABLESPACE|VIEW|MATERIALIZED|ROLE|USER|OWNED|KEYSPACE|COLLECTION|INDEX|SEQUENCE)\b|"
    r"\bTRUNCATE\s+(TABLE\s+)?[\w\"`\[.]+|"
    r"\bdropDatabase\s*\(|\.drop\s*\(\s*\)|\.(deleteMany|remove)\s*\(\s*(\{\s*\})?\s*\)|\bFLUSH(ALL|DB)\b", re.I)
SQL_ALTER = re.compile(r"\bALTER\s+TABLE\b", re.I)
SQL_DROP = re.compile(r"\bDROP\b", re.I)
SQL_CHANGE = re.compile(r"\bDELETE\s+FROM\b|\bUPDATE\s+(ONLY\s+)?[\w\"`\[\].]+\s+SET\b", re.I)
SQL_WHERE = re.compile(r"\bWHERE\b", re.I)
SQL_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
SQL_FILE = re.compile(r"(?:\s-f\s*|--file[=\s]|<\s*|\s-i\s*|\.read\s+|\bcat\s+|\bsource\s+|@)[\"']?([^\s\"'<>;&|]+\.\w+)")
SQL_REASON = "destructive SQL or database command"
MAX_SQL = 2_000_000

BULK = re.compile(r"\brm\s+(?:-[\w-]+\s+)*-(?:-recursive\b|\w*[rR])|"
                  r"\b(?:Remove-Item|ri|rd|rmdir|del|erase)\b[^;&|]*\s(?:-r(?:ec(?:urse)?)?\b|/s\b)", re.I)
RMTREE = re.compile(r"\brmtree\s*\(|\brm(?:Sync)?\s*\([^)]*recursive")          # in code, also from a heredoc
CODE = re.compile(r"\b(python[\d.]*|py|node|ruby|perl|php|deno|bun)\b", re.I)
FIND = re.compile(r"\bfind\s[^;&|]*(?:-delete\b|-exec(?:dir)?\s+(?:rm|shred|unlink)\b)")
FIND_FILTER = re.compile(r"\s-(?:i?name|i?path|i?regex|empty|size|[acm]?newer\w*|[acm](?:time|min))\b")


def shorten(cmd: str) -> str:
    def keep(m: re.Match) -> str:
        words = m.group(0).split()
        last = {w: i for i, w in enumerate(words)}
        first = {w: i for i, w in reversed(list(enumerate(words)))}
        return " ".join(w for i, w in enumerate(words) if i in (first[w], last[w]))
    return RM_OPTIONS.sub(keep, cmd)


def destroys_data(text: str) -> bool:
    """SQL that deletes data. One pass per statement: a file of 2 MB has to be read in time."""
    if SQL.search(text):
        return True
    for statement in text.split(";"):
        alter = SQL_ALTER.search(statement)
        if alter and SQL_DROP.search(statement, alter.end()):
            return True
        change = None
        for change in SQL_CHANGE.finditer(statement):
            pass
        if change and not SQL_WHERE.search(statement, change.end()):       # the last one: a WHERE after it covers all
            return True
    return False


def _sql(cmd: str, bare: str, cwd: Path) -> bool:
    if not CLIENT.search(bare):
        return False
    if destroys_data(SQL_COMMENT.sub(" ", cmd) if "\n" in cmd else cmd):
        return True
    for name in SQL_FILE.findall(cmd):
        try:
            if not (cwd / name).is_file():
                continue                 # not there (or a pipe): nothing to read
            with open(cwd / name, encoding="utf-8", errors="replace") as f:
                if destroys_data(SQL_COMMENT.sub(" ", f.read(MAX_SQL))):
                    return True
        except (OSError, ValueError):
            continue
    return False


def everything(cmd: str) -> bool:
    """`find . -delete` without a filter: the same as `rm -rf .`."""
    return any(not FIND_FILTER.search(m.group(0)) and re.match(r"find\s+(?:-[HLP]\s+)*(?:\.\.?/?|/|~/?)\s", m.group(0))
               for m in FIND.finditer(cmd))


def _uncommitted(root: Path, targets: list[Path]) -> str | None:
    """The reason to ask about the first directory to delete with changes or new files that git does not have
    (ignored files do not count). A directory that git does not answer about in time counts too: the human decides."""
    for t in targets:
        if not t.is_dir() or t.is_symlink():
            continue
        try:
            rel = t.relative_to(root).as_posix()
            r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=normal", "--", rel], cwd=root,
                               capture_output=True, timeout=4)        # less than the guard has for the whole check
        except subprocess.TimeoutExpired:
            return f"deleting {rel}: git did not say in time whether it has changes that are not committed"
        except (ValueError, OSError):
            continue
        if r.returncode == 0 and r.stdout.strip():
            return f"deleting {rel} with changes that are not committed (git cannot restore them)"
    return None


def check(cmd: str, bare: list[str], targets: list[Path], root: Path | None, cwd: Path) -> list[str]:
    """Reasons to ask. `bare`: variants of the command without the text of heredocs and quotes; `targets`: paths
    the command writes or deletes."""
    hits = [reason for rx, reason in _COMMANDS if any(rx.search(v) for v in bare)]
    if any(_sql(cmd, v, cwd) for v in bare):
        hits.append(SQL_REASON)
    if root is not None and (any(BULK.search(v) or (CODE.search(v) and RMTREE.search(cmd)) for v in bare)
                             or any(not FIND_FILTER.search(m.group(0)) for v in bare for m in FIND.finditer(v))):
        reason = _uncommitted(root, targets)
        if reason:
            hits.append(reason)
    return hits

"""Optional submission evidence. Never join answer values to bulk reads or exports."""

from __future__ import annotations

import json
import os
import re
import stat
import unicodedata

from . import connector_vault, database, store, tracker

MAX_BYTES = 64 * 1024
MAX_FIELDS = 40
_WARNING = "Leave out passwords, keys, codes, government IDs, financial account details and personal demographics."
_PROTECTED = re.compile(
    r"password|passphrase|security question|one time|verification code|birth|credit card|debit card|"
    r"bank (?:account|details)|aadh?aar|passport|national id|social security|tax id|pan (?:number|card)|"
    r"api key|private key|access token|authorization header|secret|cookie|"
    r"\b(?:ssn|otp|pin|cvv|dob|pan|gender|sex|race|ethnicity|religion|caste|disability|"
    r"disabilities|sexual orientation|veteran|marital status|medical|health|token)\b"
)
_SECRETS = re.compile(
    r"(?i)(?:\b(?:bearer\s+|sk-|github_pat_|ghp_|xox[baprs]-|eyJ)[a-z0-9_\-./+]{10,}|"
    r"(?:password|passphrase|token|secret|api[_ -]?key|authorization|cookie)\s*[:=]|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\b\d{3}-\d{2}-\d{4}\b|"
    r"\b[A-Z]{5}[0-9]{4}[A-Z]\b|(?<![\d+])(?:\d[ -]?){12,19}\b)"
)


def _protect(raw, encrypt):
    """Match the connector vault on Windows and hosted. Keep a separate POSIX key off DB."""
    try:
        if database.hosted() or os.name == "nt":
            return connector_vault._codec(raw, encrypt)
        from cryptography.fernet import Fernet, InvalidToken

        folder = connector_vault.directory()
        key = folder / "application-answers.key"
        if encrypt:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        meta = folder.lstat()
        if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
            raise OSError
        if encrypt and not key.exists():
            try:
                with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
                    f.write(Fernet.generate_key())
            except FileExistsError:
                pass
        with os.fdopen(os.open(key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
                raise OSError
            cipher = Fernet(f.read(45))
        try:
            return cipher.encrypt(raw) if encrypt else cipher.decrypt(raw)
        except InvalidToken:
            raise OSError from None
    except (OSError, ImportError, ValueError):
        raise ValueError("Cannot access this workspace’s private answer key.") from None


def validate(answers):
    if not isinstance(answers, list) or not 1 <= len(answers) <= MAX_FIELDS:
        raise ValueError(f"Enter between 1 and {MAX_FIELDS} question and answer pairs.")
    for pair in answers:
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                or not all(isinstance(item, str) and item.strip() for item in pair)):
            raise ValueError("Enter both the question and the submitted answer in every row.")
        key, value = pair
        if len(key) > 300 or len(value) > 12000 or any(
                (ord(c) < 32 and c not in "\r\n\t") or 0xd800 <= ord(c) <= 0xdfff for c in key + value):
            raise ValueError("Check the field lengths and remove unsupported characters.")
        label = re.sub(r"[_\W]+", " ", unicodedata.normalize("NFKC", key).casefold())
        if _PROTECTED.search(label) or _SECRETS.search(unicodedata.normalize("NFKC", key + "\n" + value)):
            raise ValueError(_WARNING)
    if len(json.dumps(answers, ensure_ascii=False).encode()) > MAX_BYTES:
        raise ValueError("Keep the submitted answers under 64 KiB.")


def parse(raw):
    try:
        if len(raw) > MAX_BYTES * 6:
            raise ValueError
        return json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("Check the submitted answers.") from None


def save(conn, app_id, answers, *, consent):
    """Call within a tracker write session, only after recording an actual submission."""
    if consent is not True:
        raise ValueError("Confirm that you want to save these answers.")
    validate(answers)
    if not tracker.row(conn, app_id)["applied_at"]:
        raise ValueError("Record the actual submission before saving answers.")
    if conn.execute("SELECT 1 FROM tracker_answers WHERE app=?", (app_id,)).fetchone():
        raise ValueError("Answers are already recorded. Remove that copy before replacing it.")
    payload = json.dumps([app_id, answers], ensure_ascii=False).encode()
    conn.execute("INSERT INTO tracker_answers (app, saved, content) VALUES (?, ?, ?)",
                 (app_id, store.now(), _protect(payload, True)))
    tracker.log(conn, app_id, "Submitted answers saved", f"{len(answers)} fields")


def read(conn, app_id):
    row = conn.execute("SELECT content FROM tracker_answers WHERE app=?", (app_id,)).fetchone()
    if not row:
        raise KeyError(app_id)
    identity, answers = json.loads(_protect(bytes(row[0]), False))
    if identity != app_id:
        raise ValueError("These answers do not belong to this application.")
    return answers


def remove(conn, app_id):
    if not conn.execute("SELECT 1 FROM tracker_answers WHERE app=?", (app_id,)).fetchone():
        raise KeyError(app_id)
    conn.execute("DELETE FROM tracker_answers WHERE app=?", (app_id,))
    tracker.log(conn, app_id, "Submitted answers removed", "Removed from this workspace")

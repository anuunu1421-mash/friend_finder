"""MySQL database layer with atomic transactions for Christmas Friend Finder."""

from contextlib import contextmanager
import secrets
from typing import Any

import pymysql
from pymysql.cursors import DictCursor

from config import Config


class AssignmentError(Exception):
    """Domain error raised when a participant cannot login or spin."""

    def __init__(self, message: str, status_code: int = 400, code: str = "error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def normalize_name(name: str) -> str:
    """Trim surrounding whitespace and collapse internal whitespace."""
    return " ".join((name or "").strip().split())


def _connect(include_db: bool = True) -> pymysql.Connection:
    """Create a new PyMySQL connection with InnoDB-friendly defaults."""
    kwargs: dict[str, Any] = {
        "host": Config.DB_HOST,
        "port": Config.DB_PORT,
        "user": Config.DB_USER,
        "password": Config.DB_PASSWORD,
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "autocommit": False,
        "connect_timeout": 10,
        "read_timeout": 15,
        "write_timeout": 15,
    }
    if Config.DB_SSL_CA:
        kwargs["ssl"] = {"ca": Config.DB_SSL_CA}
    elif Config.DB_SSL_MODE.upper() in ("REQUIRED", "VERIFY_CA", "VERIFY_IDENTITY", "TRUE", "1"):
        kwargs["ssl"] = {"check_hostname": Config.DB_SSL_MODE.upper() == "VERIFY_IDENTITY"}
    if include_db:
        kwargs["database"] = Config.DB_NAME
    return pymysql.connect(**kwargs)


@contextmanager
def get_connection(include_db: bool = True):
    """Yield a managed MySQL connection and ensure clean close."""
    conn = _connect(include_db=include_db)
    try:
        yield conn
    finally:
        conn.close()


def check_db_health() -> bool:
    """Verify MySQL connectivity for production healthchecks."""
    try:
        with get_connection(include_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True
    except Exception:
        return False


def init_db(seed_defaults: bool = True) -> None:
    """Ensure the database, tables, view, and initial participants exist."""
    try:
        conn_check = _connect(include_db=True)
        conn_check.close()
    except pymysql.err.OperationalError as err:
        # 1049 = Unknown database; create it only when not already provisioned (e.g. local MySQL).
        if err.args and err.args[0] == 1049:
            with get_connection(include_db=False) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        f"CREATE DATABASE IF NOT EXISTS `{Config.DB_NAME}` "
                        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                    )
                conn.commit()
        else:
            raise

    with get_connection(include_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Participants (
                    participant_id INT AUTO_INCREMENT PRIMARY KEY,
                    participant_name VARCHAR(100) NOT NULL,
                    has_drawn BOOLEAN NOT NULL DEFAULT FALSE,
                    is_available BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE KEY uq_participant_name (participant_name)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Friend_Assignments (
                    assignment_id INT AUTO_INCREMENT PRIMARY KEY,
                    giver_id INT NOT NULL,
                    receiver_id INT NOT NULL,
                    assigned_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE KEY uq_giver (giver_id),
                    UNIQUE KEY uq_receiver (receiver_id),
                    CONSTRAINT fk_assignments_giver
                        FOREIGN KEY (giver_id) REFERENCES Participants(participant_id)
                        ON DELETE CASCADE,
                    CONSTRAINT fk_assignments_receiver
                        FOREIGN KEY (receiver_id) REFERENCES Participants(participant_id)
                        ON DELETE CASCADE,
                    CONSTRAINT chk_no_self_assignment CHECK (giver_id <> receiver_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute(
                """
                CREATE OR REPLACE VIEW Available_Participants AS
                SELECT participant_id, participant_name
                FROM Participants
                WHERE is_available = TRUE
                """
            )

            if seed_defaults:
                cur.execute("SELECT COUNT(*) AS cnt FROM Participants")
                if cur.fetchone()["cnt"] == 0:
                    for name in Config.DEFAULT_PARTICIPANTS:
                        clean = normalize_name(name)
                        if clean:
                            cur.execute(
                                "INSERT INTO Participants (participant_name) VALUES (%s)",
                                (clean,),
                            )
        conn.commit()


def get_participant_by_name(name: str) -> dict[str, Any] | None:
    """Fetch a participant by case-insensitive trimmed name."""
    clean = normalize_name(name)
    if not clean:
        return None
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT participant_id, participant_name, has_drawn, is_available
                FROM Participants
                WHERE LOWER(participant_name) = LOWER(%s)
                LIMIT 1
                """,
                (clean,),
            )
            return cur.fetchone()


def get_participant_by_id(participant_id: int) -> dict[str, Any] | None:
    """Fetch a participant by primary key."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT participant_id, participant_name, has_drawn, is_available
                FROM Participants
                WHERE participant_id = %s
                LIMIT 1
                """,
                (participant_id,),
            )
            return cur.fetchone()


def get_available_participants_for(giver_id: int) -> list[dict[str, Any]]:
    """Return available receivers excluding the logged-in giver without altering DB."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.participant_id, p.participant_name
                FROM Participants p
                WHERE p.is_available = TRUE
                  AND p.participant_id <> %s
                  AND NOT EXISTS (
                      SELECT 1
                      FROM Friend_Assignments fa
                      WHERE fa.receiver_id = p.participant_id
                  )
                ORDER BY p.participant_id ASC
                """,
                (giver_id,),
            )
            return list(cur.fetchall())


def get_assignment_for_giver(giver_id: int) -> dict[str, Any] | None:
    """Return the assigned receiver details for a giver, if one exists."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    fa.assignment_id,
                    fa.giver_id,
                    fa.receiver_id,
                    fa.assigned_at,
                    g.participant_name AS giver_name,
                    r.participant_name AS receiver_name
                FROM Friend_Assignments fa
                JOIN Participants g ON g.participant_id = fa.giver_id
                JOIN Participants r ON r.participant_id = fa.receiver_id
                WHERE fa.giver_id = %s
                LIMIT 1
                """,
                (giver_id,),
            )
            return cur.fetchone()


def perform_atomic_spin(giver_id: int) -> dict[str, Any]:
    """Atomically select, assign, and persist a Christmas friend for giver_id.

    Uses InnoDB row locking in deterministic participant_id order so concurrent
    spins cannot assign the same receiver twice or create lock-order deadlocks.
    """
    with get_connection() as conn:
        try:
            with conn.cursor() as cur:
                # Lock all participant rows in deterministic order to serialize
                # concurrent spins without deadlocks.
                cur.execute(
                    """
                    SELECT participant_id, participant_name, has_drawn, is_available
                    FROM Participants
                    ORDER BY participant_id ASC
                    FOR UPDATE
                    """
                )
                all_participants = list(cur.fetchall())
                by_id = {row["participant_id"]: row for row in all_participants}

                giver = by_id.get(giver_id)
                if giver is None:
                    conn.rollback()
                    raise AssignmentError(
                        "Participant record not found.",
                        status_code=404,
                        code="not_found",
                    )

                cur.execute(
                    "SELECT assignment_id FROM Friend_Assignments WHERE giver_id = %s FOR UPDATE",
                    (giver_id,),
                )
                existing_assignment = cur.fetchone()
                if giver["has_drawn"] or existing_assignment is not None:
                    conn.rollback()
                    raise AssignmentError(
                        f"{giver['participant_name']} has already drawn a Christmas Friend and cannot spin again.",
                        status_code=409,
                        code="already_drawn",
                    )

                cur.execute("SELECT receiver_id FROM Friend_Assignments FOR UPDATE")
                assigned_receiver_ids = {row["receiver_id"] for row in cur.fetchall()}

                available_all = [
                    row
                    for row in all_participants
                    if row["is_available"] and row["participant_id"] not in assigned_receiver_ids
                ]
                candidates = [
                    row for row in available_all if row["participant_id"] != giver_id
                ]

                if not candidates:
                    conn.rollback()
                    raise AssignmentError(
                        "No eligible Christmas Friends remain in the selection pool.",
                        status_code=409,
                        code="no_candidates",
                    )

                # Prevent final-participant self-assignment deadlock when 2 givers remain.
                remaining_giver_ids = [
                    row["participant_id"]
                    for row in all_participants
                    if not row["has_drawn"]
                ]
                if len(remaining_giver_ids) == 2:
                    other_id = next(
                        pid for pid in remaining_giver_ids if pid != giver_id
                    )
                    other_in_pool = any(
                        c["participant_id"] == other_id for c in candidates
                    )
                    giver_in_pool = any(
                        r["participant_id"] == giver_id for r in available_all
                    )
                    if other_in_pool and not giver_in_pool:
                        candidates = [
                            c for c in candidates if c["participant_id"] == other_id
                        ]

                chosen = secrets.choice(candidates)
                receiver_id = chosen["participant_id"]

                cur.execute(
                    """
                    INSERT INTO Friend_Assignments (giver_id, receiver_id)
                    VALUES (%s, %s)
                    """,
                    (giver_id, receiver_id),
                )
                cur.execute(
                    "UPDATE Participants SET has_drawn = TRUE WHERE participant_id = %s",
                    (giver_id,),
                )
                cur.execute(
                    "UPDATE Participants SET is_available = FALSE WHERE participant_id = %s",
                    (receiver_id,),
                )
            conn.commit()
            return {
                "giver_id": giver_id,
                "giver_name": giver["participant_name"],
                "receiver_id": receiver_id,
                "receiver_name": chosen["participant_name"],
            }
        except AssignmentError:
            raise
        except Exception:
            conn.rollback()
            raise


def list_participants_status() -> list[dict[str, Any]]:
    """Return participant status without revealing any giver-to-receiver pairings."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT participant_id, participant_name, has_drawn, is_available, created_at
                FROM Participants
                ORDER BY participant_id ASC
                """
            )
            return list(cur.fetchall())


def add_participant(name: str) -> dict[str, Any]:
    """Register a new participant after duplicate and length validation."""
    clean = normalize_name(name)
    if not clean:
        raise AssignmentError("Participant name cannot be empty.", status_code=400)
    if len(clean) > 100:
        raise AssignmentError(
            "Participant name must be 100 characters or fewer.", status_code=400
        )

    with get_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT participant_id FROM Participants
                    WHERE LOWER(participant_name) = LOWER(%s)
                    """,
                    (clean,),
                )
                if cur.fetchone():
                    conn.rollback()
                    raise AssignmentError(
                        f"'{clean}' is already registered on the guest list.",
                        status_code=409,
                    )

                cur.execute(
                    "INSERT INTO Participants (participant_name) VALUES (%s)",
                    (clean,),
                )
                new_id = cur.lastrowid
            conn.commit()
            return {
                "participant_id": new_id,
                "participant_name": clean,
                "has_drawn": False,
                "is_available": True,
            }
        except AssignmentError:
            raise
        except pymysql.err.IntegrityError:
            conn.rollback()
            raise AssignmentError(
                f"'{clean}' is already registered on the guest list.",
                status_code=409,
            )


def remove_participant(participant_id: int) -> None:
    """Remove a participant only if no assignments involve them."""
    with get_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM Friend_Assignments",
                )
                if cur.fetchone()["cnt"] > 0:
                    conn.rollback()
                    raise AssignmentError(
                        "Cannot remove participants once draws have begun. Reset the event first.",
                        status_code=409,
                    )
                cur.execute(
                    "DELETE FROM Participants WHERE participant_id = %s",
                    (participant_id,),
                )
                if cur.rowcount == 0:
                    conn.rollback()
                    raise AssignmentError("Participant not found.", status_code=404)
            conn.commit()
        except AssignmentError:
            raise
        except Exception:
            conn.rollback()
            raise


def reset_event(participant_names: list[str] | None = None) -> None:
    """Clear all assignments and reset draw/availability flags (optionally replacing names)."""
    with get_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM Friend_Assignments")
                if participant_names is not None:
                    cleaned: list[str] = []
                    seen_lower: set[str] = set()
                    for raw in participant_names:
                        c = normalize_name(raw)
                        if c and c.lower() not in seen_lower:
                            cleaned.append(c)
                            seen_lower.add(c.lower())
                    if len(cleaned) < 2:
                        conn.rollback()
                        raise AssignmentError(
                            "At least 2 unique participants are required.",
                            status_code=400,
                        )
                    cur.execute("DELETE FROM Participants")
                    for c in cleaned:
                        cur.execute(
                            "INSERT INTO Participants (participant_name) VALUES (%s)",
                            (c,),
                        )
                else:
                    cur.execute(
                        "UPDATE Participants SET has_drawn = FALSE, is_available = TRUE"
                    )
            conn.commit()
        except AssignmentError:
            raise
        except Exception:
            conn.rollback()
            raise

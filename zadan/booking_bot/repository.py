import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path


class Repository:
    def __init__(self, db_path: str):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        with closing(self.connect()) as connection:
            connection.executescript(
                """
                PRAGMA foreign_keys = ON;

                CREATE TABLE IF NOT EXISTS masters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    specialization TEXT NOT NULL,
                    work_start_time TEXT NOT NULL,
                    work_end_time TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS services (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    price REAL NOT NULL CHECK (price >= 0),
                    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0)
                );

                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_id INTEGER UNIQUE NOT NULL,
                    full_name TEXT NOT NULL,
                    phone TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS appointments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER NOT NULL,
                    master_id INTEGER NOT NULL,
                    service_id INTEGER NOT NULL,
                    start_datetime TEXT NOT NULL,
                    end_datetime TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    is_notified INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (client_id) REFERENCES clients(id),
                    FOREIGN KEY (master_id) REFERENCES masters(id),
                    FOREIGN KEY (service_id) REFERENCES services(id),
                    CHECK (status IN ('active', 'cancelled'))
                );

                CREATE INDEX IF NOT EXISTS idx_appointments_master_time
                    ON appointments(master_id, status, start_datetime);

                CREATE TABLE IF NOT EXISTS blocked_slots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    master_id INTEGER NOT NULL,
                    slot_datetime TEXT NOT NULL,
                    UNIQUE(master_id, slot_datetime),
                    FOREIGN KEY (master_id) REFERENCES masters(id)
                );
                """
            )
            if connection.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
                connection.executemany(
                    "INSERT INTO services(title, price, duration_minutes) VALUES (?, ?, ?)",
                    [
                        ("Стрижка", 1500, 60),
                        ("Окрашивание", 3500, 120),
                        ("Маникюр", 2000, 90),
                    ],
                )
            if connection.execute("SELECT COUNT(*) FROM masters").fetchone()[0] == 0:
                connection.executemany(
                    """
                    INSERT INTO masters(name, specialization, work_start_time, work_end_time)
                    VALUES (?, ?, ?, ?)
                    """,
                    [
                        ("Анна", "Парикмахер", "09:00", "18:00"),
                        ("Мария", "Мастер ногтевого сервиса", "10:00", "19:00"),
                    ],
                )
            connection.commit()

    def get_services(self) -> list[sqlite3.Row]:
        with closing(self.connect()) as connection:
            return connection.execute(
                "SELECT * FROM services ORDER BY title"
            ).fetchall()

    def get_masters(self) -> list[sqlite3.Row]:
        with closing(self.connect()) as connection:
            return connection.execute(
                "SELECT * FROM masters ORDER BY name"
            ).fetchall()

    def get_service(self, service_id: int) -> sqlite3.Row | None:
        with closing(self.connect()) as connection:
            return connection.execute(
                "SELECT * FROM services WHERE id = ?", (service_id,)
            ).fetchone()

    def get_master(self, master_id: int) -> sqlite3.Row | None:
        with closing(self.connect()) as connection:
            return connection.execute(
                "SELECT * FROM masters WHERE id = ?", (master_id,)
            ).fetchone()

    def get_active_appointments(
        self, master_id: int, selected_date: date
    ) -> list[sqlite3.Row]:
        start = f"{selected_date.isoformat()}T00:00"
        end = f"{selected_date.isoformat()}T23:59"
        with closing(self.connect()) as connection:
            return connection.execute(
                """
                SELECT start_datetime, end_datetime
                FROM appointments
                WHERE master_id = ? AND status = 'active'
                  AND start_datetime >= ? AND start_datetime <= ?
                """,
                (master_id, start, end),
            ).fetchall()

    def get_blocked_slots(self, master_id: int, selected_date: date) -> set[str]:
        start = f"{selected_date.isoformat()}T00:00"
        end = f"{selected_date.isoformat()}T23:59"
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT slot_datetime FROM blocked_slots
                WHERE master_id = ? AND slot_datetime >= ? AND slot_datetime <= ?
                """,
                (master_id, start, end),
            ).fetchall()
        return {row["slot_datetime"] for row in rows}

    def block_slot(self, master_id: int, slot: datetime) -> None:
        with closing(self.connect()) as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO blocked_slots(master_id, slot_datetime)
                VALUES (?, ?)
                """,
                (master_id, slot.isoformat(timespec="minutes")),
            )
            connection.commit()

    def unblock_slot(self, master_id: int, slot: datetime) -> None:
        with closing(self.connect()) as connection:
            connection.execute(
                "DELETE FROM blocked_slots WHERE master_id = ? AND slot_datetime = ?",
                (master_id, slot.isoformat(timespec="minutes")),
            )
            connection.commit()

    def get_or_create_client(
        self, telegram_id: int, full_name: str, phone: str
    ) -> int:
        with closing(self.connect()) as connection:
            connection.execute(
                """
                INSERT INTO clients(telegram_id, full_name, phone)
                VALUES (?, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    full_name = excluded.full_name,
                    phone = excluded.phone
                """,
                (telegram_id, full_name, phone),
            )
            connection.commit()
            row = connection.execute(
                "SELECT id FROM clients WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
            return int(row["id"])

    def create_appointment(
        self,
        client_id: int,
        master_id: int,
        service_id: int,
        start: datetime,
        end: datetime,
    ) -> bool:
        start_text = start.isoformat(timespec="minutes")
        end_text = end.isoformat(timespec="minutes")
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            overlap = connection.execute(
                """
                SELECT 1 FROM appointments
                WHERE master_id = ? AND status = 'active'
                  AND start_datetime < ? AND end_datetime > ?
                LIMIT 1
                """,
                (master_id, end_text, start_text),
            ).fetchone()
            if overlap:
                connection.rollback()
                return False
            connection.execute(
                """
                INSERT INTO appointments(
                    client_id, master_id, service_id,
                    start_datetime, end_datetime, status, is_notified
                ) VALUES (?, ?, ?, ?, ?, 'active', 0)
                """,
                (client_id, master_id, service_id, start_text, end_text),
            )
            connection.commit()
            return True
        except sqlite3.Error:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_client_appointments(self, telegram_id: int) -> list[sqlite3.Row]:
        with closing(self.connect()) as connection:
            return connection.execute(
                """
                SELECT a.id, a.start_datetime, a.end_datetime,
                       s.title AS service_title, m.name AS master_name
                FROM appointments a
                JOIN clients c ON c.id = a.client_id
                JOIN services s ON s.id = a.service_id
                JOIN masters m ON m.id = a.master_id
                WHERE c.telegram_id = ? AND a.status = 'active'
                  AND a.end_datetime >= ?
                ORDER BY a.start_datetime
                """,
                (telegram_id, datetime.now().isoformat(timespec="minutes")),
            ).fetchall()

    def cancel_appointment(self, appointment_id: int, telegram_id: int) -> bool:
        with closing(self.connect()) as connection:
            cursor = connection.execute(
                """
                UPDATE appointments
                SET status = 'cancelled'
                WHERE id = ? AND status = 'active'
                  AND client_id = (
                      SELECT id FROM clients WHERE telegram_id = ?
                  )
                """,
                (appointment_id, telegram_id),
            )
            connection.commit()
            return cursor.rowcount == 1

    def get_reminder_candidates(self, from_time: datetime, to_time: datetime):
        with closing(self.connect()) as connection:
            return connection.execute(
                """
                SELECT a.id, a.start_datetime, c.telegram_id,
                       s.title AS service_title, m.name AS master_name
                FROM appointments a
                JOIN clients c ON c.id = a.client_id
                JOIN services s ON s.id = a.service_id
                JOIN masters m ON m.id = a.master_id
                WHERE a.status = 'active' AND a.is_notified = 0
                  AND a.start_datetime >= ? AND a.start_datetime <= ?
                """,
                (
                    from_time.isoformat(timespec="minutes"),
                    to_time.isoformat(timespec="minutes"),
                ),
            ).fetchall()

    def mark_appointment_notified(self, appointment_id: int) -> None:
        with closing(self.connect()) as connection:
            connection.execute(
                "UPDATE appointments SET is_notified = 1 WHERE id = ?",
                (appointment_id,),
            )
            connection.commit()

    def get_schedule(self, selected_date: date) -> list[sqlite3.Row]:
        start = f"{selected_date.isoformat()}T00:00"
        end = f"{selected_date.isoformat()}T23:59"
        with closing(self.connect()) as connection:
            return connection.execute(
                """
                SELECT a.id, a.start_datetime, a.end_datetime,
                       m.name AS master_name, s.title AS service_title,
                       c.full_name, c.phone
                FROM appointments a
                JOIN masters m ON m.id = a.master_id
                JOIN services s ON s.id = a.service_id
                JOIN clients c ON c.id = a.client_id
                WHERE a.status = 'active'
                  AND a.start_datetime >= ? AND a.start_datetime <= ?
                ORDER BY a.start_datetime
                """,
                (start, end),
            ).fetchall()

from datetime import date, datetime, timedelta
from .repository import Repository


class BookingService:
    SLOT_STEP_MINUTES = 30

    def __init__(self, repository: Repository):
        self.repository = repository

    def get_available_slots(
        self, master_id: int, service_id: int, selected_date: date
    ) -> list[datetime]:
        master = self.repository.get_master(master_id)
        service = self.repository.get_service(service_id)
        if master is None or service is None:
            return []

        work_start = datetime.strptime(master["work_start_time"], "%H:%M").time()
        work_end = datetime.strptime(master["work_end_time"], "%H:%M").time()
        duration = int(service["duration_minutes"])

        candidate = datetime.combine(selected_date, work_start)
        work_end_datetime = datetime.combine(selected_date, work_end)
        appointments = self.repository.get_active_appointments(
            master_id, selected_date
        )
        blocked_slots = self.repository.get_blocked_slots(
            master_id, selected_date
        )
        busy = [
            (
                datetime.fromisoformat(row["start_datetime"]),
                datetime.fromisoformat(row["end_datetime"]),
            )
            for row in appointments
        ]

        result = []
        while candidate + timedelta(minutes=duration) <= work_end_datetime:
            candidate_end = candidate + timedelta(minutes=duration)
            has_overlap = any(
                candidate < app_end and candidate_end > app_start
                for app_start, app_end in busy
            )
            is_blocked = candidate.isoformat(timespec="minutes") in blocked_slots
            if not has_overlap and not is_blocked:
                result.append(candidate)
            candidate += timedelta(minutes=self.SLOT_STEP_MINUTES)
        return result

    def create_appointment(
        self,
        telegram_id: int,
        full_name: str,
        phone: str,
        master_id: int,
        service_id: int,
        start: datetime,
    ) -> bool:
        service = self.repository.get_service(service_id)
        if service is None:
            return False
        end = start + timedelta(minutes=int(service["duration_minutes"]))
        client_id = self.repository.get_or_create_client(
            telegram_id, full_name, phone
        )
        return self.repository.create_appointment(
            client_id, master_id, service_id, start, end
        )

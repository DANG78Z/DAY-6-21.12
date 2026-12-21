import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from booking_bot.booking_service import BookingService
from booking_bot.repository import Repository


class BookingServiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db_path = Path(folder.name) / "test.db"
        self.repository = Repository(str(db_path))
        self.repository.initialize()
        self.service = BookingService(self.repository)
        self.master_id = 1
        self.service_id = 1
        self.selected_date = date.today() + timedelta(days=1)

    def test_generates_slots_inside_work_hours(self):
        slots = self.service.get_available_slots(
            self.master_id, self.service_id, self.selected_date
        )
        self.assertTrue(slots)
        self.assertGreaterEqual(slots[0].hour, 9)
        self.assertLess(slots[-1].hour, 18)

    def test_existing_appointment_removes_overlapping_slot(self):
        start = datetime.combine(self.selected_date, datetime.strptime("10:00", "%H:%M").time())
        end = start.replace(hour=11)
        client_id = self.repository.get_or_create_client(
            1001, "Тестовый клиент", "+79990000000"
        )
        created = self.repository.create_appointment(
            client_id, self.master_id, self.service_id, start, end
        )
        self.assertTrue(created)
        slots = self.service.get_available_slots(
            self.master_id, self.service_id, self.selected_date
        )
        self.assertNotIn(start, slots)

    def test_create_rejects_second_booking_in_same_slot(self):
        start = datetime.combine(self.selected_date, datetime.strptime("12:00", "%H:%M").time())
        end = start.replace(hour=13)
        first_client = self.repository.get_or_create_client(
            1002, "Первый клиент", "+79990000001"
        )
        second_client = self.repository.get_or_create_client(
            1003, "Второй клиент", "+79990000002"
        )
        self.assertTrue(
            self.repository.create_appointment(
                first_client, self.master_id, self.service_id, start, end
            )
        )
        self.assertFalse(
            self.repository.create_appointment(
                second_client, self.master_id, self.service_id,
                start.replace(hour=12, minute=30),
                start.replace(hour=13, minute=30),
            )
        )

    def test_cancel_frees_slot(self):
        start = datetime.combine(self.selected_date, datetime.strptime("14:00", "%H:%M").time())
        end = start.replace(hour=15)
        client_id = self.repository.get_or_create_client(
            1004, "Клиент отмены", "+79990000003"
        )
        self.assertTrue(
            self.repository.create_appointment(
                client_id, self.master_id, self.service_id, start, end
            )
        )
        appointments = self.repository.get_client_appointments(1004)
        self.assertEqual(len(appointments), 1)
        self.assertTrue(
            self.repository.cancel_appointment(appointments[0]["id"], 1004)
        )
        slots = self.service.get_available_slots(
            self.master_id, self.service_id, self.selected_date
        )
        self.assertIn(start, slots)

    def test_admin_blocked_slot_is_not_available(self):
        start = datetime.combine(self.selected_date, datetime.strptime("15:00", "%H:%M").time())
        self.repository.block_slot(self.master_id, start)
        slots = self.service.get_available_slots(
            self.master_id, self.service_id, self.selected_date
        )
        self.assertNotIn(start, slots)
        self.repository.unblock_slot(self.master_id, start)
        slots = self.service.get_available_slots(
            self.master_id, self.service_id, self.selected_date
        )
        self.assertIn(start, slots)


if __name__ == "__main__":
    unittest.main()

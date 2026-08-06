# Varianta actualizată a sheets.py (HEADER actualizat cu ChatID și funcție pentru citirea ChatID din foaie)
import json
import logging
from typing import List, Dict
from google.oauth2 import service_account
import gspread
from datetime import datetime

log = logging.getLogger(__name__)

# Am adăugat coloana "ChatID" imediat după "Telefon"
HEADER = ["ID Programare", "Data", "Ora", "Tip Automobil", "Servicii", "Nume Client", "Telefon", "ChatID", "Status", "Data Creării"]

class SheetsClient:
    def __init__(self, service_account_json_str: str, sheet_id: str):
        # service_account_json_str is JSON string (from env)
        info = json.loads(service_account_json_str)
        creds = service_account.Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
        self.gc = gspread.authorize(creds)
        self.sheet = self.gc.open_by_key(sheet_id).sheet1
        # Nu mai folosim cache în memorie pentru chat ids; citim direct din foaie

    def ensure_header(self):
        try:
            first_row = self.sheet.row_values(1)
            if first_row != HEADER:
                # Dacă foaia există dar are antet diferit, inserăm antetul corect pe prima linie
                self.sheet.insert_row(HEADER, index=1)
        except Exception as e:
            log.exception("Failed to ensure header: %s", e)

    def append_row(self, row: List[str]):
        try:
            self.sheet.append_row(row, value_input_option="USER_ENTERED")
        except Exception:
            log.exception("Failed to append row")

    def get_all_rows(self):
        try:
            records = self.sheet.get_all_records()
            return records
        except Exception:
            log.exception("Failed to read sheet")
            return []

    def get_bookings_for_date(self, date_str: str):
        # date_str: YYYY-MM-DD
        all_rec = self.get_all_rows()
        return [r for r in all_rec if r.get("Data") == date_str]

    def get_bookings_for_datetime(self, date_str: str, time_str: str):
        all_rec = self.get_all_rows()
        return [r for r in all_rec if r.get("Data") == date_str and r.get("Ora") == time_str]

    def get_chat_id_for_appointment(self, appointment_id: str):
        """
        Caută în foaie rândul cu ID Programare == appointment_id și returnează valoarea din coloana ChatID (sau None).
        """
        try:
            all_rec = self.get_all_rows()
            for r in all_rec:
                if r.get("ID Programare") == appointment_id:
                    return r.get("ChatID") or None
            return None
        except Exception:
            log.exception("Failed to get chat id for appointment %s", appointment_id)
            return None
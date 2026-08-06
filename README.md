# Wolf Detailing — Telegram Booking Bot

Acest proiect este un bot Telegram pentru programări la Wolf Detailing (Chișinău). Funcționează async cu python-telegram-bot v20+, salvează programările în Google Sheets și trimite mementouri cu 1 oră înainte.

Conținut livrabile:
- bot.py
- sheets.py
- requirements.txt
- .env.example

## 1. Creare bot în @BotFather și obținere token
1. Deschide Telegram și începe conversație cu @BotFather.
2. Trimite comanda `/newbot`.
3. Urmează pașii (nume și username) — BotFather îți va da un token. Copiază-l și adaugă-l în `.env` -> `TELEGRAM_TOKEN`.

## 2. Creare cont de serviciu Google și activare Google Sheets API
1. Deschide Google Cloud Console: https://console.cloud.google.com/
2. Creează sau selectează un proiect.
3. Activează API-ul Google Sheets: Library -> Google Sheets API -> Enable.
4. Mergi la „Service Accounts” -> Create Service Account.
5. Creează contul de serviciu, apoi generează o cheie (JSON). Salvează fișierul JSON local.
6. Deschide fișierul JSON și copiază conținutul complet. În `GOOGLE_SERVICE_ACCOUNT_JSON` din `.env` poți lipi conținutul JSON (ca un singur string; dacă rulezi pe server, folosește secret manager și setează var de mediu cu conținutul JSON).

Alternativă (mai sigură): păstrează fișierul JSON pe server și încărcă-l dintr-un secret; codul actual acceptă JSON în variabilă de mediu.

## 3. Partajare Google Sheet cu contul de serviciu
1. Creează un Google Sheet nou.
2. Copiază ID-ul din URL (partea dintre `/d/` și `/edit`) și pune-l în `SHEET_ID`.
3. Deschide Share și adaugă email-ul contului de serviciu (se găsește în JSON sub `client_email`) cu permisiune Editor.

Sheet trebuie să aibă coloanele (ordinea este importantă):
ID Programare | Data | Ora | Tip Automobil | Servicii | Nume Client | Telefon | Status | Data Creării

Scriptele vor crea antetul automat la prima rulare dacă lipsește.

## 4. Obținere ID-ul grupului Telegram pentru notificări
1. Adaugă botul în grupul în care doriți notificările și dați-i permisiunea să posteze.
2. Pentru a obține chat id:
   - Trimite un mesaj în grup.
   - Folosește endpoint-ul getUpdates sau un mic script Python care apelează `getUpdates` și inspectează `message.chat.id`.
   - Exemplu rapid: după ce botul este pornit, în logs vei putea vedea eventual erori care conțin chat id; altfel folosește un util `curl` la Bot API `getUpdates`.
3. Pune chat id (ex: `-1001234567890`) în `TELEGRAM_GROUP_ID`.

## 5. Instalare și rulare local
1. Clonează repository / plasează fișierele `bot.py`, `sheets.py`, `requirements.txt`.
2. Creează fișier `.env` pornind de la `.env.example` și completează variabilele.
3. Creează un mediu virtual Python 3.10+:
   python -m venv venv
   source venv/bin/activate
4. Instalează dependențele:
   pip install -r requirements.txt
5. Rulează botul:
   python bot.py

Botul va porni în polling mode.

## Mentenață 24/7 (opțional)
Poți rula acest serviciu pe VPS (Debian/Ubuntu), Docker, sau platforme ca Railway/Render/Heroku. Asigură-te că:
- Variabilele de mediu sunt configurate (TOKEN, GOOGLE_SERVICE_ACCOUNT_JSON, SHEET_ID, TELEGRAM_GROUP_ID).
- Rulezi cu un proces manager (systemd, supervisor) sau cu Docker container.

Notă: .env conține credențiale; nu le publica.

## Observații tehnice și limitări
- Toate interacțiunile sunt prin butoane inline (cu excepția numărului de telefon și numelui).
- Botul verifică disponibilitatea direct în Google Sheet pentru a evita dublările.
- Mementourile sunt trimise pe baza unei memorii in-memory a corespondenței appointment_id -> chat_id (se încearcă stocarea în momentul creării). Dacă ai nevoie de persistență (după restart), recomand să adaugi o coloană `ChatID` în foaie și să o scrii la creare; în acest exemplu am păstrat implementarea simplificată, dar pot adapta la cerere.
- Prețurile afișate sunt "de la X MDL" (placeholders) conform cerinței.

Dacă dorești, pot:
- Adăuga salvarea chat_id în foaie (coloană nouă);
- Adăuga paginare pentru alegerea zilelor (mai mult de 7 zile);
- Construi un Dockerfile & systemd unit.
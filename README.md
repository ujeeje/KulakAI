# KulakAI Web

Kerangka aplikasi web Django 5.2 + **Tailwind CSS** dengan **Landing Page** (`/`) dan **5 modul utama**:

- `/` → **Landing Page KulakAI** (`templates/landing.html`)
1. `procurement/` → `/procurement/` (**Pengadaan**)
2. `menu/` → `/menu/` (**Penyusunan Menu**)
3. `suppliers/` → `/suppliers/` (**Daftar Pemasok**)
4. `finance/` → `/finance/` (**Keuangan**)
5. `profiles/` → `/profiles/` (**Profil**)

Rancangan MVT tiap modul didokumentasikan di [PRD.md](./PRD.md).

## Menjalankan Lokal

```powershell
cd kulakai_web
python manage.py runserver
```

Buka `http://localhost:8000/` untuk Landing Page, lalu klik **Buka Aplikasi** untuk masuk ke 5 modul.

## Menjalankan Tes

```powershell
python manage.py test
```

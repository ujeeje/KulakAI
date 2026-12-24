# KulakAI Web

Kerangka aplikasi web Django 5.2 + **Tailwind CSS** dengan **Landing Page** (`/`) dan **5 folder modul utama (masih kosongan)**:

- `/` → **Landing Page KulakAI** (`templates/landing.html`)
1. `pengadaan/` → `/pengadaan/` (**Pengadaan**)
2. `menu/` → `/menu/` (**Penyusunan Menu**)
3. `pemasok/` → `/pemasok/` (**Daftar Pemasok**)
4. `keuangan/` → `/keuangan/` (**Keuangan**)
5. `profil/` → `/profil/` (**Profil**)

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

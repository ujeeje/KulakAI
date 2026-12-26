# KulakAI Web

Aplikasi web operasional pengadaan dapur B2B berbasis **Django 5.2 + Tailwind CSS**, mengimplementasikan spesifikasi penuh di [PRD.md](./PRD.md) dan sistem desain *anti-slop* di [colors.md](./colors.md).

## Struktur Modul

- `/` → **Landing Page KulakAI** (`templates/landing.html`)
1. `procurement/` → `/procurement/` (**Pengadaan 5 Tahap**: Input Menu & Stok, Tanya Harga WA & Split-PO, Persetujuan PO, QC Fisik & Surat Jalan / Pemasok Cadangan, Selesai & Masuk Keuangan)
2. `menu/` → `/menu/` (**Penyusunan Menu**: Paket menu & komponen bahan per 1 porsi dengan *autocomplete* komoditas pemasok)
3. `suppliers/` → `/suppliers/` (**Daftar Pemasok**: Mitra otomatis dari riwayat transaksi, skor reputasi, & skema `REGULAR` / `CONTRACT`)
4. `finance/` → `/finance/` (**Keuangan**: Tagihan VA per kirim, rekap kontrak bulanan `GROUP BY supplier, billing_period`, & catatan beli mandiri darurat)
5. `profiles/` → `/profiles/` (**Profil**: Autentikasi Manajer, identitas dapur tunggal, nomor WhatsApp resmi, batas waktu WA, & bank Virtual Account)

## Menjalankan Lokal

```powershell
cd kulakai_web
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Buka `http://localhost:8000/`, lalu masuk menggunakan tombol **Masuk Instan · Akun Demo** di `/profiles/login/` (atau login manual: `manajer@berkahcikarang.co.id` / `kulakai2026`).

## Menjalankan Pengujian Otomatis

```powershell
python manage.py test -v 2
```

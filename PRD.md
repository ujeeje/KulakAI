# KulakAI Web — PRD (MVT Specification)

Dokumen spesifikasi **Models, Views, dan Templates (MVT)** untuk seluruh 5 modul utama aplikasi web KulakAI, mengacu pada diagram swimlane alur pengadaan.

---

## 1. `profiles` Module

**Models:**

- **Model `User`** *(custom auth model)*
  - `id` : UUID unik yang dimiliki setiap akun Manajer Dapur
  - `email` : Email unik untuk login Manajer Dapur
  - `full_name` : Nama lengkap Manajer Dapur
  - `whatsapp_number` : Nomor WhatsApp pribadi Manajer Dapur
  - `is_active` : Status aktif akun (`BooleanField`)
  - `date_joined` : Waktu akun terdaftar

- **Model `KitchenProfile`** *(1-to-1 dengan `User`)*
  - `id` : UUID unik yang dimiliki setiap profil dapur
  - `manager` : `OneToOneField` ke `User`, relasi 1 dapur untuk 1 Manajer Dapur
  - `kitchen_name` : Nama dapur atau katering (mis. Katering Berkah Cikarang)
  - `address` : Alamat lengkap lokasi dapur untuk tujuan pengiriman barang & nota fisik
  - `daily_portion_capacity` : Kapasitas porsi harian dapur (nilai default saat input pengadaan)
  - `official_whatsapp_number` : Nomor WhatsApp resmi dapur untuk kirim RFQ, PO, penolakan, & potongan ke pemasok
  - `rfq_timeout_minutes` : Batas waktu tunggu balasan harga pemasok via WA sebelum otomatis tanya pemasok lain di jaringan (menit, default `90`)
  - `delivery_deadline` : Batas jam kedatangan barang di dapur untuk proses QC fisik (default `05:00`)
  - `monthly_recap_day` : Tanggal penutupan & pengiriman rekap tagihan bulanan (`1`–`28`)
  - `preferred_va_bank` : Bank Virtual Account default untuk pembayaran tagihan (`BCA` / `BRI` / `BNI` / `MANDIRI`)
  - `updated_at` : Waktu terakhir profil & pengaturan dapur diperbarui

**Views (Method):**

- `register_view()` : Registrasi akun Manajer Dapur beserta pembuatan profil dapur awal
  - Auth: Guest
- `login_view()` : Login Manajer Dapur menggunakan email atau nomor WhatsApp dan kata sandi
  - Auth: Guest
- `logout_view()` : Keluar dari sesi aktif Manajer Dapur
  - Auth: Manager
- `profile_view()` : Menampilkan detail profil Manajer Dapur, identitas dapur, nomor WA resmi, dan pengaturan batas waktu
  - Auth: Manager
- `profile_update()` : Mengedit data profil Manajer Dapur, identitas dapur, nomor WA resmi, serta pengaturan batas waktu & bank VA
  - Auth: Manager

**Templates:**

- `login.html` : Halaman login Manajer Dapur
- `register.html` : Halaman registrasi akun Manajer Dapur dan data dapur awal
- `profile_detail.html` : Halaman utama modul Profil untuk melihat data manajer, dapur, nomor WA resmi, dan pengaturan aktif
- `profile_form.html` : Formulir untuk mengedit profil manajer, identitas dapur, dan pengaturan batas waktu

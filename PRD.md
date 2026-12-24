# KulakAI Web — PRD

Dokumen spesifikasi **Models, Views, dan Templates (MVT)** untuk seluruh 5 modul utama aplikasi web KulakAI, mengacu pada diagram swimlane alur pengadaan.

---

## 1. `profiles` Module

**Models:**

- **Model `User`**
  - `id` : UUID unik yang dimiliki setiap akun Manajer Dapur
  - `email` : Email unik untuk login Manajer Dapur
  - `full_name` : Nama lengkap Manajer Dapur
  - `whatsapp_number` : Nomor WhatsApp pribadi Manajer Dapur
  - `is_active` : Status aktif akun (`BooleanField`)
  - `date_joined` : Waktu akun terdaftar

- **Model `KitchenProfile`** 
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
- `profile_dashboard.html` : Halaman utama modul Profil untuk melihat data manajer, dapur, nomor WA resmi, dan pengaturan aktif
- `profile_form.html` : Formulir untuk mengedit profil manajer, identitas dapur, dan pengaturan batas waktu

---

## 2. `menu` Module

**Models:**

- **Model `Menu`** *(Daftar Menu Masakan)*
  - `id` : UUID unik yang dimiliki setiap menu
  - `kitchen` : `ForeignKey` ke `KitchenProfile`, dapur pemilik menu
  - `menu_name` : Nama menu atau paket masakan (mis. Paket Ayam Bakar & Capcay)
  - `description` : Deskripsi singkat atau catatan menu (opsional)
  - `is_active` : Status aktif menu (`BooleanField`)
  - `created_at` : Waktu menu dibuat

- **Model `RecipeComponent`** *(Komponen Bahan Penyusun Resep per 1 Porsi)*
  - `id` : UUID unik yang dimiliki setiap komponen bahan dalam resep
  - `menu` : `ForeignKey` ke `Menu`, menu yang memiliki komponen bahan ini
  - `item_name` : Nama item/bahan baku (mis. Ayam Broiler, Beras Medium, Wortel)
  - `quantity` : Kuantitas atau takaran bahan per 1 porsi (`DecimalField`, mis. `0.115`)
  - `unit` : Satuan bahan (`kg` / `gram` / `liter` / `pcs` / `ikat`)
  - `max_unit_price` : Batas anggaran maksimal per satuan (`DecimalField`, acuan evaluasi harga di modul Pengadaan)

**Views (Method):**

- `menu_view()` : Menampilkan daftar menu beserta rincian komponen resepnya
  - Auth: Manager
- `menu_create()` : Menambahkan menu baru beserta komponen-komponen bahan per porsi
  - Auth: Manager
- `menu_update()` : Mengedit data menu serta menambah, mengubah, atau menghapus komponen bahan dalam resep
  - Auth: Manager
- `menu_delete()` : Menghapus atau menonaktifkan menu
  - Auth: Manager

**Templates:**

- `menu_dashboard.html` : Halaman utama modul Penyusunan Menu untuk melihat dan mengelola daftar menu beserta komponen resepnya
- `menu_form.html` : Formulir untuk menambah atau mengedit menu beserta baris komponen bahan secara dinamis

---

## 3. `finance` Module

**Models:**

- **Model `Invoice`** *(Tagihan & Catatan Pengeluaran — mencakup Per Kirim VA, Rekap Kontrak Bulanan, dan Beli Mandiri Darurat)*
  - `id` : UUID unik yang dimiliki setiap tagihan/pengeluaran
  - `kitchen` : `ForeignKey` ke `KitchenProfile`, dapur pemilik tagihan
  - `supplier` : `ForeignKey` ke `Supplier` (`null=True, blank=True`), pemasok penerima pembayaran (kosong jika beli mandiri darurat)
  - `purchase_order` : `ForeignKey` ke `PurchaseOrder` (`null=True, blank=True`), referensi PO terkait
  - `invoice_type` : Jenis tagihan (`PER_DELIVERY` / `MONTHLY_CONTRACT` / `EMERGENCY`)
  - `billing_period` : Periode bulan penagihan (format `YYYY-MM`, mis. `2026-12`)
  - `description` : Keterangan singkat tagihan atau nama bahan yang dibeli mandiri
  - `gross_amount` : Nominal awal tagihan sebelum potongan (`DecimalField`)
  - `deduction_amount` : Total potongan selisih hasil 3-Way Match (`DecimalField`, default `0`)
  - `net_amount` : Nominal tagihan bersih yang wajib dibayar (`DecimalField`)
  - `va_number` : Nomor Virtual Account tujuan pembayaran (`CharField`, kosong jika darurat tunai)
  - `receipt_photo` : `ImageField`, foto nota/bukti pembelian darurat (opsional)
  - `status` : Status tagihan (`IN_RECAP` / `UNPAID` / `PAID`)
  - `paid_at` : Waktu pelunasan tercatat (`DateTimeField`, opsional)
  - `created_at` : Waktu tagihan dibuat

**Views (Method):**

- `finance_view()` : Menampilkan dasbor Keuangan (ringkasan total belanja & potongan, filter tagihan per kirim VA, rekap bulanan, pengeluaran darurat, serta riwayat pembayaran)
  - Auth: Manager
- `invoice_pay()` : Mengonfirmasi pelunasan tagihan bersih (per kirim maupun rekap bulanan — sekalian mengirim rekap bulanan & VA ke WA pemasok jika kontrak bulanan) menjadi `PAID` dan menyimpan riwayat
  - Auth: Manager
- `invoice_create()` : Mencatat pengeluaran beli mandiri / ubah menu darurat (`invoice_type = EMERGENCY`)
  - Auth: Manager

**Templates:**

- `finance_dashboard.html` : Halaman utama modul Keuangan berisi ringkasan pengeluaran, daftar tagihan per kirim VA, rekap bulanan, pengeluaran darurat, dan riwayat pembayaran
- `invoice_form.html` : Formulir untuk mencatat pengeluaran beli mandiri / darurat

---

## 4. `suppliers` Module

**Models:**

- **Model `Supplier`** *(Pemasok Terverifikasi dalam Jaringan KulakAI)*
  - `id` : UUID unik yang dimiliki setiap pemasok
  - `supplier_name` : Nama usaha atau lapak pemasok (mis. CV Ayam Jaya Cikarang)
  - `contact_name` : Nama pemilik atau admin pemasok yang dihubungi via WhatsApp
  - `whatsapp_number` : Nomor WhatsApp aktif pemasok untuk menerima RFQ, PO, penolakan, & rekap tagihan
  - `area` : Lokasi pasar atau wilayah operasional pemasok (mis. Pasar Induk Cibitung)
  - `commodities` : Daftar bahan yang dipasok (mis. `Ayam Broiler, Telur Ayam`) untuk pencocokan otomatis oleh Agen
  - `status` : Status skema relasi pemasok (`REGULAR` / `CONTRACT` — bayar per kirim / kontrak bulanan)
  - `contract_unit_price` : Harga acuan kontrak bulanan per satuan (`DecimalField`, opsional jika `status = CONTRACT`)
  - `reputation_score` : Skor reputasi skala `0`–`100` (`DecimalField`, default `95.0`; otomatis turun saat barang ditolak QC & diperbarui saat transaksi selesai)
  - `is_verified` : Status verifikasi pemasok di jaringan KulakAI (`BooleanField`)
  - `is_active` : Status aktif pemasok (`BooleanField`)

**Views (Method):**

- `supplier_view()` : Menampilkan daftar pemasok yang sedang/sudah pernah bertransaksi dengan dapur (filter `Semua`, `Regular`, dan `Contract`) beserta skor reputasi dan total transaksi
  - Auth: Manager
- `supplier_detail()` : Menampilkan detail pemasok, nomor WA, skor reputasi, status `REGULAR`/`CONTRACT`, dan riwayat transaksi bersama
  - Auth: Manager
- `supplier_status_update()` : Mengubah status pemasok antara `REGULAR` dan `CONTRACT` (beserta harga acuan kontrak jika `CONTRACT`)
  - Auth: Manager

**Templates:**

- `supplier_dashboard.html` : Halaman utama modul Daftar Pemasok yang otomatis terisi dari pemasok yang sedang/sudah pernah bertransaksi, lengkap dengan filter `Regular` / `Contract`
- `supplier_detail.html` : Halaman detail pemasok, riwayat transaksi, serta pengaturan status `Regular` / `Contract`

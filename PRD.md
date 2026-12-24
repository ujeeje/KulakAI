# KulakAI Web — PRD

Dokumen spesifikasi **Models, Views, dan Templates (MVT)** untuk seluruh 5 modul utama aplikasi web KulakAI. Seluruh query data pada modul `menu`, `suppliers`, `procurement`, dan `finance` wajib terisolasi per dapur (`kitchen = request.user.kitchenprofile`).

---

## 1. `profiles` Module

**Models:**

- **Model `User`**
  - `id` : UUID unik yang dimiliki setiap akun Manajer Dapur
  - `email` : Email unik untuk login Manajer Dapur
  - `full_name` : Nama lengkap Manajer Dapur
  - `is_active` : Status aktif akun (`BooleanField`)
  - `date_joined` : Waktu akun terdaftar

- **Model `KitchenProfile`** 
  - `id` : UUID unik yang dimiliki setiap profil dapur
  - `manager` : `OneToOneField` ke `User`, relasi 1 dapur untuk 1 Manajer Dapur
  - `kitchen_name` : Nama dapur atau katering (mis. Katering Berkah Cikarang)
  - `address` : Alamat lengkap lokasi dapur untuk tujuan pengiriman barang & nota fisik
  - `daily_portion_capacity` : Kapasitas porsi harian dapur (nilai default saat input pengadaan)
  - `official_whatsapp_number` : Nomor WhatsApp resmi dapur untuk kirim RFQ, PO, penolakan, & rekap ke pemasok
  - `rfq_timeout_minutes` : Batas waktu tunggu balasan harga pemasok via WA sebelum otomatis tanya pemasok lain di jaringan (menit, default `90`)
  - `delivery_deadline` : Batas jam kedatangan barang di dapur untuk proses QC fisik (default `05:00`)
  - `preferred_va_bank` : Bank Virtual Account default untuk pembayaran tagihan (`BCA` / `BRI` / `BNI` / `MANDIRI`)
  - `updated_at` : Waktu terakhir profil & pengaturan dapur diperbarui

**Views (Method):**

- `register_view()` : Registrasi akun Manajer Dapur beserta pembuatan profil dapur awal
  - Auth: Guest
- `login_view()` : Login Manajer Dapur menggunakan email dan kata sandi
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
  - `item_name` : Nama item/bahan baku (mis. Ayam Broiler, Beras Medium, Wortel — dilengkapi saran *autocomplete* dari daftar komoditas pemasok)
  - `quantity` : Kuantitas atau takaran bahan per 1 porsi (`DecimalField`, mis. `0.115`)
  - `unit` : Satuan beli pasar (`kg` / `liter` / `pcs` / `ikat`)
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
- `menu_form.html` : Formulir untuk menambah atau mengedit menu beserta baris komponen bahan secara dinamis (dengan *autocomplete* komoditas pemasok)

---

## 3. `finance` Module

**Models:**

- **Model `Invoice`** *(1 baris per PO atau pengeluaran darurat — mencakup Per Kirim VA, Rekap Kontrak Bulanan, dan Beli Mandiri Darurat)*
  - `id` : UUID unik yang dimiliki setiap tagihan/pengeluaran
  - `kitchen` : `ForeignKey` ke `KitchenProfile`, dapur pemilik tagihan
  - `supplier` : `ForeignKey` ke `Supplier` (`null=True, blank=True`), pemasok penerima pembayaran (kosong jika beli mandiri darurat)
  - `purchase_order` : `ForeignKey` ke `PurchaseOrder` (`null=True, blank=True`), referensi PO terkait (1 PO = 1 baris `Invoice`; untuk kontrak bulanan dikelompokkan berdasarkan `supplier` + `billing_period`)
  - `invoice_type` : Jenis tagihan (`PER_DELIVERY` / `MONTHLY_CONTRACT` / `EMERGENCY`)
  - `billing_period` : Periode bulan penagihan (format `YYYY-MM`, mis. `2026-12`)
  - `description` : Keterangan singkat tagihan atau nama bahan yang dibeli mandiri
  - `gross_amount` : Nominal awal tagihan sebelum potongan (`DecimalField`)
  - `deduction_amount` : Total potongan selisih hasil penyesuaian Surat Jalan (`DecimalField`, default `0`)
  - `net_amount` : Nominal tagihan bersih yang wajib dibayar (`DecimalField`)
  - `va_number` : Nomor Virtual Account tujuan pembayaran (`CharField`, sama untuk seluruh `Invoice` dalam 1 pelunasan rekap bulanan; kosong jika darurat tunai)
  - `receipt_photo` : `ImageField`, foto nota/bukti pembelian darurat (opsional)
  - `status` : Status tagihan (`IN_RECAP` / `UNPAID` / `PAID`)
  - `paid_at` : Waktu pelunasan tercatat (`DateTimeField`, opsional)
  - `created_at` : Waktu tagihan dibuat

**Views (Method):**

- `finance_view()` : Menampilkan dasbor Keuangan (ringkasan total belanja & potongan, tagihan per kirim VA, **rekap bulanan hasil `GROUP BY supplier, billing_period`**, pengeluaran darurat, serta riwayat pembayaran)
  - Auth: Manager
- `invoice_pay()` : Mengonfirmasi pelunasan tagihan via VA — mendukung bayar 1 `invoice_id` (`PER_DELIVERY`) maupun bayar 1 grup `(supplier, billing_period)` sekaligus (`MONTHLY_CONTRACT`, menandai seluruh `Invoice` `IN_RECAP` bulan itu menjadi `PAID` dengan 1 nomor VA & mengirim rekap ke WA pemasok)
  - Auth: Manager
- `invoice_create()` : Mencatat pengeluaran beli mandiri / ubah menu darurat (`invoice_type = EMERGENCY`, status langsung `PAID`); menerima opsional `?po_id=<uuid>` untuk otomatis menutup status PO dari `EMERGENCY_MANUAL` → `COMPLETED`
  - Auth: Manager

**Templates:**

- `finance_dashboard.html` : Halaman utama modul Keuangan berisi ringkasan pengeluaran, daftar tagihan per kirim VA, rekap bulanan, pengeluaran darurat, dan riwayat pembayaran
- `invoice_form.html` : Formulir untuk mencatat pengeluaran beli mandiri / darurat

---

## 4. `suppliers` Module

**Models:**

- **Model `Supplier`** *(Pemasok Terverifikasi dalam Jaringan KulakAI — terisolasi per dapur)*
  - `id` : UUID unik yang dimiliki setiap pemasok
  - `kitchen` : `ForeignKey` ke `KitchenProfile`, mengisolasi daftar & status relasi pemasok per akun dapur (saat dapur baru mendaftar otomatis disiapkan salinan direktori pemasok terverifikasi jaringan)
  - `supplier_name` : Nama usaha atau lapak pemasok (mis. CV Ayam Jaya Cikarang)
  - `contact_name` : Nama pemilik atau admin pemasok yang dihubungi via WhatsApp
  - `whatsapp_number` : Nomor WhatsApp aktif pemasok untuk menerima RFQ, PO, penolakan, & rekap tagihan
  - `area` : Lokasi pasar atau wilayah operasional pemasok (mis. Pasar Induk Cibitung)
  - `commodities` : Daftar bahan yang dipasok (mis. `Ayam Broiler, Telur Ayam`) untuk pencocokan otomatis (*case-insensitive partial keyword match*) dengan `RecipeComponent.item_name`
  - `status` : Status skema relasi pemasok (`REGULAR` / `CONTRACT` — bayar per kirim / kontrak bulanan)
  - `contract_prices` : `JSONField`, harga acuan kontrak bulanan terpisah per komoditas (mis. `{"Ayam Broiler": 37000, "Telur Ayam": 27000}`, default `{}`)
  - `reputation_score` : Skor reputasi skala `0`–`100` (`DecimalField`, default `95.0`; otomatis turun saat barang ditolak QC & diperbarui saat transaksi selesai)
  - `is_verified` : Status verifikasi pemasok di jaringan KulakAI (`BooleanField`)
  - `is_active` : Status aktif pemasok (`BooleanField`)

**Views (Method):**

- `supplier_view()` : Menampilkan daftar pemasok yang sedang/sudah pernah bertransaksi dengan dapur (filter `Semua`, `Regular`, dan `Contract`) beserta skor reputasi dan total transaksi
  - Auth: Manager
- `supplier_detail()` : Menampilkan detail pemasok, nomor WA, skor reputasi, status `REGULAR`/`CONTRACT`, harga kontrak per komoditas, dan riwayat transaksi bersama
  - Auth: Manager
- `supplier_status_update()` : Mengubah status pemasok antara `REGULAR` dan `CONTRACT` beserta pengaturan `contract_prices` per komoditas jika `CONTRACT`
  - Auth: Manager

**Templates:**

- `supplier_dashboard.html` : Halaman utama modul Daftar Pemasok yang otomatis terisi dari pemasok yang sedang/sudah pernah bertransaksi, lengkap dengan filter `Regular` / `Contract`
- `supplier_detail.html` : Halaman detail pemasok, riwayat transaksi, serta pengaturan status `Regular` / `Contract`

---

## 5. `procurement` Module

**Procedure (5 Tahap Pengadaan):**

1. **Tahap 1 — Input Menu & Stok (`cycle_create()`):** Manajer klik `+ Buat Pengadaan Baru`, memilih `Menu`, mengisi jumlah `portions`, sisa stok tiap komponen (`stock_snapshot`), dan sumber pemasok (`NETWORK` / `CONTRACT`). Sistem menghitung kebutuhan bersih (`max(0, portions × quantity - sisa_stok)`) dari `RecipeComponent`, mencocokkan pemasok lewat *partial keyword match* (jika mode `CONTRACT` belum punya pemasok kontrak untuk bahan terkait, otomatis *fallback* ke `NETWORK`, atau pilih manual jika tidak ada kecocokan), menyimpan `ProcurementCycle`, dan mengirim `SupplierOffer` via WA → masuk ke **Tahap 2**.
2. **Tahap 2 — Tanya Harga & Bandingkan WA (`cycle_detail()`, `offer_action()`):** Memantau balasan WA pemasok (*menunggu / sudah balas / lewat batas waktu* → alihkan ke pemasok lain di jaringan), lalu membandingkan `effective_unit_price`, `reputation_score`, dan `max_unit_price` dari `RecipeComponent`. Jika stok 1 pemasok kurang, sistem otomatis menyusun **Split-PO** dengan mengisi `allocated_qty` ke beberapa pemasok terbaik. Jika harga/stok belum cocok, Manajer bisa **Nego Ulang via WA**, **Ganti Menu** (ubah `cycle.menu` → hitung ulang kebutuhan & tanya WA baru), atau **Batalkan** (`CANCELLED`). Jika cocok, susun rekomendasi PO → masuk ke **Tahap 3** (`PENDING_PO_APPROVAL`).
3. **Tahap 3 — Persetujuan Pesanan PO (`po_approve()`):** Manajer meninjau rekomendasi pemasok (termasuk pembagian Split-PO) & total PO sebelum dikirim ke WA.
   - **Tolak:** kembali ke **Tahap 2** (`NEEDS_DECISION` untuk nego ulang / ganti menu / batal).
   - **Setuju:** terbitkan `PurchaseOrder` (`ISSUED`, memakai `allocated_qty` tiap `SupplierOffer` terpilih) & kirim PO resmi ke WA pemasok → masuk ke **Tahap 4** (`PO_ISSUED`).
4. **Tahap 4 — Pengiriman & Serah Terima Surat Jalan (`po_detail()`, `po_receive()`, `backup_approve()`):** Setelah sopir tiba dan QC fisik dilakukan langsung di depan sopir hingga Surat Jalan diputuskan, Manajer mencatat hasilnya di web:
   - **Sesuai PO (`COMPLETED`):** Surat Jalan disetujui penuh → lanjut ke **Tahap 5**.
   - **Koreksi Berat (`COMPLETED_ADJUSTED`):** Surat Jalan disetujui dengan koreksi berat riil → input `received_qty` & foto Surat Jalan (`delivery_note_photo`) → sistem otomatis menghitung `deduction_amount` & `net_amount` serta mengirim rekap koreksi ke WA pemasok → lanjut ke **Tahap 5**.
   - **Ditolak / Tidak Tiba:** Surat Jalan tidak disetujui (barang dibawa balik sopir) atau gagal kirim → kirim konfirmasi batal ke WA pemasok, turunkan `reputation_score`, lalu cari pemasok cadangan:
     - Jika **ada cadangan (`PENDING_BACKUP_APPROVAL`):** Manajer klik **Setuju** (PO lama `CANCELLED`, terbitkan & kirim PO cadangan ke WA → tetap di **Tahap 4** menunggu barang pengganti) atau **Tolak** (cari cadangan berikutnya).
     - Jika **cadangan habis (`EMERGENCY_MANUAL`):** Manajer beli mandiri / ubah menu darurat dan mencatatnya via `invoice_create(?po_id=...)` di modul `finance`, yang otomatis menutup status PO menjadi `COMPLETED`.
5. **Tahap 5 — Selesai & Masuk Keuangan (`COMPLETED` / `COMPLETED_ADJUSTED`):** Barang diterima, `reputation_score` pemasok diperbarui, status siklus otomatis menjadi `COMPLETED` setelah **seluruh PO aktif (non-`CANCELLED`) di siklus itu selesai**, dan sistem otomatis membuat `Invoice` di modul `finance` (`PER_DELIVERY` = `UNPAID` via VA untuk pemasok `REGULAR`, atau `MONTHLY_CONTRACT` = `IN_RECAP` untuk pemasok `CONTRACT`).

**Models:**

- **Model `ProcurementCycle`** *(Siklus Pengadaan — melacak posisi Tahap 1 s.d. 5)*
  - `id` : UUID unik yang dimiliki setiap siklus pengadaan
  - `kitchen` : `ForeignKey` ke `KitchenProfile`, dapur pemilik siklus pengadaan
  - `menu` : `ForeignKey` ke `Menu`, paket menu yang dipilih
  - `target_date` : Tanggal masak/pengiriman bahan (`DateField`)
  - `portions` : Jumlah porsi yang direncanakan (`PositiveIntegerField`)
  - `stock_snapshot` : `JSONField`, catatan sisa stok dapur per `RecipeComponent` saat siklus dibuat (mis. `{"<component_id>": "15.0"}`)
  - `sourcing_mode` : Pilihan sumber pemasok (`NETWORK` / `CONTRACT` — jaringan pemasok / kontrak bulanan)
  - `status` : Status siklus (`SOURCING` / `NEEDS_DECISION` / `PENDING_PO_APPROVAL` / `PO_ISSUED` / `COMPLETED` / `CANCELLED`)
  - `created_at` : Waktu siklus dibuat

- **Model `SupplierOffer`** *(Tanya Harga WA & Balasan Pemasok — Tahap 2)*
  - `id` : UUID unik tiap sesi tanya harga WA ke pemasok
  - `cycle` : `ForeignKey` ke `ProcurementCycle`, siklus pengadaan terkait
  - `recipe_component` : `ForeignKey` ke `RecipeComponent`, komponen bahan yang ditanyakan
  - `supplier` : `ForeignKey` ke `Supplier`, pemasok tujuan di jaringan/kontrak
  - `requested_qty` : Jumlah kebutuhan bersih yang ditanyakan ke pemasok (`DecimalField`)
  - `status` : Status sesi WA (`WAITING_REPLY` / `REPLIED` / `TIMED_OUT` / `SELECTED`)
  - `response_deadline` : Batas waktu balas pemasok (`DateTimeField`, mengacu batas waktu di `KitchenProfile`)
  - `available_qty` : Stok tersedia yang dibalas pemasok (`DecimalField`, opsional)
  - `allocated_qty` : Kuota jumlah yang dialokasikan ke pemasok ini oleh sistem (`DecimalField`, default `0` — mendukung Split-PO ke beberapa pemasok jika stok 1 pemasok kurang)
  - `unit_price` : Harga per satuan yang dibalas pemasok (`DecimalField`, opsional)
  - `shipping_fee` : Ongkos kirim yang dibalas pemasok (`DecimalField`, default `0`)
  - `effective_unit_price` : Harga efektif per satuan termasuk ongkir (`DecimalField`, otomatis dihitung di `save()` dari `unit_price + shipping_fee / qty`)
  - `message_log` : `JSONField`, riwayat percakapan WA keluar-masuk secara kronologis (`[{"sender": "AGENT/SUPPLIER", "text": "...", "timestamp": "..."}]`)
  - `is_negotiated` : Penanda apakah sudah pernah dinego ulang (`BooleanField`, default `False`)
  - `created_at` : Waktu tanya harga WA dikirim

- **Model `PurchaseOrder`** *(PO Resmi/Cadangan & Catatan Surat Jalan — Tahap 3 s.d. 5)*
  - `id` : UUID unik tiap pesanan resmi
  - `cycle` : `ForeignKey` ke `ProcurementCycle`, siklus pengadaan asal
  - `recipe_component` : `ForeignKey` ke `RecipeComponent` (`on_delete=SET_NULL`, `null=True`), referensi komponen bahan dari menu
  - `item_name` : Snapshot nama bahan saat PO diterbitkan (`CharField`, agar riwayat PO aman meski resep diubah nanti)
  - `unit` : Snapshot satuan bahan saat PO diterbitkan (`CharField`)
  - `supplier` : `ForeignKey` ke `Supplier`, pemasok terpilih
  - `po_number` : Nomor PO unik (mis. `PO-20261225-001`)
  - `ordered_qty` : Jumlah bahan yang dipesan pada PO ini, diambil dari `SupplierOffer.allocated_qty` (`DecimalField`, mendukung Split-PO)
  - `agreed_unit_price` : Harga satuan deal (`DecimalField`)
  - `shipping_fee` : Ongkos kirim deal (`DecimalField`, default `0`)
  - `gross_amount` : Nominal awal PO sebelum penyesuaian (`DecimalField`, otomatis dihitung di `save()` dari `ordered_qty × agreed_unit_price + shipping_fee`, seragam dengan `Invoice.gross_amount`)
  - `is_backup` : Penanda apakah ini PO cadangan pengganti (`BooleanField`, default `False`)
  - `proposed_backup_supplier` : `ForeignKey` ke `Supplier` (`null=True, blank=True`), kandidat pemasok cadangan yang menunggu persetujuan Manajer
  - `excluded_supplier_ids` : `JSONField`, daftar ID pemasok yang sudah ditolak agar tidak diusulkan ulang
  - `received_qty` : Jumlah riil yang diterima & disepakati di Surat Jalan (`DecimalField`, opsional)
  - `delivery_note_photo` : `ImageField`, foto arsip Surat Jalan / Nota fisik (`opsional`, disarankan saat `COMPLETED_ADJUSTED`)
  - `receiving_notes` : Catatan penyesuaian berat atau alasan penolakan (`TextField`, opsional)
  - `deduction_amount` : Nominal potongan selisih penyesuaian berat (`DecimalField`, default `0`, otomatis dihitung di `save()`, seragam dengan `Invoice.deduction_amount`)
  - `net_amount` : Nominal tagihan bersih terkunci sesuai Surat Jalan (`DecimalField`, otomatis dihitung di `save()` dari `gross_amount - deduction_amount`, seragam dengan `Invoice.net_amount`)
  - `status` : Status tunggal PO (`ISSUED` / `PENDING_BACKUP_APPROVAL` / `EMERGENCY_MANUAL` / `COMPLETED` / `COMPLETED_ADJUSTED` / `CANCELLED`)
  - `created_at` : Waktu PO diterbitkan

**Views (Method):**

- `procurement_view()` : Menampilkan dasbor Pengadaan (daftar pengadaan lengkap dengan progress bar 5 tahap, tombol `+ Buat Pengadaan Baru`, serta pintasan aksi yang menunggu Manajer)
  - Auth: Manager
- `cycle_create()` : **Tahap 1** — Input menu, porsi, sisa stok, & pilihan jaringan/kontrak → hitung kebutuhan bersih dari `RecipeComponent` & kirim tanya harga WA
  - Auth: Manager
- `cycle_detail()` : **Tahap 2 & 3** — Menampilkan progress bar 5 tahap, status tanya harga WA, perbandingan harga/reputasi/anggaran, dan panel persetujuan pesanan (PO)
  - Auth: Manager
- `offer_action()` : **Tahap 2** — Aksi simulasi balasan WA pemasok, *timeout* (alihkan ke pemasok lain), nego ulang via WA, ganti menu, atau batalkan siklus
  - Auth: Manager
- `po_approve()` : **Tahap 3** — Menyetujui rekomendasi PO (terbitkan & kirim PO resmi ke WA pemasok → Tahap 4) atau menolak (kembali ke Tahap 2)
  - Auth: Manager
- `po_detail()` : **Tahap 4 & 5** — Menampilkan progress bar 5 tahap, detail PO, form pencatatan hasil Surat Jalan, panel persetujuan pemasok cadangan, serta ringkasan selesai + tautan ke `finance`
  - Auth: Manager
- `po_receive()` : **Tahap 4 → 5** — Mencatat hasil Surat Jalan (`COMPLETED`, `COMPLETED_ADJUSTED`, atau ditolak → `PENDING_BACKUP_APPROVAL`/`EMERGENCY_MANUAL`), memperbarui skor reputasi, mencari cadangan jika ditolak, dan otomatis membuat `Invoice` di `finance` saat selesai
  - Auth: Manager
- `backup_approve()` : **Tahap 4** — Menyetujui pemasok cadangan (kirim PO cadangan ke WA) atau menolak (cari pemasok cadangan berikutnya)
  - Auth: Manager

**Templates:**

- `procurement_dashboard.html` : Halaman utama modul Pengadaan berisi daftar pengadaan dengan indikator 5 tahap, tombol buat pengadaan baru, dan pintasan aksi tertunda
- `cycle_form.html` : Halaman Tahap 1 — formulir pilih menu, jumlah porsi, sisa stok dapur, dan sumber pemasok (jaringan/kontrak)
- `cycle_detail.html` : Halaman Tahap 2 & 3 — stepper 5 tahap, pantau tanya harga WA, *timeout*, nego/ganti menu, dan persetujuan pesanan (PO)
- `po_detail.html` : Halaman Tahap 4 & 5 — stepper 5 tahap, form pencatatan hasil Surat Jalan (Sesuai / Koreksi Berat / Ditolak), persetujuan pemasok cadangan, dan ringkasan selesai menuju `finance`

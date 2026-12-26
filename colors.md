# KulakAI Design System (`colors.md`)

Acuan warna, tipografi, perataan (*alignment*), dan tata letak vertikal **KulakAI Web**.
Prinsip utama: **Full-Width Typography over Boxes** — antarmuka mengisi lebar layar penuh secara proporsional dengan satu jenis huruf tunggal (**Plus Jakarta Sans**) dan hierarki berbasis ukuran huruf, ketebalan, kontras tinta, serta *whitespace*.

---

## 1. Typography (100% Plus Jakarta Sans)

Seluruh antarmuka — termasuk judul, teks isi, label tahap, nomor PO, nomor Virtual Account, harga Rupiah, dan kuantitas — menggunakan **Plus Jakarta Sans** secara konsisten tanpa font *monospace* terpisah. Seluruh kolom angka tetap menggunakan `font-variant-numeric: tabular-nums` (`.tabular`) agar digit angka sejajar rapi secara vertikal.

---

## 2. Color Palette (Minimalist Paper & Deep Forest)

| Token | Hex | Tailwind Class | Peran |
| :--- | :--- | :--- | :--- |
| `surface` | `#FFFFFF` | `bg-surface` | Kanvas penuh layar (tanpa kartu berbingkai) |
| `subtle` | `#F7F7F5` | `bg-subtle` | Sidebar navigasi kiri dan sorotan baris lembut |
| `line` | `#EBEBE6` | `border-line` | Garis pemisah horizontal tipis (`border-b`) antarseksi/baris |
| `line-input` | `#D4D4CE` | `border-line-input` | Garis input form dan tombol sekunder |
| `ink` | `#121413` | `text-ink` | Judul, nama item, nominal utama |
| `ink-secondary` | `#525754` | `text-ink-secondary` | Teks isi dan informasi pendukung |
| `ink-muted` | `#858A86` | `text-ink-muted` | Label kolom, metadata, keterangan waktu |
| `brand` | `#0B4F3A` | `bg-brand` / `text-brand` | Aksi utama (*Primary CTA*) & status aktif/selesai |
| `brand-hover` | `#073829` | `hover:bg-brand-hover` | Hover aksi utama |
| `warn` | `#B45309` | `text-warn` | Teks status *Pending Approval* / *Unpaid* / *Adjusted* |
| `danger` | `#B91C1C` | `text-danger` | Teks status *Rejected* / *Over Budget* / *Emergency* |

---

## 3. Strict Layout & Alignment Rules

1. **Full-Width Fluid Workspace:** Seluruh halaman (Landing Page maupun 5 modul utama) mengisi penuh lebar viewport dengan padding tepi proporsional (`px-6 md:px-10 lg:px-14`), bukan dipotong sempit di tengah layar.
2. **No Outlined Cards & No Left-Badge Clutter:** Tidak ada bingkai kartu berlapis dan tidak ada *pill badge*/kotak tombol di sebelah kiri judul teks.
3. **Strict Left vs Right Alignment:**
   - **Rata Kiri (`text-left`):** Seluruh teks, nama menu/bahan/pemasok, nomor PO, VA, status, tanggal, dan pasangan *key-value*.
   - **Rata Kanan (`text-right tabular`):** Khusus kolom angka kuantitatif (`Qty`, `Score`, `Unit Price`, `Shipping`, `Deduction`, `Total Amount`) beserta judul kolomnya.
4. **Chronological Vertical Flow (`01 → 05`):** Proses pengadaan mengalir berurutan dari atas ke bawah.

# Panduan Dataset — Tugas 2 (Data Product)

Folder ini digunakan untuk menempatkan dataset yang dipakai dalam dashboard analitik.

> **PENTING:** Jangan pernah melakukan `git commit` atau `git push` file dataset besar (>100MB) langsung ke repository GitHub! File data besar harus diabaikan melalui `.gitignore`.

---

> **Data teks:** boleh jika setiap baris memiliki kolom waktu dan kategori/wilayah. Hasil NLP disimpan sebagai kolom baru dalam Parquet (lihat README utama, bagian Jenis Data).

## Informasi Dataset Kelompok

- **Nama Dataset:** **USGS Global Earthquake Catalog**
- **Sumber Data:** [huggingface.co/datasets/mnemoraorg/usgs-global-earthquake-catalog](https://huggingface.co/datasets/mnemoraorg/usgs-global-earthquake-catalog)
- **Ukuran File Mentah:** 527 MB
- **Jumlah Baris:** 2864890
- **Format File:** CSV

---

## Instruksi Pengunduhan & Penyiapan Data

Tuliskan perintah atau script untuk mengunduh dataset secara otomatis:

```Shell
git clone https://huggingface.co/datasets/mnemoraorg/usgs-global-earthquake-catalog
```

---

## Skema Struktur Kolom Data

| Nama Kolom | Tipe Data | Deskripsi Makna Bisnis |
|------------|:---------:|------------------------|
| `time` | Datetime | Waktu terjadinya gempa bumi (UTC) |
| `latitude` | Float64 | Koordinat lintang lokasi gempa |
| `longitude` | Float64 | Koordinat bujur lokasi gempa |
| `depth` | Float64 | Kedalaman pusat gempa (km) |
| `mag` | Float64 | Besarnya magnitudo gempa |
| `magType` | Utf8 | Jenis pengukuran magnitudo |
| `nst` | Float64 | Jumlah stasiun seismik untuk menentukan lokasi gempa |
| `gap` | Float64 | Celah azimut terbesar antarstasiun seismik (derajat) |
| `dmin` | Float64 | Jarak episentrum ke stasiun terdekat (derajat) |
| `rms` | Float64 | RMS residual waktu tempuh gelombang seismik (detik) |
| `net` | Utf8 | Kode jaringan seismik penyedia informasi |
| `id` | Utf8 | Identitas unik kejadian seismik |
| `updated` | Datetime | Waktu terakhir pembaruan data (UTC) |
| `place` | Utf8 | Deskripsi lokasi geografis gempa |
| `type` | Utf8 | Kategori kejadian seismik |
| `horizontalError` | Float64 | Ketidakpastian posisi horizontal (km) |
| `depthError` | Float64 | Ketidakpastian kedalaman gempa (km) |
| `magError` | Float64 | Ketidakpastian pengukuran magnitudo |
| `magNst` | Float64 | Jumlah stasiun untuk menghitung magnitudo |
| `status` | Utf8 | Status peninjauan data kejadian |
| `locationSource` | Utf8 | Sumber penentuan lokasi gempa |
| `magSource` | Utf8 | Sumber penentuan magnitudo gempa |
# Global Earthquake Analytics

Dashboard analitik interaktif untuk mengeksplorasi katalog gempa bumi global menggunakan Streamlit, DuckDB, Polars, dan Parquet. Proyek ini dikerjakan untuk Tugas 2 mata kuliah **Analisis Big Data**.

Dashboard ditujukan untuk deployment di Streamlit Community Cloud. URL publik dicantumkan setelah deployment tersedia.

---

## Informasi Umum

| Parameter | Keterangan |
|-----------|------------|
| **Tipe Tugas** | Kelompok (2–3 Mahasiswa) |
| **Diumumkan** | Pertemuan 8 (Phase 1); repositori dibagikan Pertemuan 9 |
| **Platform Pengumpulan** | GitHub (fork dari [`UMM-GURU/tugas2-abd-2026`](https://github.com/UMM-GURU/tugas2-abd-2026)) & Streamlit Community Cloud |
| **Bobot Penilaian** | 30% dari Nilai Akhir Mata Kuliah (Sub-CPMK 3 dan 4) |
| **Deadline Final** | Minggu 14 |

## Ringkasan Produk dan Data

Proyek mengolah **USGS Global Earthquake Catalog** (CSV mentah, sekitar 527 MB dan 2.864.890 baris) menjadi artefak Parquet dan ringkasan analitik. Dataset mencakup catatan bertanggal 1 Januari 2001–25 Oktober 2025. Data diproses melalui notebook validasi, pembersihan, feature engineering, konversi Parquet, kueri DuckDB, transformasi Polars, dan analitik lanjutan.

Dashboard mendukung filter global, KPI, analisis temporal, distribusi dan kualitas data, analisis spasial, data explorer berpaginasi, serta evaluasi forecasting jumlah catatan bulanan. Forecast adalah evaluasi historis agregat—bukan prediksi gempa individual atau penilaian bahaya.

Backend dapat membaca artefak lokal (`data/processed/`) atau dataset publik Hugging Face pada revisi commit tetap melalui `hf://`. `ABD_RUNTIME_PROFILE=local` menggunakan kebijakan lokal; `constrained` membatasi DuckDB ke 512 MB dan satu thread. Pengukuran runtime lokal yang direkam mencapai puncak RSS proses 218,24 MiB; ini bukan pengukuran resource di cloud.

---

## Jenis Data

- Data **tabular** (CSV/Parquet), minimal >1 juta baris atau >500 MB, dengan kolom waktu dan kategori/wilayah.
- Data **teks** (ulasan, tweet, berita) boleh, asalkan tiap baris punya metadata (waktu, kategori/wilayah) dan dihitung per dokumen.
- Pemrosesan NLP (sentimen, topik, kata kunci) dilakukan **offline**; dashboard hanya membaca hasilnya dalam Parquet.
- Korpus teks murni tanpa metadata **tidak diterima**.

---

## Tahapan Milestone Pengerjaan (Incremental Milestones)

| Fase | Diberikan | Target Check-in | Deliverable Utama |
|------|:---------:|:---------------:|-------------------|
| **Phase 1: Pitch dan Architecture** | Pertemuan 8 | Pertemuan 10 | Pembentukan tim, fork repositori dan pengisian `identitas.md`, pengajuan proposal topik dan skema arsitektur data di `docs/architecture.md`. |
| **Phase 2: Data Pipeline dan Query Engine** | Pertemuan 10 | Pertemuan 11 | Integrasi DuckDB/Polars backend, skrip ekstraksi data dan caching efisien siap dihubungkan ke Streamlit. |
| **Phase 3: Streamlit UI dan Deploy** | Pertemuan 11 | Pertemuan 12 | Prototype dashboard live di Streamlit Community Cloud, CI hijau di GitHub Actions, pengujian interaktivitas widget dan chart Plotly. |
| **Final Release dan Presentasi** | Pertemuan 12 | Minggu 14 | Final deployment production, video presentasi 3–4 menit, penyelesaian laporan `README.md`. Tautan video dan dashboard di README paling lambat Minggu 14 (lihat **Video Presentasi**). Tidak ada presentasi di kelas. |

---

## Persiapan GitHub

### 1. Fork Repositori Tugas (oleh satu anggota)

Anggota yang berperan **Repo & Deploy Maintainer** melakukan fork repositori berikut ke akun GitHub-nya. Di repo milik akun pribadi, hanya pemilik yang bisa mengatur *Settings* (branch protection, GitHub Actions), jadi pemilik fork sebaiknya sekaligus Maintainer:

https://github.com/UMM-GURU/tugas2-abd-2026

1. Login ke GitHub dan buka repositori di atas.
2. Klik tombol **Fork** di pojok kanan atas.
3. Fork kelompok saat ini berada di [`maullanailhammm/tugas2-abd-2026`](https://github.com/maullanailhammm/tugas2-abd-2026).

### 2. Tambahkan Anggota Lain sebagai Collaborator

Pada repositori hasil fork, buka **Settings → Collaborators → Add people**, lalu undang akun GitHub anggota lain. Setiap anggota wajib menerima undangan tersebut agar dapat melakukan push.

### 3. Clone Repositori

Setiap anggota melakukan clone repositori hasil fork milik ketua:

```bash
git clone https://github.com/maullanailhammm/tugas2-abd-2026.git
cd tugas2-abd-2026
```

### 4. Identitas dan kontribusi

Nama, NIM, akun GitHub, dan peran anggota telah dicatat di [`identitas.md`](identitas.md). Perubahan dikirim melalui branch per peran dan pull request; kontribusi dinilai dari commit akun GitHub masing-masing.

---

## Anggota Tim dan Pembagian Peran

Identitas lengkap (nama, NIM, akun GitHub, peran) dicantumkan di [`identitas.md`](identitas.md). Setiap anggota memegang **satu peran**, dan peran itulah dasar nilai perorangan (lihat [Penilaian](#penilaian)).

| No | Nama | Peran | Wilayah Kerja Utama |
|:--:|------|-------|---------------------|
| 1 | Khoirunnisa Hikmah | **Data Backend** | `src/`, `tests/`, `scripts/`, `notebooks/`, `data/README.md`, dan publikasi dataset olahan di Hugging Face Datasets |
| 2 | Maullana Mariandi | **Aplikasi Frontend + Repo & Deploy Maintainer** | `app.py`, `.streamlit/`, `.github/`, `Dockerfile`, `requirements.txt`, `README.md`, pengaturan repository, dan deployment Streamlit Community Cloud |

Kelompok beranggotakan dua orang; Maullana Mariandi merangkap **Repo & Deploy Maintainer**.

---

## Tautan Produk Data

- **Live Dashboard (Streamlit Community Cloud):** Belum tersedia.
- **Dataset olahan (Hugging Face Datasets):** [maullanailhammm/global-earthquake-analytics](https://huggingface.co/datasets/maullanailhammm/global-earthquake-analytics) — aplikasi menggunakan revisi `cf561def55aad6552dc599fb7bd0b0508b3ffb26`.
- **Video presentasi (3–4 menit):** Belum tersedia.

---

## Prasyarat dan Menjalankan Dashboard Secara Lokal

### 1. Menjalankan Langsung dengan Python (Lokal)
```bash
pip install -r requirements.txt
streamlit run app.py
```
Akses dashboard di browser melalui: `http://localhost:8501`

Mode lokal membutuhkan empat artefak pada `data/processed/`. Jika artefak lokal tidak tersedia, pilih dataset Hugging Face yang telah dipatok:

```powershell
$env:ABD_DATA_SOURCE = "remote"
$env:ABD_HF_DATASET = "maullanailhammm/global-earthquake-analytics"
$env:ABD_HF_REVISION = "cf561def55aad6552dc599fb7bd0b0508b3ffb26"
streamlit run app.py
```

### 2. Menjalankan di Lingkungan Docker (lokal; bukti reprodusibilitas)
```bash
docker build -t bigdata-dashboard .
docker run -p 8501:8501 -e ABD_DATA_SOURCE=remote -e ABD_RUNTIME_PROFILE=constrained bigdata-dashboard
```

Secara default aplikasi membaca data lokal. Untuk membaca dataset Hugging Face pada revisi bawaan, setel `ABD_DATA_SOURCE=remote` sebelum menjalankan Streamlit. Profil opsional `ABD_RUNTIME_PROFILE=constrained` ditujukan untuk lingkungan dengan memori terbatas. Detail pengaturan ada di [`docs/tutorial_deploy.md`](docs/tutorial_deploy.md).

Pada Streamlit Community Cloud, tambahkan konfigurasi berikut di **App settings → Secrets** agar aplikasi memakai dataset remote dan profil memori terbatas:

```toml
ABD_DATA_SOURCE = "remote"
ABD_HF_DATASET = "maullanailhammm/global-earthquake-analytics"
ABD_HF_REVISION = "cf561def55aad6552dc599fb7bd0b0508b3ffb26"
ABD_RUNTIME_PROFILE = "constrained"
```

---

## Deploy dan CI/CD

Langkah lengkap ada di **[`docs/tutorial_deploy.md`](docs/tutorial_deploy.md)**. Ringkasnya:

```text
branch fitur ──PR──▶ GitHub Actions (lint + test) ──lolos + review──▶ merge ke main ──▶ Streamlit Community Cloud deploy otomatis
                                                                                          │
                                         dataset olahan (Parquet) di HuggingFace Datasets ┘  dibaca lewat hf://
```

Streamlit Community Cloud **tidak memakai Docker**: environment dibangun dari `requirements.txt` (dan `packages.txt` untuk paket sistem). `Dockerfile` tetap dipertahankan untuk menjalankan dashboard secara lokal dan dinilai sebagai bukti reprodusibilitas.

Workflow `validate` menjalankan compile, Ruff, dan regression tests yang tidak memerlukan dataset. Job `dataset-regression` mengunduh dataset pada revision SHA yang dikonfigurasi lewat `HF_DATASET_REPO_ID` dan `HF_DATASET_REVISION`, lalu menjalankan seluruh test berbasis data.

---

## Struktur Folder Repositori

```text
.
├── .github/
│   ├── scripts/
│   │   └── bangunkan_app.py     # Membuka dashboard agar tidak tidur (dipakai jaga_app_aktif.yml)
│   └── workflows/
│       ├── lint_check.yml       # CI dan dataset-regression bersyarat
│       └── jaga_app_aktif.yml   # Cron enam jam untuk menjaga dashboard tetap aktif
├── data/
│   └── README.md                # Sumber dan instruksi dataset
├── docs/
│   ├── architecture.md          # Pitch, arsitektur, dan strategi analitik
│   ├── tutorial_deploy.md       # Deploy, CI/CD, HF, Docker, dan cron
│   ├── model_results/           # Bukti evaluasi forecasting
│   ├── benchmark_results/       # Hasil benchmark
│   └── runtime_validation/      # Hasil validasi penggunaan memori
├── src/
│   ├── data_source.py           # Sumber lokal dan remote HF dengan revisi tetap
│   ├── queries.py               # Kueri DuckDB
│   ├── advanced_analytics.py    # Evaluasi model dan insight analitik
│   └── runtime_config.py        # Profil runtime local/constrained
├── notebooks/                   # Pipeline, validasi, analisis, dan benchmark
├── scripts/                     # Utilitas benchmark dan profiling
├── tests/                       # Unit, integrasi, dan regression tests
├── app.py                       # Skrip utama aplikasi Streamlit
├── Dockerfile                   # Container lokal; bukan target deploy Streamlit Cloud
├── identitas.md                 # Nama, NIM, akun GitHub, dan peran anggota
├── requirements.txt             # Dependensi runtime dengan versi tetap
└── README.md                    # Laporan utama proyek tim
```

---

## Insight Utama

1. **Skala data:** katalog berisi 2.864.890 baris dalam file mentah sekitar 527 MB, sehingga pipeline menyimpan hasil olahan sebagai Parquet dan melakukan agregasi dengan DuckDB.
2. **Puncak di periode uji:** pada rentang holdout Jan 2023–Sep 2025, Juli 2025 memiliki 15.550 catatan gempa, tertinggi dalam 33 bulan holdout.
3. **Titik terendah di periode uji:** November 2024 memiliki 9.346 catatan pada rentang holdout yang sama.
4. **Evaluasi MAE:** Ridge Regression memperoleh MAE 965,44 catatan per bulan, lebih rendah dari baseline naïf lag-1 sebesar 1.152,52 pada 33 bulan uji.
5. **Batasan evaluasi:** Ridge memperoleh RMSE 1.419,68 dan R² −0,105; meskipun RMSE lebih rendah dari seasonal naïf (1.589,78), R² negatif menunjukkan kemampuan prediksi tetap terbatas. Hasil ini hanya evaluasi historis jumlah catatan, bukan prediksi gempa atau bahaya seismik.

---

## Etika Data dan UU PDP

Katalog USGS yang digunakan berisi metadata kejadian seismik (waktu, koordinat, magnitudo, kedalaman, dan atribut katalog), bukan data identitas atau kontak individu. Risiko utama adalah salah tafsir visualisasi atau angka sebagai prediksi/penilaian bahaya dan pengaitan lokasi kejadian dengan konteks lain. Dashboard menyajikan statistik agregat dan sampel terbatas, tidak mengungkap identitas personal, dan menyatakan bahwa analisis bukan alat prediksi gempa atau asesmen bahaya. Tim tidak menyimpan token HF di repository; kredensial opsional hanya disimpan melalui Secrets.

---

## Penilaian

Tugas 2 menghasilkan **dua nilai per mahasiswa**: **Sub-CPMK 3** (analitik skala besar, model, dan evaluasi) dan **Sub-CPMK 4** (data app, deployment, Docker, dan etika data). Setiap nilai dihitung dari tiga komponen:

| Komponen | Bobot | Dinilai dari |
|----------|:-----:|--------------|
| **Produk tim** | 40% | Sama untuk semua anggota |
| **Peran perorangan** | 50% | Rubrik sesuai peran di `identitas.md`, hanya dari commit dan PR milik sendiri |
| **Pemahaman perorangan** | 10% | Penjelasan Anda sendiri di video tentang bagian yang Anda kerjakan |

Setiap kriteria dimulai dari 100 dan dikurangi dengan alasan tertulis, seperti Tugas 1. Bobot di tabel berikut adalah bobot di dalam Sub-CPMK yang sama.

### Produk Tim (40%)

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Skala data | 3 | 50% | Dataset > 1 juta baris atau > 500 MB, terverifikasi lewat tautan HF Datasets |
| Relevansi & insight | 3 | 50% | `docs/architecture.md` terisi; minimal 5 butir di bagian **Insight Utama** |
| Dashboard live & berfungsi | 4 | 40% | URL `*.streamlit.app` di README bisa dibuka; semua filter dan grafik berjalan saat dicoba dosen di masa penilaian |
| Video presentasi & demo | 4 | 35% | Video 3–4 menit sesuai isi wajib di bagian **Video Presentasi** di bawah |
| Etika data & UU PDP | 4 | 25% | Bagian **Etika Data dan UU PDP** di README: risiko data pribadi dan cara melindunginya |

### Video Presentasi

Presentasi kelompok **seluruhnya berupa video rekaman** berdurasi **3–4 menit**; tidak ada presentasi di kelas. Unggah ke YouTube (boleh *unlisted*) atau Google Drive yang bisa dibuka siapa saja, lalu cantumkan tautannya di **Tautan Produk Data**. Setiap anggota **tampil dan bersuara** menjelaskan bagian perannya sendiri; penjelasan ini menjadi nilai **Pemahaman perorangan** (anggota yang tidak tampil mendapat 0).

| Perkiraan waktu | Segmen | Penyaji | Wajib terlihat |
|---|---|---|---|
| 0:00–0:20 | Pembuka | bebas | Kelompok dan anggota, pertanyaan bisnis, sumber dan skala data (jumlah baris, ukuran) |
| 0:20–1:00 | Pipeline data | Data Backend | Alur data mentah → Parquet → HF Datasets, contoh query DuckDB, model dan metrik evaluasi (jika ada) |
| 1:00–2:30 | Demo dashboard | Aplikasi Frontend | Dibuka dari URL `*.streamlit.app` (bukan localhost), memakai filter, KPI dan grafik, **2–3 insight utama beserta angkanya** |
| 2:30–3:10 | Repo dan deploy | Maintainer | PR yang di-review, CI hijau, proteksi `main`, redeploy otomatis setelah merge, cron keep-alive, rilis `v1.0` |
| 3:10–3:40 | Etika dan penutup | bebas | Risiko data pribadi dan UU PDP, keterbatasan analisis, kesimpulan |

Nilai video dimulai dari 100 dan dikurangi:

| Temuan | Pengurangan |
|---|---|
| Durasi di luar 3:00–4:15 | −10 |
| Segmen wajib tidak ada | −10 per segmen |
| Demo dari localhost, bukan URL Streamlit Cloud | −15 |
| Insight hanya membaca grafik, tanpa angka dan maknanya | −10 |
| Suara atau tampilan tidak jelas | −5 |
| Tautan tidak ada atau tidak bisa dibuka | nilai video 0 |

Kelompok dengan anggota kurang dari tiga tetap menyajikan semua segmen.

**Dashboard harus tetap live** sampai nilai diumumkan: dosen membuka URL dan mencoba filter serta grafik sendiri (Langkah 8 tutorial menjaga aplikasi tidak tidur).

### Rubrik Peran (50%)

Bukti diambil dari **commit dan pull request akun GitHub Anda sendiri**: baris yang Anda tulis (dilihat dengan `git blame`) di wilayah peran Anda. Pekerjaan anggota lain di wilayah peran Anda tidak dihitung untuk Anda; membantu peran lain boleh, tetapi tidak menggantikan pekerjaan di peran sendiri.

**Data Backend** — wilayah: `src/`, `tests/`, `scripts/`, `notebooks/`, `data/README.md`

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Pipeline data skala besar | 3 | 40% | Skrip unduh dan pembersihan yang bisa dijalankan ulang; DuckDB/Polars (bukan Pandas); pemrosesan out-of-core; output Parquet; data besar tidak di-commit |
| Analitik lanjutan & evaluasi model | 3 | 35% | Minimal satu analitik lanjutan (ML, NLP/sentimen, forecasting, clustering, atau deteksi anomali) dengan data latih/uji, metrik evaluasi (F1, RMSE, AUC, dll.), dan strategi hemat memori |
| Kualitas data & test | 3 | 25% | Aturan validasi dan penanganan null/duplikat; minimal 3 test sendiri di `tests/` |
| Query engine untuk dashboard | 4 | 60% | `src/queries.py` dipakai `app.py`: kueri berparameter (`?`), agregasi di DuckDB, data dibaca dari HF Datasets (`hf://`) |
| Dokumentasi & publikasi data | 4 | 40% | `data/README.md` diisi sendiri; Parquet olahan dipublikasikan di HuggingFace Datasets |

**Aplikasi Frontend** — wilayah: `app.py`, `pages/`, `.streamlit/config.toml`

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Analisis & narasi insight | 3 | 100% | Minimal 5 narasi insight di dashboard yang menjelaskan grafik dan hasil model |
| Interaktivitas | 4 | 30% | Minimal 3 widget filter; hasil kosong ditangani dengan pesan, bukan error |
| Visualisasi | 4 | 35% | Minimal 6 grafik Plotly/Altair, minimal 3 jenis, dengan judul dan label sumbu |
| Performa & caching | 4 | 20% | `@st.cache_data`/`@st.cache_resource`; data mentah tidak dibaca langsung di aplikasi |
| Tata letak & KPI | 4 | 15% | Kartu KPI (`st.metric`), tab/kolom, filter di sidebar |

**Repo & Deploy Maintainer** — wilayah: `.github/`, `Dockerfile`, `requirements.txt`, `packages.txt`, `README.md`

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Reprodusibilitas & pengujian otomatis | 3 | 100% | `requirements.txt` dengan versi; CI menjalankan `pytest` dan hijau di `main`; README menjelaskan cara menjalankan |
| Alur kerja Git & pull request | 4 | 35% | Branch protection + status check wajib di `main`; minimal 5 PR di-merge, mayoritas di-review anggota lain; pesan commit bermakna |
| Deploy & Docker | 4 | 40% | Aplikasi live dari `main` di Streamlit Community Cloud; tidak ada token/rahasia di repo; `Dockerfile` menjalankan Streamlit |
| Dokumentasi & rilis | 4 | 25% | README tanpa isian template, AI disclosure terisi, rilis/tag `v1.0` |

Kelompok 2 orang: anggota yang merangkap Maintainer dinilai dengan rata-rata rubrik kedua perannya. Mahasiswa yang mengerjakan sendiri memegang ketiga peran.

### Aturan Kontribusi

- Anggota **tanpa commit sendiri** di wilayah perannya mendapat nilai peran 0.
- Kerjakan bertahap: commit sendiri yang hanya tersebar di kurang dari 3 hari mengurangi nilai peran 10 poin.
- Akun GitHub di `identitas.md` harus sama dengan akun yang dipakai untuk commit, karena kontribusi dihitung dari riwayat commit. Pastikan email commit terhubung ke akun GitHub (*Settings → Emails*).
- Baris `identitas.md` yang belum diisi nama dan NIM mengurangi 10 poin di tiap Sub-CPMK.

---

## Pernyataan Penggunaan AI (AI Disclosure Statement)

Pernyataan untuk sinkronisasi dan dokumentasi ini:
- **Apakah menggunakan AI?** Ya.
- **Alat:** GitHub Copilot.
- **Komponen yang dibantu:** audit resolusi konflik merge dan penyelarasan dokumentasi dengan implementasi repository.
- **Komitmen Tim:** Seluruh anggota meninjau perubahan akhir, memahami kode yang diserahkan, dan bertanggung jawab atas integritas serta fungsionalitas aplikasi saat evaluasi.
